#!/usr/bin/env python3
"""TUI for the A121 range ranger: live target distance + measurement rate.

Tracks a target out to 15 m (marked inner inside 5 m) and shows its distance, the
rate of the distance measurements, and a live range-profile strip.

  .venv/bin/python alarm_tui.py
  .venv/bin/python alarm_tui.py --seconds 30
  .venv/bin/python alarm_tui.py --learn 0    # no background: strongest echo wins
  q or Esc: quit      r: relearn the background scene
"""
import argparse
import curses
import locale
import time
from collections import deque

import numpy as np

from alarm import CONFIRM, END_M, INNER_M, MIN_M, QUIET, THRESHOLD, build
from fast_distance import connect, interpolate, num

LEARN_S = 3.0     # background learning time, s
REFRESH = 0.1     # TUI redraw interval, s
HZ_WINDOW = 1.0   # seconds over which the measurement rate is measured
BLOCKS = "▁▂▃▄▅▆▇█"


def col(n):
    """Colour pair n, or plain when the terminal has no colours."""
    return curses.color_pair(n) if curses.has_colors() else 0


def strip(profile, width):
    """Range profile as one line of blocks, normalised to its peak."""
    n = len(profile)
    cols = [profile[c * n // width:max(c * n // width + 1, (c + 1) * n // width)].max()
            for c in range(width)]
    peak = max(cols) or 1.0
    return "".join(BLOCKS[min(7, int(v / peak * 7.99))] if v > 0 else " "
                   for v in cols)


def draw(stdscr, s):
    h, w = stdscr.getmaxyx()
    stdscr.erase()

    def put(row, c, text, attr=0):
        if 0 <= row < h and 0 <= c < w:
            stdscr.addnstr(row, c, text, w - c, attr)

    put(0, 0, "A121 RANGE — %g m search" % END_M, curses.A_BOLD)
    put(0, max(0, w - 21), "[q]uit  [r]elearn")

    if s["learning"]:
        put(2, 2, "TARGET  learning the scene… %.1f s" % s["learn_left"],
            curses.A_BOLD)
    elif s["inside"]:
        attr = col(1) if s["dist"] < INNER_M else col(2)
        put(2, 2, "TARGET  %.2f m" % s["dist"], curses.A_BOLD | attr)
        if s["dist"] < INNER_M:
            put(3, 2, "INNER — inside %g m" % INNER_M, col(1) | curses.A_BOLD)
    else:
        put(2, 2, "TARGET  clear", curses.A_DIM)

    put(5, 2, "measurement rate   %.0f Hz" % s["hz"])
    put(6, 2, "frames %d   changed %d   uptime %d:%02d" %
        (s["nframes"], s["hits"],
         int(s["elapsed"]) // 60, int(s["elapsed"]) % 60), curses.A_DIM)

    width = max(20, w - 4)
    for m in (0, 5, 10, 15):
        put(h - 3, 2 + min(width - 3, int(m / END_M * (width - 3))),
            "%dm" % m, curses.A_DIM)
    text = strip(s["profile"], width)
    rel = 0
    if s["inside"]:
        rel = min(width - 1, max(0, int((s["target_m"] - s["m0"])
                                        / (s["m1"] - s["m0"]) * width)))
    put(h - 2, 2, text[:rel])
    if s["inside"]:
        put(h - 2, 2 + rel, text[rel:rel + 1], col(1) | curses.A_BOLD)
        put(h - 2, 3 + rel, text[rel + 1:])
    else:
        put(h - 2, 2, text[rel:])


def main(stdscr, args):
    locale.setlocale(locale.LC_ALL, "")
    try:
        curses.curs_set(0)
    except curses.error:
        pass
    stdscr.nodelay(True)
    if curses.has_colors():
        curses.start_color()
        try:
            curses.use_default_colors()
        except curses.error:
            pass
        curses.init_pair(1, curses.COLOR_RED, -1)    # inner-zone marker
        curses.init_pair(2, curses.COLOR_GREEN, -1)  # target in range

    client = connect(args.port)
    cfg, metres = build()
    zone = (metres >= MIN_M) & (metres <= END_M)
    idx = np.flatnonzero(zone)
    client.setup_session(cfg)
    client.start_session()

    learned, bg, sd = [], None, None
    times = deque()
    profile = None
    streak = quiet = 0
    inside = False
    dist = target_m = 0.0
    nframes = hits = 0
    begin = last_draw = time.monotonic()
    try:
        while True:
            key = stdscr.getch()
            if key in (ord("q"), 27):
                break
            if key == ord("r"):
                bg, learned = None, []
                streak = quiet = 0
                inside = False
            r = client.get_next()
            row = np.abs(np.concatenate([f.ravel() for f in r.subframes]))
            now = time.monotonic()
            nframes += 1
            times.append(now)
            while times and now - times[0] > HZ_WINDOW:
                times.popleft()
            hz = ((len(times) - 1) / (times[-1] - times[0])) if len(times) > 1 else 0.0
            profile = row.copy() if profile is None else profile + 0.05 * (row - profile)

            if bg is None:
                if not args.learn:
                    bg = np.zeros_like(row)
                    sd = np.ones_like(row)
                else:
                    learned.append(row)
                    if now - begin >= args.learn:
                        bg = np.mean(learned, 0)
                        sd = np.std(learned, 0)
                        # still echoes flicker: allow a share of their strength
                        sd = np.hypot(np.maximum(sd, np.median(sd)), 0.05 * np.abs(bg))
            else:
                score = np.abs(row - bg)[zone] / sd[zone]
                changed = score.max() > args.threshold
                hits += changed
                if changed:
                    streak += 1
                    quiet = 0
                    if streak >= CONFIRM:
                        inside = True
                        i = idx[int(score.argmax())]
                        dist = interpolate(row, metres, i)
                        target_m = metres[i]
                else:
                    quiet += 1
                    streak = 0
                    if inside and quiet >= QUIET:
                        inside = False

            if now - last_draw >= REFRESH:
                last_draw = now
                draw(stdscr, dict(
                    learning=bg is None,
                    learn_left=max(0.0, args.learn - (now - begin)),
                    inside=inside, dist=dist, target_m=target_m,
                    hz=hz, nframes=nframes, hits=hits,
                    elapsed=now - begin, profile=profile,
                    m0=metres[0], m1=metres[-1]))
            if args.seconds and now - begin >= args.seconds:
                break
    finally:
        client.stop_session()
        client.close()
    return dict(nframes=nframes, hits=hits, elapsed=time.monotonic() - begin)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", default="/dev/ttyACM0", help="serial port of the A121")
    ap.add_argument("--seconds", type=num(0, 86400, "seconds"), default=0,
                    help="stop after N s (0-86400); 0 = run until q")
    ap.add_argument("--learn", type=num(0, 60, "learn"), default=LEARN_S,
                    help="background learning time, s (0-60); 0 = off")
    ap.add_argument("--threshold", type=num(0.5, 100, "threshold"), default=THRESHOLD,
                    help="change must exceed this x the learned noise (0.5-100)")
    args = ap.parse_args()
    try:
        s = curses.wrapper(main, args)
    except KeyboardInterrupt:
        s = None
    if s:
        avg = s["nframes"] / s["elapsed"] if s["elapsed"] > 0 else 0.0
        print("%d frames, %d changed readings, %.0f Hz average over %d s" %
              (s["nframes"], s["hits"], avg, round(s["elapsed"])))