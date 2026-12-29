"use strict";

// First-time setup of one PMS from its Holding Statement workbook.
function setupScreen(box) {
  let answers = {}, fixes = {}, mapping = null;
  const files = {};
  const LABELS = { sec: "Security", open_date: "Opening date", open_qty: "Opening quantity", open_cost: "Opening cost",
    buy_date: "Buy date", buy_qty: "Buy quantity", buy_amt: "Buy amount", sale_date: "Sale date", sale_qty: "Sale quantity" };
  let known = {}; // security ID -> name, from the last check
  const table = el("div"), report = el("div"), cols = el("div");

  const forget = () => { answers = {}; fixes = {}; report.replaceChildren(); say(""); };
  const restart = () => { mapping = null; table.replaceChildren(); forget(); };

  const sheet = el("select", { onchange: restart });
  const atEnd = el("select", { onchange: restart },
    new Option("Opening columns only (start of the sheet)", ""),
    new Option("Opening + buys - sales (end of the sheet)", "1"));
  const today = new Date();
  const asAt = el("input", { type: "date", value: `${today.getFullYear() - (today.getMonth() < 3 ? 1 : 0)}-03-31`, onchange: forget });
  const password = el("input", { type: "password", onchange: forget });

  const drop = (kind, label, after) => {
    const button = el("button", { type: "button", className: "drop", textContent: `${label}: click to choose the file` });
    button.onclick = () => busy(async () => {
      const reply = await pywebview.api.pick(kind);
      if (reply.error) return say(plain(reply.error));
      if (!reply.name) return;
      files[kind] = reply.name;
      button.textContent = `✓ ${label}: ${reply.name}`;
      await after();
    });
    return button;
  };

  const book = drop("workbook", "Holding Statement workbook", async () => {
    restart();
    sheet.replaceChildren();
    const reply = await pywebview.api.sheets();
    if (reply.error) return say(plain(reply.error));
    sheet.append(...reply.sheets.map((n) => new Option(reply.hidden.includes(n) ? `${n} (hidden)` : n, n)));
  });
  const appraisal = drop("start_appraisal", "Appraisal PDF of that date", async () => forget());

  const args = () => [state.pms, sheet.value,
    Object.fromEntries([...cols.querySelectorAll("select")].map((s) => [s.name, s.value === "" ? null : Number(s.value)])),
    Boolean(atEnd.value), asAt.value, password.value, answers, fixes];

  const show_columns = el("button", { type: "button", textContent: "Show columns" });
  show_columns.onclick = () => busy(async () => {
    if (!files.workbook) return say("Choose the workbook first.");
    restart();
    const reply = await pywebview.api.columns(sheet.value);
    if (reply.error) return say(plain(reply.error));
    mapping = reply.mapping;
    const rows = Object.entries(mapping).map(([field, at]) => {
      const pick = el("select", { name: field, ariaLabel: LABELS[field] || field, onchange: forget },
        new Option("Choose", ""), ...reply.columns.map((c, i) => new Option(c, i)));
      pick.value = at ?? "";
      return el("tr", {}, el("td", { textContent: LABELS[field] || field }), el("td", {}, pick));
    });
    cols.replaceChildren(el("table", {},
      el("tr", {}, el("th", { textContent: "The app needs" }), el("th", { textContent: "Column found" })), ...rows));
    const next = el("button", { type: "button", className: "main", textContent: "Check against appraisal", onclick: check });
    table.replaceChildren(cols, next);
  });

  const line = (text) => el("p", { textContent: text });
  const undoable = (text, remove) => el("p", {}, `${text} `,
    el("button", { type: "button", textContent: "Remove", onclick: () => { remove(); check(); } }));

  function costCard([row, security, day, qty, held]) {
    const cost = el("input", { type: "number", min: 0, step: "any", ariaLabel: "Total cost" });
    const from = el("select", { ariaLabel: "Where is it from?" }, new Option("Where is it from?", ""),
      ...["Bonus", "Statement", "Older sheet", "Other"].map((x) => new Option(x, x)));
    from.onchange = () => { if (from.value === "Bonus") cost.value = 0; };
    const save = el("button", { type: "button", textContent: "Save and recheck" });
    save.onclick = () => {
      if (cost.value === "" || Number(cost.value) < 0 || !from.value) return say("Enter a cost (0 or more) and where it is from.");
      fixes[row] = [cost.value, from.value];
      check();
    };
    return el("div", { className: "card" },
      el("strong", { textContent: `Row ${row}: ${security}, ${qty} shares bought ${day}, ${held} still held` }),
      el("p", { textContent: `Total cost of all ${qty} shares` }), cost, from, save);
  }

  function nameCard(name, securities) {
    const pick = el("select", { ariaLabel: `What is ${name}?` }, new Option("Choose", ""), new Option("New security", "new"),
      ...securities.map(([id, n]) => new Option(n, id)));
    pick.onchange = () => { if (pick.value) { answers[name] = pick.value; check(); } };
    return el("div", { className: "card" }, el("strong", { textContent: `Appraisal name: ${name}` }), el("div", {}, pick));
  }

  function check() {
    return busy(async () => {
      if (!mapping || !files.start_appraisal) return say("Choose the appraisal PDF first.");
      report.replaceChildren();
      say("Checking...");
      const r = await pywebview.api.check(...args());
      if (r.error) return say(plain(r.error));
      say(r.message);
      known = Object.fromEntries(r.securities);
      const save = el("button", { type: "button", className: "main", textContent: "Save setup" });
      save.onclick = async () => {
        let saved = false;
        await busy(async () => {
          const reply = await pywebview.api.save_workbook(...args());
          if (reply.error) return say(plain(reply.error));
          saved = true;
        });
        if (saved) {
          Object.assign(chosen, { fy: Number(asAt.value.slice(0, 4)), q: 1 }); // the quarter after 31 March
          await show(addScreen);
          say("Setup saved. Now add the Apr–Jun statements.");
        }
      };
      report.replaceChildren(
        ...Object.entries(fixes).map(([row, [cost, from]]) => undoable(`Row ${row}: you entered cost ${cost} (${from})`, () => delete fixes[row])),
        ...Object.entries(answers).map(([name, a]) => undoable(`${name}: you chose ${a === "new" ? "New security" : known[a] || a}`, () => delete answers[name])),
        ...r.missing.map(costCard),
        ...r.unknown.map((name) => nameCard(name, r.securities)),
        ...r.sold.map((row) => line(`Row ${row}: no cost, but those shares are all sold. Not needed for setup.`)),
        ...r.problems.map(line),
        ...r.differences.map((d) => line(`${d[0]}: quantity in sheet ${d[1]}, appraisal ${d[2]}`)),
        ...r.costs.map((d) => line(`${d[0]} (cost only): sheet ${d[1].toFixed(2)}, appraisal ${d[2].toFixed(2)}`)),
        ...(r.ready ? [save] : []));
    });
  }

  box.append(
    el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) }),
    pmsHeading(setupScreen, () => `Set up ${state.name}`),
    el("p", { className: "dim", textContent: "Done once. Starting lots must be as at a 31 March." }),
    book,
    el("div", { className: "period" }, el("label", {}, "Sheet ", sheet), el("label", {}, "Lots ", atEnd), el("label", {}, "As at ", asAt)),
    appraisal,
    el("label", { className: "password" }, "PDF password, if any", password),
    show_columns, table, report);
}
