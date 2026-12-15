"""Compare declared shot sizes at direct edits. Actual framing still needs a viewer."""
import re
from itertools import pairwise

from direct_dialogue import QUOTE, sections_of, shot_number


SIZES = ("大远景", "远景", "大全景", "中全景", "全景", "中近景", "中景", "近景", "大特写", "特写")
SIZE = re.compile("(?:" + "|".join(SIZES) + ")(?!深)")
SHOT_ROW = re.compile(r"^(?:镜头?\s*|S)(\d+)(?=[，,、：:\s]|$)", re.I)


def planned_edges(plan, clip):
    """Return only the direct neighbours of this clip in a verified, untrimmed plan."""
    if not plan or plan["edit"] != "whole_clips":
        return {}
    rows = plan["clips"]
    i = plan["order"].index(clip)
    checks = {}
    if i:
        checks["first"] = (rows[i].get("first_size"), rows[i - 1]["clip_id"], rows[i - 1].get("last_size"))
    if i + 1 < len(rows):
        checks["last"] = (rows[i].get("last_size"), rows[i + 1]["clip_id"], rows[i + 1].get("first_size"))
    return checks


def conflicting_plan(plan, clip):
    for side, (size, neighbour, other) in planned_edges(plan, clip).items():
        if size and size == other:
            before, after = (neighbour, clip) if side == "first" else (clip, neighbour)
            return f"same_planned_shot_size:{before}:{after}:{size}"


def require_size_change(before, after, landing, opening):
    if not landing or not opening:
        raise ValueError(f"missing_planned_shot_size:{before}:{after}")
    if landing == opening:
        raise ValueError(f"same_planned_shot_size:{before}:{after}:{landing}")


def scene_sizes(plan, data):
    """Require both sides of each direct cut, including cuts between separate scenes."""
    clip = data["clip_id"]
    for side, (size, neighbour, other) in planned_edges(plan, clip).items():
        if side == "first":
            require_size_change(neighbour, clip, other, size)
        else:
            require_size_change(clip, neighbour, size, other)
    row = plan["clips"][plan["order"].index(clip)]
    if data["continuity"].get("previous_episode") and not row.get("first_size"):
        raise ValueError("missing_episode_opening_size:" + clip)
    return {side: row[side + "_size"] for side in ("first", "last") if row.get(side + "_size")}


def size_errors(plan, data, edges):
    for side, expected in scene_sizes(plan, data).items():
        edge = edges[side]
        if edge["size"] != expected:
            yield dict(code="boundary_size_differs_from_plan" if edge["size"] else "boundary_size_unresolved",
                       side=side, shot_id=edge["shot_id"], expected=expected, actual=edge["size"])


def edge_sizes(data, text, *, compact=False):
    """Use shot identities, never row order, angle numbers, or arbitrary action prose."""
    if not compact:
        text = dict(sections_of(text)).get("光学与景别", "")
        # Older manuscripts put several numbered shots on a single optics line.
        text = re.sub(r"(?<=[。；;])\s*(?=(?:镜头?\s*|S)\d+[，,、：:\s])", "\n", text, flags=re.I)
    rows = {}
    for line in text.splitlines():
        line = line.strip()
        if marker := SHOT_ROW.match(line):
            rows.setdefault(marker[1], []).append(QUOTE.sub("", line[marker.end():]))
    ends = {}
    for side, position, label in (("first", 0, "起幅"), ("last", -1, "落幅")):
        shots = data.get("shots", [])
        shot = str(shots[position]["id"]) if shots else ""
        number = shot_number(shot)
        lines = rows.get(number, [])
        line = lines[0] if len(lines) == 1 else ""
        marked = re.findall(r"(起幅|落幅)[：:为\s]*(" + SIZE.pattern + ")", line)
        if marked:
            sizes = [size for name, size in marked if name == label]
        else:
            sizes = SIZE.findall(line)
        ends[side] = {"shot_id": shot, "size": sizes[0] if len(sizes) == 1 else None}
    return ends


def framing_review(plan, clip, ends):
    """Text clues do not prove a cut works, even if two labels differ."""
    for side, (expected, neighbour, other) in planned_edges(plan, clip).items():
        edge = ends[side]
        details = dict(**edge, side=side, neighbour=neighbour)
        if not edge["size"]:
            yield dict(code="boundary_size_unresolved", **details)
        elif expected and expected != edge["size"]:
            yield dict(code="boundary_size_differs_from_plan", expected=expected, **details)
        elif other == edge["size"]:
            yield dict(code="same_boundary_size_as_neighbour", **details)


def framing_joins(order, edges):
    for before, after in pairwise(order):
        left, right = edges[before]["last"], edges[after]["first"]
        if not left["size"] or not right["size"]:
            status = "OPEN"
        elif left["size"] == right["size"]:
            status = "SAME_SIZE"
        else:
            status = "DIFFERENT_LABELS"
        yield {"out": dict(clip_id=before, **left), "in": dict(clip_id=after, **right), "status": status}
