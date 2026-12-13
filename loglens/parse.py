"""Turn log lines into events: a minute, a level and a message shape.

Timestamps understood (the clock time is taken as written, offsets ignored):
  2026-12-13T02:00:01Z / 2026-12-13 02:00:01,123   (ISO-like, most app logs)
  13/Dec/2026:02:00:01 +0000                        (nginx / Apache access logs)
  Dec 13 02:00:01                                   (syslog; year from --year)

Levels: ERROR / ERR / FATAL / CRITICAL, WARN / WARNING, INFO, DEBUG as upper-case
words; nginx-style [error] [warn] [crit] [info]; and HTTP 5xx status codes in
access logs count as errors. Lines with none of these are "other".

A line with no timestamp (a stack trace line, say) is counted as unstamped and
left out of the timeline.
"""

import calendar
import re
from collections import namedtuple

Event = namedtuple("Event", "minute level message")

MONTHS = {n: i + 1 for i, n in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}

ISO = re.compile(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)(?:[.,]\d+)?(?:Z|[+-]\d\d:?\d\d)?")
APACHE = re.compile(r"\[?(\d\d)/(\w{3})/(\d{4}):(\d\d):(\d\d):(\d\d)(?: [+-]\d{4})?\]?")
SYSLOG = re.compile(r"^(\w{3})\s+(\d{1,2}) (\d\d):(\d\d):(\d\d)")

WORD_LEVEL = re.compile(r"\b(CRITICAL|FATAL|ERROR|ERR|WARNING|WARN|INFO|DEBUG)\b")
BRACKET_LEVEL = re.compile(r"\[(emerg|alert|crit|error|warn|notice|info|debug)\]")
STATUS = re.compile(r'"\s(\d{3})\s')

LEVEL_OF = {
    "CRITICAL": "error", "FATAL": "error", "ERROR": "error", "ERR": "error",
    "WARNING": "warn", "WARN": "warn", "INFO": "info", "DEBUG": "info",
    "emerg": "error", "alert": "error", "crit": "error", "error": "error",
    "warn": "warn", "notice": "info", "info": "info", "debug": "info",
}
LEVELS = ("error", "warn", "info", "other")

NORMALISE = [
    (re.compile(r"\b[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}\b"), "<id>"),
    (re.compile(r"\b0x[0-9a-fA-F]+\b"), "<hex>"),
    (re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b"), "<ip>"),
    (re.compile(r"\b(?=[0-9a-fA-F]*\d)[0-9a-fA-F]{8,}\b"), "<id>"),
    (re.compile(r"\d+"), "<n>"),
    (re.compile(r"\s+"), " "),
]


def _minute(y, mo, d, h, mi):
    try:
        return calendar.timegm((y, mo, d, h, mi, 0)) // 60
    except (ValueError, OverflowError):
        return None


def parse_time(line, year):
    """Minute number (minutes since 1970, clock time as written) and the end of the stamp."""
    head = line[:80]
    m = ISO.search(head)
    if m:
        y, mo, d, h, mi = (int(x) for x in m.groups()[:5])
        return _minute(y, mo, d, h, mi), m.end()
    m = APACHE.search(head)
    if m:
        d, mon, y, h, mi = m.group(1), m.group(2).lower(), m.group(3), m.group(4), m.group(5)
        if mon in MONTHS:
            return _minute(int(y), MONTHS[mon], int(d), int(h), int(mi)), m.end()
    m = SYSLOG.match(line)
    if m and m.group(1).lower() in MONTHS:
        return _minute(year, MONTHS[m.group(1).lower()], int(m.group(2)), int(m.group(3)), int(m.group(4))), m.end()
    return None, 0


def parse_level(text):
    m = BRACKET_LEVEL.search(text)
    if m:
        return LEVEL_OF[m.group(1)]
    m = WORD_LEVEL.search(text)
    if m:
        return LEVEL_OF[m.group(1)]
    m = STATUS.search(text)
    if m and m.group(1).startswith("5"):
        return "error"
    return "other"


def shape(message):
    """Collapse numbers, ids and addresses so repeats of one problem group together."""
    text = message
    for pattern, repl in NORMALISE:
        text = pattern.sub(repl, text)
    text = text.strip(" -:[]")
    return text[:140] if text else "(empty message)"


def parse_log(lines, year):
    """Return (events, unstamped_count, total_lines). Blank lines are ignored."""
    events = []
    unstamped = 0
    total = 0
    for raw in lines:
        line = raw.rstrip("\n")
        if not line.strip():
            continue
        total += 1
        minute, end = parse_time(line, year)
        if minute is None:
            unstamped += 1
            continue
        rest = line[end:]
        level = parse_level(line)
        message = rest
        if level != "other":
            message = WORD_LEVEL.sub("", message, count=1)
            message = BRACKET_LEVEL.sub("", message, count=1)
        events.append(Event(minute, level, shape(message)))
    return events, unstamped, total
