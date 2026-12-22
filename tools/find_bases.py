"""Match bonus/split names in security_id_map.csv to base names. Prints IDs and quantities, never names."""
import csv
import difflib
import os
import re
import sys
from collections import defaultdict

LABEL = re.compile(r"(?:bonus\d+|\d{8}facevaluesplitrs\d+to\d+)$")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.reader(f))


def register(path):
    qty = defaultdict(float)
    if os.path.exists(path):
        rows = read(path)
        s, q = rows[0].index("security"), rows[0].index("quantity")
        for r in rows[1:]:
            qty[norm(r[s])] += float(r[q] or 0)
    else:
        print(f"Not found: {path}")
    return qty


def main(map_path, out):
    names = {norm(name): sid for sid, name, *_ in read(map_path)[1:]}
    plain = [n for n in names if n and not LABEL.search(n)]
    parent = os.path.dirname(os.path.abspath(out))
    app = [("1 Apr", register(os.path.join(parent, "parity_25_26", "closing_register.csv"))),
           ("30 Jun", register(os.path.join(out, "opening_30jun26.csv"))),
           ("30 Sep", register(os.path.join(out, "closing_30sep26.csv")))]
    for name, sid in names.items():
        label = LABEL.search(name)
        if not label:
            continue
        stem = name[:label.start()]
        base = stem if stem in plain else max(plain, key=lambda n: difflib.SequenceMatcher(None, stem, n).ratio())
        like = difflib.SequenceMatcher(None, stem, base).ratio()
        print(f"{sid} = {names[base]} ({'exact' if stem == base else f'closest, {like:.0%}'}) [{label[0]}]")
        print("  base in app: " + " | ".join(f"{day} {qty[base]:,.2f}" for day, qty in app))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit("usage: find_bases.py security_id_map.csv out_folder")
    main(*sys.argv[1:])
