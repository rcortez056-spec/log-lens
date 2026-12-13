# log-lens

![tests](https://github.com/rcortez056-spec/log-lens/actions/workflows/tests.yml/badge.svg)

Turn a log file into an error timeline: when it went wrong, what it said, and when the app went quiet.

## The problem

When something breaks you get a log with thousands of lines, and the real story is buried: a burst of errors at 3 a.m., the same failure repeated 300 times with a different number each time, a service that simply stopped logging. `grep` finds lines; it does not show you the shape of the night.

log-lens reads a log and shows:

- an **error timeline** with spikes marked
- each **spike as one incident**: when it started and ended, how many errors, and what they said
- **repeated problems grouped together**, with numbers, ids and addresses collapsed (`timeout after 5012ms` and `timeout after 7340ms` count as one problem)
- **quiet gaps**: stretches with no log lines at all, which often mean a crash
- an **interactive timeline**: change the bucket size with a slider, switch levels on and off, click a bar to see what happened in it

Python 3.9+, no dependencies.

## Run it

```
python -m loglens examples/app.log
python -m loglens examples/app.log --html timeline.html
python -m loglens examples/app.log --fail-on-spike          # exit 1 for CI
tail -n 5000 /var/log/app.log | python -m loglens -
```

Options: `--bucket MIN`, `--gap MIN` (silence to report, default 15), `--top N`, `--year YYYY` (for syslog dates), `--format text|json`.

## Real output

The example log is made up (`examples/make_example.py` writes it): a database timeout flood at 03:10, a warning burst at 09:00, and silence from 14:20.

```
log-lens: app.log
3094 lines, 3093 with a timestamp, 1 without (skipped)
2026-12-13 00:00 to 2026-12-13 18:00  (18h01m, 5m buckets)
errors 385   warnings 79   info 2629   other 0

errors over time  [         +@ .         .    . .. ..   ...     ..        ]

ERROR SPIKES (32+ errors in a bucket, normal is about 1.8)
  2026-12-13 03:10 to 2026-12-13 03:40  367 errors, peak 69 per 5m
       309x  database connection timeout after <n>ms (host db-<n>)
        58x  failed to save session <id>

QUIET GAPS (no log lines at all)
  2026-12-13 14:19 to 2026-12-13 14:50  (31m)

MOST REPEATED PROBLEMS
    309x  error database connection timeout after <n>ms (host db-<n>)  (first 2026-12-13 03:10, last 2026-12-13 03:39)
     58x  error failed to save session <id>  (first 2026-12-13 03:10, last 2026-12-13 03:39)
     49x  warn  cache miss ratio high: <n>%  (first 2026-12-13 09:00, last 2026-12-13 09:11)
     30x  warn  slow query took <n>ms on orders  (first 2026-12-13 00:28, last 2026-12-13 17:26)
     12x  error payment gateway returned <n> for order <n>  (first 2026-12-13 04:05, last 2026-12-13 15:28)
      6x  error template render failed for page /checkout  (first 2026-12-13 09:00, last 2026-12-13 09:10)
```

Live demo of the interactive timeline: https://log-lens-examples.vercel.app

The same file is in the repo at `examples/report.html`.

## Honest limits

- Timestamps are read as written. Time zone offsets are ignored, so a log that mixes zones will be misplaced.
- Understood formats: ISO-style (`2026-12-13 02:00:01`), Apache/nginx access (`13/Dec/2026:02:00:01 +0000`) and syslog (`Dec 13 02:00:01`, year from `--year`). Other formats are skipped and counted as unstamped.
- Levels come from upper-case words (`ERROR`, `WARN`...), nginx brackets (`[error]`) and HTTP 5xx codes. A lowercase "error" in a message is not treated as a level.
- Lines without a timestamp (stack-trace lines) are counted but not placed on the timeline.
- A spike means far more errors in a bucket than this log's own normal (average plus three standard deviations, at least 3). A log that is always on fire has no spikes, by this definition.
- Grouping collapses digits, hex, ids and IPs. Two different problems that differ only in a number will be merged.
- The whole file is read into memory. It is meant for log excerpts, not multi-gigabyte files.
- It shows what happened and when. It does not tell you why.

## License

MIT
