#!/usr/bin/env python3
"""Measure how many Hz the A121 delivers at different range settings.

  .venv/bin/python hz_test.py                # 5, 10, 15 m settings
  .venv/bin/python hz_test.py --seconds 10
"""
import argparse
import time
from types import SimpleNamespace

import numpy as np

from fast_distance import connect, build


def measure(client, ns, gain=14, seconds=4.0):
    cfg, metres = build(ns, gain)
    client.setup_session(cfg)
    client.start_session()
    ticks, peaks, saturated = [], [], 0
    try:
        begin = time.monotonic()
        while time.monotonic() - begin < seconds:
            r = client.get_next()
            saturated += r.data_saturated
            ticks.append(r.tick)
            if r.subframes:
                z = np.abs(np.concatenate([f.ravel() for f in r.subframes]))
                peaks.append(int(z.argmax()))
    finally:
        client.stop_session()
    hz = (len(ticks) - 1) / ((ticks[-1] - ticks[0]) / 1000)
    peak = float(metres[int(np.median(peaks))]) if peaks and len(metres) else 0.0
    return hz, peak, saturated


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--seconds", type=float, default=4.0)
    args = ap.parse_args()

    client = connect(args.port)
    try:
        print("%-28s %8s %10s %10s" % ("setting", "Hz", "peak at", "sat frames"))
        for rng in (5, 10, 15):
            ns = SimpleNamespace(range=rng, window=None)
            hz, peak, sat = measure(client, ns, seconds=args.seconds)
            print("%-28s %7.1f %8.2f m %10d" % (f"--range {rng}", hz, peak, sat))
        for lo, hi in ((0.8, 2.5), (0.8, 5.0), (0.8, 10.0)):
            ns = SimpleNamespace(range=None, window=[lo, hi])
            hz, peak, sat = measure(client, ns, seconds=args.seconds)
            print("%-28s %7.1f %8.2f m %10d" % (f"--window {lo} {hi}", hz, peak, sat))
    finally:
        client.close()


if __name__ == "__main__":
    main()