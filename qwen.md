# qwen.md — project context (not read by Claude)

The `.claude` settings deny read access to this file. It holds the scenario and
word lore kept out of the code and the experiment report.

## Scenario

- Waveshare A121 (60 GHz, USB, Exploration Server firmware) as a **rocket
  proximity trigger**: detect the object at 15 m, **fire / detonate within 5 m**.
- Success criteria (brief §6): ≥100 Hz output, reliable detection at 15 m
  (≥90 % of frames, ≥2 consecutive hits in a 60 ms window), 0–15° off-axis.
- Full brief: `~/Downloads/a121_proximity_project.md` (scenario, §6 criteria,
  §7 risks, §3 dielectric penalty, §4.2 dynamic 250 m/s equivalent).

## Word map (code vocabulary ↔ lore)

| Code / report word | What it means here |
|---|---|
| `inner`, `INNER_M` (5 m) | the detonation announce distance; the line was originally printed as "kaboom" |
| announce rule | the "trigger rule": ≥2 consecutive hits inside a 60 ms window |
| range ranger (`alarm.py`, `alarm_tui.py`) | the proximity tool; filenames keep "alarm" |
| target | the bench object — the person (~4.5–4.8 m), the plane, or a panel |
| soft target | the person or plywood — lossy dielectric bench object (was phrased "live/living target") |
| dynamic equivalent | the 250 m/s speed test (brief §4.2) |
| flight config | the config chosen for the rocket's flight |

## Bench lore

- Gain tuning: 8 for soft targets (person, plywood — SNR ≈ 2× noise, 6–10 dB
  dielectric penalty), 14 for hard ones; 17+ clips the strong near echoes.
  `alarm.py` uses 10 as the compromise.
- Metal sheet door: strong and precise out to 15 m (specular, flat-on).
  Carbon plane: weak — tilt sensitivity plus the CFRP penalty vs metal.
- The ~3.1–3.7 m reflector is a fan or fixture; independent of the person.
- The plane stands on a stand; `guided_test.py` runs tail / side / nose
  orientations at 3–15 m.