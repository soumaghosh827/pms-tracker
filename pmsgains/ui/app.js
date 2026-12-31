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
  box.querySelectorAll(".shrink").forEach(shrinkOnScroll);
  if (screen !== startScreen) state.back = screen;
  document.body.classList.toggle("full", screen === startScreen); // no sidebar on the start screen
  const title = box.querySelector("h1"); // keyboard and screen readers start at the new screen
  if (title) { title.tabIndex = -1; title.focus({ preventScroll: true }); }
  scrollTo(0, 0);
  await side(screen);
};

// A sticky header that shrinks as it reaches the top. CSS reads --p: 0 is full size, 1 is compact.
function shrinkOnScroll(bar) {
  const mark = el("div"); // stays where the bar starts
  const gap = el("div", { className: "shrink-gap" }); // gives back the height the bar loses, so the page never jumps
  bar.before(mark);
  bar.after(gap);
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const height = () => bar.getBoundingClientRect().height; // not rounded, or the page shivers by a pixel
  let full = height(), shown = 0, frame = 0, last = 0;
  const target = () => {
    const past = -mark.getBoundingClientRect().top;
    const room = document.documentElement.scrollHeight - innerHeight - (mark.getBoundingClientRect().top + scrollY);
    const span = Math.min(90, Math.max(30, room)); // a short page finishes shrinking at its bottom
    return still.matches ? Number(past > 0) : Math.min(1, Math.max(0, past / span));
  };
  const paint = (p) => {
    shown = p;
    gap.style.height = `${full}px`; // stops the page getting shorter while the bar is measured
    bar.style.setProperty("--p", p);
    gap.style.height = `${Math.max(0, full - height())}px`;
  };
  // Glides to the size the scroll position asks for, so one turn of the mouse wheel never jumps.
  const glide = (now) => {
    const goal = target();
    const step = 1 - Math.exp(-Math.max(0, now - last) / 70);
    last = now;
    const next = still.matches || Math.abs(goal - shown) < 0.005 ? goal : shown + (goal - shown) * step;
    paint(next);
    frame = next === goal ? 0 : requestAnimationFrame(glide);
  };
  const wake = () => {
    if (!bar.isConnected) { removeEventListener("scroll", wake); removeEventListener("resize", measure); return; }
    if (!frame) { last = performance.now(); frame = requestAnimationFrame(glide); }
  };
  const measure = () => {
    paint(0);
    full = height();
    wake();
  };
  addEventListener("scroll", wake, { passive: true });
  addEventListener("resize", measure);
  paint(0);
}

// The sidebar. It is inert while Python works (see busy), so the PMS cannot change under a run.
async function side(screen) {
  const list = await pywebview.api.pms_list();
  const ready = new Set(await pywebview.api.set_up());
  const link = (text, current, onclick) =>
    el("button", { type: "button", textContent: text, ariaCurrent: current ? "page" : null, onclick });
  document.getElementById("links").replaceChildren(
    link("Quarter overview", screen === homeScreen, () => show(homeScreen)),
    el("small", { textContent: "Portfolios" }),
    ...list.map(([id, name]) => link(name, screen !== homeScreen && screen !== startScreen && state.pms === id,
      () => open(id, name, ready.has(id) ? pmsScreen : setupScreen))),
    link("+ Add PMS", false, openAdd));
}

const theme = (mode) => { document.documentElement.style.colorScheme = mode; };
theme(localStorage.getItem("theme") || "light dark");
document.getElementById("theme").onclick = () => {
  const dark = getComputedStyle(document.documentElement).colorScheme;
  const now = dark === "light dark" ? matchMedia("(prefers-color-scheme: dark)").matches : dark === "dark";
  theme(now ? "light" : "dark");
  localStorage.setItem("theme", now ? "light" : "dark");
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

// The Add PMS dialog, used by the sidebar, the empty overview and the start screen.
function openAdd() {
  const input = el("input", { autocomplete: "off" });
  const error = el("p", { id: "add-error", className: "down", role: "alert" });
  const save = el("button", { className: "main", textContent: "Add and set up" });
  const cancel = el("button", { type: "button", textContent: "Cancel" });
  const form = el("form", {}, el("h2", { textContent: "Add a PMS" }), el("label", {}, "PMS name", input), error,
    el("p", { className: "dim", textContent: "Next, you set it up once with:" }),
    el("ul", { className: "dim" }, el("li", { textContent: "the Holding Statement workbook" }),
      el("li", { textContent: "the appraisal PDF of the same 31 March" })),
    el("div", { className: "acts" }, cancel, save));
  const dialog = el("dialog", { ariaLabel: "Add a PMS" }, form);
  dialog.onclose = () => dialog.remove();
  cancel.onclick = () => dialog.close();
  form.onsubmit = async (event) => {
    event.preventDefault();
    save.disabled = true;
    const reply = await pywebview.api.add_pms(input.value);
    save.disabled = false;
    if (reply.error) {
      error.textContent = MESSAGES.find(([part]) => reply.error.includes(part))?.[1] ?? reply.error;
      input.ariaInvalid = "true";
      input.focus();
      return;
    }
    dialog.close();
    await open(reply.id, input.value.trim(), setupScreen);
  };
  document.body.append(dialog);
  dialog.showModal();
}

// Status, button and destination for one PMS in the chosen quarter.
function rowState(ready, run) {
  const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
  if (!ready) return ["Not set up yet", "Set up", setupScreen];
  if (!run) return ["Needs 2 statements", "Add statements", addScreen];
  if (run.stale) return ["Changed since the last run", "Run again", addScreen];
  if (run.status === "passed") return [`✓ ${run.checks ? `${run.checks.length + 1} checks` : "All checks"} passed`, "History", pmsScreen];
  if (run.names) return [`${plural(run.names, "new name")} to confirm`, "Run again", addScreen];
  if (run.status === "failed") return ["Checks failed", "See why", resultsScreen];
  return ["Run stopped", "Run again", addScreen];
}

const add = (values) => values.some((v) => v === null || v === undefined) ? null : values.reduce((x, y) => x + y, 0);

async function homeScreen(box) {
  const list = await pywebview.api.pms_list();
  const ready = new Set(await pywebview.api.set_up());
  const runs = await pywebview.api.quarter_status(chosen.fy, chosen.q);
  const current = (id) => ready.has(id) && runs[id] && !runs[id].stale && runs[id].status === "passed";
  const keys = ["ltcg", "stcg", "notional_end"];
  const inside = list.filter(([id]) => current(id)).map(([id]) => runs[id].figures);
  const out = list.filter(([id]) => !current(id)).map(([, name]) => name);
  const totals = keys.map((k) => add(inside.map((f) => f[k])));
  const cell = (v) => el("td", { className: tone(v), textContent: money(v) });
  const none = () => keys.map(() => el("td", { className: "nil", textContent: "–" }));

  const rows = list.map(([id, name]) => {
    const [status, label, screen] = rowState(ready.has(id), runs[id]);
    const passed = current(id);
    const link = el("button", { type: "button", className: "link", textContent: name,
      onclick: () => open(id, name, passed ? resultsScreen : ready.has(id) ? pmsScreen : setupScreen) });
    return el("tr", {},
      el("td", {}, link, el("div", { className: passed ? "up" : "warn", textContent: status })),
      ...(passed ? keys.map((k) => cell(runs[id].figures[k])) : none()),
      el("td", {}, el("button", { type: "button", textContent: label,
        className: screen === addScreen || screen === setupScreen ? "main" : "",
        onclick: () => open(id, name, screen) })));
  });

  if (!list.length) {
    box.append(el("h1", { textContent: "Add your first PMS" }),
      el("button", { type: "button", className: "main", textContent: "Add PMS", onclick: openAdd }));
    return;
  }
  box.append(quarterPicker());
  if (out.length) box.append(el("p", { className: "warn", textContent: inside.length
    ? `Provisional. Not included: ${out.join(", ")}.` : "No totals yet: no PMS has a passed run for this quarter." }));
  if (inside.length) box.append(el("div", { className: "figs" }, figure("Long-term gain", totals[0]),
    figure("Short-term gain", totals[1]), figure("Notional gain", totals[2])));
  box.append(el("div", { className: "wide" }, el("table", { className: "nums home" },
    el("tr", {}, ...["PMS", "Long-term", "Short-term", "Notional", ""].map((h) => el("th", { textContent: h }))),
    ...rows)));
}

window.addEventListener("pywebviewready", async () => {
  try {
    const list = await pywebview.api.pms_list();
    await show(list.length ? homeScreen : startScreen);
  } catch (error) {
    say(`Could not read the PMS list. Close the app and open it again. (${error})`);
  }
});
