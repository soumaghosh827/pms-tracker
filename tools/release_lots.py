"""Replace a held security's lots in an opening CSV with verified lots. The input is not changed."""
import csv
import os
import re
import sys


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main(map_path, lots_path, opening_path, out_path):
    with open(map_path, newline="", encoding="utf-8-sig") as f:
        names = {row[0]: norm(row[1]) for row in csv.reader(f) if row}
    lots, new = read(opening_path), list(enumerate(read(lots_path), start=2))
    for sid in sorted({r["id"] for _, r in new}):
        old = [l for l in lots if norm(l["security"]) == names.get(sid)]
        if not old or any(l["status"] == "ok" for l in old):
            sys.exit(f"STOPPED: {sid} is not a held security in this file. Nothing written.")
        lots = [l for l in lots if norm(l["security"]) != names[sid]]
        added = [dict(security=old[0]["security"], purchase_date=r["purchase_date"], quantity=r["quantity"],
                      cost_per_unit=float(r["total_cost"]) / float(r["quantity"]), status="ok",
                      source=f"{os.path.basename(lots_path)} row {i}")
                 for i, r in new if r["id"] == sid]
        lots += added
        print(f"{sid}: {sum(float(l['quantity']) for l in old):,.2f} held -> "
              f"{sum(float(l['quantity']) for l in added):,.2f} in {len(added)} lots")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["security", "purchase_date", "quantity", "cost_per_unit",
                                          "status", "source"])
        w.writeheader()
        w.writerows(lots)
    print(f"Written: {out_path} ({len(lots)} lots)")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: release_lots.py security_id_map.csv lots.csv opening.csv out.csv")
    main(*sys.argv[1:])