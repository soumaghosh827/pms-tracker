"use strict";

// Where one security's realised gain came from: each sale, and the lots it used, oldest first.
async function traceScreen(box, security) {
  const reply = await pywebview.api.trace(state.pms, chosen.fy, chosen.q, security);
  const back = el("button", { type: "button", textContent: "Back to results", onclick: () => show(resultsScreen) });
  if (reply.error || !reply.sales.length) {
    box.append(back, el("h1", { textContent: security }),
      el("p", { textContent: reply.error ? plain(reply.error) : "No sale to trace in a current result." }));
    return;
  }

  const sales = reply.sales;
  const time = (iso) => new Date(`${iso}T00:00`).getTime();
  const sum = (lots, key) => lots.reduce((total, lot) => total + lot[key], 0);
  const holder = el("div");
  let timers = [];

  function draw(sale) {
    timers.forEach(clearTimeout);
    const sold = +sum(sale.lots, "quantity").toFixed(3);
    const end = time(sale.date);
    const yearBefore = new Date(`${sale.date}T00:00`);
    yearBefore.setFullYear(yearBefore.getFullYear() - 1);
    const first = Math.min(yearBefore.getTime(), ...sale.lots.map((l) => time(l.bought)));
    const start = first - (end - first) * 0.04;
    const at = (t) => ((t - start) / (end - start)) * 100;

    const total = sale.lots[0].total; // not recorded for quarters run earlier
    const left = el("i"), count = el("p");
    const holding = el("div", { className: "holding" }, left);
    holding.ariaHidden = "true";
    const tally = (gone) => {
      const still = +(total - gone).toFixed(3);
      const share = (still / total) * 100;
      left.style.width = `${share}%`;
      count.textContent = gone
        ? `${still} still held, ${still && share < 1 ? "under 1" : Math.round(share)}% of the ${+total.toFixed(3)} held before this sale`
        : `${+total.toFixed(3)} held just before this sale`;
    };
    if (total) tally(0);

    // One lot finishes drawing before the next starts. Long lists overlap, so a replay stays short.
    const gap = matchMedia("(prefers-reduced-motion: reduce)").matches ? 0 : Math.min(900, 9000 / sale.lots.length);
    const rows = sale.lots.map((lot, i) => {
      const used = el("i"), line = el("i"), dot = el("b"), cut = el("s");
      dot.style.left = line.style.left = `${at(time(lot.bought))}%`;
      cut.style.left = `${at(yearBefore.getTime())}%`;
      const track = el("div", { className: "track" }, cut, line, dot);
      const bar = el("div", { className: "qty" }, used);
      track.ariaHidden = bar.ariaHidden = "true";
      timers.push(setTimeout(() => {
        used.style.width = `${(lot.quantity / (lot.held || sold)) * 100}%`;
        line.style.width = `${100 - at(time(lot.bought))}%`;
        if (total) tally(sum(sale.lots.slice(0, i + 1), "quantity"));
      }, 250 + i * gap));
      return el("details", { className: `lot ${lot.long ? "long" : "short"}` },
        el("summary", {},
          el("div", {}, bar, el("small", { textContent: lot.held
            ? `${+lot.quantity.toFixed(3)} of ${+lot.held.toFixed(3)} in this lot sold`
            : `${+lot.quantity.toFixed(3)} shares from this lot` })),
          el("div", {}, track, el("small", { className: "dim",
            textContent: `Bought ${showDay(lot.bought)} at ${money(lot.cost)}` })),
          el("div", { className: "gain" }, money(lot.gain), el("br"),
            el("small", { textContent: lot.long ? "long-term" : "short-term" }))),
        el("p", { className: "dim", textContent: `Bought: ${lot.source}. Sold: ${sale.source}.` }));
    });

    holder.replaceChildren(
      el("h2", { textContent: `${sold} shares sold at ${money(sale.rate)} on ${showDay(sale.date)}` }),
      el("p", { className: "dim", textContent: `The oldest shares are sold first. The dashed line is 12 months before the sale, ${showDay(
        yearBefore.toLocaleDateString("en-CA"))}: shares bought before it are long-term. Select a row to see its source.` }),
      ...(total ? [count, holding] : []),
      ...rows,
      el("p", { className: "total" }, "Gain on this sale", el("strong", { textContent: money(sum(sale.lots, "gain")) })));
  }

  const pick = el("select", { ariaLabel: "Sale" }, ...sales.map((s, i) =>
    new Option(`${showDay(s.date)}: ${+sum(s.lots, "quantity").toFixed(3)} shares`, i)));
  pick.onchange = () => draw(sales[pick.value]);
  const all = sum(sales.flatMap((s) => s.lots), "gain");
  draw(sales[0]);

  box.append(back, el("h1", { textContent: security }),
    ...(sales.length > 1 ? [el("p", {}, `${sales.length} sales this quarter, total gain ${money(all)}. Showing `, pick)] : []),
    holder,
    el("button", { type: "button", textContent: "Replay", onclick: () => draw(sales[pick.value || 0]) }));
}
