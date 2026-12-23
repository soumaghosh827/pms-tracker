"""Security names on the Holding Statement's Main Sheet may end with a bracketed note."""
from __future__ import annotations


def split_note(name) -> tuple[str, str]:
    """Return (name, note). Only closed brackets at the END are removed, so 'X (India) Ltd' is kept."""
    text = str(name).strip()
    notes: list[str] = []
    while text.endswith(")") and text.count(")") > text.count("("):  # mistyped extra bracket
        text = text[:-1].rstrip()
    while text.endswith(")"):
        depth = 0
        for i in range(len(text) - 1, -1, -1):
            depth += (text[i] == ")") - (text[i] == "(")
            if depth == 0:
                break
        if depth or i == 0:
            break
        notes.insert(0, text[i + 1:-1].strip())
        text = text[:i].rstrip()
    return text, "; ".join(notes)
