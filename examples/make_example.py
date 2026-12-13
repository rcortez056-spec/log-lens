"""Writes examples/app.log: a made-up 18-hour application log (not real data).

Story: a database slows down around 03:10 and floods the log with timeouts,
a deploy at 09:00 brings a burst of warnings, and the app goes silent from
14:20 to 14:50. Run:  python examples/make_example.py
"""

import os
import random

random.seed(7)
rows = []


def add(minute_of_day, level, text):
    s = random.randint(0, 59)
    rows.append((minute_of_day * 60 + s, "2026-12-13 %02d:%02d:%02d %s %s" % (minute_of_day // 60, minute_of_day % 60, s, level, text)))


for minute in range(0, 18 * 60 + 1):
    if 14 * 60 + 20 <= minute < 14 * 60 + 50:
        continue  # the app goes silent
    for _ in range(random.randint(1, 4)):
        add(minute, "INFO", "request GET /api/orders/%d 200 %dms" % (random.randint(1000, 99999), random.randint(8, 90)))
    if random.random() < 0.04:
        add(minute, "WARN", "slow query took %dms on orders" % random.randint(400, 900))
    if random.random() < 0.015:
        add(minute, "ERROR", "payment gateway returned 502 for order %d" % random.randint(1000, 99999))

for minute in range(3 * 60 + 10, 3 * 60 + 40):
    for _ in range(random.randint(6, 14)):
        add(minute, "ERROR", "database connection timeout after %dms (host db-%d)" % (random.randint(5000, 9000), random.randint(1, 2)))
    for _ in range(random.randint(1, 3)):
        add(minute, "ERROR", "failed to save session %08x" % random.getrandbits(32))

for minute in range(9 * 60, 9 * 60 + 12):
    for _ in range(random.randint(3, 6)):
        add(minute, "WARN", "cache miss ratio high: %d%%" % random.randint(60, 95))
    if random.random() < 0.5:
        add(minute, "ERROR", "template render failed for page /checkout")

rows.sort()
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "app.log")
with open(out, "w") as fh:
    for _, line in rows:
        fh.write(line + "\n")
    fh.write("    at com.shop.Session.save(Session.java:88)\n")
print("wrote", out, len(rows) + 1, "lines")
