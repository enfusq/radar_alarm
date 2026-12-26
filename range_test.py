#!/usr/bin/env python3
"""Record range tests at ~105 Hz, 1-15 m, no averaging between readings.

  python range_test.py empty                 record the scene without the target first
  python range_test.py plane-nose 5          then the target at a measured 5 m
Everything is saved in recordings/. Do not move the radar after "empty".
"""
import argparse
import time
from pathlib import Path

import numpy as np
from acconeer.exptool import a121

from fast_distance import UNIT, connect

STEP = 96  # 24 cm
SECTIONS = [(0.96, 4.8, 8), (4.8, 8.16, 24), (8.16, 11.52, 72), (11.52, 15.6, 134)]
OUT = Path(__file__).resolve().parent / "recordings"


def record(port, seconds, gain):
    subs = [a121.SubsweepConfig(
        start_point=round(a / UNIT), num_points=round((b - a) / (STEP * UNIT)), step_length=STEP,
        profile=a121.Profile.PROFILE_5, hwaas=h, receiver_gain=gain,
        prf=a121.PRF.PRF_6_5_MHz) for a, b, h in SECTIONS]
    ready = a121.IdleState.READY
    cfg = a121.SessionConfig(a121.SensorConfig(
        subsweeps=subs, sweeps_per_frame=1, frame_rate=None, double_buffering=True,
        inter_frame_idle_state=ready, inter_sweep_idle_state=ready), extended=False)
    metres = np.concatenate([(s.start_point + np.arange(s.num_points) * STEP) * UNIT for s in subs])
    client, data, ticks, saturated = connect(port), [], [], 0
    try:
        client.setup_session(cfg)
        client.start_session()
        begin = time.monotonic()
        while time.monotonic() - begin < seconds:
            r = client.get_next()
            data.append(np.concatenate([f.ravel() for f in r.subframes]))
            ticks.append(r.tick)
            saturated += r.data_saturated
        client.stop_session()
    finally:
        client.close()
    hz = (len(ticks) - 1) / ((ticks[-1] - ticks[0]) / 1000)
    return np.array(data), metres, np.array(ticks), hz, saturated


def save(label, distance, gain, y, m, ticks):
    OUT.mkdir(exist_ok=True)
    name = time.strftime("%Y%m%d-%H%M%S_") + label + (f"_{distance:g}m" if distance else "")
    np.savez_compressed(OUT / f"{name}.npz", y=y, metres=m, ticks=ticks, gain=gain, distance=distance or 0)
    return name


def analyse(y, m, distance, empty):
    """Compare a recording with the empty scene, looking within 1 m of the distance."""
    bg, sd = empty.mean(0), empty.std(0)
    noise = np.hypot(np.maximum(sd, 1e-6), 0.05 * np.abs(bg))  # 5 %: flicker of still echoes
    score = np.abs(y - bg) / noise
    near = np.abs(m - distance) <= 1.0
    if not near.any():
        raise SystemExit("That distance is outside 1-15 m.")
    limit = 3.5  # noise alone crosses this about once in 30 s over all points
    k = np.where(near)[0][np.sqrt((score[:, near] ** 2).mean(0)).argmax()]
    return dict(
        seen=100 * (score[:, near].max(1) > limit).mean(),
        elsewhere=100 * (score[:, ~near].max(1) > limit).mean(),
        peak=m[k], snr=10 * np.log10(max(1e-3, (score[:, k] ** 2).mean() - 1)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("label", help='"empty" or a name such as plane-nose')
    ap.add_argument("distance", type=float, nargs="?", help="measured distance in metres")
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--seconds", type=float, default=10)
    ap.add_argument("--gain", type=int, default=14)
    args = ap.parse_args()
    if args.label != "empty" and args.distance is None:
        ap.error("give the measured distance, for example: plane-nose 5")
    empties = sorted(OUT.glob("*_empty.npz"))
    if args.label != "empty" and not empties:
        ap.error('record "empty" first')

    y, m, ticks, hz, saturated = record(args.port, args.seconds, args.gain)
    name = save(args.label, args.distance, args.gain, y, m, ticks)
    print(f"Saved recordings/{name}.npz: {len(y)} readings at {hz:.0f} Hz"
          + (f", {saturated} SATURATED (retry all with --gain {args.gain - 3})" if saturated else ""))
    if args.label == "empty":
        return

    ref = np.load(empties[-1])
    if int(ref["gain"]) != args.gain:
        raise SystemExit("The last empty recording used another gain; record empty again.")
    r = analyse(y, m, args.distance, ref["y"])
    print(f"Target zone {args.distance:g} m +/- 1 m: seen in {r['seen']:.0f}% of readings, "
          f"strongest at {r['peak']:.1f} m, signal over noise {r['snr']:.0f} dB")
    print(f"Changes elsewhere: {r['elsewhere']:.0f}% of readings"
          + ("  <- movement outside the target zone; record 'empty' again." if r["elsewhere"] > 5 else ""))


if __name__ == "__main__":
    main()
