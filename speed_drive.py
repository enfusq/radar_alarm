#!/usr/bin/env python3
"""Drive-speed measurement on an empty road at constant speed.

The road surface is the reflector: aim the radar FORWARD and slightly DOWN so the
beam hits the road ~3-20 m ahead (past the hood). The road is stationary and the car
moves toward it, so Doppler reads ~ -v*cos(tilt) ~= -v (full car speed) and a constant
speed gives a steady, lockable peak. num_points=1 keeps the sweep rate high enough for
highway speeds (max_speed 40 m/s = 144 km/h, no aliasing).

  .venv/bin/python speed_drive.py --check          # is the beam on the road? (before driving)
  .venv/bin/python speed_drive.py                  # scan depths, lock the best, report 5 s
  .venv/bin/python speed_drive.py --seconds 20     # longer, tighter estimate
  .venv/bin/python speed_drive.py --depth 8        # measure one depth only
  .venv/bin/python speed_drive.py --hwaas 128      # force more averaging (weak/wet road)
"""
import argparse
import time

import numpy as np
from acconeer.exptool import a121
from acconeer.exptool.a121.algo.speed import Detector, DetectorConfig

from fast_distance import connect, UNIT

DEPTHS_M = (2, 3, 4, 6, 8, 10, 12, 15, 20)


def check_beam(client, seconds=3.0):
    """High-sensitivity range scan: is the beam hitting a reflector at range?"""
    sub = a121.SubsweepConfig(
        start_point=round(0.24 / UNIT), num_points=round((24 - 0.24) / (48 * UNIT)),
        step_length=48, profile=a121.Profile.PROFILE_5, hwaas=256,
        receiver_gain=14, prf=a121.PRF.PRF_5_2_MHz)
    cfg = a121.SessionConfig(a121.SensorConfig(
        subsweeps=[sub], sweeps_per_frame=1, frame_rate=None, double_buffering=True,
        inter_frame_idle_state=a121.IdleState.READY, inter_sweep_idle_state=a121.IdleState.READY),
        extended=False)
    m = (sub.start_point + np.arange(sub.num_points) * 48) * UNIT
    client.setup_session(cfg)
    client.start_session()
    frames = []
    begin = time.monotonic()
    try:
        while time.monotonic() - begin < seconds:
            frames.append(np.abs(np.concatenate([f.ravel() for f in client.get_next().subframes])))
    finally:
        client.stop_session()
    mean = np.mean(frames, 0)
    far = mean[m >= 2.0]
    noise = float(np.median(far))
    peaks = [(float(m[i]), float(mean[i])) for i in np.where(mean > 3 * noise)[0] if m[i] >= 2.0]
    print(f"Beam check ({seconds:.0f} s, HWAAS 256). Noise floor beyond 2 m: {noise:.1f}")
    print("Range profile (every 2 m):")
    for t in np.arange(2, 24.1, 2):
        i = int(np.argmin(np.abs(m - t)))
        print(f"  {m[i]:5.2f} m : {mean[i]:9.1f}")
    if peaks:
        best = max(peaks, key=lambda p: p[1])
        road = [p for p in peaks if p[0] >= 3.0]
        print(f"-> Strongest return {best[0]:.1f} m ({best[1] / noise:.0f}x noise).")
        if road:
            rb = max(road, key=lambda p: p[1])
            print(f"-> Beam hits the road at range ({rb[0]:.1f} m, {rb[1] / noise:.0f}x). "
                  "Aim looks good for a speed lock.")
        else:
            print(f"-> Only a close return (~{best[0]:.1f} m = hood / near road). "
                  "Aim farther out at the road 3-20 m ahead; a steep tilt reduces "
                  "the measured speed by cos(tilt).")
    else:
        print("-> No return beyond 2 m (noise floor only). "
              "Aim forward and slightly down at the road 3-20 m ahead.")
    return bool(peaks)


def measure_depth(client, sid, m, seconds, max_speed, threshold, num_bins=64, hwaas=None):
    dc = DetectorConfig(max_speed=max_speed, num_bins=num_bins, threshold=threshold,
                        start_point=round(m / UNIT), num_points=1, hwaas=hwaas)
    det = Detector(client=client, sensor_id=sid, detector_config=dc)
    det.start()
    try:
        vals, ratios = [], []
        begin = time.monotonic()
        while time.monotonic() - begin < seconds:
            r = det.get_next()
            vals.append(float(np.ravel(r.speed_per_depth)[0]))
            psd = np.ravel(r.extra_result.psd)
            thr = float(np.ravel(r.extra_result.actual_thresholds)[0])
            ratios.append(psd.max() / thr if thr else 0.0)
    finally:
        det.stop()
    return np.asarray(vals), np.asarray(ratios)


def report(m, vals, ratios):
    v = vals
    med = float(np.median(v))
    locked = max(ratios) >= 5.0 and v.std() < max(2.0, 0.2 * abs(med))
    print(f"Depth {m} m, {len(v)} frames, peak {max(ratios):.1f}x threshold")
    print(f"  median {med:+6.2f} m/s = {med * 3.6:+6.1f} km/h   (car speed = |median|)")
    print(f"  mean {v.mean():+6.2f}  std {v.std():5.2f}  "
          f"p10 {np.percentile(v, 10):+.1f}  p90 {np.percentile(v, 90):+.1f}")
    if locked:
        print(f"  LOCKED  ->  car speed {abs(med):.2f} m/s = {abs(med) * 3.6:.1f} km/h")
    elif abs(med) < 1.0 and max(ratios) >= 5.0:
        print("  LOCKED at ~0 -> car body (co-moving) or stopped; aim at the road, not the hood.")
    else:
        print("  NO LOCK (noise) - no coherent reflector in the beam; check aim / rain.")
    return locked


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--check", action="store_true", help="range scan only: is the beam on the road?")
    ap.add_argument("--depth", type=float, help="measure only this depth (m); default = auto-scan")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--scan-seconds", type=float, default=1.5)
    ap.add_argument("--max-speed", type=float, default=40.0)
    ap.add_argument("--threshold", type=float, default=2.0)
    ap.add_argument("--hwaas", type=int, help="force HWAAS (default: detector auto)")
    args = ap.parse_args()

    client = connect(args.port)
    try:
        if args.check:
            check_beam(client)
            return
        sid = next(iter(client.server_info.sensor_infos))
        kw = dict(max_speed=args.max_speed, threshold=args.threshold, hwaas=args.hwaas)
        if args.depth is not None:
            report(args.depth, *measure_depth(client, sid, args.depth, args.seconds, **kw))
            return
        print("Scanning depths for the strongest Doppler lock...")
        scores = []
        for m in DEPTHS_M:
            _, ratios = measure_depth(client, sid, m, args.scan_seconds, **kw)
            scores.append((max(ratios), m))
            print(f"  {m:4.1f} m : peak {max(ratios):6.1f}x threshold")
        best = max(scores)[1]
        print(f"\nStrongest lock at {best} m -> measuring {args.seconds:.0f} s there.\n")
        report(best, *measure_depth(client, sid, best, args.seconds, **kw))
    finally:
        client.close()


if __name__ == "__main__":
    main()