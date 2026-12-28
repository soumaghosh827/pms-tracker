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
let answers = {}, fixes = {};
const startOver = () => { answers = {}; fixes = {} };
const wipe = ids => ids.forEach(i => $(i).replaceChildren());
$('pms').addEventListener('change', () => { startOver(); wipe(['cols','report','sheet']) });
$('sheet').addEventListener('change', () => { startOver(); wipe(['cols','report']) });
const line = (box, text) => { const d = document.createElement('div'); d.textContent = text; $(box).append(d); return d };
const button = (box, text, fn) => { const b = document.createElement('button'); b.textContent = text; b.onclick = fn; $(box).append(b); return b };
const args = () => [$('pms').value, $('sheet').value, Object.fromEntries([...document.querySelectorAll('#cols select')]
  .map(s => [s.dataset.field, s.value === '' ? null : +s.value])), !!$('atend').value, $('asat').value, $('password').value, answers, fixes];
async function pickBook(){ await pick('workbook'); const r = await api().sheets(); if (r.error) return say(r);
  startOver(); $('sheet').replaceChildren(...r.sheets.map(n => new Option(r.hidden.includes(n) ? n + ' (hidden)' : n, n))); wipe(['cols','report']) }
async function columns(){ const r = await api().columns($('sheet').value); if (r.error) return say(r);
  startOver(); wipe(['cols','report']);
  for (const [field, at] of Object.entries(r.mapping)){ const s = document.createElement('select'); s.dataset.field = field;
    s.add(new Option('Choose', '')); r.columns.forEach((c,i) => s.add(new Option(c, i))); s.value = at ?? '';
    line('cols', field.replace('_', ' ') + ' ').append(s) }
  button('cols', 'Check against appraisal', check) }
function askCost([row, security, day, qty, held]){
  const box = line('report', `Row ${row} | ${security} | ${day} | ${qty} shares, ${held} still held. Total cost of all ${qty}: `);
  const cost = document.createElement('input'), from = document.createElement('select'), note = document.createElement('span');
  cost.type = 'number'; cost.min = 0; cost.step = 'any';
  from.add(new Option('Where is it from?', ''));
  ['Bonus', 'Statement', 'Older sheet', 'Other'].forEach(x => from.add(new Option(x, x)));
  from.onchange = () => { if (from.value === 'Bonus') cost.value = 0 };
  const b = document.createElement('button'); b.textContent = 'Save and recheck';
  b.onclick = () => { if (cost.value === '' || +cost.value < 0 || !from.value) { note.textContent = 'Enter a cost (0 or more) and where it is from.'; return }
    fixes[row] = [cost.value, from.value]; check() };
  box.append(cost, from, b, note) }
async function check(){ say({message:'Checking...'}); wipe(['report']);
  const r = await api().check(...args()); say(r); if (r.error) return line('report', r.error);
  for (const [row, [cost, from]] of Object.entries(fixes)){ const d = line('report', `Row ${row}: you entered cost ${cost} (${from}) `);
    const b = document.createElement('button'); b.textContent = 'Remove'; b.onclick = () => { delete fixes[row]; check() }; d.append(b) }
  r.missing.forEach(askCost);
  r.sold.forEach(row => line('report', `Row ${row}: no cost, but those shares are all sold. Not needed for setup.`));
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

    def set_up(self):
        """IDs of the PMSs that already have security names, so setup is done."""
        return [pms for pms, _ in self._store.pms_list() if self._store.load_register(pms).rows]

    def sheets(self):
        return _safe(lambda: {"sheets": onboard.sheets(self._picked["workbook"]),
                              "hidden": onboard.hidden_sheets(self._picked["workbook"])})

    def columns(self, sheet):
        return _safe(lambda: onboard.propose(self._picked["workbook"], sheet))

    def _appraisal(self, password):
        out = self._store.folder / "setup" / "appraisal"
        return extract(self._picked["start_appraisal"], out, password or None)[0]

    def check(self, pms, sheet, mapping, at_end, day, password, answers, fixes):
        def go():
            book = self._picked["workbook"]
            r = onboard.check(book, sheet, mapping, at_end, self._appraisal(password), answers, fixes)
            main = {}
            for sid, name, _ in r.register.rows:
                main.setdefault(sid, name)
            ready = bool(r.lots) and not (r.problems or r.unknown or r.differences or r.missing)
            note = "Matches the appraisal." if ready else "See below."
            return {"message": f"{len(r.lots)} lots read. {note}", "problems": r.problems, "unknown": r.unknown,
                    "differences": r.differences, "costs": r.costs, "missing": r.missing, "sold": r.sold,
                    "securities": sorted(main.items(), key=lambda s: s[1].lower()), "ready": ready}
        return _safe(go)

    def save_workbook(self, pms, sheet, mapping, at_end, day, password, answers, fixes):
        def go():
            if not pms or not day:
                raise ValueError("choose a PMS and the date")
            onboard.save(self._store, int(pms), self._picked["workbook"], sheet, mapping, at_end,
                         dt.date.fromisoformat(day), self._appraisal(password), answers, fixes)
            return {"message": "Setup saved. Run the next quarter."}
        return _safe(go)


def _safe(action):
    try:
        return action()
    except Exception as e:  # noqa: BLE001, show it on screen
        return {"error": f"{type(e).__name__}: {e}"}
