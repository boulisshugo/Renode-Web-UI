// Generic form renderer: builds an editor for any value from its JSON schema
// (as produced by pydantic). Sections therefore need no frontend code.
//
// Widget lookup for a field, in order:
//   1. schema.ui.widget (set in Python with ui("name")) -> registered widget
//   2. the field's type: enum -> select, boolean -> checkbox, number, string,
//      array (list editor), object (nested fieldset)
// Register more widgets with registerWidget(name, fn); fn receives a FieldContext
// and returns an HTMLElement.

import { h } from "./dom.js";

const widgets = new Map();

/** @typedef {{schema:object, value:any, set:(v:any)=>void, ui:object, root:object, ctx:object, path:string}} FieldContext */
export function registerWidget(name, fn) { widgets.set(name, fn); }
export function getWidget(name) { return widgets.get(name); }

/** Resolve $ref / allOf / Optional (anyOf with null) into one flat schema. */
export function deref(schema, root) {
  let s = schema || {};
  for (let guard = 0; guard < 10; guard++) {
    if (s.$ref) {
      const name = s.$ref.split("/").pop();
      const { $ref, ...rest } = s;
      s = { ...(root.$defs || {})[name], ...rest };
    } else if (Array.isArray(s.allOf) && s.allOf.length === 1) {
      const { allOf, ...rest } = s;
      s = { ...allOf[0], ...rest };
    } else if (Array.isArray(s.anyOf)) {
      const nonNull = s.anyOf.filter((x) => x.type !== "null");
      if (nonNull.length === 1) {
        const { anyOf, ...rest } = s;
        s = { ...nonNull[0], ...rest, nullable: nonNull.length !== s.anyOf.length };
      } else break;
    } else break;
  }
  return s;
}

/** Default value for a schema (used when the user adds a list item). */
export function defaultFor(schema, root) {
  const s = deref(schema, root);
  if (s.default !== undefined) return structuredClone(s.default);
  if (s.nullable) return null;
  if (s.enum) return s.enum[0];
  if (s.const !== undefined) return s.const;
  switch (s.type) {
    case "object": {
      const o = {};
      for (const [k, p] of Object.entries(s.properties || {})) o[k] = defaultFor(p, root);
      return o;
    }
    case "array": return [];
    case "boolean": return false;
    case "integer": case "number": return 0;
    default: return "";
  }
}

/** Render all properties of an object schema into `container`. */
export function renderObject(schema, root, obj, onChange, ctx, path = "") {
  const s = deref(schema, root);
  const frag = document.createDocumentFragment();
  for (const [key, prop] of Object.entries(s.properties || {})) {
    if (obj[key] === undefined) obj[key] = defaultFor(prop, root);
    frag.append(renderField({
      schema: prop, root, ctx, path: path ? `${path}.${key}` : key,
      value: obj[key],
      set: (v) => { obj[key] = v; onChange(); },
      onChange,
    }));
  }
  return frag;
}

/** A labelled field (label + editor + help text). */
export function renderField(fc) {
  const s = deref(fc.schema, fc.root);
  const ui = s.ui || {};
  const editor = renderEditor({ ...fc, schema: s, ui });
  const title = s.title || fc.path.split(".").pop();
  if (s.type === "boolean" && !ui.widget) {
    return h("div", { class: "field checkbox" }, editor,
      h("div", {}, h("label", { class: "title", for: editor.id }, title), s.description ? h("div", { class: "help" }, s.description) : null));
  }
  if ((s.type === "object" && !ui.widget)) {
    return h("fieldset", {}, h("legend", {}, title), s.description ? h("div", { class: "help" }, s.description) : null, editor);
  }
  return h("div", { class: "field" },
    h("label", { class: "title" }, title),
    editor,
    s.description ? h("div", { class: "help" }, s.description) : null);
}

let uid = 0;

/** Only the editor, no label (used in table cells). */
export function renderEditor(fc) {
  const s = deref(fc.schema, fc.root);
  const ui = fc.ui || s.ui || {};
  fc = { ...fc, schema: s, ui };
  if (ui.widget && widgets.has(ui.widget)) return widgets.get(ui.widget)(fc);

  if (s.enum) {
    const sel = h("select", {}, ...s.enum.map((v) => h("option", { value: JSON.stringify(v), selected: v === fc.value }, String(v))));
    if (s.nullable) sel.prepend(h("option", { value: "null", selected: fc.value == null }, "—"));
    sel.onchange = () => fc.set(JSON.parse(sel.value));
    return sel;
  }
  switch (s.type) {
    case "boolean": {
      const cb = h("input", { type: "checkbox", id: `f${++uid}`, checked: !!fc.value });
      cb.onchange = () => fc.set(cb.checked);
      return cb;
    }
    case "integer":
    case "number": {
      const inp = h("input", { type: "number", value: fc.value ?? "", min: s.minimum, max: s.maximum,
        step: s.type === "integer" ? 1 : "any", placeholder: ui.placeholder || (s.nullable ? "default" : "") });
      inp.oninput = () => {
        if (inp.value === "") return fc.set(s.nullable ? null : 0);
        const v = s.type === "integer" ? parseInt(inp.value, 10) : parseFloat(inp.value);
        if (!Number.isNaN(v)) fc.set(v);
      };
      return inp;
    }
    case "array": return renderList(fc);
    case "object": {
      const box = h("div");
      box.append(renderObject(s, fc.root, fc.value || {}, fc.onChange || (() => fc.set(fc.value)), fc.ctx, fc.path));
      return box;
    }
    default: {
      const inp = h("input", { type: "text", value: fc.value ?? "", placeholder: ui.placeholder || "", spellcheck: "false" });
      inp.oninput = () => fc.set(s.nullable && inp.value === "" ? null : inp.value);
      return inp;
    }
  }
}

// -- lists --------------------------------------------------------------------------

function renderList(fc) {
  const items = deref(fc.schema.items || {}, fc.root);
  if (!Array.isArray(fc.value)) fc.set((fc.value = []));
  const arr = fc.value;
  const wrap = h("div", { class: "list-wrap" });
  const changed = () => { (fc.onChange || (() => fc.set(arr)))(); };
  const rerender = () => { wrap.replaceChildren(build()); changed(); };

  const moveBtns = (i) => [
    h("button", { class: "icon small", title: "Move up", disabled: i === 0, onclick: () => { [arr[i - 1], arr[i]] = [arr[i], arr[i - 1]]; rerender(); } }, "↑"),
    h("button", { class: "icon small", title: "Move down", disabled: i === arr.length - 1, onclick: () => { [arr[i + 1], arr[i]] = [arr[i], arr[i + 1]]; rerender(); } }, "↓"),
    h("button", { class: "icon small danger", title: "Remove", onclick: () => { arr.splice(i, 1); rerender(); } }, "✕"),
  ];
  const addBtn = (label) => h("div", { class: "list-actions" },
    h("button", { class: "small", onclick: () => { arr.push(defaultFor(items, fc.root)); rerender(); } }, label));

  function build() {
    const frag = document.createDocumentFragment();
    if (items.type !== "object") {
      // list of scalars (e.g. list[str]); ui.item_widget picks the widget for each item
      const itemUi = { ...fc.ui, widget: fc.ui.item_widget };
      const list = h("div", { class: "list" });
      arr.forEach((v, i) => {
        const ed = renderEditor({ ...fc, schema: items, ui: itemUi, value: v, set: (nv) => { arr[i] = nv; changed(); }, onChange: changed, path: `${fc.path}.${i}` });
        list.append(h("div", { class: "row" }, ed, ...moveBtns(i)));
      });
      if (!arr.length) list.append(h("div", { class: "list-empty" }, "Empty."));
      frag.append(list, addBtn("+ Add"));
      return frag;
    }
    const columns = fc.ui.columns;
    frag.append(columns ? buildTable(columns) : buildCards(), addBtn(`+ Add ${singular(fc.schema.title || items.title || "item")}`));
    return frag;
  }

  function buildTable(columns) {
    const props = items.properties || {};
    const others = Object.keys(props).filter((k) => !columns.includes(k));
    const table = h("table", { class: "table" },
      h("thead", {}, h("tr", {}, ...columns.map((c) => h("th", {}, deref(props[c], fc.root).title || c)), h("th"))));
    const body = h("tbody");
    arr.forEach((item, i) => {
      const tr = h("tr");
      for (const c of columns) {
        tr.append(h("td", {}, renderEditor({ schema: props[c], root: fc.root, ctx: fc.ctx, path: `${fc.path}.${i}.${c}`,
          value: item[c], set: (v) => { item[c] = v; changed(); }, onChange: changed })));
      }
      const details = h("tr", { class: "details hidden" }, h("td", { colspan: columns.length + 1 }));
      if (others.length) {
        const sub = { type: "object", properties: Object.fromEntries(others.map((k) => [k, props[k]])) };
        details.firstChild.append(renderObject(sub, fc.root, item, changed, fc.ctx, `${fc.path}.${i}`));
      }
      tr.append(h("td", { class: "actions-cell" },
        others.length ? h("button", { class: "icon small", title: "More options", onclick: () => details.classList.toggle("hidden") }, "⋯") : null,
        ...moveBtns(i)));
      body.append(tr);
      if (others.length) body.append(details);
    });
    table.append(body);
    if (!arr.length) return h("div", {}, table, h("div", { class: "list-empty" }, "Empty."));
    return table;
  }

  function buildCards() {
    const list = h("div", { class: "list" });
    arr.forEach((item, i) => {
      const titleEl = h("span", { class: "card-title" });
      const card = h("div", { class: "card" });
      const refreshTitle = () => {
        titleEl.textContent = item.description || item.name || item.target || item.peripheral || item.address || `#${i + 1}`;
        card.classList.toggle("disabled", item.enabled === false);
      };
      const onItemChange = () => { refreshTitle(); changed(); };
      const body = h("div", { class: "card-body" });
      body.append(renderObject(items, fc.root, item, onItemChange, fc.ctx, `${fc.path}.${i}`));
      card.append(h("div", { class: "card-head" }, titleEl, ...moveBtns(i)), body);
      refreshTitle();
      list.append(card);
    });
    if (!arr.length) list.append(h("div", { class: "list-empty" }, "None yet."));
    return list;
  }

  wrap.append(build());
  return wrap;
}

function singular(title) {
  const t = title.replace(/\s*\(.*\)\s*$/, "").trim();
  if (/ies$/i.test(t)) return t.slice(0, -3) + "y";
  return t.replace(/s$/i, "").toLowerCase();
}
