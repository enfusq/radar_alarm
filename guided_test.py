#!/usr/bin/env python3
"""Guided distance test: follow the instruction, press Enter, repeat.

  .venv/bin/python guided_test.py
"""
import argparse
import csv
import time

import range_test as rt

STEPS = (
    [("empty", None, "Take the plane away. Leave its stand in place.")]
    + [("plane-tail", d, "Plane on the stand, TAIL towards the radar") for d in (3, 5, 7, 10, 15)]
    + [("plane-side", 5, "Turn the plane: SIDE towards the radar"),
       ("plane-nose", 5, "Turn the plane: NOSE towards the radar"),
       ("empty", None, "Take the plane away again. This checks that nothing shifted.")]
)


def countdown(seconds):
    for left in range(seconds, 0, -1):
        print(f"\r  Get behind the radar... {left} ", end="", flush=True)
        time.sleep(1)
    print("\r  RECORDING, stay still...      ", flush=True)


def ask(prompt, allowed):
    while True:
        answer = input(prompt).strip().lower()
        if answer in allowed:
            return answer
        print("  Please press Enter or one of the letters shown.")


def verdict(r):
    return "GOOD" if r["seen"] >= 90 else "WEAK" if r["seen"] >= 20 else "NOT SEEN"


def summary(rows, stamp):
    if not rows:
        return
    print("\n=== RESULTS ===\n%-12s %6s %6s %8s  %s" % ("target", "dist", "seen", "signal", "verdict"))
    for r in rows:
        print("%-12s %4g m %5.0f%% %5.0f dB  %s" % (r["label"], r["distance"], r["seen"], r["snr"], r["verdict"]))
    path = rt.OUT / f"{stamp}_results.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"Saved in recordings/{path.name}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--seconds", type=float, default=10, help="length of each recording")
    ap.add_argument("--delay", type=int, default=5, help="countdown before recording")
    ap.add_argument("--gain", type=int, default=14)
    args = ap.parse_args()

    stamp, gain, empty, results, i = time.strftime("%Y%m%d-%H%M%S"), args.gain, None, {}, 0
    print("Fix the radar firmly in place and do not move it during the test.")
    try:
        while i < len(STEPS):
            label, distance, todo = STEPS[i]
            print(f"\n--- Step {i + 1} of {len(STEPS)}: {label}" + (f" at {distance} m ---" if distance else " ---"))
            print("  " + todo + (f", {distance} m from the radar." if distance else ""))
            can_skip = empty is not None
            choice = ask("  Enter = record" + (", s = skip" if can_skip else "") + ", q = quit: ",
                         ("", "s", "q") if can_skip else ("", "q"))
            if choice == "q":
                break
            if choice == "s":
                i += 1
                continue
            countdown(args.delay)
            try:
                y, m, ticks, hz, saturated = rt.record(args.port, args.seconds, gain)
            except (Exception, SystemExit) as e:
                print(f"\a  FAILED: {e}\n  Check the USB cable. This step will be repeated.")
                continue
            if saturated and empty is None and gain > 4:
                gain -= 3
                print(f"  Echo too strong, lowered the gain to {gain}. Repeating this step.")
                continue
            name = rt.save(label, distance, gain, y, m, ticks)
            print(f"\a  DONE. {len(y)} readings at {hz:.0f} Hz, saved as {name}.npz")
            if saturated:
                print("  Note: the echo was too strong for the radar at times, so its strength is not exact.")
            if distance:
                r = rt.analyse(y, m, distance, empty)
                results[i] = dict(label=label, distance=distance, seen=round(r["seen"], 1),
                                  snr=round(r["snr"], 1), peak_m=round(float(r["peak"]), 2),
                                  elsewhere=round(r["elsewhere"], 1), verdict=verdict(r))
                print(f"  {verdict(r)}: seen in {r['seen']:.0f}% of readings, signal {r['snr']:.0f} dB, "
                      f"strongest at {r['peak']:.1f} m")
                if r["elsewhere"] > 5:
                    print(f"  WARNING: changes outside the target zone in "
                          f"{r['elsewhere']:.0f}% of readings — check for movement.")
            elif empty is None:
                empty = y
            else:
                changed = max(rt.analyse(y, m, d, empty)["seen"] for d in range(2, 16, 2))
                print("  Baseline stable — results valid." if changed <= 5 else
                      f"  WARNING: baseline changed in {changed:.0f}% of readings — "
                      "radar or stand moved; repeat the test.")
            after = ask("  Enter = next step, r = redo this one, q = quit: ", ("", "r", "q"))
            if after == "q":
                break
            if after == "r":
                if label == "empty" and i == 0:
                    empty = None
                results.pop(i, None)
                continue
            i += 1
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
    summary([results[k] for k in sorted(results)], stamp)


if __name__ == "__main__":
    main()
