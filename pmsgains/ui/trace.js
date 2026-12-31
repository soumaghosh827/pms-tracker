"use strict";

// Where one security's realised gain came from: each sale, then the purchases it used (oldest first),
// then the working and sources of each purchase. Each level opens only when selected.
async function traceScreen(box, security) {
  const reply = await pywebview.api.trace(state.pms, chosen.fy, chosen.q, security);
  const back = el("button", { type: "button", textContent: `‹ ${state.name} · ${quarterTitle()} results`, onclick: () => show(resultsScreen) });
  const title = el("h1", { textContent: security });
  if (reply.error || !reply.sales.length) {
    box.append(back, title,
      el("p", { textContent: reply.error ? plain(reply.error) : "No sale to trace in a current result." }));
    return;
  }

  const sales = reply.sales;
  const sum = (lots, key) => lots.reduce((total, lot) => total + lot[key], 0);
  const count = (n) => n.toLocaleString("en-IN", { maximumFractionDigits: 3 });
  const word = (value) => (value < 0 ? "loss" : "gain");
  const text = (tag, textContent, className = "") => el(tag, { textContent, className });
  const num = (value) => text("span", value, "r");
  const amount = (value) => text("span", money(value), `r ${tone(value)}`);

  // One shape for every source: what it is, the file or sheet name, then the place inside it.
  const source = (label, from) => {
    const pdf = from.match(/^(?:.*[\\/])?([^\\/]+)[\\/]transactions\.xlsx page (\d+), row (\d+)$/);
    const sheet = from.match(/^([^,\\/]+) row (\d+)$/);
    const [name, place] = pdf ? [pdf[1], `page ${pdf[2]}, extracted row ${pdf[3]}`]
      : sheet ? [sheet[1], `row ${sheet[2]}`] : [from, ""];
    return el("p", { className: "source" }, text("span", `${label}:`), text("b", name), text("span", place));
  };

  const purchase = (sale, lot, sold) => {
    const used = count(lot.quantity);
    const rest = lot.held ? +(lot.held - lot.quantity).toFixed(3) : null;
    const from = rest === null ? `Sold ${used} from this purchase`
      : rest === 0 ? `Sold all ${used}`
        : `Sold ${used} of ${count(lot.held)}. ${count(rest)} remain.`;
    const cost = lot.quantity * lot.cost;
    const fill = el("i");
    fill.style.width = `${(lot.quantity / (lot.held || sold)) * 100}%`;
    const bar = el("div", { className: "qty" }, fill);
    bar.ariaHidden = "true"; // the same figures are written below it
    return el("details", { className: `lot ${lot.long ? "long" : "short"}` },
      el("summary", {},
        el("div", {}, text("strong", `Bought ${showDay(lot.bought)}`), el("br"),
          text("small", `${money(lot.cost)} per share, ${lot.long ? "long" : "short"}-term`, "dim")),
        el("div", {}, bar, text("small", from)),
        amount(lot.gain)),
      el("div", { className: "detail" },
        text("p", `Sale amount ${money(cost + lot.gain)} (${used} × ${money(sale.rate)}) − cost ${money(cost)} (${used} × ${money(lot.cost)}) = ${word(lot.gain)} ${money(Math.abs(lot.gain))}`),
        source("Purchase found in", lot.source),
        source("Sale found in", sale.source)));
  };

  const heads = el("div", { className: "trace-row heads" }, el("span"), text("span", "Sold on"), num("Shares"),
    num("Sale price per share"), num("Gain or loss"));
  const rows = sales.map((sale, i) => {
    const sold = +sum(sale.lots, "quantity").toFixed(3);
    const total = sale.lots[0].total; // not recorded for quarters run earlier
    const node = el("details", { className: "sale", open: i === 0 },
      el("summary", { className: "trace-row" },
        text("span", showDay(sale.date)), num(count(sold)), num(money(sale.rate)), amount(sum(sale.lots, "gain"))),
      el("div", { className: "bought" },
        text("p", `${total ? `${count(total)} shares held before this sale, ${count(+(total - sold).toFixed(3))} after. ` : ""}Oldest purchases are used first.`, "dim"),
        ...sale.lots.map((lot) => purchase(sale, lot, sold))));
    node.name = "sale"; // opening one sale closes the others
    node.ontoggle = () => { // bring the opened sale out from under the sticky headings
      const covered = node.open ? heads.getBoundingClientRect().bottom - node.getBoundingClientRect().top : 0;
      if (covered > 0) scrollBy(0, -covered - 8);
    };
    return node;
  });

  const lots = sales.flatMap((s) => s.lots);
  box.append(el("div", { className: "shrink trace-head" }, back, title),
    text("p", "Select a sale to see which purchases it used.", "dim"),
    heads,
    ...rows,
    el("div", { className: "trace-row all" }, el("span"), text("span", `${sales.length} ${sales.length > 1 ? "sales" : "sale"} this quarter`),
      num(count(+sum(lots, "quantity").toFixed(3))), el("span"), amount(sum(lots, "gain"))));
  const head = box.querySelector(".trace-head");
  new ResizeObserver(() => box.style.setProperty("--stuck", `${head.getBoundingClientRect().height}px`))
    .observe(head, { box: "border-box" });
}
