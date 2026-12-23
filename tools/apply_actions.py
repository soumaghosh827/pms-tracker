"""Add past splits and bonus lots to an opening-lots CSV. Writes a new file; the input is not changed."""
import csv
import os
import re
import sys


def norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main(map_path, actions_path, opening_path, out_path):
    with open(map_path, newline="", encoding="utf-8-sig") as f:
        names = {row[0]: norm(row[1]) for row in csv.reader(f) if row}
    lots = read(opening_path)
    fields = ["security", "purchase_date", "quantity", "cost_per_unit", "status", "source"]
    actions = list(enumerate(read(actions_path), start=2))
    for row, a in sorted(actions, key=lambda x: x[1]["date"]):
        sid, kind, day, value = a["id"], a["type"], a["date"], float(a["value"])
        where = f"{os.path.basename(actions_path)} row {row}"
        own = [l for l in lots if norm(l["security"]) == names.get(sid)]
        if not own:
            sys.exit(f"STOPPED: no opening lots for {sid}. Nothing written.")
        before = sum(float(l["quantity"]) for l in own)
        if kind == "split":  # value = new shares per old share
            for l in own:
                if l["purchase_date"] < day:
                    l["quantity"] = float(l["quantity"]) * value
                    l["cost_per_unit"] = float(l["cost_per_unit"]) / value
                    l["source"] = f"{l.get('source') or ''}; split x{value:g} on {day} ({where})"
        elif kind == "bonus":  # value = bonus shares received, at zero cost
            if any(l["purchase_date"] == day and float(l["cost_per_unit"]) == 0 for l in own):
                sys.exit(f"STOPPED: {sid} already has a zero-cost lot on {day}. Nothing written.")
            lots.append(dict(security=own[0]["security"], purchase_date=day, quantity=value,
                             cost_per_unit=0.0, status=own[0]["status"], source=f"bonus, {where}"))
        else:
            sys.exit(f"STOPPED: unknown type '{kind}' for {sid}. Nothing written.")
        after = sum(float(l["quantity"]) for l in lots if norm(l["security"]) == names[sid])
        print(f"{sid} {kind} {day}: {before:,.2f} -> {after:,.2f}")
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(lots)
    print(f"Written: {out_path} ({len(lots)} lots)")


if __name__ == "__main__":
    if len(sys.argv) != 5:
        sys.exit("usage: apply_actions.py security_id_map.csv actions.csv opening.csv out.csv")
    main(*sys.argv[1:])