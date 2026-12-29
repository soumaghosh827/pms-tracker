"use strict";

const QUARTERS = ["Apr–Jun", "Jul–Sep", "Oct–Dec", "Jan–Mar"];

// The quarter that ended most recently; the financial year starts in April.
const lastQuarter = new Date();
lastQuarter.setMonth(lastQuarter.getMonth() - 3, 1);
const chosen = {
  fy: lastQuarter.getFullYear() - (lastQuarter.getMonth() < 3 ? 1 : 0),
  q: Math.floor(((lastQuarter.getMonth() + 9) % 12) / 3) + 1,
  files: {},
};

const quarterTitle = () => `${QUARTERS[chosen.q - 1]} ${Number(chosen.fy) + (Number(chosen.q) === 4 ? 1 : 0)}`;

// Previous and next around the quarter's name: this financial year and the two before it.
function quarterPicker() {
  const now = new Date();
  const thisFy = now.getFullYear() - (now.getMonth() < 3 ? 1 : 0);
  const at = Number(chosen.fy) * 4 + Number(chosen.q) - 1;
  const step = (by, text, label) => {
    const to = at + by, fy = Math.floor(to / 4), q = (to % 4) + 1;
    return el("button", { type: "button", textContent: text, ariaLabel: label,
      disabled: fy < thisFy - 2 || new Date(fy, q * 3, 1) > now,
      onclick: async () => {
        Object.assign(chosen, { fy, q });
        await show(homeScreen);
        view.querySelector(`[aria-label="${label}"]:not(:disabled)`)?.focus();
      } });
  };
  return el("div", { className: "picker" }, step(-1, "‹", "Previous quarter"),
    el("h1", { textContent: quarterTitle() }), step(1, "›", "Next quarter"));
}

// The day as people read it, without time-zone shifts.
const showDay = (iso) => new Date(`${iso}T00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

// Splits and bonuses typed for this PMS and quarter. They apply on the next run.
async function actionsCard(changed) {
  const pms = state.pms, fy = chosen.fy, q = Number(chosen.q);
  const year = fy + (q === 4 ? 1 : 0);
  const month = [4, 7, 10, 1][q - 1];
  const pad = (n) => String(n).padStart(2, "0");

  const security = el("select", {}, new Option("Choose", ""));
  const kind = el("select", {}, new Option("Bonus", "bonus"), new Option("Split", "split"));
  const day = el("input", { type: "date", min: `${year}-${pad(month)}-01`,
    max: `${year}-${pad(month + 2)}-${month === 4 || month === 7 ? 30 : 31}` });
  const value = el("input", { type: "number", min: 0, step: "any" });
  const valueText = el("span", { textContent: "Shares received" });
  kind.onchange = () => { valueText.textContent = kind.value === "bonus" ? "Shares received" : "New shares per old"; };
  const list = el("div");

  const load = async () => {
    const reply = await pywebview.api.entries(pms, fy, q);
    if (reply.error) return say(plain(reply.error));
    const names = Object.fromEntries(reply.securities);
    if (security.options.length === 1) security.append(...reply.securities.map(([id, n]) => new Option(n, id)));
    list.replaceChildren(...reply.entries.map((e) => el("div", { className: "row" },
      el("span", { textContent: `${names[e.security]}: ${e.type === "bonus"
        ? `bonus of ${e.value} shares` : `split, ${e.value} new shares per old`}, ${showDay(e.date)}` }),
      el("button", { type: "button", textContent: "Remove",
        ariaLabel: `Remove ${e.type} of ${names[e.security]}`,
        onclick: () => change(() => pywebview.api.remove_entry(pms, e.id)) }))));
  };

  // A change makes the results on screen out of date, so they are cleared.
  const change = (call, done) => busy(async () => {
    const reply = await call();
    if (reply.error) {
      const text = plain(reply.error);
      return say(`${text[0].toUpperCase()}${text.slice(1)}.`);
    }
    changed();
    say(reply.message);
    if (done) done();
    await load();
  });

  const add = el("button", { textContent: "Add" });
  const fields = el("form", { className: "period" },
    el("label", {}, "Security", security), el("label", {}, "Type", kind),
    el("label", {}, "Date", day), el("label", {}, valueText, value), add);
  fields.onsubmit = (event) => {
    event.preventDefault();
    change(() => pywebview.api.add_entry(pms, fy, q, security.value, kind.value, day.value, value.value),
      () => { value.value = ""; });
  };

  await load();
  return el("div", { className: "card" }, el("strong", { textContent: "Splits and bonuses this quarter (if any)" }),
    fields, list);
}

// Which statements belong to the chosen quarter.
function fileDates() {
  const q = Number(chosen.q), year = chosen.fy + (q === 4 ? 1 : 0), month = [4, 7, 10, 1][q - 1];
  const iso = (m, d) => `${year}-${String(m).padStart(2, "0")}-${d}`;
  const end = showDay(iso(month + 2, month === 4 || month === 7 ? 30 : 31));
  return { from: showDay(iso(month, "01")), end };
}

async function addScreen(box) {
  // Picked files belong to one PMS and one quarter.
  const key = `${state.pms}:${chosen.fy}:${chosen.q}`;
  if (chosen.filesFor !== key) {
    await pywebview.api.clear();
    Object.assign(chosen, { files: {}, filesFor: key });
  }
  const run = el("button", { type: "button", className: "main", textContent: "Run the quarter" });
  const ready = () => { run.disabled = !(chosen.files.statement && chosen.files.appraisal); };

  const drop = (kind, label) => {
    const text = () => chosen.files[kind] ? `✓ ${label}: ${chosen.files[kind]}` : `${label}: click to choose the file`;
    const button = el("button", { type: "button", className: "drop", textContent: text() });
    button.onclick = async () => {
      await busy(async () => {
        const reply = await pywebview.api.pick(kind);
        if (reply.error) say(reply.error);
        if (reply.name) chosen.files[kind] = reply.name;
        if (reply.name) { result.replaceChildren(); progress.replaceChildren(); } // old results belong to the old file
        button.textContent = text();
      });
      ready();
    };
    return button;
  };

  const password = el("input", { type: "password" });
  const result = el("div");
  const progress = el("div");
  run.onclick = () => busy(async () => {
    result.replaceChildren();
    say("Running. This can take a while.");
    progress.replaceChildren();
    const line = (mark, text, className = "") => el("p", { className, textContent: `${mark} ${text}` });
    const draw = (stages, done) => progress.replaceChildren(
      ...stages.map((name, i) => line(done || i < stages.length - 1 ? "✓" : "•", name)));
    let running = true, reply;
    const timer = setInterval(async () => {
      const stages = await pywebview.api.stages();
      if (running) draw(stages, false); // a late answer never overwrites the final list
    }, 300);
    try {
      reply = await pywebview.api.run(state.pms, chosen.fy, chosen.q, password.value);
    } finally {
      running = false;
      clearInterval(timer);
    }
    draw(await pywebview.api.stages(), reply.passed);
    // Names are settled before any check runs, so a run with check results has passed that one.
    const checks = reply.checks?.length ? [["every security name is confirmed", 0], ...reply.checks] : [];
    const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const pause = (ms) => new Promise((done) => setTimeout(done, ms));
    for (const [label, n] of checks) {
      progress.append(line(n ? "✗" : "✓", `${label[0].toUpperCase()}${label.slice(1)}: ${n || "none"}`, n ? "warn" : ""));
      if (!still) await pause(200);
    }
    if (checks.length) await pause(1200); // time to read them before the results open
    say(reply.error || reply.message);
    result.append(...(reply.warnings || []).map((text) => el("p", { textContent: text })));
    if (reply.choices) {
      form.hidden = true; // names get the whole screen
      title.textContent = `Confirm ${reply.choices.names.length} new name${reply.choices.names.length === 1 ? "" : "s"}`;
      await askNames(reply.choices, result, () => { showForm(); run.onclick(); });
      say("");
      title.focus();
    }
    if (reply.page && !reply.choices) {
      await show(resultsScreen);
      say(reply.message);
    }
  });
  ready();

  const undo = el("button", { type: "button", textContent: "Undo name save", hidden: state.undo !== state.pms });
  undo.onclick = () => busy(async () => {
    const reply = await pywebview.api.undo_names();
    say(reply.error ? plain(reply.error) : reply.message);
    if (!reply.error) {
      state.undo = null;
      undo.hidden = true;
      result.replaceChildren();
      showForm();
    }
  });

  const heading = `Add ${state.name}’s statements`;
  const title = el("h1", { textContent: heading, tabIndex: -1 });
  const form = el("div", {},
    drop("statement", `Transaction PDF, ${fileDates().from} to ${fileDates().end}`),
    drop("appraisal", `Appraisal PDF dated ${fileDates().end}`),
    el("label", { className: "password" }, "PDF password, if any", password),
    run,
    progress,
    await actionsCard(() => result.replaceChildren()));
  const showForm = () => { form.hidden = false; title.textContent = heading; };

  box.append(
    el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) }),
    title,
    el("p", { className: "dim", textContent: `${state.name}, ${quarterTitle()}` }),
    form,
    undo,
    result);
}

// Lock the screen while Python works, so the PMS cannot change under a run.
let working = 0;
async function busy(work) {
  const nav = document.getElementById("side");
  working += 1;
  nav.inert = true;
  const controls = [...view.querySelectorAll("button, input, select")].filter((c) => !c.disabled);
  controls.forEach((c) => { c.disabled = true; });
  try {
    await work();
  } catch (error) {
    say(`That did not work. ${error}`);
  } finally {
    controls.forEach((c) => { c.disabled = false; });
    working -= 1;
    nav.inert = working > 0;
  }
}
