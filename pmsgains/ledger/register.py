"""One permanent ID per security; every spelling is listed under it. The file is private: it holds names."""
from __future__ import annotations

import csv
import difflib
import re

RETIRED = "retired"


def key(name) -> str:
    """Ignore capitals, spacing, punctuation and Ltd/Limited. Nothing looser."""
    words = re.findall(r"[a-z0-9]+", str(name).lower())
    joined = "".join("limited" if w == "ltd" else w for w in words)
    return re.sub(r"ltd$", "limited", joined)  # older files store names with no spaces


class Register:
    def __init__(self, rows=()):
        self.rows: list[list[str]] = []
        self._id: dict[str, str] = {}
        self._main: dict[str, str] = {}
        for sid, name, note in rows:
            self._put(sid, name, note)

    def _put(self, sid: str, name: str, note: str) -> None:
        k = key(name)
        if k:
            if self._id.get(k, sid) != sid:
                raise ValueError(f"one spelling is listed under {self._id[k]} and {sid}")
            self._id[k] = sid
            self._main.setdefault(sid, k)
        self.rows.append([sid, name, note])

    def find(self, name) -> str | None:
        return self._id.get(key(name))

    def main_key(self, name) -> str | None:
        """The key of the security's first spelling, for grouping."""
        sid = self.find(name)
        return None if sid is None else self._main[sid]

    def add(self, name, same_as: str | None = None) -> str:
        if not key(name):
            raise ValueError("empty security name")
        if self.find(name):
            if same_as not in (None, self.find(name)):
                raise ValueError(f"this spelling already belongs to {self.find(name)}")
            return self.find(name)
        if same_as is None:
            sid = f"S{max((int(r[0][1:]) for r in self.rows), default=0) + 1:03d}"
            self._put(sid, name, "main")
        else:
            if same_as not in self._main:
                raise ValueError(f"no security has ID {same_as}")
            sid = same_as
            self._put(sid, name, "spelling")
        return sid

    def suggest(self, name, n: int = 3) -> list[tuple[str, str]]:
        """Closest IDs with the matching spelling. For a person to choose from, never applied."""
        def parts(text):  # "New Ltd Previously. Old Ltd" also matches on either name alone
            found = [str(text), *re.split(r"\bpreviously\b", str(text), flags=re.I)]
            return {key(p).replace("limited", "") for p in found} - {""}

        mine = parts(name)

        def likeness(a, b):
            if min(len(a), len(b)) >= 6 and (a.startswith(b) or b.startswith(a)):
                return 1.0  # one name is the other with words added
            return difflib.SequenceMatcher(None, a, b).ratio()

        def score(spelling):
            return max((likeness(a, b) for a in mine for b in parts(spelling)), default=0.0)

        close = sorted((r for r in self.rows if key(r[1]) and score(r[1]) >= 0.8),
                       key=lambda r: score(r[1]), reverse=True)
        best: dict[str, str] = {}
        for sid, spelling, _ in close:
            best.setdefault(sid, spelling)
        return list(best.items())[:n]

    @classmethod
    def seed(cls, ids: dict[str, str], aliases: dict[str, str]):
        """ids: name -> ID. aliases: other name -> base name. Returns (register, merged ID pairs)."""
        base = {key(a): key(b) for a, b in aliases.items()}
        by_key: dict[str, str] = {}
        for name, sid in sorted(ids.items(), key=lambda x: x[1]):
            by_key.setdefault(key(name), sid)
        reg, merged = cls(), []
        # base names first, so each security's first spelling is its main one
        for name, sid in sorted(ids.items(), key=lambda x: (key(x[0]) in base, x[1])):
            k = key(name)
            target = by_key.get(base.get(k, k), by_key[k])
            note = "main" if target not in reg._main else "spelling"
            reg._put(target, name, note)
            if target != sid:
                reg._put(sid, "", f"{RETIRED}, same as {target}")
                if k not in base:
                    merged.append((sid, target))
        return reg, merged

    @classmethod
    def load(cls, path):
        with open(path, newline="", encoding="utf-8-sig") as f:
            return cls((r["id"], r["name"], r["note"]) for r in csv.DictReader(f))

    def save(self, path) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["id", "name", "note"])
            w.writerows(sorted(self.rows, key=lambda r: r[0]))  # stable: main spelling stays first
