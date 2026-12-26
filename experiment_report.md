# A121 Ranger — experiment report

Chronological lab journal: Experiment B (refresh rate), bench benchmarks,
Experiment A preview (15 m detection), person-at-5 m (live soft target).

Hardware: Waveshare A121 (Acconeer A121 SoC + STM32L432), USB UART bridge,
firmware = **Exploration Server (service mode)** via `acconeer-exptool`.
Server `ticks_per_second = 1000`, so `Result.tick` is in **milliseconds**.
Sensor Hz is measured from consecutive ticks; end-to-end (e2e) Hz from wall-clock
between received frames. `predHz` = server's `max_sweep_rate / sweeps_per_frame`.

Method: `rate_sweep.py` (one variable at a time) + a confirmatory batch.
Gain 14, double buffering on, `frame_rate = None` (sensor runs at max).

## Results

### Rate vs range covered (profile 5, hwaas 128, step 12 cm, spf 1)

| range | points | PRF (MMD/MUR) | sensor Hz | e2e Hz |
|---|---|---|---|---|
| 0.2–3 m  | 23  | 15.6 (5.1/9.6)   | 324 | 323 |
| 0.2–5 m  | 40  | 15.6 (5.1/9.6)   | 187 | 186 |
| 0.2–7 m  | 56  | 13.0 (7.0/11.5)  | 112 | 112 |
| 0.2–10 m | 81  | 8.7 (12.7/17.3)  | 52  | 52  |
| 0.2–15 m | 123 | 6.5 (18.5/23.1)  | 25.5| 25.5|

### Each knob at 15 m coverage (profile 5, PRF 6.5, spf 1, step 12 cm unless noted)

| knob | value | sensor Hz |
|---|---|---|
| HWAAS | 16 / 32 / 64 / 128 / 256 | 190 / 99 / 50 / 25.5 / 12.8 |
| sweeps_per_frame | 1 / 2 / 4 / 8 | 25.5 / 12.8 / 6.4 / 3.2 |
| step length | 12 cm / 24 cm / 48 cm | 25.5 / 50.5 / 101 |
| profile (at 15 m) | 1 / 2 / 3 / 4 / 5 | 15.9 / 20.0 / 25.5 / 25.5 / 25.5 |

### Fast configs that still cover 15 m (the binding constraint)

| config | points | sensor Hz | e2e Hz |
|---|---|---|---|
| 15 m, hwaas 32, step 12 cm | 123 | 98.8  | 98.8  |
| 15 m, hwaas 16, step 12 cm | 123 | 189.7 | 190.8 |
| 15 m, hwaas 32, step 24 cm | 62  | 195.2 | 195.2 |
| 15 m, hwaas 16, step 24 cm | 62  | 372.8 | 371.6 |

### Ceiling

Short range (0.2–3 m), hwaas 16, step 24 cm, spf 1, PRF 15.6:
**777 Hz** sensor / 779 Hz e2e. Profile 1, 3 and 5 all tie at 777 Hz at short range.

## Findings

1. **Scaling law:** frame rate ∝ 1 / (points × hwaas × sweeps_per_frame).
   Halving any one roughly doubles the rate. PRF and profile set the per-sample
   cost and the range a config can cover.
2. **No PC/UART bottleneck:** sensor Hz ≡ e2e Hz for every config (≤1 % apart),
   including 777 Hz. USB at 2 Mbaud keeps up; the sensor frame time is the limit.
3. **≥100 Hz is met** with margin for any range ≤ ~7 m at hwaas 128, and for
   15 m coverage once hwaas is cut to ≤32 or the step coarsened to 24 cm
   (99–373 Hz). The 60 ms 15→5 m window then holds 6–22 frames — enough for the
   "≥2 consecutive confirm" rule. At the heavy 15 m config (25.5 Hz) it holds only
   ~1.6 frames, too few.
4. **Predicted vs measured:** `predHz` matches sensor Hz within ~1 % for slow
   configs but overestimates the ceiling (2459 predicted vs 777 actual). Trust the
   empirical number.
5. **Profile interacts with range:** at 15 m, profile 1 is slowest (15.9 Hz) and
   profiles 3–5 tie fastest (25.5 Hz); at short range all profiles tie. For full-range
   work use profile 3–5.
6. **MUR check:** every config above has MUR ≥ its target range (e.g. PRF 6.5 → MUR
   23.1 m > 15 m), so no range folding for the 15 m target. Keep MUR ≥ max target range.

## Success-criteria status (brief §6)

- [x] End-to-end ≥100 Hz confirmed with logged timestamps (many configs; e.g. 190 Hz @15 m).
- [~] Measured max refresh rate: **777 Hz** ceiling; rate-vs-config table above. The
      "still detects at 15 m" qualifier: proxy test (11.5–13.2 m reflections) says
      **yes at 190 Hz** (90% frames, 100% of 60 ms windows with ≥2 hits) — see
      Experiment A preview below. Real 15 m target still pending.
- [ ] Detection reliably at 15 m (≥90 % frames / ≥2 consecutive in 60 ms), 0–15° off-axis — **pending**:
      target placements at 10–15 m off-axis not yet done (see Open / next).
- [ ] Plywood-vs-metal comparison — pending (needs both targets).

## Recommendation (provisional)

A single config that covers 15 m at ≥100 Hz is the sweet spot for threshold-based
announcing:
**15 m coverage, hwaas 32, step 24 cm → ~195 Hz** (balanced sensitivity vs rate), or
**hwaas 16, step 24 cm → ~373 Hz** if plywood at 15 m proves detectable at low averaging.
Final choice waits on Experiment A (does plywood@15m survive hwaas 16–32 + coarse step?).
Alternative: two-stage — fast short-range profile for the final 5 m announce, slower
full-range profile for acquisition. Range-slope prediction is a bonus, not required.

## Benchmarks at the ~6 m ceiling (2026-12-23)

Radar back on the bench; the only strong reflector is the ceiling at **5.56 m**
(scene scan, averaged 213 frames: 5.52 m @100%, 3.84 m @50%, 6.24 m @30%,
7.68 m @15%, 12.0 m @13% — secondaries are weak, ceiling dominates).

| benchmark | config | Hz | detection | spread |
|---|---|---|---|---|
| full 15 m profile | PRF 6.5, hwaas 32–240, step 12 cm | 27 | 263/263 (100%) | 6.4 mm |
| window 0.8–10 m | hwaas 128 | 54 | — | — |
| window 4.5–7 m | 21 pts, hwaas 128 | 198 | 1975/1975 (100%) | 3.8 mm |
| window 5.2–6.0 m | 7 pts, hwaas 128 | 583 | 5828/5828 (100%) | 2.6 mm |
| window 5.4–5.8 m | 4 pts, hwaas 128 | **790** | 7909/7909 (100%) | 5.3 mm |
| hz_test --range 5 / 10 / 15 | stock section configs | 399 / 59 / 27 | — | — |

Confirms Experiment B: rate ∝ 1/(points × hwaas), ceiling ≈ 777–790 Hz at minimal
profiles; detection 100% at every rate, range spread ≤ 6 mm on a static reflector.
The 60 ms 15→5 m window holds ~1.6 frames at the full 15 m profile (27 Hz) but
6–47 frames once the window narrows — the two-stage plan (fast profile near the
target) is the way to hit the ≥100 Hz requirement.

## Experiment A preview — is 100 Hz at 15 m possible? (2026-12-23)

Question: can a profile covering 15 m still *detect* far targets at ≥100 Hz?
Bench proxy: the weak 11.5/13.2 m reflections (10–12% of the 7.4 m echo) stand in
for "15 m plywood"; no target is actually at 15 m yet. Method: `far_matrix.py` —
per-frame detection = far-zone peak above k× the zone noise median.

### Rate-vs-detection matrix (0.24–15 m, PRF 6.5, profile 5, gain 14, 8 s/run)

| config | pts | Hz | far ≥6.5 m (3×) | outer ≥10.5 m (2×) |
|---|---|---|---|---|
| h128 / 12 cm | 123 | 25.5 | 100% | 98% |
| h64 / 12 cm  | 123 | 50.5 | 100% | 97% |
| h32 / 12 cm  | 123 | 98.8 | 100% | 92% |
| **h16 / 12 cm** | 123 | **189.6** | 100% | **90%** |
| h32 / 24 cm  | 62  | 195.2 | 99% | 73% |
| h16 / 24 cm  | 62  | 373.0 | 90% | 73% |
| h8 / 24 cm   | 62  | 484.2 | 81% | 70% |
| h16 / 48 cm  | 31  | 696.4 | 94% | 51% |

### Detection floor at 12 cm step (6 s/run)

| hwaas | Hz | outer det |
|---|---|---|
| 16 | 189.7 | 92% |
| 8  | 302.8 | 89% |
| 4  | 302.8 | 87% |

h8 and h4 tie at 303 Hz — below hwaas 8 the profile is overhead-bound, not
averaging-bound. Far-zone (3×) detection is threshold-sensitive (87–100% across
runs, peak often lands on the 6.7 m smear edge); outer (2×) is the stable metric.

### Announce-rule validation (h16 / 12 cm, 10 s, 1899 frames)

- 60 ms window = 11 frames at 190 Hz.
- Windows with ≥2 consecutive outer hits: **100.0%**.
- Hit runs: median 5 frames; 88% of runs are ≥2 consecutive.

### Verdict

**Yes — 100 Hz at 15 m is possible with ~2× margin.** Recommended config:
**15 m coverage, PRF 6.5, profile 5, hwaas 16, step 12 cm → ~190 Hz**, with the
brief's "≥2 consecutive confirm" rule (validated: 100% of windows). Key reasons:

1. **Fine step is essential for weak far echoes:** 24 cm step loses ~17–27 points
   of outer-zone detection vs 12 cm at the same rate — coarse bins quantize the
   11–13 m reflections away.
2. **hwaas 16 is the detection sweet spot** at 12 cm step (90–92% outer);
   h8 goes faster (303 Hz) but drops to ~87–89% — still passes the "≥2 consecutive"
   clause, so a faster variant exists if rate ever matters more than per-frame odds.
3. Untested part: the proxy is 11.5–13.2 m reflections of unknown material; real
   plywood at 15 m adds ~2 dB path loss + the dielectric penalty (brief §3).
   The 15 m target placement (Exp A static test) is still the open item.

## Person-at-5m — live soft target (2026-12-23)

A person stands at 5 m (echo at **5.04 m**). Humans are lossy, curved, living
targets — a better proxy for the plywood plane than the static walls. A second
flickering reflector sits at ~3.1 m with identical stats (jitter 27 mm, CV 25%);
identity unknown (see Open).

### Threshold curve + announce rule, 12 cm step, PRF 6.5, person zone 4.5–5.6 m

| config | Hz | thr | det/frame | announce (≥2 in 60 ms) |
|---|---|---|---|---|
| h32, gain 8  | 99  | 1.5× | **92.7%** | **99.4%** (k=6) |
| h32, gain 8  | 99  | 2.0× | 68.4% | 87.2% |
| h16, gain 8  | 190 | 1.5× | 88.9% | **100.0%** (k=11) |
| h16, gain 8  | 190 | 2.0× | 53.7% | 92.2% |
| h16, gain 14 | 190 | 1.5× | 84.5% | 100.0% |
| h16, gain 14 | 190 | 2.0× | 44.4% | 83.4% |

### Findings

1. **The person echo is weak**: SNR ≈ 1.9–2.1× the zone noise median (vs 5–10×
   for static reflectors). Soft targets cost ~6–10 dB — consistent with the
   brief's plywood dielectric penalty estimate.
2. **Gain 8 beats the stock gain 14** for this target (SNR 2.06 vs 1.93;
   announce@2× 91.7% vs 83.4%). Gain 17+ starts clipping the strong near echoes.
   → use gain 8–11 for soft targets.
3. **The announce rule is forgiving**: at 190 Hz an 11-frame 60 ms window needs
   only 2 consecutive hits, so even 50–90% per-frame detection reaches ≥92–100%
   of windows. Per-frame ≥90% is the harder clause — met by h32 (92.7%), not
   h16 (88.9%).
4. **Recommended live-target config**: h32 / 12 cm / gain 8 → 99 Hz, det 92.7%,
   announce 99.4% — passes both success clauses at 5 m. For ≥100 Hz strictly:
   h16 / gain 8 → 190 Hz, announce 100% (per-frame 88.9%, just under 90%).
5. Still pending: the target at **15 m** (person at 5 m only covers the
   5 m announce range) and plywood-vs-metal.

## Live tooling

- `alarm.py` — range ranger: learns the static scene, then reports the
  target distance every 3 s (`--period`), marked `inner` inside 5 m. 0.24–15 m
  sweep (PRF 6.5, 12 cm step, hwaas 32, gain 10) at 99 Hz. `--learn 0` tracks
  the strongest echo instead of changes.
- `alarm_tui.py` — curses view of the same tracker: live distance, measurement
  Hz, frame/changed counters, range-profile strip with the target marked.
  `q`/Esc quit, `r` relearns the background; `--learn`/`--threshold` mirror
  alarm.py.

## Open / next

- Scene map (2026-12-23): the living target moved 6.5 → 5 → 4.5 m and is
  believed at **~4.5–4.8 m** (echo 4.80 m @69% — the only reflector tracking
  their moves; flickeriest far zone, CV 22%). A transient ~0.96 m echo appeared
  and vanished (a hand reaching in, or an object) — not the target. Persistent:
  near clutter 1.7–3.2 m, the ~3.1–3.7 m pair (a fan or fixture; |r| < 0.15 vs
  the target), ~5.5 m, wall ~6.6 m, far cluster 8.0–8.9 / 11.9–14.5 m (mostly
  static). Ground-truth distances pending — 12 cm bins and a cluttered room make
  echo attribution ambiguous.
- Experiment A proper: target at 10/12/15/18 m and 0/5/15° off-axis, plus a
  metal plate for the plywood comparison. Person-at-5m covers the 5 m announce
  range only.
- Dynamic 250 m/s equivalent: range-migration trick or a moving target (brief §4.2).