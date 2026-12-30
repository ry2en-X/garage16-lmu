# The strategy calculator (V1.2.1)

Runs in the desktop client only (`client/strategy/`). `calc.py` is pure arithmetic; the window (before the race) and the overlay (during it) ask the
same solver. The website computes nothing, it only supplies averages for a car the driver has no laps with (`GET /stints/averages`).

## What is minimised
Everything of the race that is not driving, for the number of laps the race really has:

    lane + refuelling + tyres + waiting for a prescribed minimum   (per stop)
    + what old tyres cost per lap

Laps and time depend on each other in a timed race. The solver looks for the smallest number of laps that fills the time, for every number of stops
that is possible and the next ones, and takes the plan that reaches the end with the most laps, then with the least time. Equally fast plans: full
stints first, the short one last. A short stint moves forward only where that is faster (tyres, a prescribed minimum).

## Inputs
| Input | Unit | Where it comes from | When unknown |
|---|---|---|---|
| Lap time, energy per lap, fuel per lap | s, %, l | own clean laps, then the website's averages (never the energy), or typed | said, no plan without a lap time |
| Tank | l | LMU | typed |
| Pit lane | s | own stops (time lost without standing), then 25 s | |
| Refuelling | %/s or l/s | cars with virtual energy: 2.4 %/s (measured, `LMU_VERIFICATION_PROTOCOL.md` (x)); others: measured at the driver's own stop, or typed | "?" beside the times, never a guess |
| Tyre change | s | 3 s per tyre, one after the other with the refuelling | |
| Shortest standing time of the rules | s | typed ("Rules: stand at least") | 0 |
| Tyre life | laps | wear per lap of the most worn tyre down to "Tread at the end" (20 %), or typed as "Laps per tyre set", which wins | tyres do not limit |
| Tyre sets, mandatory stops, longest stint, reserve | | typed | 0.3 laps reserve |

"Rules: stand at least" was called "Shortest stop". It is no estimate: a stop that is done earlier waits until that time is over.

## Limits
- Wear is a straight line. It was measured from 100 % down to 48 % of the tread; below that it is an assumption. Compounds are not told apart, and a
  change of fewer than four tyres counts as a new set.
- Repairs, penalties, traffic, safety cars and rain are not planned.
- Only with a prescribed minimum time, in rare cases, the plan is up to 2.5 s slower than the best one possible (checked against trying out every
  plan: below 0.5 % of the random races). Without a minimum none was found.

## The Indianapolis example
8 h, 77.5 s, 2.17 % and 1.74 l per lap, 110 l, stand at least 54 s, 5 sets of 95 laps, lane 25 s, reserve 0.3 laps:

- 100 / 2.17 = 46.08 laps, minus the reserve: 45 full laps per stint.
- **8 stops, 364 laps: 8 × 45 + 4.** New tyres at stops 2, 4 and 6. A full stop fills 97.65 % in 40.7 s, with tyres 52.7 s, and waits until 54 s are over.
- 7 stops would lose one stop less and therefore have 365 laps to drive, but reach only 8 × 45 = 360.
- With **no reserve** 46 laps fit into a stint: 7 stops, 365 laps, 7 × 46 + 43. That is where an earlier "7 stops with 46 laps each" came from: at most
  2.16 % per lap were allowed, 2.17 % are driven. 0.01 % per lap decides. The window names this saving, it does not hide it in the plan.

`tests/client/test_v121_strategy.py` holds these numbers, the measured stops and a comparison with trying out every plan.
