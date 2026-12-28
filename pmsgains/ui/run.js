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

function quarterPicker() {
  const year = el("input", { type: "number", value: chosen.fy });
  year.onchange = () => { chosen.fy = year.value; show(homeScreen); };
  const quarter = el("select", {}, ...QUARTERS.map((label, i) => el("option", { value: i + 1, textContent: label })));
  quarter.value = chosen.q;
  quarter.onchange = () => { chosen.q = quarter.value; show(homeScreen); };
  return el("div", { className: "period" },
    el("label", {}, "Financial year starting ", year),
    el("label", {}, "Quarter ", quarter));
}

function addScreen(box) {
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
        button.textContent = text();
      });
      ready();
    };
    return button;
  };

  const password = el("input", { type: "password" });
  const result = el("div");
  run.onclick = () => busy(async () => {
    result.replaceChildren();
    say("Running. This can take a while.");
    const reply = await pywebview.api.run(state.pms, chosen.fy, chosen.q, password.value);
    say(reply.error || reply.message);
    result.append(...(reply.warnings || []).map((text) => el("p", { textContent: text })));
    if (reply.choices) {
      result.append(el("p", { textContent: "Confirm these names on the old screen for now, then run again." }),
        el("ul", {}, ...reply.choices.names.map((item) => el("li", { textContent: item.name }))));
    }
    if (reply.page) result.append(el("iframe", { title: "Review of this run", srcdoc: reply.page }));
  });
  ready();

  box.append(
    el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) }),
    el("h1", { textContent: `Add ${state.name}’s statements` }),
    el("p", { className: "dim", textContent: quarterTitle() }),
    drop("statement", "Transaction PDF"),
    drop("appraisal", "Appraisal PDF"),
    el("label", { className: "password" }, "PDF password, if any", password),
    run,
    result);
}

// Lock the screen while Python works, so the PMS cannot change under a run.
async function busy(work) {
  const controls = [...view.querySelectorAll("button, input, select")].filter((c) => !c.disabled);
  controls.forEach((c) => { c.disabled = true; });
  try {
    await work();
  } catch (error) {
    say(`That did not work. ${error}`);
  } finally {
    controls.forEach((c) => { c.disabled = false; });
  }
}
