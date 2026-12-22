"""Save name aliases by NAME from IDs, e.g. S086=S062. Screen shows IDs, never names."""
import csv
import difflib
import os
import sys

from compare_q2_gains import load_book, v2


def main(workbook, out, pairs):
    load_book(workbook)
    names = {i: name for name, i in v2.SEC_IDS.items()}
    rows = []
    for pair in pairs:
        alias, _, base = pair.upper().partition("=")
        if alias not in names or base not in names or alias == base:
            sys.exit(f"STOPPED: bad pair '{pair}'. Nothing written.")
        rows.append((names[alias], names[base]))
        like = difflib.SequenceMatcher(None, *rows[-1]).ratio()
        print(f"{alias} -> {base}: names {like:.0%} similar")
    if {a for a, _ in rows} & {b for _, b in rows}:
        sys.exit("STOPPED: a name is both alias and base. Nothing written.")
    path = os.path.join(out, "aliases.csv")
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["alias", "base"])
        w.writerows(rows)
    print(f"Written: {path} ({len(rows)} aliases)")


if __name__ == "__main__":
    if len(sys.argv) < 4:
        sys.exit("usage: make_aliases.py workbook.xlsx out_folder ALIAS=BASE ...")
    main(sys.argv[1], sys.argv[2], sys.argv[3:])
