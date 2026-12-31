# The strategy calculator (V1.2.1.1)

Runs in the desktop client only (`client/strategy/`). `calc.py` and `solver.py` are pure arithmetic; the window (before the race) and the overlay (during it) ask the
same solver. The website computes nothing, it only supplies averages for a car the driver has no laps with (`GET /stints/averages`).

## What is minimised
Everything of the race that is not driving, for the number of laps the race really has:

    lane + refuelling + tyres + waiting for a prescribed minimum   (per stop)
    + what old tyres cost per lap

Subject to:

- every stint has at least one lap and ends with the reserve (0.3 laps) in the car, not longer than the driving time or the tyres' life allow;
- the last filling also holds the reserve, and in a race over time one lap more (the leader can be just ahead of the clock). Where the tank is too small for
  that it is filled up; what is missing is charged with the time it would take, for comparing plans only, so that no plan looks faster for going without;
- no more sets of tyres than allowed, at least the prescribed stops, at least one change where one is prescribed.

A race over time ends at the first line after its time. For every number of stops the plan is made for the smallest number of laps whose fastest plan lasts
that long. The best plan is the one that loses least; in a race over time it then also gets furthest, and is there first. So plans with different numbers
of laps are compared by the time they lose, not by an estimate.

Equally fast plans, always the same one: the one that lacks least in the tank at the finish, then full stints first and the short one last, then old tyres
kept as long as possible. This only decides between plans that are equally fast; a short stint moves forward where that is faster.

## How the fastest plan is found, and why no other is faster
`solver.py` works out one number of laps and stops; `calc.py` asks it for the laps and the stops that can matter.

1. **Filling in needs no search.** During a prescribed minimum some fuel costs no time. Fuel on board is never a disadvantage in this model and is worth at
   most what it costs to fill in. So the best is to take what is free, as far as it fits, and to pay only for what the next stint needs. (What is shown is
   the least filling that is just as fast.)
2. **A lower bound for every moment of a race:** all stops use their free fuel fully, all laps are spread over the sets of tyres as evenly as their life and the
   number of stints allow. No real plan can lose less.
3. **A search that leaves out only what cannot be faster:** by the bound, or because the same moment was already reached with as much fuel and tyres as good.
   Less fuel is worth at most its price, which makes one answer count for many moments.
4. **The laps** of a race over time by halving: with more laps a plan never loses less. **The stops**, the most promising number first, until the bound of all
   others is above the best plan.

The first bound is nearly always the answer, then the search only has to find a plan that reaches it. Otherwise the distance between the best plan found and
what is proven is halved until they meet (0.000001 s).

**The guarantee:** by the figures given, no plan is faster. It ends in three places, and the client says so:

- **Work.** At most 150,000 steps for one question, counted and not timed, so that every PC comes to the same answer. Then the row says "probably fastest" and below
  it by how many seconds another plan could be faster at most; that number is proven as well. Of 3,000 random races up to 24 hours two were not proven (26.5 s
  at most). For 29 neither a plan nor a proof was found: their tyre sets are only enough, if at all, when very many stops use up the time.
- **More than 400 stops** are not looked at. Should they be able to be faster, the same line appears; when there is no plan with
  fewer, it says that none was found that could sensibly be driven, not that there is none.
- **Refuelling rate not known** (a car without virtual energy, before its first stop): the rate is unknown, not zero. The parts that are known are worked out, the
  refuelling is shown as "?", no plan is called the fastest, and whether saving fuel pays off is left open.

The overlay uses the same search with 20,000 steps. It names the next stop and never calls a plan the fastest, so it shows no such line.

## Checked
`tests/client/strategy_reference.py` tries all numbers of stops, stint lengths, tyre changes and fillings, without any of the rules above and without any code
in common; for small races it is compared with the list of every single plan. `python -m tests.client.strategy_evidence` repeats all of it (about five
minutes, seeds fixed; `--times 10`, `--seed 1` for more and other races):

| | Races | Different |
|---|---|---|
| Reference against the list of every plan | 1,500 | 0 |
| Solver, laps and stops given | 15,000 | 0, largest difference 0.00000001 s |
| The rule for equally fast plans | 6,000 with 77,008 plans | 0 |
| Whole races | 1,500 | 0 |
| From the middle of a race on (overlay) | 1,500 | 0 |
| Work cut short: is the distance it names true? | 1,500 | 0 |

The random races have up to 10 laps, 4 to 5 stops where the number is given, and amounts in whole units; larger ones are too many possibilities for the
reference. For large races the proof is the bound itself, not the comparison.

Time (one core of a server): half of the random races up to 24 hours in 4 ms, 99 % within 0.35 s, the slowest took 2 to 5 s in several runs, with 1 MB of memory. Indianapolis: 8 h
in 8 ms (2,450 steps), 24 h with 24 stops in 15 ms (8,500 steps). The overlay never spends more than 5 % of the time on it.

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
- "Fastest" means by these figures. That they fit the car is measured for the energy cars (`LMU_VERIFICATION_PROTOCOL.md` (x), (y)). Not measured: how LMP2 and
  LMP3 refuel, that a car loses the same time with every lap on its tyres, and that it is as fast with a full tank as with an empty one (every lap counts the same).
- V1.2.1 said here that its plans were up to 2.5 s slower than the best ones. That was only true for plans that fill in no more than the next stint needs. Compared
  with all plans, 41 of 1,183 large random races were slower, by 63 s at most.

## The Indianapolis example
8 h, 77.5 s, 2.17 % and 1.74 l per lap, 110 l, stand at least 54 s, 5 sets of 95 laps, lane 25 s, reserve 0.3 laps:

- 100 / 2.17 = 46.08 laps, minus the reserve: 45 full laps per stint.
- **8 stops, 364 laps: 8 × 45 + 4.** New tyres at stops 2, 4 and 6. A full stop fills 97.65 % in 40.7 s, with tyres 52.7 s, and waits until 54 s are over.
- 7 stops would lose one stop less and therefore have 365 laps to drive, but reach only 8 × 45 = 360.
- With **no reserve** 46 laps fit into a stint: 7 stops, 365 laps, 7 × 46 + 43. That is where an earlier "7 stops with 46 laps each" came from: at most
  2.16 % per lap were allowed, 2.17 % are driven. 0.01 % per lap decides. The window names this saving, it does not hide it in the plan.

`tests/client/test_v121_strategy.py` holds these numbers and the measured stops, `test_v1211_strategy.py` the comparison with the reference.
