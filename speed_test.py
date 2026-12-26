#!/usr/bin/env python3
"""Measure speed (Doppler) with the A121 speed detector.

  .venv/bin/python speed_test.py                 # default car config, 5 s
  .venv/bin/python speed_test.py --max-speed 60 --seconds 10
"""
import argparse
import time

import numpy as np
from acconeer.exptool.a121.algo.speed import Detector, DetectorConfig

from fast_distance import connect


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--max-speed", type=float, default=40.0, help="m/s (~x3.6 = km/h)")
    ap.add_argument("--start-point", type=int, default=1200, help="depth to measure (points; x0.0025 = m)")
    ap.add_argument("--num-points", type=int, default=1)
    ap.add_argument("--num-bins", type=int, default=128, help="velocity bins (res = max_speed/num_bins)")
    ap.add_argument("--threshold", type=float, default=10.0)
    ap.add_argument("--seconds", type=float, default=5.0)
    args = ap.parse_args()

    config = DetectorConfig(
        max_speed=args.max_speed, num_bins=args.num_bins, threshold=args.threshold,
        start_point=args.start_point, num_points=args.num_points)
    client = connect(args.port)
    sensor_id = next(iter(client.server_info.sensor_infos))  # this module: slot 1
    detector = Detector(client=client, sensor_id=sensor_id, detector_config=config)
    detector.start()
    speeds, walls = [], []
    begin = time.monotonic()
    try:
        while time.monotonic() - begin < args.seconds:
            r = detector.get_next()
            speeds.append(float(r.max_speed))
            walls.append(time.monotonic())
    finally:
        detector.stop()
        client.close()

    s = np.asarray(speeds)
    span = walls[-1] - walls[0] if len(walls) > 1 else 0
    hz = (len(walls) - 1) / span if span > 0 else 0
    print(f"{len(s)} frames at {hz:.0f} Hz over {args.seconds:.0f} s "
          f"(max_speed setting {args.max_speed} m/s, depth {args.start_point * 0.0025:.2f} m)")
    print(f"speed  median {np.median(s):6.2f} m/s  mean {s.mean():6.2f}  "
          f"std {s.std():5.2f}  min {s.min():6.2f}  max {s.max():6.2f}")
    print(f"       median {np.median(s) * 3.6:6.1f} km/h")
    # show the distribution so a clean lock vs noise is visible
    hist, edges = np.histogram(s, bins=12)
    for h, lo in zip(hist, edges[:-1]):
        print(f"  {lo:6.1f} m/s  {'#' * min(h, 40)} {h}")


if __name__ == "__main__":
    main()