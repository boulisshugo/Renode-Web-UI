// Minimal DOM helpers (no framework on purpose: nothing to build or install).

/** h("div", {class: "x", onclick: fn}, child1, "text", ...) */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (k === "style" && typeof v === "object") Object.assign(el.style, v);
    else if (k in el && typeof v !== "string") el[k] = v;
    else if (k === "value") el.value = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children.flat()) {
    if (c === null || c === undefined || c === false) continue;
    el.append(c instanceof Node ? c : document.createTextNode(String(c)));
  }
  return el;
}

export function escapeHtml(s) {
  return s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
}

let toastTimer;
export function toast(message, kind = "") {
  const el = document.getElementById("toast");
  el.textContent = message;
  el.className = `toast ${kind}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.add("hidden"), kind === "error" ? 7000 : 2500);
}

export function debounce(fn, ms) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}

/** Simple modal; resolves with what `onOk` returns, or null when cancelled. */
export function modal({ title, body, okLabel = "OK", onOk, extraFoot = [] }) {
  return new Promise((resolve) => {
    const close = (v) => { backdrop.remove(); document.removeEventListener("keydown", onKey); resolve(v); };
    const ok = h("button", { class: "primary", onclick: async () => { const v = await onOk(); if (v !== undefined) close(v); } }, okLabel);
    const backdrop = h("div", { class: "modal-backdrop", onclick: (e) => { if (e.target === backdrop) close(null); } },
      h("div", { class: "modal" },
        h("div", { class: "modal-head" }, h("h3", {}, title)),
        h("div", { class: "modal-body" }, body),
        h("div", { class: "modal-foot" }, ...extraFoot, h("span", { style: { flex: 1 } }), h("button", { onclick: () => close(null) }, "Cancel"), ok)));
    const onKey = (e) => { if (e.key === "Escape") close(null); };
    document.addEventListener("keydown", onKey);
    document.body.append(backdrop);
  });
}
