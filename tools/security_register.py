"""Build or extend the security register. Screen shows IDs and counts, never names.

  security_register.py seed security_id_map.csv aliases.csv security_register.csv
  security_register.py confirm security_register.csv names_to_confirm.csv
"""
import csv
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pmsgains.ledger.register import Register  # noqa: E402


def read(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def seed(id_map, aliases, out):
    if os.path.exists(out):
        sys.exit("STOPPED: the register already exists. Seeding again would lose confirmed spellings.")
    ids = {}
    for r in read(id_map):
        values = list(r.values())  # columns: id, normalised name
        ids[values[1]] = values[0]
    reg, merged = Register.seed(ids, {r["alias"]: r["base"] for r in read(aliases)})
    reg.save(out)
    print(f"Written: {out} | names: {len(ids)} | securities: {len({r[0] for r in reg.rows if r[1]})}")
    for old, new in merged:
        print(f"  check: {old} merged into {new} (Ltd/Limited only)")


def confirm(path, answers):
    reg = Register.load(path)
    rows = read(answers)
    for i, r in enumerate(rows, start=2):
        same = (r.get("same_as") or "").strip()
        if not same:
            sys.exit(f"STOPPED: row {i} has no same_as (an ID, or new). Nothing written.")
        try:
            reg.add(r["name"], None if same.lower() == "new" else same.upper())
        except ValueError as e:
            sys.exit(f"STOPPED: row {i}: {e}. Nothing written.")
    reg.save(path)
    print(f"Register updated: {len(rows)} names")


def main(argv):
    actions = {"seed": (seed, 3), "confirm": (confirm, 2)}
    if not argv or argv[0] not in actions or len(argv) - 1 != actions[argv[0]][1]:
        sys.exit(__doc__)
    actions[argv[0]][0](*argv[1:])


if __name__ == "__main__":
    main(sys.argv[1:])
