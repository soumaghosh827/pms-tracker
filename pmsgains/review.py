"""The review page: verdict, figures, what needs action, and every check with its evidence."""
from html import escape

LEVELS = {1: "Fix first: the numbers may be wrong", 2: "Decide", 3: "Check", 4: "For information"}
CSS = """:root{color-scheme:light dark}
body{font:15px/1.5 system-ui,sans-serif;max-width:68em;margin:auto;padding:24px;font-variant-numeric:tabular-nums}
.verdict{padding:12px 16px;border:2px solid;border-radius:8px;font-weight:600;font-size:1.15em}
.ok{color:light-dark(#176b34,#6fd28f)}.bad{color:light-dark(#a3231f,#ff8d85)}
.figs{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}.figs div{flex:1;min-width:12em;border:1px solid #8886;border-radius:8px;padding:10px 14px}
.figs b{display:block;font-size:1.35em}
details{border-bottom:1px solid #8886;padding:8px 0}summary{cursor:pointer}summary small{display:block;margin-left:1.4em;opacity:.75}
.box{overflow:auto;max-height:28em;margin-top:8px}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid #8884;padding:4px 8px;text-align:left;vertical-align:top}td.n{text-align:right;white-space:nowrap}
th{position:sticky;top:0;background:Canvas}"""


def cell(v):
    if isinstance(v, float):
        return f"<td class=n>{v:,.2f}"
    return f"<td>{escape('' if v is None else str(v))}"


def table(head, rows):
    if not rows:
        return "<p>Nothing to list.</p>"
    return ("<div class=box><table><tr>" + "".join(f"<th>{escape(h)}" for h in head) + "</tr>"
            + "".join("<tr>" + "".join(map(cell, r)) + "</tr>" for r in rows) + "</table></div>")


def write_review(path, title, items, figures, checks, evidence):
    """items: (level, security, problem, action). checks: (label, how, failed, head, rows). evidence: (label, head, rows)."""
    todo = sum(1 for i in items if i[0] < 4)
    passed = sum(1 for c in checks if not c[2])
    out = [f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'><title>{escape(title)}</title>",
           f"<style>{CSS}</style><h1>{escape(title)}</h1>",
           f"<p class='verdict {'bad' if todo else 'ok'}'>"
           + (f"✗ Not ready: {todo} items need action." if todo else f"✓ All {passed} checks passed.") + "</p><div class=figs>"]
    out += [f"<div>{escape(k)}<b>{'not available' if v is None else f'{v:,.2f}'}</b></div>" for k, v in figures]
    out.append("</div>")
    for level, heading in LEVELS.items():
        rows = [i[1:] for i in items if i[0] == level]
        if rows:
            out.append(f"<details{' open' if level < 4 else ''}><summary><b>{heading} ({len(rows)})</b></summary>"
                       + table(("Security", "Problem", "What to do"), rows) + "</details>")
    out.append(f"<h2>Checks: {passed} of {len(checks)} passed</h2>")
    for label, how, failed, head, rows in checks:
        mark = f"<span class=bad>✗ {failed} failed:</span>" if failed else "<span class=ok>✓</span>"
        out.append(f"<details><summary>{mark} {escape(label[:1].upper() + label[1:])}<small>{escape(how)}</small></summary>"
                   + table(head, rows) + "</details>")
    if evidence:
        out.append("<h2>Trace the figures</h2>")
    out += [f"<details><summary>{escape(label)}</summary>{table(head, rows)}</details>" for label, head, rows in evidence]
    with open(path, "w", encoding="utf-8") as f:
        f.write("".join(out))
