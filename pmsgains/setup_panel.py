"""The workbook setup part of the window."""
import datetime as dt

from pmsgains.service import onboard
from pmsgains.service.extract import extract

PANEL = """<details><summary>Set up from the Holding Statement workbook</summary>
<div><button onclick="pickBook()">Workbook</button><span id=workbook></span><select id=sheet></select></div>
<div><select id=atend><option value="">Opening columns only (start of the sheet)
<option value=1>Opening + buys - sales (end of the sheet)</select> lots as at <input type=date id=asat></div>
<div><button onclick="pick('start_appraisal')">Appraisal PDF of that date</button><span id=start_appraisal></span></div>
<button onclick=columns()>Show columns</button><div id=cols></div><div id=report></div></details>
<script>
let answers = {};
$('pms').addEventListener('change', () => { answers = {}; ['cols','report','sheet'].forEach(i => $(i).replaceChildren()) });
const line = (box, text) => { const d = document.createElement('div'); d.textContent = text; $(box).append(d); return d };
const button = (box, text, fn) => { const b = document.createElement('button'); b.textContent = text; b.onclick = fn; $(box).append(b) };
const args = () => [$('pms').value, $('sheet').value, Object.fromEntries([...document.querySelectorAll('#cols select')]
  .map(s => [s.dataset.field, s.value === '' ? null : +s.value])), !!$('atend').value, $('asat').value, $('password').value, answers];
async function pickBook(){ await pick('workbook'); const r = await api().sheets(); if (r.error) return say(r);
  $('sheet').replaceChildren(...r.sheets.map(n => new Option(n, n))); $('cols').replaceChildren(); $('report').replaceChildren() }
async function columns(){ const r = await api().columns($('sheet').value); if (r.error) return say(r);
  answers = {}; $('cols').replaceChildren(); $('report').replaceChildren();
  for (const [field, at] of Object.entries(r.mapping)){ const s = document.createElement('select'); s.dataset.field = field;
    s.add(new Option('Choose', '')); r.columns.forEach((c,i) => s.add(new Option(c, i))); s.value = at ?? '';
    line('cols', field.replace('_', ' ') + ' ').append(s) }
  button('cols', 'Check against appraisal', check) }
async function check(){ say({message:'Checking...'}); $('report').replaceChildren();
  const r = await api().check(...args()); say(r); if (r.error) return;
  r.problems.forEach(p => line('report', p));
  r.differences.forEach(d => line('report', `${d[0]}: quantity in sheet ${d[1]}, appraisal ${d[2]}`));
  r.costs.forEach(d => line('report', `${d[0]} (cost only): sheet ${d[1].toFixed(2)}, appraisal ${d[2].toFixed(2)}`));
  r.unknown.forEach(name => { const s = document.createElement('select');
    s.add(new Option('Choose', '')); s.add(new Option('New security', 'new')); r.securities.forEach(([i,n]) => s.add(new Option(n, i)));
    s.onchange = () => { answers[name] = s.value; if (s.value) check(); else delete answers[name] };
    line('report', 'Appraisal name: ' + name + ' ').append(s) });
  if (r.ready) button('report', 'Save setup', async () => say(await api().save_workbook(...args()))) }
</script>"""


class SetupApi:
    """Mixed into the window's Api, which provides _store and _picked."""

    def sheets(self):
        return _safe(lambda: {"sheets": onboard.sheets(self._picked["workbook"])})

    def columns(self, sheet):
        return _safe(lambda: onboard.propose(self._picked["workbook"], sheet))

    def _appraisal(self, password):
        out = self._store.folder / "setup" / "appraisal"
        return extract(self._picked["start_appraisal"], out, password or None)[0]

    def check(self, pms, sheet, mapping, at_end, day, password, answers):
        def go():
            book = self._picked["workbook"]
            r = onboard.check(book, sheet, mapping, at_end, self._appraisal(password), answers)
            main = {}
            for sid, name, _ in r.register.rows:
                main.setdefault(sid, name)
            ready = bool(r.lots) and not (r.problems or r.unknown or r.differences)
            return {"message": f"{len(r.lots)} lots read. " + ("Matches the appraisal." if ready else "See below."),
                    "problems": r.problems, "unknown": r.unknown, "differences": r.differences, "costs": r.costs,
                    "securities": sorted(main.items(), key=lambda s: s[1].lower()), "ready": ready}
        return _safe(go)

    def save_workbook(self, pms, sheet, mapping, at_end, day, password, answers):
        def go():
            if not pms or not day:
                raise ValueError("choose a PMS and the date")
            onboard.save(self._store, int(pms), self._picked["workbook"], sheet, mapping, at_end,
                         dt.date.fromisoformat(day), self._appraisal(password), answers)
            return {"message": "Setup saved. Run the next quarter."}
        return _safe(go)


def _safe(action):
    try:
        return action()
    except Exception as e:  # noqa: BLE001, show it on screen
        return {"error": f"{type(e).__name__}: {e}"}
