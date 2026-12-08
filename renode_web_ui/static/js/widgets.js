// Built-in widgets referenced from Python with ui("<name>", ...).

import { api } from "./api.js";
import { h, modal, toast } from "./dom.js";
import { registerWidget, renderEditor } from "./form.js";

// -- file picker (server side, so it returns real Windows paths) -----------------------

let lastDir = localStorage.getItem("renode-web-ui-lastdir") || "";

/**
 * pickPath({title, accept: [".elf"], save: bool, directory: bool, initial}) -> Promise<string|null>
 */
export async function pickPath({ title = "Select a file", accept = [], save = false, directory = false, initial = "" } = {}) {
  let current = null;
  let selected = null;
  const pathInput = h("input", { type: "text", spellcheck: "false" });
  const nameInput = h("input", { type: "text", placeholder: "file name", spellcheck: "false" });
  const roots = h("div", { class: "fs-roots" });
  const list = h("ul", { class: "fs-list" });
  const filterLabel = accept.filter(Boolean).length ? `Showing ${accept.filter(Boolean).join(", ")} files` : "";

  async function load(path) {
    try {
      const res = await api.get(`/api/fs/list?path=${encodeURIComponent(path || "")}&accept=${encodeURIComponent(accept.join(","))}`);
      current = res;
      lastDir = res.path;
      localStorage.setItem("renode-web-ui-lastdir", lastDir);
      pathInput.value = res.path;
      roots.replaceChildren(...res.roots.map((r) => h("button", { class: "small", onclick: () => load(r) }, r)));
      list.replaceChildren(
        ...(res.parent ? [h("li", { class: "dir", ondblclick: () => load(res.parent), onclick: () => load(res.parent) }, "..")] : []),
        ...res.entries.filter((e) => e.dir || !directory).map((e) => {
          const li = h("li", { class: e.dir ? "dir" : "file", title: e.path }, e.name);
          li.onclick = () => {
            if (e.dir) return load(e.path);
            list.querySelectorAll(".selected").forEach((x) => x.classList.remove("selected"));
            li.classList.add("selected");
            selected = e.path;
            nameInput.value = e.name;
          };
          li.ondblclick = () => { if (!e.dir) okBtnClick(); };
          return li;
        }));
    } catch (err) { toast(err.message, "error"); }
  }
  pathInput.onkeydown = (e) => { if (e.key === "Enter") load(pathInput.value); };

  const join = (dir, name) => (/[\\/]$/.test(dir) ? dir + name : dir + current.sep + name);
  let okBtnClick;
  const body = h("div", {},
    roots,
    h("div", { class: "row", style: { marginTop: "8px" } }, pathInput, h("button", { onclick: () => load(pathInput.value) }, "Go")),
    list,
    save ? h("div", { class: "row", style: { marginTop: "8px" } }, nameInput) : null,
    filterLabel ? h("div", { class: "muted small-text", style: { marginTop: "6px" } }, filterLabel) : null);
  const promise = modal({
    title, body, okLabel: directory ? "Select this folder" : save ? "Save" : "Open",
    onOk: () => {
      if (directory) return current?.path;
      if (save) {
        if (!nameInput.value.trim()) { toast("Enter a file name"); return undefined; }
        return join(current.path, nameInput.value.trim());
      }
      if (!selected) { toast("Select a file"); return undefined; }
      return selected;
    },
  });
  okBtnClick = () => document.querySelector(".modal-foot button.primary")?.click();
  const start = initial ? initial.replace(/[\\/][^\\/]*$/, "") : lastDir;
  await load(start);
  if (save && initial) nameInput.value = initial.split(/[\\/]/).pop();
  return promise;
}

// -- widgets -----------------------------------------------------------------------

function fileWidget(fc) {
  const inp = h("input", { type: "text", value: fc.value ?? "", placeholder: fc.ui.placeholder || "path", spellcheck: "false" });
  inp.oninput = () => fc.set(inp.value);
  const btn = h("button", {
    class: "small",
    onclick: async () => {
      const p = await pickPath({ title: fc.schema.title || "Select", accept: fc.ui.accept || [], save: !!fc.ui.save,
        directory: !!fc.ui.directory, initial: inp.value });
      if (p) { inp.value = p; fc.set(p); }
    },
  }, "Browse…");
  return h("div", { class: "row" }, inp, btn);
}
registerWidget("file", fileWidget);

// list[str] of files: the list editor renders each item with the "file" widget
registerWidget("files", (fc) => renderEditor({ ...fc, ui: { ...fc.ui, widget: undefined, item_widget: "file" } }));

registerWidget("code", (fc) => {
  const ta = h("textarea", { class: "code-input", rows: fc.ui.rows || 4, spellcheck: "false" });
  ta.value = fc.value ?? "";
  ta.oninput = () => fc.set(ta.value);
  ta.onkeydown = (e) => {
    if (e.key === "Tab") {
      e.preventDefault();
      const { selectionStart: a, selectionEnd: b } = ta;
      ta.setRangeText("    ", a, b, "end");
      fc.set(ta.value);
    }
  };
  return ta;
});

registerWidget("textarea", (fc) => {
  const ta = h("textarea", { rows: fc.ui.rows || 3 });
  ta.value = fc.value ?? "";
  ta.oninput = () => fc.set(ta.value);
  return ta;
});

const HEX = /^(0[xX][0-9a-fA-F_]+|[0-9][0-9_]*)$/;
registerWidget("hex", (fc) => {
  const inp = h("input", { type: "text", value: fc.value ?? "", placeholder: fc.ui.placeholder || "0x…", spellcheck: "false" });
  const check = () => inp.classList.toggle("invalid", inp.value.trim() !== "" && !HEX.test(inp.value.trim()));
  inp.oninput = () => { check(); fc.set(fc.schema.nullable && inp.value.trim() === "" ? null : inp.value.trim()); };
  check();
  return inp;
});

// Text box with completion from the detected platform peripherals (see app.js).
registerWidget("peripheral", (fc) => {
  const kind = fc.ui.kind || "any";
  const inp = h("input", { type: "text", value: fc.value ?? "", list: `periph-${kind}`, spellcheck: "false", placeholder: fc.ui.placeholder || "sysbus.…" });
  inp.oninput = () => fc.set(inp.value);
  return inp;
});

registerWidget("password", (fc) => {
  const inp = h("input", { type: "password", value: fc.value ?? "" });
  inp.oninput = () => fc.set(inp.value);
  return inp;
});
