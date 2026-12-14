from __future__ import print_function
import sys

if len(sys.argv) < 2:
    print("usage: python la_summary.py <export file> [labels in column order]")
    print("labels: MARKER, RESPONSE, CLOCK, or X for a column to ignore, for example MARKER,RESPONSE,CLOCK")
    print("with no labels given, the columns are recognized by how often they change")
    sys.exit(1)

path = sys.argv[1]
given = [n.strip().upper() for n in sys.argv[2].split(",")] if len(sys.argv) > 2 else None
out_path = path + ".summary.txt"
LIST_US = 300.0
EXPECTED = "12 34 AB CD 00 07 00 18"

lines = []
def emit(text=""):
    print(text)
    lines.append(text)

def data_rows():
    with open(path) as f:
        in_header = True
        ncol = None
        for line in f:
            if in_header:
                if line.startswith("16505_Data_Header_End"):
                    in_header = False
                continue
            p = [x for x in line.split() if x != "-"]
            if len(p) < 4 or p[-1] != "ps":
                continue
            if ncol is None:
                ncol = len(p) - 3
            if len(p) != ncol + 3 or any(x not in ("0", "1") for x in p[:ncol]):
                continue
            try:
                yield p[:ncol], int(p[ncol + 1])
            except ValueError:
                continue

changes = None
prev = None
for v, t in data_rows():
    if changes is None:
        changes = [0] * len(v)
    elif v != prev:
        for c in range(len(v)):
            if v[c] != prev[c]:
                changes[c] += 1
    prev = v

if changes is None:
    print("no data rows found")
    sys.exit(1)

ncol = len(changes)
if given:
    if len(given) != ncol:
        print("the file has %d columns but %d labels were given" % (ncol, len(given)))
        sys.exit(1)
    role = given
else:
    role = ["X"] * ncol
    order = sorted(range(ncol), key=lambda c: changes[c])
    if ncol == 2:
        role[0], role[1] = "MARKER", "RESPONSE"
    elif ncol >= 3:
        role[order[-1]] = "CLOCK"
        role[order[-2]] = "RESPONSE"
        role[order[-3]] = "MARKER"
    else:
        role[0] = "RESPONSE"
ci = [role.index("MARKER") if "MARKER" in role else None, role.index("RESPONSE") if "RESPONSE" in role else None]
clock_col = role.index("CLOCK") if "CLOCK" in role else None

rows = 0
first_t = last_t = None
interval = None
level = [None, None]
edges = [[], []]
clock_rises = 0
clock_first = clock_last = None
clock_prev = None

for p, t in data_rows():
    rows += 1
    if first_t is None:
        first_t = t
    elif interval is None:
        interval = t - last_t
    for c in (0, 1):
        if ci[c] is None:
            continue
        x = 1 if p[ci[c]] == "1" else 0
        if level[c] is None or x != level[c]:
            level[c] = x
            edges[c].append((t, x))
    if clock_col is not None:
        x = p[clock_col]
        if clock_prev == "0" and x == "1":
            clock_rises += 1
            if clock_first is None:
                clock_first = t
            clock_last = t
        clock_prev = x
    last_t = t
for c in (0, 1):
    if not edges[c]:
        edges[c].append((first_t, 0))

if rows == 0:
    print("no data rows found")
    sys.exit(1)

def us(ps):
    return ps / 1e6

def stats(values):
    return "n %d, min %.3f, max %.3f, mean %.3f" % (len(values), min(values), max(values), sum(values) / len(values))

names = ("marker", "response")
emit("file: %s" % path)
emit("columns: %s (changes per column: %s)%s" % (",".join(role), ",".join(str(x) for x in changes), "" if given else " recognized automatically"))
emit("rows %d, span %.3f us, sample interval %.3f ns" % (rows, us(last_t - first_t), (interval or 0) / 1000.0))
for c in (0, 1):
    emit("channel %d (%s): starts at %d, %d level changes" % (c + 1, names[c], edges[c][0][1], len(edges[c]) - 1))

m_rise = [t for t, v in edges[0][1:] if v == 1]
m_fall = [t for t, v in edges[0][1:] if v == 0]
r_fall = [t for t, v in edges[1][1:] if v == 0]
r_rise = [t for t, v in edges[1][1:] if v == 1]

if clock_col is not None:
    emit()
    if clock_rises > 1:
        period_ps = (clock_last - clock_first) / float(clock_rises - 1)
        emit("clock: %d rising edges, mean period %.3f ns = %.4f MHz" % (clock_rises, period_ps / 1000.0, 1e6 / period_ps))
        emit("  (each period is only a few samples long, so only the mean is meaningful)")
    else:
        emit("clock: no activity")

emit()
emit("marker (channel 1), times in us")
if m_rise:
    widths = []
    j = 0
    for t in m_rise:
        while j < len(m_fall) and m_fall[j] <= t:
            j += 1
        if j < len(m_fall):
            widths.append(us(m_fall[j] - t))
    if widths:
        emit("  high pulse width: " + stats(widths))
    if len(m_rise) > 1:
        emit("  rising edge to rising edge: " + stats([us(b - a) for a, b in zip(m_rise, m_rise[1:])]))
    delays = []
    j = 0
    for t in m_rise:
        while j < len(r_fall) and r_fall[j] <= t:
            j += 1
        if j < len(r_fall):
            delays.append(us(r_fall[j] - t))
    if delays:
        emit("  marker rising edge to next response falling edge: " + stats(delays))
else:
    emit("  no rising edge on the marker channel in this file")

emit()
emit("response (channel 2), times in us")
starts = []
prev_rise = None
for t, v in edges[1][1:]:
    if v == 1:
        prev_rise = t
    elif prev_rise is not None and t - prev_rise > 5000000:
        starts.append(t)
idle = []
prev_rise = None
for t, v in edges[1][1:]:
    if v == 1:
        prev_rise = t
    elif prev_rise is not None and t - prev_rise > 5000000:
        idle.append(us(t - prev_rise))
if idle:
    emit("  idle high before each response: " + stats(idle))
if len(starts) > 1:
    periods = [us(b - a) for a, b in zip(starts, starts[1:])]
    emit("  response start to response start: " + stats(periods))
    period = sum(periods) / len(periods)
    times = [t for t, v in edges[1]]
    values = [v for t, v in edges[1]]
    def level_at(t):
        lo, hi = 0, len(times)
        while lo < hi:
            mid = (lo + hi) // 2
            if times[mid] <= t:
                lo = mid + 1
            else:
                hi = mid
        return values[lo - 1]
    def decode(bit_ps):
        counts = {}
        for s in starts:
            if s + 81 * bit_ps > last_t:
                break
            bits = "".join(str(level_at(s + (k + 0.5) * bit_ps)) for k in range(80))
            chars = [bits[i * 10:i * 10 + 10] for i in range(8)]
            ok = all(ch[0] == "0" and ch[9] == "1" for ch in chars)
            text = " ".join("%02X" % int(ch[8:0:-1], 2) for ch in chars)
            counts[(text, ok)] = counts.get((text, ok), 0) + 1
        return counts
    best = None
    for label, ratio in (("internal 16 MHz clock, 6 of 800 cycles", 0.0075), ("external 10 MHz clock, 4 of 500 cycles", 0.008)):
        bit_ps = period * 1e6 * ratio
        counts = decode(bit_ps)
        score = counts.get((EXPECTED, True), 0)
        if best is None or score > best[0]:
            best = (score, label, bit_ps, counts)
    score, label, bit_ps, counts = best
    emit("  bit time from the period: %.2f ns (%.4f Mbps), assuming %s" % (bit_ps / 1000.0, 1e6 / bit_ps, label))
    for (text, ok), n in sorted(counts.items(), key=lambda kv: -kv[1]):
        emit("  decoded %d x %s, start and stop bits %s, %s" % (
            n, text, "ok" if ok else "BAD", "as expected" if text == EXPECTED else "NOT the expected bytes"))
else:
    emit("  fewer than two response starts found (need an idle gap, then a falling edge, twice)")

emit()
origin = m_rise[0] - 2000000 if m_rise else first_t
origin = max(origin, first_t)
emit("level changes for %.0f us starting at %.2f us into the file (time in us, channel, new level)" % (LIST_US, us(origin - first_t)))
merged = sorted([(t, 1, v) for t, v in edges[0][1:]] + [(t, 2, v) for t, v in edges[1][1:]])
shown = 0
for t, c, v in merged:
    if t < origin:
        continue
    if us(t - origin) > LIST_US:
        break
    emit("%9.2f  %s  %d" % (us(t - origin), names[c - 1], v))
    shown += 1
if shown == 0:
    emit("  none")

with open(out_path, "w") as f:
    f.write("\n".join(lines) + "\n")
print()
print("summary written to " + out_path)
