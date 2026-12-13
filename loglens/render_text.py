import json

from .analyze import minute_label

BARS = " .:-=+*#%@"


def _dur(m):
    if m < 60:
        return "%dm" % m
    h, r = divmod(m, 60)
    if h < 48:
        return "%dh%02dm" % (h, r) if r else "%dh" % h
    return "%dd%02dh" % divmod(h, 24)


def _spark(values, width=60):
    """One text line: how many errors in each slice of the log's time span."""
    if not values:
        return ""
    step = max(1, -(-len(values) // width))
    cols = [sum(values[i : i + step]) for i in range(0, len(values), step)]
    peak = max(cols) or 1
    return "".join(BARS[min(len(BARS) - 1, (c * (len(BARS) - 1) + peak - 1) // peak)] if c else " " for c in cols)


def to_text(r, label, stats):
    lines = ["log-lens: %s" % label]
    lines.append("%d lines, %d with a timestamp, %d without (skipped)" % (stats["total"], stats["total"] - stats["unstamped"], stats["unstamped"]))
    if r["empty"]:
        lines.append("No timestamped lines found.")
        return "\n".join(lines) + "\n"
    t = r["totals"]
    lines.append(
        "%s to %s  (%s, %dm buckets)"
        % (minute_label(r["first"]), minute_label(r["last"]), _dur(r["span"]), r["bucket"])
    )
    lines.append(
        "errors %d   warnings %d   info %d   other %d"
        % (t.get("error", 0), t.get("warn", 0), t.get("info", 0), t.get("other", 0))
    )
    lines.append("")
    errs = [c["error"] for c in r["counts"]]
    lines.append("errors over time  [%s]" % _spark(errs))
    lines.append("")

    if r["incidents"]:
        lines.append("ERROR SPIKES (%d+ errors in a bucket, normal is about %.1f)" % (round(r["limit"]), r["mean_errors"]))
        for inc in r["incidents"]:
            lines.append(
                "  %s to %s  %d errors, peak %d per %dm"
                % (minute_label(inc["start"]), minute_label(inc["end"]), inc["errors"], inc["peak"], r["bucket"])
            )
            for m in inc["top"]:
                lines.append("      %4dx  %s" % (m["count"], m["message"]))
        lines.append("")
    else:
        lines.append("No error spikes.")
        lines.append("")

    if r["gaps"]:
        lines.append("QUIET GAPS (no log lines at all)")
        for g in r["gaps"]:
            lines.append("  %s to %s  (%s)" % (minute_label(g["start"]), minute_label(g["end"]), _dur(g["minutes"])))
        lines.append("")

    if r["top"]:
        lines.append("MOST REPEATED PROBLEMS")
        for m in r["top"]:
            lines.append(
                "  %5dx  %-5s %s  (first %s, last %s)"
                % (m["count"], m["level"], m["message"], minute_label(m["first"]), minute_label(m["last"]))
            )
    return "\n".join(lines) + "\n"


def to_json(r, label, stats):
    if r["empty"]:
        return json.dumps({"file": label, "empty": True, **stats}, indent=2)
    stamp = minute_label
    return json.dumps(
        {
            "file": label,
            "lines": stats["total"],
            "unstamped": stats["unstamped"],
            "from": stamp(r["first"]),
            "to": stamp(r["last"]),
            "bucket_minutes": r["bucket"],
            "totals": r["totals"],
            "spike_threshold": r["limit"],
            "spikes": [
                {
                    "start": stamp(i["start"]),
                    "end": stamp(i["end"]),
                    "errors": i["errors"],
                    "peak": i["peak"],
                    "top": i["top"],
                }
                for i in r["incidents"]
            ],
            "quiet_gaps": [
                {"start": stamp(g["start"]), "end": stamp(g["end"]), "minutes": g["minutes"]} for g in r["gaps"]
            ],
            "top_problems": [
                dict(m, first=stamp(m["first"]), last=stamp(m["last"])) for m in r["top"]
            ],
        },
        indent=2,
    )
