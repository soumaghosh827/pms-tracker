"""Confirm new security names on screen, with the evidence from both PDFs."""
import re

from pmsgains.core.models import BUY, SELL
from pmsgains.core.quarters import fy_quarters
from pmsgains.ledger.appraisal import read_appraisal
from pmsgains.ledger.mapper import load
from pmsgains.ledger.register import Register
from pmsgains.service import flow
from pmsgains.setup_panel import _safe

NAMES = """<script>
$('names').before(Object.assign(document.createElement('button'), {textContent:'Undo last name save',
  onclick: async () => say(await api().undo_names())}));
async function askNames(pms, c){
  const r = await api().name_evidence(pms, $('fy').value, $('q').value, c.names.map(x => x.name));
  if (r.error) return say(r);
  const el = (tag, text='') => Object.assign(document.createElement(tag), {textContent: text});
  const rows = {};
  const redraw = () => { for (const [name, row] of Object.entries(rows)){
    const v = row.pick.value;
    if (v.startsWith('=')){ row.mark.textContent = ' Counted with ' + v.slice(1) + ' '; row.more.open = false; continue }
    const group = [name, ...Object.keys(rows).filter(n => rows[n].pick.value === '=' + name)];
    const sum = k => group.reduce((t, n) => t + r.names[n][k], 0);
    const b = sum('bought'), s = sum('sold'), h = sum('held'), old = v && v !== 'new';
    const ok = b > 0 && Math.abs(b - s - h) <= 0.001;
    const verdict = old ? '' : ok ? ' ✓ adds up: likely a new security'
      : !b ? ' ⚠ no buy found: likely another spelling'
      : b - s < h ? ' ⚠ does not add up: likely held before, or a bonus'
      : ' ⚠ does not add up: likely listed under another spelling';
    row.mark.textContent = ` Bought ${b} − sold ${s} = ${+(b - s).toFixed(3)}, appraisal ${h}${verdict} `;
    row.more.open = !old && !ok } };
  for (const item of c.names){
    const pick = el('select'), mark = el('span'), more = el('details'), box = el('div');
    pick.add(new Option('Choose', '')); pick.add(new Option('New security', 'new'));
    const group = (label, list) => { if (!list.length) return; const g = el('optgroup'); g.label = label;
      g.append(...list.map(([value, text]) => new Option(text, value))); pick.append(g) };
    group('Close matches', item.suggested);
    group('Same as another new name', c.names.filter(x => x !== item).map(x => ['=' + x.name, x.name]));
    group('Existing securities', c.securities);
    more.append(el('summary', 'Details'), ...r.names[item.name].details.map(t => el('div', t)));
    pick.onchange = redraw;
    box.append(el('b', item.name), mark, pick, more); $('names').append(box);
    rows[item.name] = {pick, mark, more} }
  redraw();
  const save = el('button', 'Save names and run again');
  save.onclick = async () => { const x = await api().save_names(pms, Object.fromEntries(
      Object.entries(rows).filter(([, row]) => row.pick.value).map(([n, row]) => [n, row.pick.value])));
    if (x.error) say(x); else { await load(); run() } };
  $('names').append(save) }
</script>"""


class NamesApi:
    """Mixed into the window's Api, which provides _store."""

    def name_evidence(self, pms, fy, quarter, names):
        def go():
            q = fy_quarters(int(fy))[int(quarter) - 1]
            files = self._store.files(int(pms), q.end)
            run = self._store.folder / "runs" / str(int(pms)) / q.end.isoformat()
            sheet = {k: str(run / k / files[k].stem / "transactions.xlsx") for k in ("statement", "appraisal")}
            trades = [t for t in load(sheet["statement"])[0] if q.start < t.date <= q.end]
            holdings = read_appraisal(sheet["appraisal"])
            out = {}
            for name in names:
                mine = [t for t in trades if t.security == name]
                held = [h for h in holdings if h["name"] == name]
                details = [f"Appraisal {files['appraisal'].name}, {h['where']}: {h['qty']:g} shares" for h in held]
                for t in mine:
                    where = re.search(r"(page \d+, )?row \d+$", t.source)
                    details.append(f"{t.date:%d %b} {t.description} {t.quantity or 0:g}: "
                                   f"{files['statement'].name}, {where.group() if where else t.source}")
                out[name] = {"bought": sum(t.quantity or 0 for t in mine if t.side == BUY),
                             "sold": sum(t.quantity or 0 for t in mine if t.side == SELL),
                             "held": sum(h["qty"] for h in held), "details": details}
            return {"names": out}
        return _safe(go)

    def save_names(self, pms, answers):
        """answers: {name: "new", a security ID, or "=other name"}. All saved, or none."""
        def go():
            if not pms or not answers:
                raise ValueError("choose at least one name")
            register = self._store.load_register(int(pms))
            before = [list(r) for r in register.rows]
            for name, same in answers.items():
                if not same.startswith("="):
                    register.add(name, None if same == "new" else same)
            for name, same in answers.items():
                if same.startswith("="):
                    target = register.find(same[1:])
                    if target is None:
                        raise ValueError(f"choose New or an existing security for {same[1:]}")
                    register.add(name, target)
            self._store.save_register(int(pms), register)
            self._undo = (int(pms), before)
            self._before = None  # only the latest change can be undone
            return {"message": "Names saved."}
        return _safe(go)

    def undo_names(self):
        def go():
            if not getattr(self, "_undo", None):
                raise ValueError("nothing to undo since the app was opened")
            pms, rows = self._undo
            self._store.save_register(pms, Register(rows))
            flow.mark_stale(self._store, pms)
            self._undo = None
            return {"message": "Last name save undone. Run again."}
        return _safe(go)
