"""See every security, and fix a wrongly confirmed name: join two securities or separate a spelling."""
import difflib
import re

from pmsgains.ledger.register import Register, key
from pmsgains.service import flow
from pmsgains.setup_panel import _safe

SECURITIES = """<script>
const secBox = Object.assign(document.createElement('details'), {innerHTML:
  '<summary>Securities (fix a name)</summary><button id=secShow>Show</button><button id=secUndo>Undo last change</button>' +
  '<input id=secFind placeholder="Find a name"><div id=secAsk></div><div id=secList></div>'});
document.body.append(secBox);
const mk = (tag, text='') => Object.assign(document.createElement(tag), {textContent: text});
const press = (text, fn) => { const b = mk('button', text); b.onclick = fn; return b };
async function secLoad(){
  const r = await api().securities_list($('pms').value); if (r.error) return say(r);
  $('secAsk').replaceChildren();
  $('secList').replaceChildren(...r.securities.map(s => {
    const box = mk('fieldset'), join = mk('select'); box.dataset.text = s.names.join(' ').toLowerCase();
    box.append(mk('b', s.names[0]), mk('span', ` ${s.quantity} shares (${r.as_at || 'no lots saved'}) `));
    join.add(new Option('Same company as...', ''));
    r.securities.filter(o => o !== s).forEach(o => join.add(new Option(`${o.names[0]} (${o.quantity} shares)`, o.id)));
    join.onchange = () => { const o = r.securities.find(x => x.id === join.value); if (!o) return;
      ask(`Join "${s.names[0]}" (${s.quantity} shares) into "${o.names[0]}" (${o.quantity} shares).`, r.rerun, 'join', o.id, s.id) };
    box.append(join);
    if (s.names.length > 1) s.names.forEach(n => { const d = mk('div', 'Spelling: ' + n + ' ');
      d.append(press('Separate', () => ask(`Make "${n}" a different company from "${s.names.find(x => x !== n)}". ` +
        'Typed splits and bonuses stay with the original.', r.rerun, 'separate', s.id, n))); box.append(d) });
    return box })) }
function ask(text, rerun, action, a, b){
  const again = rerun.length ? 'Then run these quarters again, in order (ending): ' + rerun.join(', ') : 'No quarter needs running again.';
  $('secAsk').replaceChildren(mk('p', text + ' ' + again), press('Save change', async () => {
    const r = await api().change_name($('pms').value, action, a, b); say(r);
    if (!r.error){ $('review').hidden = true; await secLoad(); await load() } }), press('Cancel', secLoad));
  $('secAsk').scrollIntoView() }
$('secShow').onclick = secLoad;
$('secUndo').onclick = async () => { const r = await api().undo_change(); say(r); if (!r.error){ $('review').hidden = true; await secLoad(); await load() } };
$('secFind').oninput = () => [...$('secList').children].forEach(x => x.hidden = !x.dataset.text.includes($('secFind').value.toLowerCase()));
$('pms').addEventListener('change', () => { $('secList').replaceChildren(); $('secAsk').replaceChildren() });
</script>"""


def joined(rows, keep, drop):
    """All of drop's spellings move under keep; keep's first spelling stays the main one."""
    ids = {r[0] for r in rows}
    if keep == drop or not {keep, drop} <= ids:
        raise ValueError("choose two different securities")
    return [r for r in rows if r[0] != drop] + [[keep, r[1], "spelling"] for r in rows if r[0] == drop]


def separated(rows, sid, name):
    """One spelling becomes its own security, with a new ID."""
    moved = [r for r in rows if r[0] == sid and key(r[1]) == key(name)]
    left = [list(r) for r in rows if r not in moved]
    stay = next((r for r in left if r[0] == sid and key(r[1])), None)
    if not moved or stay is None:
        raise ValueError("a security needs at least two spellings to separate one")
    stay[2] = "main"
    new = f"S{max(int(r[0][1:]) for r in rows) + 1:03d}"
    return left + [[new, moved[0][1], "main"]]


def _base(name):
    """The company part of a name: no punctuation, Ltd or corporate-action ending."""
    text = re.sub(r"\b(limited|ltd)\b", "", name.lower())
    text = re.sub(r"[^a-z0-9]", "", text)
    return re.sub(r"(bonus\d*|\d{8}.*)$", "", text)


def alike(securities):
    """Pairs of IDs whose names look like one company. Only a suggestion: the person decides."""
    bases = [(s["id"], [b for b in map(_base, s["names"]) if b]) for s in securities]
    return [[a, b] for i, (a, ours) in enumerate(bases) for b, theirs in bases[i + 1:]
            if any(difflib.SequenceMatcher(None, x, y).ratio() >= 0.9 for x in ours for y in theirs)]


class SecuritiesApi:
    """Mixed into the window's Api, which provides _store."""

    def securities_list(self, pms):
        def go():
            register = self._store.load_register(int(pms))
            with self._store._db() as db:
                ends = [e for (e,) in db.execute(
                    "SELECT DISTINCT quarter_end FROM lots WHERE pms = ? ORDER BY 1", (int(pms),))]
                lots = db.execute("SELECT security, quantity FROM lots WHERE pms = ? AND quarter_end = ?",
                                  (int(pms), ends[-1] if ends else "")).fetchall()
            found = {}
            for sid, name, _ in register.rows:
                if key(name):
                    found.setdefault(sid, {"id": sid, "names": [], "quantity": 0.0})["names"].append(name)
            for name, qty in lots:
                sid = register.find(name)
                if sid in found and qty:
                    found[sid]["quantity"] = round(found[sid]["quantity"] + float(qty), 3)
            return {"securities": sorted(found.values(), key=lambda s: s["names"][0].lower()),
                    "as_at": ends[-1] if ends else None, "rerun": ends[1:]}  # the first is the setup
        return _safe(go)

    def securities_alike(self, pms):
        def go():
            found = self.securities_list(pms)
            if "error" in found:
                raise ValueError(found["error"])
            return {"pairs": alike(found["securities"])}
        return _safe(go)

    def change_name(self, pms, action, a, b):
        """join: a = ID to keep, b = ID to merge in. separate: a = ID, b = the spelling."""
        def go():
            p = int(pms)
            rows = self._store.load_register(p).rows
            after = joined(rows, a, b) if action == "join" else separated(rows, a, b)
            Register(after)  # refuses a spelling listed under two IDs
            with self._store._db() as db:
                typed = db.execute("SELECT security, id FROM actions WHERE pms = ?", (p,)).fetchall()
            self._apply(p, after, [(a, i) for sid, i in typed if action == "join" and sid == b])
            self._before = (p, [list(r) for r in rows], typed)
            self._undo = None  # only the latest change can be undone
            return {"message": "Saved. Run the listed quarters again."}
        return _safe(go)

    def undo_change(self):
        def go():
            if not getattr(self, "_before", None):
                raise ValueError("nothing to undo since the app was opened")
            self._apply(*self._before)
            self._before = None
            return {"message": "Change undone. Run the quarters again."}
        return _safe(go)

    def _apply(self, pms, rows, typed):
        """Names and typed splits/bonuses change together, or not at all."""
        with self._store._db() as db:
            db.executemany("UPDATE actions SET security = ? WHERE id = ?", typed)
            db.execute("DELETE FROM names WHERE pms = ?", (pms,))
            db.executemany("INSERT INTO names VALUES (?, ?, ?, ?)", [(pms, *r) for r in rows])
        flow.mark_stale(self._store, pms)
