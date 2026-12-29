"use strict";

// Every security of one PMS: join two rows that are one company, or separate a spelling.
async function securitiesScreen(box) {
  const note = el("div"), body = el("div");
  const count = (n) => n.toLocaleString("en-IN", { maximumFractionDigits: 3 });
  const quarterName = (day) => `${QUARTERS[(Number(day.slice(5, 7)) / 3 + 2) % 4]} ${day.slice(0, 4)}`;
  const button = (textContent, onclick, className = "") => el("button", { type: "button", textContent, onclick, className });
  let rerun = [];

  const again = () => rerun.length
    ? `Run these quarters again, in order: ${rerun.map(quarterName).join(", then ")}.`
    : "No quarter needs running again.";

  function ask(title, confirmText, work, ...content) {
    const dialog = el("dialog", { ariaLabel: title });
    dialog.onclose = () => dialog.remove();
    const yes = button(confirmText, () => { dialog.close(); work(); }, "main");
    dialog.append(el("h2", { textContent: title }), ...content, el("p", { className: "dim", textContent: again() }),
      el("div", { className: "acts" }, button("Cancel", () => dialog.close()), yes));
    document.body.append(dialog);
    dialog.showModal();
  }

  const change = (action, a, b) => busy(async () => {
    const reply = await pywebview.api.change_name(state.pms, action, a, b);
    if (reply.error) return say(plain(reply.error));
    const after = again();
    await draw();
    const undo = button("Undo", () => busy(async () => {
      const undone = await pywebview.api.undo_change();
      if (undone.error) return say(plain(undone.error));
      await draw();
      note.replaceChildren(el("div", { className: "card", textContent: "Change undone. Run the quarters again." }));
    }));
    note.replaceChildren(el("div", { className: "card ok" },
      el("strong", { className: "done", textContent: "✓ Saved. " }), `${after} `, undo));
    scrollTo(0, 0);
  });

  function join(first, second) {
    const together = el("p", {}, "Together: ", el("strong", { textContent: `${count(first.quantity + second.quantity)} shares` }));
    const choices = [first, second].map((s, i) => el("label", { className: "item" },
      el("input", { type: "radio", name: "keep", checked: i === 0 }),
      el("div", { textContent: s.names[0] }), el("strong", { textContent: count(s.quantity) })));
    ask("Join into one security", "Join", () => {
      const keepFirst = choices[0].querySelector("input").checked;
      change("join", (keepFirst ? first : second).id, (keepFirst ? second : first).id);
    }, el("p", { textContent: "Which name should stay?" }), ...choices, together);
  }

  const separate = (security, name) => ask("Separate this name?", "Separate", () => change("separate", security.id, name),
    el("p", { textContent: `“${name}” becomes its own security.` }),
    el("p", { className: "dim", textContent: "Splits and bonuses you typed stay with the original." }));

  async function draw() {
    const reply = await pywebview.api.securities_list(state.pms);
    const alike = await pywebview.api.securities_alike(state.pms);
    if (reply.error || alike.error) return say(plain(reply.error || alike.error));
    rerun = reply.rerun;
    const byId = new Map(reply.securities.map((s) => [s.id, s]));

    const hint = el("span", { className: "dim" });
    const go = button("Join selected", () => join(...picked()), "main");
    const rows = reply.securities.map((s) => {
      const tick = el("input", { type: "checkbox", value: s.id });
      const names = el("div", {}, s.names[0], ...s.names.slice(1).map((name) => el("small", {},
        `Also written “${name}” `, button("Separate", () => separate(s, name), "link"))));
      const row = el("label", { className: "item" }, tick, names,
        el("strong", { textContent: `${count(s.quantity)} shares` }));
      row.dataset.text = s.names.join(" ").toLowerCase();
      return row;
    });
    const picked = () => rows.map((r) => r.querySelector("input")).filter((t) => t.checked).map((t) => byId.get(t.value));
    const sync = () => {
      const chosenRows = picked();
      go.disabled = chosenRows.length !== 2;
      hint.textContent = chosenRows.length === 2 ? chosenRows.map((s) => s.names[0]).join(" + ")
        : chosenRows.length > 2 ? "Tick only two." : "Tick two securities to join them.";
    };
    const find = el("input", { type: "search", placeholder: "Find a name", ariaLabel: "Find a name" });
    find.oninput = () => rows.forEach((r) => { r.hidden = !r.dataset.text.includes(find.value.toLowerCase()); });
    const list = el("div", { onchange: sync }, ...rows);

    const pairs = alike.pairs.map(([a, b]) => [byId.get(a), byId.get(b)]);
    const suggested = pairs.map(([a, b]) => el("div", { className: "alike" },
      el("span", {}, el("strong", { textContent: a.names[0] }), ` (${count(a.quantity)}) and `,
        el("strong", { textContent: b.names[0] }), ` (${count(b.quantity)})`),
      button("Review and join", () => join(a, b))));

    note.replaceChildren();
    body.replaceChildren(
      ...(pairs.length ? [el("section", { className: "panel" },
        el("h2", { textContent: "Check these: names that look alike" }), ...suggested)] : []),
      el("section", { className: "panel" }, el("h2", { textContent: "All securities" }),
        el("p", { className: "dim", textContent: reply.as_at
          ? `Tick two that are the same company. Shares are as at ${showDay(reply.as_at)}.`
          : "Tick two that are the same company. No lots are saved yet." }),
        find, list),
      el("div", { className: "dock" }, hint, go));
    sync();
  }

  box.append(button("Back to the PMS", () => show(pmsScreen)), el("h1", { textContent: "Securities" }), note, body);
  await draw();
}
