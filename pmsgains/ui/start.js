// First-run landing page: the prototype's opening sequence, in which lots form and a sale uses the oldest first.
function startScreen(box) {
  const stage = el("div", { id: "stage", ariaHidden: "true", title: "Play again" });
  const caption = el("div", { id: "caption" });
  const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const ms = (value) => (still ? 0 : value);
  let timers = [];

  const play = () => {
    timers.forEach(clearTimeout);
    const line = el("s"), shares = [];
    stage.replaceChildren(line, el("hr"));
    [[12, 4], [9, 22], [7, 48], [10, 62]].forEach(([count, x], row) => {
      for (let k = 0; k < count; k++) {
        const bar = el("i");
        stage.append(bar);
        shares.push({ bar, row, x: x + k * 2.3, y: 8 + row * 32 });
      }
    });
    caption.replaceChildren();
    // The new line rolls up from below as the old one rolls away, like text on a drum.
    const tell = (text) => {
      const old = caption.lastElementChild;
      const next = el("p", { className: "dim", textContent: text });
      caption.append(next);
      if (!old || still) return old?.remove();
      const roll = { duration: 700, easing: "cubic-bezier(.45,0,.2,1)", fill: "both" };
      next.animate([{ transform: "rotateX(-90deg)", opacity: 0 }, { transform: "none", opacity: 1 }], roll);
      old.animate([{ transform: "none", opacity: 1 }, { transform: "rotateX(90deg)", opacity: 0 }], roll)
        .onfinish = () => old.remove();
    };
    tell("Statements come in.");
    shares.forEach((o, i) => o.bar.animate([
      { left: `${Math.random() * 95}%`, top: `${Math.random() * 180}px`, opacity: 0, transform: `rotate(${Math.random() * 180 - 90}deg)` },
      { left: `${o.x}%`, top: `${o.y}px`, opacity: 1, transform: "none" },
    ], { duration: ms(1100), delay: ms(i * 16), easing: "cubic-bezier(.2,.8,.2,1)", fill: "both" }));

    timers = [
      setTimeout(() => {
        tell("Each purchase becomes a lot.");
        line.style.opacity = 1;
        shares.forEach((o) => { o.bar.style.background = `var(--${o.row < 2 ? "long" : "short"})`; });
      }, ms(2800)),
      setTimeout(() => {
        tell("A sale uses the oldest shares first.");
        shares.slice(0, 26).forEach((o, i) => o.bar.animate(
          [{ left: `${o.x}%`, top: `${o.y}px`, opacity: 1 }, { left: `${4 + i * 2.3}%`, top: "158px", opacity: 1 }],
          { duration: ms(800), delay: ms(i * 35), easing: "cubic-bezier(.6,0,.2,1)", fill: "forwards" }));
      }, ms(5600)),
      setTimeout(() => tell("And every gain can be traced back to its lots."), ms(8800)),
    ];
  };
  stage.onclick = play;

  const enter = el("button", { type: "button", className: "main big", textContent: "Add your first PMS" });
  const need = el("p", { className: "need",
    textContent: "Have ready: the Holding Statement workbook and the appraisal PDF of the same 31 March." });
  let returning = false;
  enter.onclick = () => (returning ? show(state.back || homeScreen) : openAdd());
  pywebview.api.pms_list().then((list) => {
    returning = list.length > 0;
    if (returning) { enter.textContent = "Close"; need.textContent = ""; }
  });

  box.append(el("div", { className: "start" },
    el("h1", { textContent: "Every gain, traced to its source." }),
    el("p", { className: "lead", textContent: "Realised and notional gains for each PMS, every quarter, down to the lot." }),
    enter,
    need,
    stage,
    caption,
    el("p", { className: "key" },
      el("span", { className: "long-text", textContent: "\u25a0 Held over 12 months: long-term" }),
      el("span", { className: "warn", textContent: "\u25a0 12 months or less: short-term" })),
    el("button", { type: "button", className: "link", textContent: "Play again", onclick: play })));
  play();
}

document.getElementById("brand").onclick = () => show(homeScreen);
document.getElementById("how").onclick = () => show(startScreen);
