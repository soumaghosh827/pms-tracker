"use strict";

// The open PMS's heading, with Rename and Delete. Both sit inside busy(), so nothing runs under them.
function pmsHeading(screen, text) {
  const row = el("div", { className: "manage" });
  const title = el("h1", { textContent: text() });
  const button = (textContent, onclick, className = "") =>
    el("button", { type: "button", textContent, onclick, className });
  const explain = (error) => error.includes("PermissionError")
    ? "A file of this PMS is open. Close it (for example in Excel) and try again."
    : MESSAGES.find(([part]) => error.includes(part))?.[1] ?? plain(error);
  const close = (opener) => { say(""); row.replaceChildren(title, rename, remove); opener?.focus(); };

  const rename = button("Rename", () => {
    const input = el("input", { value: state.name, autocomplete: "off", ariaLabel: "PMS name" });
    const form = el("form", { className: "manage" }, input,
      el("button", { className: "main", textContent: "Save" }), button("Cancel", () => close(rename)));
    form.onsubmit = (event) => {
      event.preventDefault();
      const name = input.value.trim();
      busy(async () => {
        const reply = await pywebview.api.rename_pms(state.pms, name);
        if (reply.error) return say(explain(reply.error));
        state.name = name;
        title.textContent = text();
        await side(screen); // redraws the sidebar only, so files picked on this screen stay
        close();
        say(reply.message);
      });
    };
    form.onkeydown = (event) => { if (event.key === "Escape") close(rename); };
    say("");
    row.replaceChildren(form);
    input.select();
  });

  const remove = button("Delete", () => {
    const cancel = button("Cancel", () => close(remove));
    const confirm = button(`Delete ${state.name}`, () => busy(async () => {
      const name = state.name;
      const reply = await pywebview.api.delete_pms(state.pms);
      if (reply.error) return say(explain(reply.error));
      // A new PMS can get this ID, so forget everything held for it.
      Object.assign(state, { pms: null, name: "", undo: null });
      Object.assign(chosen, { files: {}, filesFor: null, password: "", autoRun: false });
      await show(homeScreen);
      say(`${name} deleted. Its data was moved to data\\deleted.`);
    }), "danger");
    const card = el("div", { className: "card" },
      el("p", { textContent: `Delete ${state.name}? Its statements, confirmed names and lots leave the app. A copy is kept in data\\deleted.` }),
      el("div", { className: "manage" }, confirm, cancel));
    card.onkeydown = (event) => { if (event.key === "Escape") close(remove); };
    say("");
    row.replaceChildren(title, card);
    cancel.focus();
  }, "danger");

  row.append(title, rename, remove);
  return row;
}

async function pmsScreen(box) {
  const view = await pywebview.api.pms_view(state.pms);
  const run = (await pywebview.api.quarter_status(chosen.fy, chosen.q))[state.pms];
  const done = run && !run.stale && (run.status === "passed" || run.status === "failed");
  const back = el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) });
  const action = el("button", { type: "button", className: done ? "" : "main",
    textContent: done ? `Open ${quarterTitle()} results` : `Add ${quarterTitle()} statements`,
    onclick: () => show(done ? resultsScreen : addScreen) });
  const title = pmsHeading(pmsScreen, () => state.name);
  if (view.error || !view.history.length) {
    box.append(back, title,
      el("p", { textContent: view.error ? plain(view.error)
        : "No quarter has a current passed run yet. Run the quarters in order, starting after setup." }), action);
    return;
  }

  const history = view.history.slice(-6);
  const latest = history[history.length - 1];
  const label = (h) => `${QUARTERS[h.quarter - 1]} ${h.fy + (h.quarter === 4 ? 1 : 0)}`;
  const figures = el("div", { className: "figs" });
  const max = Math.max(1, ...history.map((h) => Math.abs(h.realised || 0)));
  const bars = history.map((h) => {
    const bar = el("i");
    bar.style.height = `${(Math.abs(h.realised || 0) / max) * 80}px`;
    bar.ariaHidden = "true";
    return el("button", { type: "button", className: h.realised < 0 ? "loss" : "", onclick: () => pick(h) },
      money(h.realised), bar, label(h));
  });
  function pick(h) {
    figures.replaceChildren(figure(`Realised gain, ${label(h)}`, h.realised),
      figure(`Notional gain, ${label(h)}`, h.notional));
    action.textContent = `Open ${label(h)} results`; // the button follows the selected bar
    action.className = "";
    action.onclick = () => { Object.assign(chosen, { fy: h.fy, q: h.quarter }); show(resultsScreen); };
    bars.forEach((b, i) => { b.ariaPressed = String(history[i] === h); });
  }
  pick(latest);

  const most = Math.max(1, ...view.held.map((h) => h[1]));
  const held = view.held.map(([name, total, long]) => {
    const a = el("i"), b = el("i");
    a.style.width = `${(long / total) * 100}%`;
    b.style.width = `${((total - long) / total) * 100}%`;
    const split = el("div", { className: "split thin" }, a, b);
    split.style.width = `${(total / most) * 100}%`;
    split.ariaHidden = "true";
    return el("div", {}, `${name}: ${+total.toFixed(3)} shares, ${+long.toFixed(3)} long-term`, split);
  });

  box.append(back, title,
    el("p", { className: "dim", textContent: `Figures as of ${showDay(latest.end)}, the last quarter run.` }),
    action, figures,
    el("p", { textContent: "Realised gain by quarter. Select a bar to see that quarter." }),
    el("div", { className: "cols" }, ...bars),
    el("p", {}, "Shares held: ", el("span", { className: "long-text", textContent: "long-term" }), " and ",
      el("span", { className: "warn", textContent: "short-term" }), ` if sold on ${showDay(latest.end)}`),
    ...held);
}
