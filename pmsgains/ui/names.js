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
        card.sum.textContent = `Counted with ${choice.slice(1)}`;
        card.bar.style.width = "100%";
        card.node.classList.add("ok");
        card.details.open = false;
        continue;
      }
      const group = [name, ...names.filter((n) => cards.get(n).pick.value === `=${name}`)];
      const total = (key) => group.reduce((sum, n) => sum + evidence.names[n][key], 0);
      const b = total("bought"), s = total("sold"), h = total("held");
      const ok = b > 0 && Math.abs(b - s - h) <= 0.001;
      card.sum.textContent = `Bought ${b} − sold ${s} = ${+(b - s).toFixed(3)}. Appraisal shows ${h}. `
        + verdict(choice, b, s, h, ok);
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
    const sum = el("p");
    const details = el("details", {}, el("summary", { textContent: "Where this comes from" }),
      ...evidence.names[item.name].details.map((text) => el("p", { className: "dim", textContent: text })));
    const node = el("div", { className: "card" },
      el("strong", { textContent: item.name }), el("div", { className: "fit" }, bar), sum, pick, details);
    cards.set(item.name, { pick, bar, sum, details, node });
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
    ...nodes, count, save);
}
