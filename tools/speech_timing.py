"""Shared screenplay / DIRECT timing rules. Input intervals use one Decimal clock."""
from decimal import Decimal
import math

REVIEW_SECONDS = 3
PRIORITY_OVER_SECONDS = 5


def gap_summary(duration, intervals):
    """Union overlapping speech before taking the complement, including both edges."""
    gaps = []
    cursor = Decimal(0)
    for start, end in sorted(intervals) + [(duration, duration)]:
        if start > cursor:
            length = start - cursor
            gap = dict(position=position(cursor == 0, start == duration),
                       start=float(cursor), end=float(start), seconds=float(length),
                       review_3s=length >= REVIEW_SECONDS,
                       priority_over_5s=length > PRIORITY_OVER_SECONDS)
            if gap["review_3s"]:
                gap["attention"] = "重点复核" if gap["priority_over_5s"] else "复核"
            gaps.append(gap)
        cursor = max(cursor, end)
    return dict(review_threshold_s=REVIEW_SECONDS, priority_over_s=PRIORITY_OVER_SECONDS,
                gaps=gaps, longest_seconds=max((g["seconds"] for g in gaps), default=0),
                review_count=sum(g["review_3s"] for g in gaps),
                priority_count=sum(g["priority_over_5s"] for g in gaps))


def position(first, last):
    if first and last:
        return "全集"
    return "开场" if first else "集尾" if last else "中段"


def opening_attention(seconds):
    """Editorial checks, never a verdict on the dramatic value of a pause."""
    if seconds > PRIORITY_OVER_SECONDS:
        return "原则上退修，特殊情绪留白须单独论证并复验"
    if seconds >= REVIEW_SECONDS:
        return "试前移或同步，逐集说明保留理由，无必要戏剧价值则退修"
    if seconds > 2:
        return "必查首句能否前移或与动作同步"
    if seconds > 1:
        return "核对能否在首秒自然开口"
    return "核实首秒人声是否有效"


def opening(number, first_cue, info, conflict):
    """Distinguish a text cue, audible speech and an editor-confirmed effective line."""
    intervals = info.get("speech_intervals")
    first = min((start for start, _ in intervals or []), default=None)
    item = dict(first_cue=first_cue, first_voice_seconds=first, source=None,
                review_range=None, basis="待核", attention="待核首句作用及起声时间")

    def valid(value):
        return type(value) in (int, float) and math.isfinite(value) and value >= 0

    if "opening_estimate" in info:
        span = info["opening_estimate"]
        if (intervals is not None or "effective_start" in info or first_cue is None
                or not isinstance(span, list) or len(span) != 2
                or not all(valid(t) for t in span) or span[0] > span[1]):
            raise ValueError(f"第{number}集 opening_estimate 仅用于有台词且无时间轴的纸稿，须填 [最早秒, 最晚秒]，0 ≤ 最早 ≤ 最晚")
        item.update(source="estimate", basis="首句有效人声估时", review_range=span)
    elif "effective_start" in info:
        start = info["effective_start"]
        if not valid(start) or not any(a <= start < b for a, b in intervals or []):
            raise ValueError(f"第{number}集 effective_start 必须落在已提供的人物发声区间内")
        item.update(source=info["source"], basis="人工定位首句有效人声", review_range=[start, start])
    elif intervals is not None:
        seconds = first if first is not None else info["seconds"]
        item.update(source=info["source"], basis="首声候选" if first is not None else "全程无台词",
                    review_range=[seconds, seconds])
    if conflict:
        item.update(basis="待核", review_range=None, attention="正文与时间轴不符，先核对版本和声源")
    elif intervals == []:
        item["attention"] = ("全程无台词，按全长论证必要性。"
                             + (opening_attention(info["seconds"]) if info["seconds"] > PRIORITY_OVER_SECONDS else "核对是否需调整声画关系"))
    elif item["review_range"] is not None:
        item["attention"] = opening_attention(item["review_range"][1])
    elif first_cue is None:
        item["attention"] = "正文未找到人物台词，待核覆盖范围、片长和留白理由"
    if item["review_range"] is not None:
        upper = item["review_range"][1]
        item.update(review_3s=upper >= REVIEW_SECONDS, priority_over_5s=upper > PRIORITY_OVER_SECONDS)
    return item
