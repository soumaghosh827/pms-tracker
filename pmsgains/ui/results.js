"use strict";

// Indian grouping, two decimals. A missing figure is said in words, never shown as zero.
const money = (value) => value === null || value === undefined ? "not available"
  : value.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

// Colour follows the sign. The term is always written in words.
const tone = (value) => value > 0 ? "up" : value < 0 ? "down" : "nil";
const figure = (label, value) =>
  el("div", {}, label, el("strong", { className: tone(value), textContent: money(value) }));

let openFor = ""; // the PMS and quarter whose security list is open
let byName = false; // securities with a sale come first unless sorting by name

async function resultsScreen(box) {
  const { run, rows, page, sold, missing, repeats, error } = await pywebview.api.results(state.pms, chosen.fy, chosen.q);
  const head = el("div", { className: "head" }, quarterPicker(resultsScreen));
  if (error || !run) {
    box.append(head, el("h2", { textContent: state.name }),
      el("p", { textContent: error ? plain(error) : "No result yet for this quarter." }),
      el("button", { type: "button", className: "main", textContent: "Add statements", onclick: () => show(addScreen) }));
    return;
  }

  const passed = run.status === "passed" && !run.stale;
  const failed = run.checks.filter(([, n]) => n);
  const verdict = run.stale ? ": changed since this run" : passed ? ""
    : failed.length ? `: ${failed.length} ${failed.length === 1 ? "check needs" : "checks need"} you` : ": the run stopped";
  head.append(el("button", { type: "button", textContent: "Run again", className: passed ? "" : "main",
    onclick: () => show(addScreen) }));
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
  const name = el("div", { className: "name" }, el("h2", { textContent: `${state.name}${verdict}` }));
  const parts = [head, name];
  if (!passed) parts.push(el("p", { className: "warn",
    textContent: run.stale ? "Something was changed after this run. Run it again before using any figure."
      : `${run.message} Nothing was saved for the next quarter.` }));
  name.append(...(run.warnings || []).map((text) => el("p", { className: "warn", textContent: text })));
  if (missing.length) parts.push(ratesCard(missing));
  if (repeats?.length) parts.push(repeatsCard(repeats));
  parts.push(...failed.map(check));
  if (run.items?.length) parts.push(el("section", { className: "panel" },
    el("h2", { textContent: "What to fix" }),
    el("div", { className: "wide" }, el("table", {},
      el("tr", {}, ...["Security", "What is wrong", "What to do"].map((t) => el("th", { textContent: t }))),
      ...run.items.map((i) => el("tr", {},
        ...[i.security, i.problem, i.action].map((t) => el("td", { textContent: t }))))))));

  if (passed) {
    const f = run.figures;
    const ok = run.checks.filter(([, n]) => !n);
    name.querySelector("h2").after(el("details", {}, el("summary", { className: "up", textContent: `✓ ${ok.length + 1} checks passed` }),
      el("p", { textContent: "✓ Every security name is confirmed" }), ...ok.map(check)));
    const reversal = figure("Notional reversal", f.reversal);
    reversal.className = "apart";
    const where = el("span", { className: "where", textContent: `${state.name} · ${quarterTitle()}` });
    parts.push(el("div", { className: "figs stuck shrink" }, where, figure("Long-term gain", f.ltcg),
      figure("Short-term gain", f.stcg), figure("Notional gain", f.notional_end), reversal));
    // A share bar only makes sense when neither side is a loss.
    if (f.ltcg >= 0 && f.stcg >= 0 && f.ltcg + f.stcg > 0) {
      const long = el("i"), short = el("i");
      long.style.width = `${(f.ltcg / (f.ltcg + f.stcg)) * 100}%`;
      short.style.width = `${(f.stcg / (f.ltcg + f.stcg)) * 100}%`;
      const bar = el("div", { className: "split share" }, long, short);
      bar.ariaHidden = "true"; // the same figures are written above
      parts.push(bar, el("p", { className: "key" }, el("span", { className: "long-text", textContent: "■ Long-term" }),
        " ", el("span", { className: "warn", textContent: "■ Short-term" })));
    }
    if (rows.length) parts.push(...securityTable(rows, sold, f));
  }

  if (page) parts.push(el("details", {}, el("summary", { textContent: "Every check with its evidence" }),
    el("iframe", { title: "Evidence for this run", srcdoc: page })));
  if (state.undo === state.pms) parts.push(undo);
  box.append(...parts);
  const stuck = box.querySelector(".stuck");
  if (stuck) new ResizeObserver(() => box.style.setProperty("--stuck", `${stuck.offsetHeight}px`)).observe(stuck);
}

// The figures above are the only totals. The list is closed until asked for.
function securityTable(rows, sold, figures) {
  const key = `${state.pms}:${chosen.fy}:${chosen.q}`;
  const COLUMNS = [["ltcg", "ltcg", "Long-term"], ["stcg", "stcg", "Short-term"],
    ["notional", "notional_end", "Notional"], ["reversal", "reversal", "Notional reversal"]];
  const body = el("tbody");
  // Said only after adding the rows up here; a column with a missing value is not claimed either way.
  const full = COLUMNS.filter(([k, total]) => figures[total] !== null && rows.every((r) => r[k] !== null));
  const wrong = full.filter(([k, total]) => Math.abs(rows.reduce((sum, r) => sum + r[k], 0) - figures[total]) >= 0.005);
  const proof = el("p", { className: wrong.length ? "warn" : "dim", textContent: wrong.length
    ? `⚠ These columns do not add up to the figures above: ${wrong.map((c) => c[2]).join(", ")}.`
    : full.length === COLUMNS.length ? "✓ Each column adds up to its figure above." : "" });

  // The list fills the screen with its first rows; the bar at its foot opens the rest.
  const sort = el("button", { type: "button", className: "sort", title: "Change the order" });
  const toggle = el("button", { type: "button", className: "more" });
  let fit = rows.length, trs = [];

  const paint = (arriving) => {
    const open = openFor === key;
    trs.forEach((tr, i) => {
      tr.className = arriving && i >= fit ? "arrive" : "";
      tr.style.animationDelay = `${Math.min(i - fit, 10) * 18}ms`;
      tr.hidden = !open && i >= fit;
    });
    toggle.hidden = rows.length <= fit;
    toggle.ariaExpanded = String(open);
    toggle.textContent = open ? "Show fewer  ⌃" : `Show ${rows.length - fit} more of ${rows.length} securities  ⌄`;
  };
  const draw = () => {
    sort.textContent = `Security · ${byName ? "A to Z" : "sales first"} ↕`;
    const ordered = [...rows].sort((a, b) =>
      (byName ? 0 : sold.includes(b.security) - sold.includes(a.security)) || a.security.localeCompare(b.security));
    trs = ordered.map((r) => el("tr", {}, el("td", {}, sold.includes(r.security)
      ? el("button", { type: "button", className: "link", textContent: r.security,
        ariaLabel: `Trace ${r.security}`, onclick: () => show((b) => traceScreen(b, r.security)) })
      : r.security), ...COLUMNS.map(([k]) => el("td", { className: tone(r[k]), textContent: money(r[k]) }))));
    body.replaceChildren(...trs);
    paint();
  };
  sort.onclick = () => { byName = !byName; draw(); };
  toggle.onclick = () => {
    openFor = openFor === key ? "" : key;
    paint(openFor === key);
    if (openFor !== key) scrollTo(0, 0);
  };

  const foot = el("div", { className: "foot" }, toggle, proof,
    el("p", { className: "dim", textContent: sold.length ? "Underlined securities have a sale you can trace." : "No sales this quarter." }));
  const sheet = el("div", { className: "sheet" },
    el("div", { className: "wide" }, el("table", { className: "nums home securities" },
      el("thead", {}, el("tr", {}, el("th", {}, sort), ...COLUMNS.map((c) => el("th", { textContent: c[2] })))),
      body)),
    foot);
  draw();

  // As many rows as the window holds, measured once the screen is showing.
  const measure = () => {
    if (!sheet.isConnected) return removeEventListener("resize", measure);
    const row = trs.find((tr) => !tr.hidden);
    if (!row) return;
    const top = body.getBoundingClientRect().top + scrollY;
    fit = Math.max(5, Math.floor((innerHeight - top - foot.offsetHeight - 8) / row.offsetHeight));
    paint();
  };
  requestAnimationFrame(measure);
  addEventListener("resize", measure);
  return [sheet];
}

// Runs the quarter again if both PDFs are still chosen; otherwise asks for them.
async function runAgain(saved) {
  const here = chosen.filesFor === `${state.pms}:${chosen.fy}:${chosen.q}`;
  chosen.autoRun = Boolean(here && chosen.files.statement && chosen.files.appraisal);
  const auto = chosen.autoRun;
  await show(addScreen);
  if (!auto) say(`${saved} Choose both PDFs and run the quarter.`);
}

// Identical trade rows. Only the user knows whether they are separate trades.
function repeatsCard(rows) {
  const groups = [...new Set(rows.map((r) => r.group))];
  const number = (text) => money(text ? Number(text) : null);
  const blocks = groups.map((group) => {
    const same = rows.filter((r) => r.group === group), count = same.length;
    const choice = (value, text) => el("p", {}, el("label", {},
      el("input", { type: "radio", name: `repeat-${group}`, value, required: true }), ` ${text}`));
    return el("div", {},
      el("p", { textContent: `Same trade appears ${count === 2 ? "twice" : `${count} times`}: ${same[0].security}` }),
      el("div", { className: "wide" }, el("table", { className: "nums" },
        el("tr", {}, ...["Date", "Side", "Quantity", "Price", "Amount", "Row"].map((t) => el("th", { textContent: t }))),
        ...same.map((r) => el("tr", {}, ...[showDay(r.date), r.side === "buy" ? "Buy" : r.side === "sell" ? "Sell" : r.side,
          r.quantity, number(r.price), number(r.amount), r.row].map((t) => el("td", { textContent: t })))))),
      choice("separate", count === 2 ? "Two separate trades" : `${count} separate trades`),
      choice("same", `One trade, listed ${count === 2 ? "twice" : `${count} times`}`));
  });
  const form = el("form", { className: "card" }, ...blocks,
    el("p", {}, el("button", { className: "main", textContent: "Save and run again" })));
  form.onsubmit = async (event) => {
    event.preventDefault();
    const answers = Object.fromEntries(groups.map((g) => [g, form.querySelector(`[name="repeat-${g}"]:checked`).value]));
    let saved = false;
    await busy(async () => {
      const reply = await pywebview.api.answer_repeats(state.pms, chosen.fy, chosen.q, answers);
      if (reply.error) return say(plain(reply.error));
      saved = true;
    });
    if (saved) await runAgain("Answers saved.");
  };
  return form;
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
    if (saved) await runAgain("Price saved.");
  };
  return form;
}
