#!/usr/bin/env python3
"""Experiment B: how fast can the A121 run, and what does each knob cost?

Sweeps one variable at a time around a baseline, plus a "fastest ceiling" config.
For each config reports:
  sensor Hz  - frames the radar produces per second (from its own ticks)
  end-to-end Hz - frames the PC actually receives per second (wall clock)
  predicted  - the server's own max_sweep_rate / sweeps (cross-check)

  .venv/bin/python rate_sweep.py            # full sweep
  .venv/bin/python rate_sweep.py --seconds 2
"""
import argparse
import time
from dataclasses import dataclass

from acconeer.exptool import a121

from fast_distance import connect, UNIT

PRF = a121.PRF
Profile = a121.Profile


def subsweep(start_m, end_m, step_pts, hwaas, profile, prf, gain=14):
    return a121.SubsweepConfig(
        start_point=round(start_m / UNIT),
        num_points=max(3, round((end_m - start_m) / (step_pts * UNIT))),
        step_length=step_pts, profile=profile, hwaas=hwaas,
        receiver_gain=gain, prf=prf)


def session(subs, spf=1, double=True):
    ready = a121.IdleState.READY
    return a121.SessionConfig(a121.SensorConfig(
        subsweeps=subs, sweeps_per_frame=spf, frame_rate=None, double_buffering=double,
        inter_frame_idle_state=ready, inter_sweep_idle_state=ready), extended=False)


def prf_for(end_m, profiles=(Profile.PROFILE_5,)):
    """Smallest PRF whose MMD covers end_m; PRF 19.5 only for profile 1."""
    for p in (PRF.PRF_19_5_MHz, PRF.PRF_15_6_MHz, PRF.PRF_13_0_MHz,
              PRF.PRF_8_7_MHz, PRF.PRF_6_5_MHz, PRF.PRF_5_2_MHz):
        if p.mmd >= end_m and (p is not PRF.PRF_19_5_MHz or Profile.PROFILE_1 in profiles):
            return p
    return PRF.PRF_5_2_MHz


@dataclass
class Cfg:
    label: str
    start: float
    end: float
    step: int          # step_length in points (48 = 12 cm)
    hwaas: int
    profile: Profile
    prf: PRF
    spf: int = 1

    def build(self):
        return session([subsweep(self.start, self.end, self.step, self.hwaas,
                                 self.profile, self.prf)], spf=self.spf)

    def points(self):
        return max(3, round((self.end - self.start) / (self.step * UNIT)))


def measure(client, cfg, max_frames=300, max_seconds=4.0):
    config = cfg.build()
    meta = client.setup_session(config)
    spf = config.sensor_config.sweeps_per_frame
    predicted = meta.max_sweep_rate / spf
    client.start_session()
    ticks, walls = [], []
    t0 = time.monotonic()
    try:
        while True:
            r = client.get_next()
            ticks.append(r.tick)
            walls.append(time.monotonic())
            if len(ticks) >= max_frames or walls[-1] - t0 >= max_seconds:
                break
    finally:
        client.stop_session()
    sensor = (len(ticks) - 1) / ((ticks[-1] - ticks[0]) / 1000) if len(ticks) > 1 else 0.0
    e2e = (len(walls) - 1) / (walls[-1] - walls[0]) if len(walls) > 1 else 0.0
    return sensor, e2e, predicted, len(ticks)


def groups():
    g = []
    # 1. range / PRF: how much range you cover
    for end in (3, 5, 7, 10, 15):
        g.append(("range", Cfg(f"cover {end} m", 0.24, end, 48, 128, Profile.PROFILE_5,
                               prf_for(end))))
    # 2. profile at full range
    for pr in (Profile.PROFILE_1, Profile.PROFILE_2, Profile.PROFILE_3,
               Profile.PROFILE_4, Profile.PROFILE_5):
        g.append(("profile", Cfg(f"{pr.name} @15m", 0.24, 15, 48, 128, pr, PRF.PRF_6_5_MHz)))
    # 3. HWAAS at full range
    for h in (16, 32, 64, 128, 256):
        g.append(("hwaas", Cfg(f"hwaas {h} @15m", 0.24, 15, 48, h, Profile.PROFILE_5,
                               PRF.PRF_6_5_MHz)))
    # 4. sweeps per frame at full range
    for s in (1, 2, 4, 8):
        g.append(("sweeps", Cfg(f"spf {s} @15m", 0.24, 15, 48, 128, Profile.PROFILE_5,
                                PRF.PRF_6_5_MHz, spf=s)))
    # 5. step length (point density) at full range
    for st in (48, 96, 192):
        g.append(("step", Cfg(f"step {st*UNIT*100:.0f}cm @15m", 0.24, 15, st, 128,
                              Profile.PROFILE_5, PRF.PRF_6_5_MHz)))
    # 6. fastest ceiling: short range, light profile, low HWAAS, coarse step
    g.append(("ceiling", Cfg("fastest ceiling", 0.24, 3.0, 96, 16, Profile.PROFILE_1,
                             PRF.PRF_15_6_MHz, spf=1)))
    return g


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--port", default="/dev/ttyACM0")
    ap.add_argument("--seconds", type=float, default=4.0, help="cap per config")
    ap.add_argument("--frames", type=int, default=300, help="stop early at this many frames")
    args = ap.parse_args()

    client = connect(args.port)
    print("%-8s %-24s %5s %11s %5s %4s %6s %-4s %8s %8s %8s" %
          ("group", "config", "pts", "range m", "hwaas", "spf", "prfMHz", "prof",
           "sensorHz", "e2eHz", "predHz"))
    try:
        for group, cfg in groups():
            try:
                sensor, e2e, pred, n = measure(client, cfg, args.frames, args.seconds)
                print("%-8s %-24s %5d %5.1f-%-5.1f %5d %4d %6.1f %-4s %7.1f %7.1f %7.1f" %
                      (group, cfg.label, cfg.points(), cfg.start, cfg.end, cfg.hwaas,
                       cfg.spf, cfg.prf.frequency / 1e6,
                       cfg.profile.name.replace("PROFILE_", ""),
                       sensor, e2e, pred) + ("  <- %d frames" % n if n < 20 else ""))
            except Exception as e:
                print("%-8s %-24s  FAILED: %s" % (group, cfg.label, str(e).split("\n")[0][:60]))
    finally:
        client.close()


if __name__ == "__main__":
    main()