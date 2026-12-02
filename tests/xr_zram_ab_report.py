from pathlib import Path
from statistics import median
import sys

lines = Path(sys.argv[1]).read_text(encoding="utf-8").splitlines()
rows = []
pending = None
for line in lines:
    if line.startswith("AB "):
        if pending is not None:
            sys.exit("previous A/B trial did not complete cleanup")
        parts = line.split()
        pending = {
            "mode": parts[1],
            "written": int(parts[2]),
            "writeback_ns": int(parts[3]),
            "a_ns": int(parts[4]),
            "b_ns": int(parts[5]),
            "reads": int(parts[6]),
            "total_ns": int(parts[7]),
            "count": int(parts[8]),
        }
    elif line == "PASS: XR A/B trial cleanup":
        if pending is None:
            sys.exit("A/B cleanup marker has no result")
        rows.append(pending)
        pending = None
if pending is not None:
    sys.exit("last A/B trial did not complete cleanup")
if len(rows) != 26:
    sys.exit(f"expected warmup + 12 completed pairs, got {len(rows)} completed trials")
rows = rows[2:]
assert len(rows) == 24
assert [r["mode"] for r in rows[::2]] != [r["mode"] for r in rows[1::2]]

for mode in ("off", "on"):
    data = [r for r in rows if r["mode"] == mode]
    assert len(data) == 12
    print(f"{mode:3s} written_pages median {median(r['written'] for r in data):8.1f} "
          f"({min(r['written'] for r in data)}-{max(r['written'] for r in data)}); "
          f"writeback {median(r['writeback_ns'] for r in data)/1e6:8.3f} ms; "
          f"access {median(r['a_ns'] + r['b_ns'] for r in data)/1e6:8.3f} ms; "
          f"total {median(r['total_ns'] for r in data)/1e6:8.3f} ms; "
          f"reads median {median(r['reads'] for r in data):8.1f}")

pairs = [(rows[i], rows[i + 1]) for i in range(0, len(rows), 2)]
valid_pairs = [(a, b) for a, b in pairs if abs(a["written"] - b["written"]) <= 1]
print(f"page-matched pairs: {len(valid_pairs)}/12")
for field, label in (("writeback_ns", "writeback"), ("access_ns", "access"), ("total_ns", "total")):
    off_wins = 0
    on_wins = 0
    for a, b in valid_pairs:
        off, on = (a, b) if a["mode"] == "off" else (b, a)
        av = off["a_ns"] + off["b_ns"] if field == "access_ns" else off[field]
        bv = on["a_ns"] + on["b_ns"] if field == "access_ns" else on[field]
        if bv < av:
            on_wins += 1
        elif av < bv:
            off_wins += 1
    print(f"{label:9s} paired wins: off {off_wins}/{len(valid_pairs)}, on {on_wins}/{len(valid_pairs)}")
