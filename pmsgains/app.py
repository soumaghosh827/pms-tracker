"""The window. Run from the repo folder: python -m pmsgains.app"""
import datetime as dt
import functools
import sys
from pathlib import Path

from pmsgains.core.quarters import fy_quarters
from pmsgains.names_panel import NAMES, NamesApi
from pmsgains.securities_panel import SECURITIES, SecuritiesApi
from pmsgains.service import flow
from pmsgains.setup_panel import PANEL, SetupApi
from pmsgains.store import Store

DATA = Path(__file__).resolve().parents[1] / "data"  # private, never committed
UI = Path(__file__).resolve().parent / "ui"
TYPES = {"statement": "PDF files (*.pdf)", "appraisal": "PDF files (*.pdf)",
         "start_appraisal": "PDF files (*.pdf)", "workbook": "Excel files (*.xlsx;*.xlsm)"}

PAGE = """<!doctype html><meta charset=utf-8><title>PMS Gains</title>
<style>:root{color-scheme:light dark}body{font:15px/1.6 system-ui,sans-serif;margin:20px}
fieldset,details{border:1px solid #8886;border-radius:8px;margin:0 0 12px;padding:10px 14px}
button,select,input{font:inherit;margin:3px 6px 3px 0}span{opacity:.75;margin-right:12px}
iframe{width:100%;height:75vh;border:1px solid #8886;border-radius:8px;background:Canvas}</style>
<fieldset><legend>PMS</legend><select id=pms onchange=reset()></select>
<input id=name placeholder="New PMS name"><button onclick=add()>Add</button></fieldset>
<details><summary>First-time setup (once per PMS)</summary>
<div>Last completed quarter ended <input type=date id=end></div>
<div><button onclick="pick('closing')">Closing lots CSV</button><span id=closing></span></div>
<div><button onclick="pick('register')">Security register CSV</button><span id=register></span></div>
<div><button onclick="pick('march')">31 Mar rates CSV</button><span id=march></span></div>
<div><button onclick="pick('last')">Quarter-end rates CSV</button><span id=last></span></div>
<button onclick=setup()>Save setup</button></details>
<fieldset><legend>Run a quarter</legend>
<div>Financial year starting <input type=number id=fy onchange=load() value=2026 style="width:6em">
<select id=q onchange=load()><option value=1>Apr-Jun<option value=2>Jul-Sep<option value=3 selected>Oct-Dec<option value=4>Jan-Mar</select></div>
<div><button onclick="pick('statement')">Transaction PDF</button><span id=statement></span></div>
<div><button onclick="pick('appraisal')">Appraisal PDF</button><span id=appraisal></span></div>
<div><button onclick="pick('actions')">Splits and bonuses CSV (if any)</button><span id=actions></span></div>
<div><input type=password id=password placeholder="PDF password (if any)"></div>
<button id=go onclick=run()>Run</button></fieldset>
<fieldset><legend>Splits and bonuses in this quarter</legend>
<select id=sec></select><select id=etype onchange=hint()><option value=bonus>Bonus<option value=split>Split</select>
<input type=date id=edate><input type=number id=evalue min=0 step=any placeholder="Shares received">
<button onclick=addEntry()>Add</button><div id=entries></div></fieldset>
<p id=msg></p><div id=names></div><iframe id=review hidden></iframe>
<script>
const $ = id => document.getElementById(id), api = () => pywebview.api;
const say = r => { $('msg').textContent = [r.error || r.message || '', ...(r.warnings || [])].join(' | ') };
function reset(){ api().clear(); for (const k of ['closing','register','march','last','statement','appraisal','actions','workbook','start_appraisal']) $(k).textContent=''; $('names').replaceChildren(); $('review').hidden=true; say({}); load() }
async function refresh(chosen){ $('pms').replaceChildren(...(await api().pms_list()).map(([i,n]) => new Option(n,i))); if (chosen) $('pms').value=chosen }
const period = () => [$('pms').value, $('fy').value, $('q').value];
function hint(){ $('evalue').placeholder = $('etype').value === 'bonus' ? 'Shares received' : 'New shares per old' }
async function load(){
  if (!$('pms').value) return;
  const r = await api().entries(...period()); if (r.error) return say(r);
  $('sec').replaceChildren(new Option('Security', ''), ...r.securities.map(([i,n]) => new Option(n, i)));
  const names = Object.fromEntries(r.securities);
  $('entries').replaceChildren(...r.entries.map(e => {
    const row = document.createElement('div'), b = document.createElement('button');
    row.append(`${names[e.security]}: ${e.type}, ${e.date}, ${e.value} ${e.type === 'bonus' ? 'shares received' : 'new shares per old'} `, b);
    b.textContent = 'Remove'; b.onclick = async () => change(await api().remove_entry(period()[0], e.id));
    return row })) }
async function change(r){ say(r); if (!r.error){ $('review').hidden=true; await load() } }
async function addEntry(){ await change(await api().add_entry(...period(), $('sec').value, $('etype').value, $('edate').value, $('evalue').value)) }
async function add(){ const r = await api().add_pms($('name').value); say(r); if (r.id){ await refresh(r.id); $('name').value=''; reset() } }
async function pick(k){ const r = await api().pick(k); if (r.name) $(k).textContent = r.name; else if (r.error) say(r) }
async function setup(){ say(await api().setup($('pms').value, $('end').value)); load() }
function askNames(pms, c){
  const picks = c.names.map(item => {
    const s = document.createElement('select'), near = new Set(item.suggested.map(x => x[0]));
    s.dataset.name = item.name; s.add(new Option('Choose', '')); s.add(new Option('New security', 'new'));
    for (const [label, list] of [['Closest matches', item.suggested], ['Other securities', c.securities.filter(x => !near.has(x[0]))]]){
      const g = document.createElement('optgroup'); g.label = label;
      g.append(...list.map(([i,n]) => new Option(n + ' (' + i + ')', i))); s.append(g) }
    const row = document.createElement('div'); row.append(item.name + ' ', s); $('names').append(row); return s });
  const b = document.createElement('button'); b.textContent = 'Save names and run again';
  b.onclick = async () => { const r = await api().confirm_names(pms, Object.fromEntries(picks.filter(s => s.value).map(s => [s.dataset.name, s.value])));
    if (r.error) say(r); else { await load(); run() } };
  $('names').append(b) }
async function run(){ const pms = $('pms').value; $('go').disabled=true; $('names').replaceChildren(); $('review').hidden=true; say({message:'Running...'});
  const r = await api().run(pms, $('fy').value, $('q').value, $('password').value); say(r);
  if (r.page){ $('review').srcdoc=r.page; $('review').hidden=false } if (r.choices) askNames(pms, r.choices); $('go').disabled=false }
window.addEventListener('pywebviewready', async () => { await refresh(); load() });
</script>""" + PANEL + NAMES + SECURITIES


def safe(method):
    """Show errors on screen instead of failing silently."""
    @functools.wraps(method)
    def wrapper(*args):
        try:
            return method(*args)
        except Exception as e:  # noqa: BLE001
            return {"error": f"{type(e).__name__}: {e}"}
    return wrapper


class Api(SetupApi, NamesApi, SecuritiesApi):
    def __init__(self, store: Store):  # names start with _ so the page cannot reach them
        self._store = store
        self._picked: dict[str, str] = {}
        self._stages: list[str] = []

    def stages(self):
        return list(self._stages)

    def pms_list(self):
        return self._store.pms_list()

    def clear(self):
        self._picked.clear()

    @safe
    def rename_pms(self, pms, name):
        self._store.rename_pms(int(pms), name)
        return {"message": "Name saved."}

    @safe
    def delete_pms(self, pms):
        self._store.delete_pms(int(pms))
        self._picked.clear()
        self._undo = self._before = None  # a new PMS can get this ID
        return {"message": "PMS deleted."}

    @safe
    def add_pms(self, name):
        return {"id": self._store.add_pms(name)}

    @safe
    def pick(self, kind):
        import webview

        dialogs = getattr(webview, "FileDialog", None)  # newer pywebview
        found = webview.windows[0].create_file_dialog(
            dialogs.OPEN if dialogs else webview.OPEN_DIALOG,
            file_types=(TYPES.get(kind, "CSV files (*.csv)"),))
        if not found:
            return {}
        self._picked[kind] = found[0]
        return {"name": Path(found[0]).name}

    @safe
    def setup(self, pms, end):
        missing = [k for k in ("closing", "register", "march", "last") if k not in self._picked]
        if not pms or not end or missing:
            return {"error": "Choose a PMS, the quarter-end date and all four files."}
        day = dt.date.fromisoformat(end)
        if (day.month, day.day) not in ((3, 31), (6, 30), (9, 30), (12, 31)):
            return {"error": "The date must be a quarter-end."}
        march = dt.date(day.year - (day.month < 4), 3, 31)
        flow.first_setup(self._store, int(pms), day, self._picked["closing"], self._picked["register"],
                         {march: self._picked["march"], day: self._picked["last"]})
        return {"message": "Setup saved."}

    @safe
    def entries(self, pms, fy, quarter):
        end = fy_quarters(int(fy))[int(quarter) - 1].end
        return {"securities": flow.securities(self._store, int(pms)),
                "entries": self._store.entries(int(pms), end)}

    @safe
    def add_entry(self, pms, fy, quarter, security, kind, day, value):
        flow.add_entry(self._store, int(pms), int(fy), int(quarter), security, kind, day, value)
        return {"message": "Saved. Run the quarter to apply it."}

    @safe
    def remove_entry(self, pms, entry):
        flow.remove_entry(self._store, int(pms), int(entry))
        return {"message": "Removed. Run the quarter to apply the change."}

    @safe
    def add_rate(self, pms, security, day, rate, source):
        flow.add_rate(self._store, int(pms), security, day, rate, source)
        return {"message": "Price saved."}

    @safe
    def answer_repeats(self, pms, fy, quarter, answers):
        flow.answer_repeats(self._store, int(pms), int(fy), int(quarter), answers)
        return {"message": "Answers saved."}

    @safe
    def quarter_status(self, fy, quarter):
        """{PMS ID: last run of this quarter, or None}."""
        end = fy_quarters(int(fy))[int(quarter) - 1].end
        return {pms: flow.saved(self._store, pms, end) for pms, _ in self._store.pms_list()}

    @safe
    def results(self, pms, fy, quarter):
        return flow.results(self._store, int(pms), int(fy), int(quarter))

    @safe
    def pms_view(self, pms):
        return flow.pms_view(self._store, int(pms))

    @safe
    def trace(self, pms, fy, quarter, security):
        return flow.trace(self._store, int(pms), int(fy), int(quarter), security)

    @safe
    def purchases(self, pms):
        return flow.purchases(self._store, int(pms))

    @safe
    def save_transfer(self, pms, source, entered, rows, order_by, note):
        flow.save_transfer(self._store, int(pms), source, entered, rows, order_by, note)
        return {"message": "Correction saved. Run the affected quarters again."}

    @safe
    def remove_transfer(self, pms, transfer):
        flow.remove_transfer(self._store, int(pms), int(transfer))
        return {"message": "Correction removed. Run the affected quarters again."}

    @safe
    def confirm_names(self, pms, answers):
        if not pms or not answers:
            return {"error": "Choose at least one name."}
        flow.confirm_names(self._store, int(pms), answers)
        return {"message": "Names saved."}

    @safe
    def run(self, pms, fy, quarter, password):
        if not pms or "statement" not in self._picked or "appraisal" not in self._picked:
            return {"error": "Choose a PMS and both PDFs."}
        self._stages = []
        result = flow.run(self._store, int(pms), int(fy), int(quarter), self._picked["statement"],
                          self._picked["appraisal"], self._picked.get("actions"), password or None,
                          progress=self._stages.append)
        reply = {"message": result.message, "warnings": list(result.warnings), "page": None,
                 "passed": result.status == "passed", "checks": list(getattr(result.report, "checks", ()))}
        if result.names:  # the panel replaces the review page, which only has command-line steps
            reply["message"] = f"{len(result.names)} new name{'' if len(result.names) == 1 else 's'} to confirm."
            reply["choices"] = flow.name_choices(self._store, int(pms), result.names)
        elif result.review:
            reply["page"] = result.review.read_text(encoding="utf-8")
        return reply


def window_args(argv: list[str]) -> dict:
    """What the window shows: the new screens with --new, else the old page."""
    return {"url": str(UI / "index.html")} if "--new" in argv else {"html": PAGE}


def main():
    import webview

    webview.create_window("PMS Gains", js_api=Api(Store(DATA)), width=1100, height=850,
                          **window_args(sys.argv[1:]))
    import bottle  # pywebview's file server

    static_file = bottle.static_file

    def fresh_file(*args, **kwargs):
        # pywebview's own no-cache header is lost, so old screen files would keep loading
        reply = static_file(*args, **kwargs)
        reply.set_header("Cache-Control", "no-store")
        return reply

    bottle.static_file = fresh_file
    webview.start(private_mode=False)  # remembers light or dark  # remembers light or dark


if __name__ == "__main__":
    main()
