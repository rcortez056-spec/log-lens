import argparse
import datetime
import os
import sys

from .analyze import analyze
from .parse import parse_log
from .render_html import to_html
from .render_text import to_json, to_text


def build_parser():
    p = argparse.ArgumentParser(prog="loglens", description="Turn a log file into an error timeline.")
    p.add_argument("logfile", help="a log file, or - to read from standard input")
    p.add_argument("--year", type=int, default=datetime.date.today().year, help="year for syslog-style dates (default: this year)")
    p.add_argument("--bucket", type=int, metavar="MIN", help="minutes per timeline bucket (default: chosen from the log's length)")
    p.add_argument("--gap", type=int, default=15, metavar="MIN", help="report silences of at least this many minutes (default: 15)")
    p.add_argument("--top", type=int, default=8, help="how many repeated problems to list (default: 8)")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("--html", metavar="FILE", help="also write an interactive timeline to FILE")
    p.add_argument("--fail-on-spike", action="store_true", help="exit 1 if there is an error spike (for CI)")
    return p


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.bucket is not None and args.bucket < 1:
        sys.stderr.write("loglens: --bucket must be at least 1\n")
        return 2
    try:
        if args.logfile == "-":
            lines, label = sys.stdin.read().splitlines(), "stdin"
        else:
            with open(args.logfile, "r", encoding="utf-8", errors="replace") as fh:
                lines, label = fh.read().splitlines(), os.path.basename(args.logfile)
    except OSError as err:
        sys.stderr.write("loglens: cannot read %s: %s\n" % (args.logfile, err))
        return 2

    events, unstamped, total = parse_log(lines, args.year)
    stats = {"total": total, "unstamped": unstamped}
    result = analyze(events, bucket=args.bucket, gap=args.gap, top=args.top)

    out = to_json(result, label, stats) + "\n" if args.format == "json" else to_text(result, label, stats)
    sys.stdout.write(out)

    if args.html:
        try:
            with open(args.html, "w", encoding="utf-8") as fh:
                fh.write(to_html(events, result, label, args.bucket))
        except OSError as err:
            sys.stderr.write("loglens: cannot write %s: %s\n" % (args.html, err))
            return 2
    if args.fail_on_spike and not result["empty"] and result["incidents"]:
        return 1
    return 0
