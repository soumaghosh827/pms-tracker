"use strict";

const view = document.getElementById("view");
const say = (text) => { document.getElementById("msg").textContent = text; };

window.addEventListener("pywebviewready", async () => {
  try {
    const list = await pywebview.api.pms_list();
    view.textContent = `PMSs set up: ${list.length}`;
  } catch (error) {
    say(`Could not read the PMS list. Close the app and open it again. (${error})`);
  }
});
