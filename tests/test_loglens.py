import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

from loglens.analyze import analyze, auto_bucket, minute_label
from loglens.cli import main
from loglens.parse import parse_level, parse_log, parse_time, shape
from loglens.render_html import to_html

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXAMPLE = os.path.join(ROOT, "examples", "app.log")


def events_of(text, year=2026):
    return parse_log(text.splitlines(), year)[0]


class TimeTests(unittest.TestCase):
    def test_iso_forms(self):
        a = parse_time("2026-12-13T02:00:01Z msg", 2026)[0]
        b = parse_time("2026-12-13 02:00:59,123 msg", 2026)[0]
        self.assertEqual(a, b)
        self.assertEqual(minute_label(a), "2026-12-13 02:00")

    def test_iso_offset_ignored(self):
        a = parse_time("2026-12-13T02:00:01+05:30 x", 2026)[0]
        self.assertEqual(minute_label(a), "2026-12-13 02:00")

    def test_apache(self):
        m = parse_time('1.2.3.4 - - [13/Dec/2026:02:00:01 +0000] "GET / HTTP/1.1" 200 5', 2026)[0]
        self.assertEqual(minute_label(m), "2026-12-13 02:00")

    def test_syslog_uses_year(self):
        m = parse_time("Dec 13 02:00:01 host app: hi", 2025)[0]
        self.assertEqual(minute_label(m), "2025-12-13 02:00")

    def test_no_timestamp(self):
        self.assertIsNone(parse_time("    at com.x.Y(Y.java:1)", 2026)[0])

    def test_bad_date_is_not_a_crash(self):
        self.assertIsNone(parse_time("2026-13-45 99:99:99 x", 2026)[0])


class LevelTests(unittest.TestCase):
    def test_levels(self):
        cases = {
            "x ERROR boom": "error", "x FATAL boom": "error", "x CRITICAL": "error",
            "x WARNING careful": "warn", "x WARN careful": "warn", "x INFO ok": "info",
            "x DEBUG hi": "info", "[crit] nginx": "error", "[warn] nginx": "warn",
            "[notice] nginx": "info", 'x "GET / HTTP/1.1" 503 12': "error",
            'x "GET / HTTP/1.1" 404 12': "other", "plain text": "other",
        }
        for text, want in cases.items():
            self.assertEqual(parse_level(text), want, text)

    def test_lowercase_word_is_not_a_level(self):
        self.assertEqual(parse_level("no error here"), "other")


class ShapeTests(unittest.TestCase):
    def test_numbers_ids_ips(self):
        self.assertEqual(shape("timeout after 5012ms on 10.0.0.5:5432"), "timeout after <n>ms on <ip>")
        self.assertEqual(shape("session 0a3f19d2 failed"), "session <id> failed")
        self.assertEqual(shape("id 123e4567-e89b-12d3-a456-426614174000 gone"), "id <id> gone")
        self.assertEqual(shape("addr 0xdeadbeef"), "addr <hex>")

    def test_plain_words_survive(self):
        self.assertEqual(shape("database connection refused"), "database connection refused")

    def test_empty(self):
        self.assertEqual(shape("  "), "(empty message)")


class ParseLogTests(unittest.TestCase):
    def test_unstamped_counted(self):
        ev, un, total = parse_log(["2026-12-13 01:00:00 ERROR a", "  at x.y", "", "2026-12-13 01:01:00 INFO b"], 2026)
        self.assertEqual((len(ev), un, total), (2, 1, 3))

    def test_level_removed_from_message(self):
        ev = events_of("2026-12-13 01:00:00 ERROR [db] gone 42")
        self.assertEqual(ev[0].level, "error")
        self.assertEqual(ev[0].message, "db] gone <n>")


def make_log(error_minutes, quiet=None, minutes=120):
    lines = []
    for m in range(minutes):
        if quiet and quiet[0] <= m < quiet[1]:
            continue
        lines.append("2026-12-13 %02d:%02d:00 INFO ok" % (m // 60, m % 60))
        if m in error_minutes:
            for _ in range(error_minutes[m]):
                lines.append("2026-12-13 %02d:%02d:01 ERROR db timeout %d" % (m // 60, m % 60, m))
    return events_of("\n".join(lines))


class AnalyzeTests(unittest.TestCase):
    def test_empty(self):
        self.assertTrue(analyze([])["empty"])

    def test_auto_bucket(self):
        self.assertEqual(auto_bucket(120), 1)
        self.assertEqual(auto_bucket(18 * 60), 5)
        self.assertEqual(auto_bucket(10 ** 6), 1440)

    def test_spike_found(self):
        ev = make_log({50: 20, 51: 25})
        r = analyze(ev, bucket=1)
        self.assertEqual(len(r["incidents"]), 1)
        inc = r["incidents"][0]
        self.assertEqual(inc["errors"], 45)
        self.assertEqual(inc["peak"], 25)
        self.assertEqual(minute_label(inc["start"]), "2026-12-13 00:50")
        self.assertEqual(inc["top"][0]["message"], "db timeout <n>")

    def test_steady_errors_are_not_a_spike(self):
        ev = make_log({m: 1 for m in range(0, 120, 2)})
        self.assertEqual(analyze(ev, bucket=1)["incidents"], [])

    def test_few_errors_below_floor(self):
        self.assertEqual(analyze(make_log({10: 2}), bucket=1)["incidents"], [])

    def test_quiet_gap(self):
        ev = make_log({}, quiet=(30, 70))
        gaps = analyze(ev, gap=15)["gaps"]
        self.assertEqual(len(gaps), 1)
        self.assertEqual(gaps[0]["minutes"], 41)

    def test_top_ranking(self):
        ev = events_of("\n".join(
            ["2026-12-13 01:00:00 ERROR a 1"] * 3 + ["2026-12-13 01:01:00 WARN b 1"] * 5))
        top = analyze(ev)["top"]
        self.assertEqual([t["message"] for t in top], ["b <n>", "a <n>"])

    def test_totals(self):
        r = analyze(make_log({5: 4}), bucket=1)
        self.assertEqual(r["totals"]["error"], 4)
        self.assertEqual(r["totals"]["info"], 120)


class HtmlTests(unittest.TestCase):
    def embedded(self, page):
        return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S).group(1))

    def test_valid_embedded_json(self):
        ev = make_log({50: 20})
        page = to_html(ev, analyze(ev), "x.log")
        data = self.embedded(page)
        self.assertEqual(data["span"], 120)
        self.assertTrue(data["msgs"])

    def test_hostile_message_escaped(self):
        evil = "</script><img src=x onerror=alert(1)>"
        ev = events_of("2026-12-13 01:00:00 ERROR " + evil)
        page = to_html(ev, analyze(ev), evil)
        self.assertEqual(page.count("</script>"), 2)
        self.assertNotIn("<img src=x", page)
        self.assertEqual(self.embedded(page)["msgs"][0][1], "</script><img src=x onerror=alert(<n>)>")

    def test_empty_log_renders(self):
        page = to_html([], analyze([]), "empty.log")
        self.assertEqual(self.embedded(page)["msgs"], [])


class CliTests(unittest.TestCase):
    def run_cli(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        old = sys.stdout, sys.stderr
        sys.stdout, sys.stderr = out, err
        try:
            code = main(list(argv))
        finally:
            sys.stdout, sys.stderr = old
        return code, out.getvalue(), err.getvalue()

    def test_example_text(self):
        code, out, _ = self.run_cli(EXAMPLE)
        self.assertEqual(code, 0)
        self.assertIn("ERROR SPIKES", out)
        self.assertIn("QUIET GAPS", out)
        self.assertIn("database connection timeout", out)

    def test_fail_on_spike(self):
        self.assertEqual(self.run_cli(EXAMPLE, "--fail-on-spike")[0], 1)

    def test_clean_log_passes(self):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as f:
            f.write("2026-12-13 01:00:00 INFO fine\n2026-12-13 01:05:00 INFO fine\n")
        try:
            self.assertEqual(self.run_cli(f.name, "--fail-on-spike")[0], 0)
        finally:
            os.unlink(f.name)

    def test_json(self):
        code, out, _ = self.run_cli(EXAMPLE, "--format", "json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(len(data["spikes"]), 1)
        self.assertEqual(data["quiet_gaps"][0]["minutes"], 31)

    def test_missing_file_and_bad_bucket(self):
        self.assertEqual(self.run_cli("/no/such")[0], 2)
        self.assertEqual(self.run_cli(EXAMPLE, "--bucket", "0")[0], 2)

    def test_html_written(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "r.html")
            self.assertEqual(self.run_cli(EXAMPLE, "--html", p)[0], 0)
            self.assertIn("Log timeline", open(p, encoding="utf-8").read())

    def test_empty_input(self):
        with tempfile.NamedTemporaryFile("w", suffix=".log", delete=False) as f:
            f.write("no timestamps here\n")
        try:
            code, out, _ = self.run_cli(f.name)
            self.assertEqual(code, 0)
            self.assertIn("No timestamped lines", out)
        finally:
            os.unlink(f.name)

    def test_module_entrypoint(self):
        r = subprocess.run([sys.executable, "-m", "loglens", EXAMPLE], cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
