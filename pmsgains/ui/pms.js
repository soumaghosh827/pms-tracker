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
  const securities = el("button", { type: "button", textContent: "Securities", onclick: () => show(securitiesScreen) });
  const head = el("div", { className: "head" }, pmsHeading(pmsScreen, () => state.name),
    el("div", { className: "manage" }, securities, action));
  if (view.error || !view.history.length) {
    box.append(back, head, el("p", { textContent: view.error ? plain(view.error)
      : "No quarter has a current passed run yet. Run the quarters in order, starting after setup." }));
    return;
  }
  const year = el("div");
  const years = [...new Set(view.history.map((h) => h.fy))].reverse();
  const pick = el("select", { ariaLabel: "Financial year", onchange: () => yearPanels(year, view, Number(pick.value)) },
    ...years.map((fy) => new Option(yearName(fy), fy)));
  yearPanels(year, view, years[0]);
  box.append(back, head, ...(years.length > 1 ? [pick] : []), year, holdings(view));
}

const yearName = (fy) => `${fy}–${String(fy + 1).slice(2)}`;

// One financial year: its totals, then a bar pair for each quarter.
function yearPanels(holder, view, fy) {
  const runs = view.history.filter((h) => h.fy === fy);
  const last = runs[runs.length - 1];
  const gains = (h) => view.gains[h.end];
  const missing = QUARTERS.slice(0, last.quarter).filter((_, i) => !runs.some((h) => h.quarter === i + 1));
  const later = QUARTERS.slice(last.quarter);
  const note = [missing.length ? `Provisional. Not included: ${missing.join(", ")}.` : `Up to ${showDay(last.end)}.`,
    later.length ? `Not in yet: ${later.join(", ")}.` : ""].join(" ");
  const notional = figure(`Notional gain at ${showDay(last.end)}`, last.notional);
  notional.classList.add("apart");

  const max = Math.max(1, ...runs.flatMap((h) => gains(h).map((v) => Math.abs(v || 0))));
  const picked = el("p");
  const buttons = QUARTERS.map((name, i) => {
    const h = runs.find((r) => r.quarter === i + 1);
    const plot = el("span", { className: "plot" });
    const button = el("button", { type: "button", disabled: !h }, plot, name);
    if (!h) { plot.append(el("span", { className: "dim", textContent: "No result" })); return button; }
    for (const value of gains(h)) {
      const bar = el("i");
      bar.style.height = `${(Math.abs(value || 0) / max) * 110}px`;
      plot.append(bar);
    }
    plot.ariaHidden = "true";
    const [long, short] = gains(h);
    const losses = [long < 0 && "long-term", short < 0 && "short-term"].filter(Boolean);
    if (losses.length) button.append(el("small", { className: "down", textContent: `${losses.join(" and ")} loss` }));
    button.onclick = () => select(button, name, h);
    return button;
  });
  function select(button, name, h) {
    const value = (v) => el("strong", { className: tone(v), textContent: money(v) });
    const [long, short] = gains(h);
    picked.replaceChildren(`${name}: long-term `, value(long), ", short-term ", value(short), " ",
      el("button", { type: "button", textContent: "Open results",
        onclick: () => { Object.assign(chosen, { fy: h.fy, q: h.quarter }); show(resultsScreen); } }));
    buttons.forEach((b) => { b.ariaPressed = String(b === button); });
  }
  select(buttons[last.quarter - 1], QUARTERS[last.quarter - 1], last);

  holder.replaceChildren(
    el("h2", { textContent: `Financial year ${yearName(fy)}` }), el("p", { className: "dim", textContent: note }),
    el("div", { className: "figs" }, figure("Long-term gain", add(runs.map((h) => gains(h)[0]))),
      figure("Short-term gain", add(runs.map((h) => gains(h)[1]))), notional),
    el("section", { className: "panel" }, el("h2", { textContent: "Quarter by quarter" }),
      el("p", { className: "key" }, el("span", { className: "long-text", textContent: "■ Long-term" }),
        el("span", { className: "warn", textContent: "■ Short-term" })),
      el("div", { className: "qs" }, ...buttons), picked));
}

// Shares held at the latest quarter-end, the soonest to turn long-term first.
function holdings(view) {
  const end = view.history[view.history.length - 1].end;
  const today = new Date().toLocaleDateString("en-CA");
  const count = (n) => String(+n.toFixed(3));
  const day = (name) => view.turns[name]?.[0] ?? "9999";
  const rows = [...view.held].sort((a, b) => day(a[0]).localeCompare(day(b[0])));
  const next = rows.find(([name]) => view.turns[name] && view.turns[name][0] >= today);
  const lead = next
    ? el("p", {}, "Next to turn long-term: ", el("strong", {
      textContent: `${next[0]}, ${count(view.turns[next[0]][1])} shares on ${showDay(view.turns[next[0]][0])}` }))
    : el("p", { className: "dim", textContent: "No holding has a long-term date still to come." });
  const body = rows.map(([name, total, long]) => {
    const turn = view.turns[name];
    const text = turn ? `${count(turn[1])} on ${showDay(turn[0])}${turn[0] < today ? " (date passed)" : ""}` : "–";
    return el("tr", {}, ...[name, count(total), count(long), count(total - long), text]
      .map((t) => el("td", { textContent: t })));
  });
  return el("section", { className: "panel" }, el("h2", { textContent: `What you hold at ${showDay(end)}` }), lead,
    el("div", { className: "wide" }, el("table", { className: "nums" },
      el("tr", {}, ...["Security", "Shares", "Long-term", "Short-term", "Next turns long-term"]
        .map((t) => el("th", { textContent: t }))), ...body)));
}
