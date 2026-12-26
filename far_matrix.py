#!/usr/bin/env python3
"""Rate-vs-detection matrix: can a 15 m-coverage profile still detect far echoes?

Each config covers 0.24-15 m (PRF 6.5, MMD 18.5 m) at one (hwaas, step) setting.
Two detection zones are reported per config:
  far  (>= FAR_M,  3x noise)  the ~7 m reflector
  outer (> FAR2_M, 2x noise)  the weak 11.5/13.2 m reflections (15 m proxy)
Plus frame rate (Hz), peak SNR, median echo range, and range jitter.

  .venv/bin/python far_matrix.py             # full matrix
  .venv/bin/python far_matrix.py --seconds 6
"""
import argparse
import time

import numpy as np
from acconeer.exptool import a121

from fast_distance import connect, UNIT

FAR_M = 6.5          # far-zone edge: ceiling smear ends ~6.2 m, far reflector starts ~7 m
FAR2_M = 10.5        # outer zone: weak 11.5/13.2 m reflections = the 15 m proxy
PRF = a121.PRF.PRF_6_5_MHz
PROFILE = a121.Profile.PROFILE_5

# (hwaas, step length in points) -> 48 pts = 12 cm, 96 = 24 cm, 192 = 48 cm
MATRIX = [
    (128, 48, "ref 12cm"),
    (64, 48, "12cm"),
    (32, 48, "12cm"),
    (16, 48, "12cm"),
    (32, 96, "24cm"),
    (16, 96, "24cm"),
    (8, 96, "24cm"),
    (16, 192, "48cm"),
]


def session(sub):
    ready = a121.IdleState.READY
    return a121.SessionConfig(a121.SensorConfig(
        subsweeps=[sub], sweeps_per_frame=1, frame_rate=None, double_buffering=True,
        inter_frame_idle_state=ready, inter_sweep_idle_state=ready), extended=False)


def run(client, hwaas, step_pts, seconds, gain=14):
    sub = a121.SubsweepConfig(
        start_point=round(0.24 / UNIT),
        num_points=max(3, round((15.04 - 0.24) / (step_pts * UNIT))),
        step_length=step_pts, profile=PROFILE, hwaas=hwaas,
        receiver_gain=gain, prf=PRF)
    metres = (sub.start_point + np.arange(sub.num_points) * step_pts) * UNIT
    client.setup_session(session(sub))
    client.start_session()
    frames, ticks = [], []
    begin = time.monotonic()
    try:
        while time.monotonic() - begin < seconds:
            r = client.get_next()
            frames.append(np.abs(np.concatenate([f.ravel() for f in r.subframes])))
            ticks.append(r.tick)
    finally:
        client.stop_session()
    z = np.array(frames)
    hz = (len(ticks) - 1) / ((ticks[-1] - ticks[0]) / 1000) if len(ticks) > 1 else 0.0

    def zone_stats(edge, thr):
        zz = metres >= edge
        idxs = np.flatnonzero(zz)
        peaks, snrs, rngs = [], [], []
        for row in z:
            base = np.median(row[zz])
            pk = idxs[int(row[zz].argmax())]
            peaks.append(row[pk] > thr * base)
            snrs.append(row[pk] / base if base else 0.0)
            rngs.append(metres[pk])
        return (100 * np.mean(peaks), float(np.mean(snrs)),
                float(np.median(rngs)), 100 * np.std(rngs))

    d1, s1, e1, j1 = zone_stats(FAR_M, 3)
    d2, s2, e2, j2 = zone_stats(FAR2_M, 2)
    return dict(pts=sub.num_points, hz=hz,
                d1=d1, snr1=s1, echo1=e1, jit1=j1,
                d2=d2, snr2=s2, echo2=e2, jit2=j2)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--seconds", type=float, default=4.0)
    args = ap.parse_args()

    client = connect(args.port)
    print("far zone >= %.1f m (3x noise)   |   outer zone >= %.1f m (2x noise)" % (FAR_M, FAR2_M))
    print("%-14s %5s %8s %8s %8s %8s %8s %8s %8s" %
          ("config", "pts", "Hz", "det1%", "SNR1", "echo1", "det2%", "SNR2", "echo2"))
    try:
        for hwaas, step_pts, label in MATRIX:
            r = run(client, hwaas, step_pts, args.seconds)
            print("%-6s h%-4d %4d %8.1f %7.0f%% %6.1f %8.2f %7.0f%% %6.1f %8.2f" %
                  (label, hwaas, r["pts"], r["hz"], r["d1"], r["snr1"], r["echo1"],
                   r["d2"], r["snr2"], r["echo2"]))
    finally:
        client.close()


if __name__ == "__main__":
    main()