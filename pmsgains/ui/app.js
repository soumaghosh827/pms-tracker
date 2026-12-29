"use strict";

const state = { pms: null, name: "" };
const view = document.getElementById("view");
const say = (text) => { document.getElementById("msg").textContent = text; };
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const show = async (screen) => {
  say("");
  const box = el("div", { className: "screen" });
  await screen(box);
  view.replaceChildren(box);
  const title = box.querySelector("h1"); // keyboard and screen readers start at the new screen
  if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
  scrollTo(0, 0);
};

const MESSAGES = [
  ["IntegrityError", "A PMS with that name already exists."],
  ["empty PMS name", "Type a name for the PMS."],
];

async function open(id, name, screen) {
  if (id !== state.pms) {
    await pywebview.api.clear(); // picked files belong to one PMS
    chosen.files = {};
  }
  Object.assign(state, { pms: id, name });
  await show(screen);
}

// What the last run of the chosen quarter says. Only a current pass reads as passed.
function runText(run) {
  if (!run) return "Add 2 statements";
  if (run.stale) return "Changed since the last run: run again";
  if (run.status === "passed") return "All checks passed";
  if (run.names) return `${run.names} new names to confirm`;
  return run.status === "failed" ? "Checks failed" : "Run stopped: run again to see why";
}

// Totals cover only PMSs with a current pass; the rest are named, so a total never looks complete when it isn't.
function totals(list, runs) {
  if (!list.length) return [];
  const has = (id) => runs[id] && !runs[id].stale && runs[id].status === "passed";
  const inside = list.filter(([id]) => has(id)).map(([id]) => runs[id].figures);
  const out = list.filter(([id]) => !has(id)).map(([, name]) => name);
  const add = (values) => values.includes(null) || values.includes(undefined) ? null : values.reduce((a, b) => a + b, 0);
  const parts = [];
  if (inside.length) {
    parts.push(el("div", { className: "figs" },
      figure("Realised gain", add(inside.flatMap((f) => [f.ltcg, f.stcg]))),
      figure("Notional gain", add(inside.map((f) => f.notional_end)))));
  }
  if (out.length) {
    parts.push(el("p", { className: "warn", textContent: inside.length
      ? `Provisional. Not included: ${out.join(", ")}.`
      : "No totals yet: no PMS has a passed run for this quarter." }));
  }
  return parts;
}

async function homeScreen(box) {
  const list = await pywebview.api.pms_list();
  const ready = new Set(await pywebview.api.set_up());
  const runs = await pywebview.api.quarter_status(chosen.fy, chosen.q);

  const rows = list.map(([id, name]) => {
    const go = () => open(id, name, ready.has(id) ? addScreen : setupScreen);
    const run = runs[id];
    const done = run && !run.stale && (run.status === "passed" || run.status === "failed");
    const act = done ? () => open(id, name, resultsScreen) : go;
    return el("div", { className: "row" },
      el("button", { type: "button", className: "link", textContent: name, onclick: ready.has(id) ? () => open(id, name, pmsScreen) : go }),
      el("span", { className: "dim", textContent: ready.has(id) ? runText(runs[id]) : "Not set up yet" }),
      el("button", { type: "button", textContent: !ready.has(id) ? "Set up" : done ? "Open" : "Add statements", onclick: act }));
  });

  const input = el("input", { autocomplete: "off" });
  const button = el("button", { textContent: "Add PMS" });
  const form = el("form", { className: "card form" }, el("label", {}, "New PMS name", input), button);
  form.onsubmit = async (event) => {
    event.preventDefault();
    button.disabled = true;
    const reply = await pywebview.api.add_pms(input.value);
    button.disabled = false;
    if (reply.error) {
      const known = MESSAGES.find(([part]) => reply.error.includes(part));
      say(known ? known[1] : reply.error);
      input.focus();
      return;
    }
    await open(reply.id, input.value.trim(), setupScreen);
  };

  box.append(
    el("div", { className: "head" },
      el("h1", { textContent: list.length ? quarterTitle() : "Add your first PMS" }),
      ...(list.length ? [quarterPicker()] : [])),
    ...totals(list, runs),
    ...rows,
    form);
}

window.addEventListener("pywebviewready", async () => {
  try {
    const list = await pywebview.api.pms_list();
    await show(list.length ? homeScreen : startScreen);
  } catch (error) {
    say(`Could not read the PMS list. Close the app and open it again. (${error})`);
  }
});
