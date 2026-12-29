"use strict";

const plain = (error) => error.replace(/^\w+Error: /, "");

// The verdict wording matches the old screen. Nothing is chosen for the person.
function verdict(choice, b, s, h, ok) {
  if (choice && choice !== "new") return "";
  if (ok) return "✓ Adds up: likely a new security";
  if (!b) return "⚠ No buy found: likely another spelling";
  return b - s < h ? "⚠ Does not add up: likely held before, or a bonus"
    : "⚠ Does not add up: likely listed under another spelling";
}

async function askNames(choices, box, rerun) {
  const names = choices.names.map((item) => item.name);
  const evidence = await pywebview.api.name_evidence(state.pms, chosen.fy, chosen.q, names);
  if (evidence.error) return say(plain(evidence.error));

  const cards = new Map();
  const count = el("p", { className: "dim" });
  const save = el("button", { type: "button", className: "main", textContent: "Save names and run again" });

  const redraw = () => {
    for (const [name, card] of cards) {
      const choice = card.pick.value;
      if (choice.startsWith("=")) {
        card.sum.replaceChildren(`Counted with ${choice.slice(1)}`);
        card.bar.style.width = "100%";
        card.node.classList.add("ok");
        card.details.open = false;
        card.says.textContent = "";
        continue;
      }
      const group = [name, ...names.filter((n) => cards.get(n).pick.value === `=${name}`)];
      const total = (key) => group.reduce((sum, n) => sum + evidence.names[n][key], 0);
      const b = total("bought"), s = total("sold"), h = total("held");
      const ok = b > 0 && Math.abs(b - s - h) <= 0.001;
      const stat = (label, v) => el("div", {}, label, el("strong", { textContent: +v.toFixed(3) }));
      card.sum.replaceChildren(stat("Bought", b), stat("Sold", s), stat("Difference", b - s), stat("Appraisal shows", h));
      card.says.textContent = verdict(choice, b, s, h, ok);
      card.says.className = ok ? "up" : "warn";
      card.bar.style.width = `${h ? Math.max(0, Math.min(100, ((b - s) / h) * 100)) : 0}%`;
      card.node.classList.toggle("ok", ok);
      card.details.open = (!choice || choice === "new") && !ok;
    }
    const done = [...cards.values()].filter((card) => card.pick.value).length;
    count.textContent = `${done} of ${names.length} decided`;
    save.disabled = done < names.length;
  };

  const nodes = choices.names.map((item) => {
    const pick = el("select", { ariaLabel: `What is ${item.name}?`, onchange: redraw },
      new Option("Choose", ""), new Option("New security", "new"));
    const group = (label, list) => {
      if (list.length) pick.append(el("optgroup", { label }, ...list.map(([value, text]) => new Option(text, value))));
    };
    group("Close matches", item.suggested);
    group("Same as another new name", names.filter((n) => n !== item.name).map((n) => [`=${n}`, n]));
    group("Existing securities", choices.securities);

    const bar = el("i");
    const sum = el("div", { className: "sums" });
    const says = el("p");
    const details = el("details", {}, el("summary", { textContent: "Where this comes from" }),
      ...evidence.names[item.name].details.map((text) => el("p", { className: "dim", textContent: text })));
    const node = el("div", { className: "card" },
      el("strong", { textContent: item.name }), el("div", { className: "fit" }, bar), sum, says, el("label", { className: "password" }, "What is this?", pick), details);
    cards.set(item.name, { pick, bar, sum, says, details, node });
    return node;
  });

  save.onclick = async () => {
    const answers = Object.fromEntries([...cards].map(([name, card]) => [name, card.pick.value]));
    let saved = false;
    await busy(async () => {
      const reply = await pywebview.api.save_names(state.pms, answers);
      if (reply.error) return say(plain(reply.error));
      saved = true;
      state.undo = state.pms;
    });
    if (saved) rerun();
  };

  redraw();
  box.append(el("p", { className: "dim", textContent: "Choose what each name is. Nothing is chosen for you." }),
    ...nodes, el("div", { className: "dock" }, count, save));
}
