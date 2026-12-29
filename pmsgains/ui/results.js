"use strict";

// Indian grouping, two decimals. A missing figure is said in words, never shown as zero.
const money = (value) => value === null || value === undefined ? "not available"
  : value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Colour follows the sign. The term is always written in words.
const tone = (value) => value > 0 ? "up" : value < 0 ? "down" : "nil";
const figure = (label, value) =>
  el("div", {}, label, el("strong", { className: tone(value), textContent: money(value) }));

async function resultsScreen(box) {
  const { run, rows, page, sold, missing, error } = await pywebview.api.results(state.pms, chosen.fy, chosen.q);
  const back = el("button", { type: "button", textContent: "Back to the quarter", onclick: () => show(homeScreen) });
  if (error || !run) {
    box.append(back, el("h1", { textContent: `${state.name}: no result` }),
      el("p", { textContent: error ? plain(error) : "Run this quarter to see its result." }));
    return;
  }

  const passed = run.status === "passed" && !run.stale;
  const failed = run.checks.filter(([, n]) => n);
  const verdict = run.stale ? "changed since this run" : passed ? "all checks passed"
    : failed.length ? `${failed.length} ${failed.length === 1 ? "check needs" : "checks need"} you` : "the run stopped";

  const again = el("button", { type: "button", textContent: "Run this quarter again",
    className: passed ? "" : "main", onclick: () => show(addScreen) });
  const undo = el("button", { type: "button", textContent: "Undo name save" });
  undo.onclick = () => busy(async () => {
    const reply = await pywebview.api.undo_names();
    if (reply.error) return say(plain(reply.error));
    state.undo = null;
    await show(addScreen);
    say(reply.message);
  });

  const check = ([label, n]) => el("p", {
    textContent: `${n ? "✗" : "✓"} ${label[0].toUpperCase()}${label.slice(1)}: ${n || "none"}` });
  const parts = [
    back,
    el("h1", { textContent: `${state.name}: ${verdict}` }),
    el("p", { className: "dim", textContent: quarterTitle() }),
    again,
  ];
  if (!passed) parts.push(el("p", { className: "warn",
    textContent: run.stale ? "Something was changed after this run. Run it again before using any figure."
      : `${run.message} Nothing was saved for the next quarter.` }));
  parts.push(...(run.warnings || []).map((text) => el("p", { className: "warn", textContent: text })));
  if (missing.length) parts.push(ratesCard(missing));
  parts.push(...failed.map(check));

  if (passed) {
    const f = run.figures;
    parts.push(el("div", { className: "figs" },
      figure("Long-term gain", f.ltcg), figure("Short-term gain", f.stcg),
      figure("Notional gain", f.notional_end)));
    // A share bar only makes sense when neither side is a loss.
    if (f.ltcg >= 0 && f.stcg >= 0 && f.ltcg + f.stcg > 0) {
      const long = el("i"), short = el("i");
      long.style.width = `${(f.ltcg / (f.ltcg + f.stcg)) * 100}%`;
      short.style.width = `${(f.stcg / (f.ltcg + f.stcg)) * 100}%`;
      const bar = el("div", { className: "split" }, long, short);
      bar.ariaHidden = "true"; // the same figures are written above
      parts.push(bar);
    }
    parts.push(el("details", {}, el("summary", { textContent: "Notional reversal" }),
      el("p", { textContent: money(f.reversal) })));
    if (rows.length) {
      if (sold.length) parts.push(el("p", { className: "dim", textContent: "Select an underlined security to trace its gain." }));
      parts.push(el("div", { className: "wide" }, el("table", { className: "nums" },
        el("tr", {}, ...["Security", "Long-term", "Short-term", "Notional"].map((h) => el("th", { textContent: h }))),
        ...rows.map((r) => el("tr", {}, el("td", {}, sold.includes(r.security)
          ? el("button", { type: "button", className: "link", textContent: r.security,
            ariaLabel: `Trace ${r.security}`, onclick: () => show((b) => traceScreen(b, r.security)) })
          : r.security),
          ...[r.ltcg, r.stcg, r.notional].map((v) => el("td", { className: tone(v), textContent: money(v) })))))));
    }
    const ok = run.checks.filter(([, n]) => !n);
    parts.push(el("details", {}, el("summary", { textContent: `${ok.length + 1} checks passed` }),
      el("p", { textContent: "✓ Every security name is confirmed" }), ...ok.map(check)));
  }

  if (page) parts.push(el("details", {}, el("summary", { textContent: "Every check with its evidence" }),
    el("iframe", { title: "Evidence for this run", srcdoc: page })));
  if (state.undo === state.pms) parts.push(undo);
  box.append(...parts);
}

// Prices a failed run could not find. Each is saved with where it came from.
function ratesCard(missing) {
  const fields = missing.map(({ security, day }) => {
    const price = el("input", { type: "number", min: 0, step: "any", required: true });
    const source = el("input", { required: true, placeholder: "For example, NSE closing price" });
    const node = el("div", {}, el("p", { textContent: `${security} on ${showDay(day)}` }),
      el("div", { className: "period" }, el("label", {}, "Price per share", price), el("label", {}, "Where you got it", source)));
    return { security, day, price, source, node };
  });
  const form = el("form", { className: "card" },
    el("strong", { textContent: missing.length === 1 ? "Price missing" : "Prices missing" }),
    ...fields.map((f) => f.node),
    el("p", {}, el("button", { className: "main", textContent: "Save and run again" })));
  form.onsubmit = async (event) => {
    event.preventDefault();
    let saved = false;
    await busy(async () => {
      for (const f of fields) {
        const reply = await pywebview.api.add_rate(state.pms, f.security, f.day, f.price.value, f.source.value);
        if (reply.error) return say(plain(reply.error));
      }
      saved = true;
    });
    if (!saved) return;
    const here = chosen.filesFor === `${state.pms}:${chosen.fy}:${chosen.q}`;
    chosen.autoRun = Boolean(here && chosen.files.statement && chosen.files.appraisal);
    const auto = chosen.autoRun;
    await show(addScreen);
    if (!auto) say("Price saved. Choose both PDFs and run the quarter.");
  };
  return form;
}
