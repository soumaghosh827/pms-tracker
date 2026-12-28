"use strict";

const state = { pms: null, name: "" };
const view = document.getElementById("view");
const say = (text) => { document.getElementById("msg").textContent = text; };
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const show = async (screen) => {
  say("");
  const box = el("div", { className: "screen" });
  await screen(box);
  view.replaceChildren(box);
};

const MESSAGES = [
  ["IntegrityError", "A PMS with that name already exists."],
  ["empty PMS name", "Type a name for the PMS."],
];

async function open(id, name, screen) {
  if (id !== state.pms) {
    await pywebview.api.clear(); // picked files belong to one PMS
    chosen.files = {};
  }
  Object.assign(state, { pms: id, name });
  await show(screen);
}

async function homeScreen(box) {
  const list = await pywebview.api.pms_list();
  const ready = new Set(await pywebview.api.set_up());

  const rows = list.map(([id, name]) => {
    const go = () => open(id, name, ready.has(id) ? addScreen : setupScreen);
    return el("div", { className: "row" },
      el("button", { type: "button", className: "link", textContent: name, onclick: go }),
      el("span", { className: "dim", textContent: ready.has(id) ? "" : "Not set up yet" }),
      el("button", { type: "button", textContent: ready.has(id) ? "Add statements" : "Set up", onclick: go }));
  });

  const input = el("input", { autocomplete: "off" });
  const button = el("button", { textContent: "Add PMS" });
  const form = el("form", { className: "card form" }, el("label", {}, "New PMS name", input), button);
  form.onsubmit = async (event) => {
    event.preventDefault();
    button.disabled = true;
    const reply = await pywebview.api.add_pms(input.value);
    button.disabled = false;
    if (reply.error) {
      const known = MESSAGES.find(([part]) => reply.error.includes(part));
      say(known ? known[1] : reply.error);
      input.focus();
      return;
    }
    await open(reply.id, input.value.trim(), setupScreen);
  };

  box.append(
    el("h1", { textContent: list.length ? quarterTitle() : "Add your first PMS" }),
    quarterPicker(),
    ...rows,
    form);
}

window.addEventListener("pywebviewready", async () => {
  try {
    await show(homeScreen);
  } catch (error) {
    say(`Could not read the PMS list. Close the app and open it again. (${error})`);
  }
});
