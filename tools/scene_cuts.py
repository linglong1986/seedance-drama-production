"""Group a continuous scene at safe beats before assigning Clip IDs or freezing timings."""
import argparse
import json
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "validators"))
from production_limits import MAX_CLIP_SECONDS, MIN_CLIP_SECONDS, minimum_duration


def plan_cuts(ends, *, max_s=MAX_CLIP_SECONDS, min_s=0, profile="seedance_2_5"):
    """Use only supplied cut times. The final time is the end of the scene."""
    try:
        lo, hi, *ends = [Decimal(str(t)) for t in (min_s, max_s, *ends)]
    except InvalidOperation as exc:
        raise ValueError("invalid_scene_time") from exc
    if not ends or not all(t.is_finite() for t in (lo, hi, *ends)) or not 0 <= lo <= hi or hi == 0:
        raise ValueError("invalid_scene_time")
    lo = max(lo, Decimal(minimum_duration(profile)))
    if lo > hi:
        raise ValueError("profile_minimum_exceeds_limit")
    if hi > MAX_CLIP_SECONDS:
        raise ValueError(f"clip_limit_exceeds_{MAX_CLIP_SECONDS}s")
    times = [Decimal(0), *ends]
    if any(a >= b for a, b in zip(times, ends)):
        raise ValueError("scene_times_must_increase")

    # Fewest generations first. On ties avoid a tiny leftover clip.
    cost = {0: (0, Decimal(0))}
    previous = {}
    for j, end in enumerate(ends, 1):
        for i in range(j - 1, -1, -1):
            duration = end - times[i]
            if duration > hi:
                break
            if duration < lo or i not in cost:
                continue
            count, lengths = cost[i]
            candidate = count + 1, lengths + duration * duration
            if j not in cost or candidate < cost[j]:
                cost[j], previous[j] = candidate, i
    j = len(ends)
    if j not in previous:
        raise ValueError("no_feasible_scene_cut")
    spans = []
    while j:
        i = previous[j]
        spans.append([float(times[i]), float(times[j])])
        j = i
    return spans[::-1]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--max-s", default=MAX_CLIP_SECONDS,
                        help=f"Optional lower project limit (maximum {MAX_CLIP_SECONDS} seconds per Clip)")
    parser.add_argument("--profile", choices=tuple(MIN_CLIP_SECONDS), default="seedance_2_5",
                        help="Generation entry (default 4–30s) or generic planning")
    parser.add_argument("--min-s", default=0, help="Optional stricter minimum per generation")
    parser.add_argument("ends", nargs="+", help="Allowed elapsed cut times in order, ending with total seconds")
    args = parser.parse_args()
    try:
        print(json.dumps(plan_cuts(args.ends, min_s=args.min_s, max_s=args.max_s, profile=args.profile)))
    except ValueError as exc:
        parser.error(str(exc))
