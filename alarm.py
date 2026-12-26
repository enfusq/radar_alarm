#!/usr/bin/env python3
"""Range ranger: report the target's distance on a fixed cadence.

Searches 0.6-15 m, learns the static scene, then tracks whatever changes
inside the zone. Every --period seconds it prints the target's distance;
inside INNER_M (5 m) the line is marked "inner".

  .venv/bin/python alarm.py                # learn 3 s, then report every 3 s
  .venv/bin/python alarm.py --seconds 60   # stop after 60 s
  .venv/bin/python alarm.py --period 1     # report every second
  .venv/bin/python alarm.py --learn 0      # no learning: strongest echo wins
"""
import argparse
import time

import numpy as np
from acconeer.exptool import a121

from fast_distance import connect, interpolate, num, UNIT

END_M = 15.0       # search range
MIN_M = 0.6        # skip the radar's own leakage below this
INNER_M = 5.0      # inner zone: the announce distance
STEP = 48          # 12 cm range bins
HWAAS = 32         # ~99 Hz at 15 m coverage, 92% far detection
GAIN = 10          # compromise between soft targets (8) and hard ones (14)
THRESHOLD = 8.0    # a change must exceed this x the learned noise
CONFIRM = 2        # consecutive changed frames to lock on
QUIET = 3          # consecutive quiet frames to drop the target


def build():
    """One 0.24-15 m subsweep; PRF 6.5 has MMD 18.5 m, enough for END_M."""
    sub = a121.SubsweepConfig(
        start_point=round(0.24 / UNIT),
        num_points=round((END_M - 0.24) / (STEP * UNIT)),
        step_length=STEP, profile=a121.Profile.PROFILE_5,
        hwaas=HWAAS, receiver_gain=GAIN, prf=a121.PRF.PRF_6_5_MHz)
    ready = a121.IdleState.READY
    cfg = a121.SessionConfig(a121.SensorConfig(
        subsweeps=[sub], sweeps_per_frame=1, frame_rate=None,
        double_buffering=True, inter_frame_idle_state=ready,
        inter_sweep_idle_state=ready), extended=False)
    metres = (sub.start_point + np.arange(sub.num_points) * STEP) * UNIT
    return cfg, metres


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0", help="serial port of the A121")
    ap.add_argument("--seconds", type=num(0, 86400, "seconds"), default=0,
                    help="stop after N s (0-86400); 0 = run until Ctrl+C")
    ap.add_argument("--learn", type=num(0, 60, "learn"), default=3.0,
                    help="background learning time, s (0-60); 0 = off")
    ap.add_argument("--period", type=num(0.1, 60, "period"), default=3.0,
                    help="report interval, s (0.1-60)")
    ap.add_argument("--threshold", type=num(0.5, 100, "threshold"), default=THRESHOLD,
                    help="change must exceed this x the learned noise (0.5-100)")
    args = ap.parse_args()

    cfg, metres = build()
    zone = (metres >= MIN_M) & (metres <= END_M)
    idx = np.flatnonzero(zone)

    client = connect(args.port)
    client.setup_session(cfg)
    client.start_session()
    learned, bg, sd = [], None, None
    ticks, hits = [], 0
    streak = quiet = 0
    inside = False
    dist = 0.0
    begin = time.monotonic()
    next_report = begin + args.period
    try:
        while True:
            r = client.get_next()
            ticks.append(r.tick)
            row = np.abs(np.concatenate([f.ravel() for f in r.subframes]))
            now = time.monotonic()
            if bg is None:
                if not args.learn:
                    bg = np.zeros_like(row)
                    sd = np.ones_like(row)
                else:
                    learned.append(row)
                    if now - begin < args.learn:
                        continue
                    bg = np.mean(learned, 0)
                    sd = np.std(learned, 0)
                    # strong still echoes flicker with tiny vibrations: allow a
                    # share of their strength as well as the plain noise
                    sd = np.hypot(np.maximum(sd, np.median(sd)), 0.05 * np.abs(bg))
                    print("scene learned; watching %.1f-%.1f m" % (MIN_M, END_M),
                          flush=True)
                continue
            score = np.abs(row - bg)[zone] / sd[zone]
            changed = score.max() > args.threshold
            hits += changed
            if changed:
                streak += 1
                quiet = 0
                if streak >= CONFIRM:
                    inside = True
                    dist = interpolate(row, metres, idx[int(score.argmax())])
            else:
                quiet += 1
                streak = 0
                if inside and quiet >= QUIET:
                    inside = False
            if now >= next_report:
                next_report = now + args.period
                if inside:
                    line = "target at %.2f m" % dist
                    if dist < INNER_M:
                        line += "  inner"
                    print(line, flush=True)
                else:
                    print("clear", flush=True)
            if args.seconds and now - begin >= args.seconds:
                break
    except KeyboardInterrupt:
        pass
    finally:
        client.stop_session()
        client.close()
    hz = ((len(ticks) - 1) / max(1e-3, (ticks[-1] - ticks[0]) / 1000)
          if len(ticks) > 1 else 0.0)
    print("%d frames at %.0f Hz, %d changed readings" % (len(ticks), hz, hits))


if __name__ == "__main__":
    main()