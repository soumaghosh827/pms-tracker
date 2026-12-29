"use strict";

// First-time setup of one PMS from its Holding Statement workbook.
function setupScreen(box) {
  let answers = {}, fixes = {}, mapping = null, result = null;
  const files = {};
  const LABELS = { sec: "Security", open_date: "Opening date", open_qty: "Opening quantity", open_cost: "Opening cost",
    buy_date: "Buy date", buy_qty: "Buy quantity", buy_amt: "Buy amount", sale_date: "Sale date", sale_qty: "Sale quantity" };
  const OPENING = ["sec", "open_date", "open_qty", "open_cost"];
  const columns = el("div"), report = el("div");
  const note = el("span", { className: "dim" });
  const action = el("button", { type: "button", className: "main" });
  const count = (n) => n.toLocaleString("en-IN", { maximumFractionDigits: 3 });
  const money = (n) => n.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  const line = (text, className = "") => el("p", { className, textContent: text });
  const step = (title, ...body) => el("section", { className: "step" }, el("h2", { textContent: title }), ...body);

  // Columns that still need a choice.
  const unchosen = () => [...columns.querySelectorAll("select")]
    .filter((s) => s.value === "" && (atEnd.value || OPENING.includes(s.name)));

  // The one button at the bottom: what it does next, and why it is off.
  function sync() {
    const set = (label, text, off, work) => {
      action.textContent = label; note.textContent = text; action.disabled = off; action.onclick = work;
    };
    if (!mapping) {
      const ready = files.workbook && files.start_appraisal && sheet.value;
      return set("Show columns", ready ? "Both files chosen." : "Choose both files to continue.", !ready, showColumns);
    }
    if (!result) {
      const left = unchosen().map((s) => LABELS[s.name] || s.name);
      return set("Check against appraisal", left.length ? `Choose the column for ${left.join(", ")}.` : "Columns chosen.",
        left.length > 0, check);
    }
    const todo = result.missing.length + result.unknown.length + result.differences.length + result.problems.length;
    set("Save setup", result.ready ? "Ready to save. Next: Apr–Jun statements."
      : todo ? `${todo} thing${todo === 1 ? "" : "s"} to sort out.` : "Not ready to save yet.", !result.ready, save);
  }

  const act = async (work) => { await busy(work); sync(); };

  const forget = () => {
    answers = {}; fixes = {}; result = null; report.replaceChildren(); say("");
    const open = columns.querySelector("details");
    if (open) { open.open = true; open.firstChild.textContent = "Choose the columns"; open.firstChild.className = ""; }
    sync();
  };
  const restart = () => { mapping = null; columns.replaceChildren(); forget(); };

  const sheet = el("select", { onchange: restart, disabled: true }, new Option("Choose the workbook first", ""));
  const atEnd = el("select", { onchange: restart },
    new Option("Opening columns only (start of the sheet)", ""),
    new Option("Opening + buys - sales (end of the sheet)", "1"));
  const today = new Date();
  const asAt = el("input", { type: "date", value: `${today.getFullYear() - (today.getMonth() < 3 ? 1 : 0)}-03-31`, onchange: forget });
  const password = el("input", { type: "password", onchange: forget });

  const tile = (kind, title, hint, after) => {
    const chosenName = el("span", { textContent: "Choose file" });
    const button = el("button", { type: "button", className: "drop" },
      el("b", { textContent: title }), el("span", { textContent: hint }), chosenName);
    button.onclick = () => act(async () => {
      const reply = await pywebview.api.pick(kind);
      if (reply.error) return say(plain(reply.error));
      if (!reply.name) return;
      files[kind] = reply.name;
      button.classList.add("on");
      chosenName.textContent = `✓ ${reply.name} · select to change`;
      await after();
    });
    return button;
  };

  const book = tile("workbook", "Holding Statement workbook", "Excel, the sheet with your lots", async () => {
    restart();
    sheet.replaceChildren();
    sheet.disabled = true;
    const reply = await pywebview.api.sheets();
    if (reply.error) return say(plain(reply.error));
    sheet.append(...reply.sheets.map((n) => new Option(reply.hidden.includes(n) ? `${n} (hidden)` : n, n)));
    sheet.disabled = false;
  });
  const appraisal = tile("start_appraisal", "Portfolio appraisal", "PDF of the same 31 March", async () => forget());

  const args = () => [state.pms, sheet.value,
    Object.fromEntries([...columns.querySelectorAll("select")].map((s) => [s.name, s.value === "" ? null : Number(s.value)])),
    Boolean(atEnd.value), asAt.value, password.value, answers, fixes];

  function showColumns() {
    return act(async () => {
      restart();
      const reply = await pywebview.api.columns(sheet.value);
      if (reply.error) return say(plain(reply.error));
      mapping = reply.mapping;
      const rows = Object.entries(mapping).map(([field, at]) => {
        const pick = el("select", { name: field, ariaLabel: LABELS[field] || field },
          new Option("Choose", ""), ...reply.columns.map((c, i) => new Option(c, i)));
        pick.value = at ?? "";
        const flag = el("span", { className: "warn", textContent: " Not found", hidden: pick.value !== "" });
        pick.onchange = () => { flag.hidden = pick.value !== ""; forget(); };
        return el("tr", { hidden: !atEnd.value && !OPENING.includes(field) },
          el("td", { textContent: LABELS[field] || field }), el("td", {}, pick, flag));
      });
      columns.replaceChildren(step("2. Columns", el("details", { open: true },
        el("summary", { textContent: "Choose the columns" }),
        el("table", {}, el("tr", {}, el("th", { textContent: "The app needs" }), el("th", { textContent: "Column found" })), ...rows))));
    });
  }

  const undoable = (text, remove) => el("p", {}, `${text} `,
    el("button", { type: "button", textContent: "Remove", onclick: () => { remove(); check(); } }));

  function costCard([row, security, day, qty, held]) {
    const cost = el("input", { type: "number", min: 0, step: "any" });
    const from = el("select", {}, new Option("Choose", ""),
      ...["Bonus", "Statement", "Older sheet", "Other"].map((x) => new Option(x, x)));
    from.onchange = () => { if (from.value === "Bonus") cost.value = 0; };
    const keep = el("button", { type: "button", textContent: "Save and recheck" });
    keep.onclick = () => {
      if (cost.value === "" || Number(cost.value) < 0 || !from.value) return say("Enter a cost (0 or more) and where it is from.");
      fixes[row] = [cost.value, from.value];
      check();
    };
    const bought = new Date(`${day}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
    return el("div", { className: "card" },
      el("strong", { textContent: `Row ${row}: ${security} has no cost` }),
      line(`${count(qty)} shares bought ${bought}, ${count(held)} still held. Enter the total cost of all ${count(qty)}.`, "dim"),
      el("div", { className: "period" }, el("label", {}, "Total cost", cost), el("label", {}, "Where is it from?", from), keep));
  }

  function nameCard(name, securities) {
    const pick = el("select", {}, new Option("Choose", ""), new Option("New security", "new"),
      ...securities.map(([id, n]) => new Option(n, id)));
    pick.onchange = () => { if (pick.value) { answers[name] = pick.value; check(); } };
    return el("div", { className: "card" }, el("strong", { textContent: `New name in the appraisal: ${name}` }),
      el("div", { className: "period" }, el("label", {}, "What is it?", pick)));
  }

  function differenceCard([name, sheetQty, appraisalQty], unmatched) {
    const sum = (label, value, className = "") => el("span", {}, label, el("strong", { className, textContent: count(value) }));
    return el("div", { className: "card" }, el("strong", { textContent: `${name}: quantities differ` }),
      el("div", { className: "sums" }, sum("Workbook", sheetQty), sum("Appraisal", appraisalQty),
        sum("Difference", sheetQty - appraisalQty, "down")),
      line(unmatched ? "Match the new names first; this may then clear." : "Correct the workbook, then choose it again.", "dim"));
  }

  function draw() {
    const r = result, known = Object.fromEntries(r.securities);
    const entered = [
      ...Object.entries(fixes).map(([row, [cost, from]]) =>
        undoable(`Row ${row}: you entered cost ${money(Number(cost))} (${from})`, () => delete fixes[row])),
      ...Object.entries(answers).map(([name, a]) =>
        undoable(`${name}: you chose ${a === "new" ? "New security" : known[a] || a}`, () => delete answers[name]))];
    const sold = r.sold.map((row) => line(`Row ${row}: no cost, but those shares are all sold. Not needed for setup.`, "dim"));
    const costs = r.costs.map((d) => line(`${d[0]} (cost only): workbook ${money(d[1])}, appraisal ${money(d[2])}`, "dim"));
    const todo = r.missing.length + r.unknown.length + r.differences.length + r.problems.length;
    const body = r.ready
      ? [el("div", { className: "card ok" },
          el("strong", { className: "done", textContent: `✓ Quantities${costs.length ? "" : " and costs"} match the appraisal.` }),
          ...entered, ...sold, ...costs)]
      : [line(todo ? `${todo} thing${todo === 1 ? "" : "s"} to sort out before saving.` : r.message, "warn"),
          ...entered,
          ...r.missing.map(costCard),
          ...r.unknown.map((name) => nameCard(name, r.securities)),
          ...r.problems.map((text) => el("div", { className: "card" }, el("strong", { textContent: text }),
            line("Correct the workbook, then choose it again.", "dim"))),
          ...r.differences.map((d) => differenceCard(d, r.unknown.length > 0)),
          ...sold, ...costs];
    report.replaceChildren(step("3. Check against the appraisal", ...body));
  }

  function check() {
    return act(async () => {
      result = null;
      report.replaceChildren();
      say("Checking...");
      const r = await pywebview.api.check(...args());
      if (r.error) return say(plain(r.error));
      say("");
      result = r;
      const open = columns.querySelector("details");
      if (open) {
        open.open = false;
        open.firstChild.textContent = "✓ All columns matched. Select to review or change.";
        open.firstChild.className = "done";
      }
      draw();
    });
  }

  async function save() {
    let saved = false;
    await act(async () => {
      const reply = await pywebview.api.save_workbook(...args());
      if (reply.error) return say(plain(reply.error));
      saved = true;
    });
    if (saved) {
      Object.assign(chosen, { fy: Number(asAt.value.slice(0, 4)), q: 1 }); // the quarter after 31 March
      await show(addScreen);
      say("Setup saved. Now add the Apr–Jun statements.");
    }
  }

  box.append(
    el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) }),
    pmsHeading(setupScreen, () => `Set up ${state.name}`),
    el("p", { className: "dim", textContent: "Done once. Starting lots must be as at a 31 March." }),
    step("1. Files", el("div", { className: "two" }, book, appraisal),
      el("div", { className: "card period" }, el("label", {}, "Sheet", sheet), el("label", {}, "Lots", atEnd),
        el("label", {}, "As at", asAt), el("label", {}, "PDF password, if any", password))),
    columns, report,
    el("div", { className: "dock" }, note, action));
  sync();
}
