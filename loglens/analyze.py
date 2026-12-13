"""Bucket events, find error spikes and quiet gaps, rank repeated messages."""

import math
from collections import Counter, defaultdict

from .parse import LEVELS

BUCKET_CHOICES = (1, 5, 15, 30, 60, 180, 360, 1440)


def auto_bucket(span_minutes, target=300):
    for size in BUCKET_CHOICES:
        if span_minutes / size <= target:
            return size
    return BUCKET_CHOICES[-1]


def minute_label(minute):
    import datetime

    return datetime.datetime.fromtimestamp(minute * 60, datetime.timezone.utc).strftime("%Y-%m-%d %H:%M")


def analyze(events, bucket=None, gap=15, top=8, sigma=3.0, min_errors=3):
    if not events:
        return {"empty": True}
    first = min(e.minute for e in events)
    last = max(e.minute for e in events)
    span = last - first + 1
    size = bucket or auto_bucket(span)
    n = (span + size - 1) // size

    counts = [dict.fromkeys(LEVELS, 0) for _ in range(n)]
    msgs = [Counter() for _ in range(n)]
    totals = Counter()
    for e in events:
        b = (e.minute - first) // size
        counts[b][e.level] += 1
        totals[e.level] += 1
        if e.level in ("error", "warn"):
            msgs[b][(e.level, e.message)] += 1

    # Error spikes: buckets far above this log's own normal level.
    errs = [c["error"] for c in counts]
    mean = sum(errs) / n
    std = math.sqrt(sum((x - mean) ** 2 for x in errs) / n)
    limit = max(mean + sigma * std, min_errors)
    hot = [i for i, x in enumerate(errs) if x >= limit and x > 0]

    incidents = []
    for i in hot:
        if incidents and i == incidents[-1]["buckets"][-1] + 1:
            incidents[-1]["buckets"].append(i)
        else:
            incidents.append({"buckets": [i]})
    for inc in incidents:
        idx = inc["buckets"]
        merged = Counter()
        for i in idx:
            merged.update(msgs[i])
        inc["start"] = first + idx[0] * size
        inc["end"] = first + (idx[-1] + 1) * size
        inc["errors"] = sum(errs[i] for i in idx)
        inc["warnings"] = sum(counts[i]["warn"] for i in idx)
        inc["peak"] = max(errs[i] for i in idx)
        inc["top"] = [
            {"level": lv, "message": m, "count": c}
            for (lv, m), c in merged.most_common(3)
            if lv == "error"
        ]

    # Quiet gaps: no log line at all for a long time (a service that stopped logging).
    minutes = sorted({e.minute for e in events})
    gaps = []
    for a, b in zip(minutes, minutes[1:]):
        if b - a >= gap:
            gaps.append({"start": a, "end": b, "minutes": b - a})

    # Repeated problems, ranked.
    overall = Counter()
    seen = {}
    for e in events:
        if e.level in ("error", "warn"):
            key = (e.level, e.message)
            overall[key] += 1
            lo, hi = seen.get(key, (e.minute, e.minute))
            seen[key] = (min(lo, e.minute), max(hi, e.minute))
    ranked = [
        {"level": lv, "message": m, "count": c, "first": seen[(lv, m)][0], "last": seen[(lv, m)][1]}
        for (lv, m), c in sorted(overall.items(), key=lambda kv: (-kv[1], kv[0][1]))[:top]
    ]

    return {
        "empty": False,
        "first": first,
        "last": last,
        "span": span,
        "bucket": size,
        "counts": counts,
        "totals": dict(totals),
        "limit": limit,
        "mean_errors": mean,
        "incidents": incidents,
        "gaps": gaps,
        "top": ranked,
    }
