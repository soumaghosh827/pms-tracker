"use strict";

async function pmsScreen(box) {
  const view = await pywebview.api.pms_view(state.pms);
  const run = (await pywebview.api.quarter_status(chosen.fy, chosen.q))[state.pms];
  const done = run && !run.stale && (run.status === "passed" || run.status === "failed");
  const back = el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) });
  const action = el("button", { type: "button", className: done ? "" : "main",
    textContent: done ? `Open ${quarterTitle()} results` : `Add ${quarterTitle()} statements`,
    onclick: () => show(done ? resultsScreen : addScreen) });
  const title = el("h1", { textContent: state.name });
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
