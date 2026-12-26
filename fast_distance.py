#!/usr/bin/env python3
"""Fast A121 distance / "something appeared" reader (Exploration Server firmware).

  pip install acconeer-exptool scipy
  python fast_distance.py --range 5              strongest echo, 0.8-5 m
  python fast_distance.py --range 5 --learn 3    learn the scene, report only changes
  python fast_distance.py --window 1.9 3.1       track one zone at the highest rate
"""
import argparse
import time
from collections import deque

import numpy as np
from acconeer.exptool import a121

UNIT = 0.0025  # metres per range point
STEP = 48      # 12 cm between points
PRF = a121.PRF
# range: (section edges in m, pulses averaged per section, pulse rate, double buffering)
RANGES = {
    5: ([0.24, 2.4, 3.6, 5.04], [16, 48, 128], PRF.PRF_15_6_MHz, True),
    10: ([0.24, 3.12, 5.04, 7.44, 10.08], [32, 48, 112, 240], PRF.PRF_8_7_MHz, True),
    15: ([0.24, 3.12, 6.0, 10.08, 15.0], [32, 48, 80, 240], PRF.PRF_6_5_MHz, False),
}


def build(args, gain):
    if args.window:
        edges, hwaas, double = list(args.window), [128], True
        prf = next(p for p in (PRF.PRF_15_6_MHz, PRF.PRF_8_7_MHz, PRF.PRF_6_5_MHz)
                   if p.mmd >= edges[1])
    else:
        edges, hwaas, prf, double = RANGES[args.range]
    subs = [
        a121.SubsweepConfig(
            start_point=round(a / UNIT), num_points=max(3, round((b - a) / (STEP * UNIT))),
            step_length=STEP, profile=a121.Profile.PROFILE_5, hwaas=h,
            receiver_gain=gain, prf=prf)
        for a, b, h in zip(edges, edges[1:], hwaas)
    ]
    ready = a121.IdleState.READY
    cfg = a121.SessionConfig(a121.SensorConfig(
        subsweeps=subs, sweeps_per_frame=1, frame_rate=None, double_buffering=double,
        inter_frame_idle_state=ready, inter_sweep_idle_state=ready), extended=False)
    metres = np.concatenate([(s.start_point + np.arange(s.num_points) * STEP) * UNIT for s in subs])
    return cfg, metres


def connect(port):
    for attempt in range(5):  # the first try after a disconnect often times out
        try:
            return a121.Client.open(serial_port=port, override_baudrate=2_000_000)
        except Exception as e:
            error = e
            time.sleep(0.5)
    raise SystemExit(f"Cannot connect to {port}: {error}")


def num(lo, hi, name):
    """argparse type: a number in [lo, hi], with a clear error outside it."""
    def check(text):
        value = float(text)
        if not lo <= value <= hi:
            raise argparse.ArgumentTypeError(
                "%s must be %g..%g (got %g)" % (name, lo, hi, value))
        return value
    return check


def interpolate(amp, metres, i):
    if i == 0 or i == len(amp) - 1:
        return metres[i]
    a, b, c = amp[i - 1:i + 2]
    q = a - 2 * b + c
    return metres[i] + (np.clip(0.5 * (a - c) / q, -1, 1) * STEP * UNIT if q else 0.0)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--range", type=int, choices=RANGES, default=5)
    ap.add_argument("--window", type=float, nargs=2, metavar=("FROM", "TO"))
    ap.add_argument("--gain", type=int, default=14, help="lowered automatically on saturation")
    ap.add_argument("--avg", type=int, default=4, help="sliding average, readings")
    ap.add_argument("--learn", type=float, default=0, metavar="SECONDS")
    ap.add_argument("--threshold", type=float, default=8, help="times the learned noise")
    ap.add_argument("--flicker", type=float, default=0.05,
                    help="with --learn: tolerated change of still echoes (0.05 = 5%%)")
    ap.add_argument("--min", type=float, default=0.8,
                    help="without --learn: ignore the radar's own leakage closer than this (m)")
    ap.add_argument("--seconds", type=float, default=0, help="0 = until Ctrl+C")
    args = ap.parse_args()

    client = connect(args.port)
    gain, dists, hits, ticks = args.gain, [], 0, []
    try:
        while True:  # restarts only to lower the gain
            cfg, metres = build(args, gain)
            client.setup_session(cfg)
            client.start_session()
            ring, learned, bg, sd = deque(maxlen=args.avg), [], None, None
            dists, hits, ticks = [], 0, []
            begin, shown, saturated = time.monotonic(), 0.0, False
            try:
                while True:
                    r = client.get_next()
                    if r.data_saturated:
                        saturated = True
                        break
                    ring.append(np.concatenate([f.ravel() for f in r.subframes]))
                    if len(ring) < args.avg:
                        continue
                    z, now = np.mean(ring, axis=0), time.monotonic()
                    if args.learn and bg is None:
                        learned.append(z)
                        if now - begin >= args.learn:
                            bg = np.mean(learned, axis=0)
                            sd = np.std(learned, axis=0)
                            # Strong still echoes flicker with tiny vibrations, so allow
                            # for a share of their strength as well as the plain noise.
                            sd = np.hypot(np.maximum(sd, np.median(sd)), args.flicker * np.abs(bg))
                            begin = now
                            print("Scene learned; reporting changes.")
                        continue
                    if bg is None:
                        amp = np.abs(z)
                        found = True
                        score = np.where(metres >= args.min, amp, 0)
                    else:
                        amp = np.abs(z - bg)
                        score = amp / sd
                        found = score.max() > args.threshold
                    i = int(score.argmax())
                    d = interpolate(amp, metres, i)
                    ticks.append(r.tick)
                    hits += found
                    if found:
                        dists.append(d)
                    if now - shown > 0.2:
                        shown = now
                        print(f"DETECTED {d:6.3f} m  strength {score[i]:.1f}" if found else "CLEAR", flush=True)
                    if args.seconds and now - begin >= args.seconds:
                        break
            finally:
                client.stop_session()
            if not saturated:
                break
            if gain <= 4:
                raise SystemExit("Echo still saturates at the lowest gain")
            gain -= 3
            print(f"Echo too strong, lowering gain to {gain}")
    except KeyboardInterrupt:
        pass
    finally:
        client.close()
    if len(ticks) > 1:
        hz = (len(ticks) - 1) / max(1e-3, (ticks[-1] - ticks[0]) / 1000)
        spread = f", spread {np.std(dists) * 1000:.1f} mm around {np.median(dists):.3f} m" if dists else ""
        print(f"{hz:.0f} Hz, detected in {hits}/{len(ticks)} readings{spread}, gain {gain}")


if __name__ == "__main__":
    main()
