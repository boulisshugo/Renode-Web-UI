// Application shell: tabs, project state, live preview, file actions, extensions.

import { api, live } from "./api.js";
import { debounce, h, toast } from "./dom.js";
import { renderObject, registerWidget } from "./form.js";
import { highlightResc } from "./highlight.js";
import { RunPanel } from "./run.js";
import { pickPath } from "./widgets.js";

const DRAFT_KEY = "renode-web-ui-draft";

class App {
  constructor() {
    this.meta = null;
    this.project = null;
    this.projectPath = null;
    this.dirty = false;
    this.currentTab = null;
    this.issues = [];
    this.scriptText = "";
    this.peripherals = [];
    this.customTabs = []; // registered by extensions: {id, title, render(container, app)}
    this.changeListeners = [];
    this.$ = (id) => document.getElementById(id);
  }

  async init() {
    try {
      this.meta = await api.get("/api/meta");
    } catch (e) {
      document.body.replaceChildren(h("div", { style: { padding: "40px" } },
        h("h2", {}, "Cannot reach the backend"),
        h("p", {}, e.status === 401 ? "Open the link printed in the console (it contains the access token)." : e.message)));
      return;
    }
    const draft = localStorage.getItem(DRAFT_KEY);
    if (draft) {
      const d = JSON.parse(draft);
      this.project = d.project;
      this.projectPath = d.path;
      this.dirty = d.dirty;
    } else {
      this.project = await api.get("/api/project/default");
    }
    // a configuration given on the command line / dropped on the .exe
    const initial = await api.get("/api/project/initial").catch(() => ({}));
    if (initial.project && (!this.dirty || confirm(
      `Open ${initial.path || initial.imported_from}?\nThe unsaved changes of "${this.project.name}" will be lost.`))) {
      this.project = initial.project;
      this.projectPath = initial.path;
      this.dirty = !!initial.imported_from;
      this.saveDraft();
    }
    if (initial.error) setTimeout(() => toast(initial.error, "error"), 0);
    this.run = new RunPanel(this);
    live.connect();
    await this.loadExtensions();
    this.bindTopbar();
    this.renderTabs();
    this.showTab(this.meta.sections[0].id);
    this.refreshHeader();
    this.refreshRenodeInfo();
    this.refreshPreview();
    for (const err of this.meta.plugin_errors) toast(`Plugin error: ${err}`, "error");
    window.addEventListener("beforeunload", (e) => { if (this.dirty) e.preventDefault(); });
  }

  // -- extensions ----------------------------------------------------------------------
  async loadExtensions() {
    const ext = {
      registerWidget,
      registerTab: (tab) => this.customTabs.push(tab),
      api, live, h, toast,
      app: this,
      onProjectChange: (fn) => this.changeListeners.push(fn),
    };
    for (const s of this.meta.sections) {
      if (!s.ui_script) continue;
      try {
        const mod = await import(s.ui_script);
        await mod.default?.(ext);
      } catch (e) {
        toast(`UI script of '${s.id}' failed: ${e.message}`, "error");
      }
    }
  }

  // -- tabs ------------------------------------------------------------------------------
  tabList() {
    return [
      ...this.meta.sections.map((s) => ({ id: s.id, title: s.title, section: s })),
      { separator: true },
      ...this.customTabs.map((t) => ({ ...t, custom: true })),
      { id: "script", title: "Script (.resc)" },
      { id: "run", title: "Run" },
      { id: "settings", title: "Settings" },
    ];
  }

  renderTabs() {
    const counts = {};
    for (const i of this.issues) {
      counts[i.section] ??= { error: 0, warning: 0 };
      counts[i.section][i.severity]++;
    }
    this.$("tabs").replaceChildren(...this.tabList().map((t) => {
      if (t.separator) return h("li", { class: "separator" });
      const c = counts[t.id];
      const badge = c && (c.error || c.warning)
        ? h("span", { class: `badge ${c.error ? "error" : ""}`, title: `${c.error} errors, ${c.warning} warnings` }, c.error || c.warning)
        : null;
      return h("li", { class: t.id === this.currentTab ? "active" : "", "data-tab": t.id, onclick: () => this.showTab(t.id) }, t.title, badge);
    }));
  }

  showTab(id) {
    this.currentTab = id;
    const tab = this.tabList().find((t) => t.id === id);
    const main = this.$("main");
    main.scrollTop = 0;
    const layout = document.querySelector(".layout");
    const previewHidden = localStorage.getItem("renode-web-ui-preview") === "hidden";
    layout.classList.toggle("no-preview", previewHidden || ["run", "script", "settings"].includes(id));
    if (tab.section) main.replaceChildren(this.renderSection(tab.section));
    else if (tab.custom) { const box = h("div"); main.replaceChildren(box); tab.render(box, this); }
    else if (id === "run") main.replaceChildren(this.run.el);
    else if (id === "script") main.replaceChildren(this.renderScriptTab());
    else if (id === "settings") this.renderSettings(main);
    this.renderTabs();
  }

  renderSection(section) {
    const data = (this.project.sections[section.id] ??= structuredClone(section.default));
    return h("div", {},
      h("h2", {}, section.title),
      section.description ? h("p", { class: "section-desc" }, section.description) : null,
      renderObject(section.schema, section.schema, data, () => this.changed(), { app: this }, section.id));
  }

  // -- project state -------------------------------------------------------------------
  changed() {
    this.dirty = true;
    this.saveDraft();
    this.refreshHeader();
    this.refreshPreviewSoon();
    this.changeListeners.forEach((fn) => fn(this.project));
  }

  saveDraft() {
    localStorage.setItem(DRAFT_KEY, JSON.stringify({ project: this.project, path: this.projectPath, dirty: this.dirty }));
  }

  setProject(project, path, dirty = false) {
    this.project = project;
    this.projectPath = path;
    this.dirty = dirty;
    this.saveDraft();
    this.refreshHeader();
    this.showTab(this.currentTab && this.tabList().some((t) => t.id === this.currentTab) ? this.currentTab : this.meta.sections[0].id);
    this.refreshPreview();
  }

  refreshHeader() {
    const name = this.$("project-name");
    if (document.activeElement !== name) name.value = this.project.name || "";
    this.$("project-path").textContent = (this.projectPath || "unsaved project") + (this.dirty ? " •" : "");
    document.title = `${this.project.name || "Renode"}${this.dirty ? " •" : ""} — Renode Web UI`;
  }

  refreshPreviewSoon = debounce(() => this.refreshPreview(), 250);

  async refreshPreview() {
    try {
      const res = await api.post("/api/resc/generate", { project: this.project });
      this.scriptText = res.text;
      this.issues = res.issues;
    } catch (e) {
      this.scriptText = `# ${e.message}`;
      const errs = e.detail?.errors || {};
      this.issues = Object.entries(errs).map(([section, list]) => ({
        section, severity: "error",
        message: Array.isArray(list) ? list.map((x) => `${(x.loc || []).join(".")}: ${x.msg}`).join("; ") : String(list),
      }));
    }
    this.$("preview-text").innerHTML = highlightResc(this.scriptText);
    this.$("issues").replaceChildren(...this.issues.map((i) =>
      h("li", { class: i.severity, onclick: () => this.showTab(i.section) }, h("b", {}, i.section), ": ", i.message)));
    this.renderTabs();
    const scriptPre = document.querySelector("#script-full");
    if (scriptPre) scriptPre.innerHTML = highlightResc(this.scriptText);
  }

  // -- top bar ---------------------------------------------------------------------------
  bindTopbar() {
    const actions = {
      new: () => this.newProject(),
      open: () => this.openProject(),
      recent: (e) => this.showRecent(e.currentTarget),
      save: () => this.saveProject(false),
      "save-as": () => this.saveProject(true),
      settings: () => this.showTab("settings"),
    };
    document.querySelectorAll("[data-action]").forEach((b) => { b.onclick = actions[b.dataset.action]; });
    this.$("project-name").oninput = (e) => { this.project.name = e.target.value; this.changed(); };
    this.$("quick-run").onclick = () => this.run.start();
    this.$("quick-stop").onclick = () => this.run.stop();
    this.$("detect-periphs").onclick = () => this.detectPeripherals();
    this.$("toggle-preview").onclick = () => {
      localStorage.setItem("renode-web-ui-preview", "hidden");
      document.querySelector(".layout").classList.add("no-preview");
      toast("Preview hidden. The Script tab still shows it; re-enable it in Settings.");
    };
    document.addEventListener("keydown", (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); this.saveProject(false); }
    });
  }

  confirmDiscard() {
    return !this.dirty || confirm("Discard unsaved changes?");
  }

  async newProject() {
    if (!this.confirmDiscard()) return;
    this.setProject(await api.get("/api/project/default"), null);
  }

  async openProject(path = null) {
    if (!this.confirmDiscard()) return;
    path = path || await pickPath({ title: "Open a configuration (.renode.json) or a Renode script (.resc)",
      accept: [".json", ".resc"], initial: this.projectPath || "" });
    if (!path) return;
    try {
      const res = await api.post("/api/project/open", { path });
      this.setProject(res.project, res.path, !!res.imported_from);
      if (res.imported_from) toast(`Imported ${res.imported_from}. Unrecognized commands were kept in Snippets.`);
    } catch (e) { toast(e.message, "error"); }
  }

  async showRecent(anchor) {
    if (this.closeMenu) { this.closeMenu(); return; } // a second click on "Recent" closes it
    let items = [];
    try { items = (await api.get("/api/project/recent")).items; } catch (e) { toast(e.message, "error"); return; }
    const menu = h("div", { class: "menu" });
    const close = () => {
      this.closeMenu = null;
      menu.remove();
      document.removeEventListener("mousedown", outside);
      document.removeEventListener("keydown", onKey);
    };
    const outside = (e) => { if (!menu.contains(e.target) && e.target !== anchor) close(); };
    const onKey = (e) => { if (e.key === "Escape") close(); };
    const fill = (list) => menu.replaceChildren(...(list.length ? list.map((it) =>
      h("div", {
        class: `menu-item${it.exists ? "" : " missing"}`,
        title: it.exists ? it.path : `${it.path} (not found)`,
        onclick: () => { close(); if (it.exists) this.openProject(it.path); else toast(`${it.path} not found`, "error"); },
      },
      h("span", { class: "name" }, it.name),
      h("span", { class: "path" }, it.path),
      h("button", {
        class: "remove", title: "Remove from the list",
        onclick: async (e) => {
          e.stopPropagation();
          fill((await api.post("/api/project/recent/remove", { path: it.path })).items);
        },
      }, "×"))) : [h("div", { class: "menu-empty" }, "No recent configurations yet. Save or open one.")]));
    fill(items);
    const r = anchor.getBoundingClientRect();
    menu.style.top = `${r.bottom + 4}px`;
    menu.style.maxWidth = `${Math.min(560, window.innerWidth - 16)}px`;
    document.body.append(menu);
    menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - menu.offsetWidth - 8))}px`;
    document.addEventListener("mousedown", outside);
    document.addEventListener("keydown", onKey);
    this.closeMenu = close;
  }

  async saveProject(saveAs) {
    let path = this.projectPath;
    if (saveAs || !path) {
      path = await pickPath({ title: "Save the configuration", accept: [".json"], save: true,
        initial: path || `${(this.project.name || "simulation").replace(/[^\w-]+/g, "_")}.renode.json` });
      if (!path) return;
    }
    try {
      const res = await api.post("/api/project/save", { path, project: this.project, export_resc: true });
      this.projectPath = res.path;
      this.dirty = false;
      this.saveDraft();
      this.refreshHeader();
      toast(`Saved ${res.path}${res.resc ? `\nScript: ${res.resc}` : ""}`);
    } catch (e) { toast(e.message, "error"); }
  }

  // -- script tab -------------------------------------------------------------------------
  renderScriptTab() {
    const pre = h("pre", { class: "code", id: "script-full", style: { minHeight: "60vh", borderRadius: "6px" } });
    pre.innerHTML = highlightResc(this.scriptText);
    const paste = h("textarea", { class: "code-input", rows: 8, placeholder: "…or paste a .resc script here" });
    return h("div", {},
      h("h2", {}, "Script"),
      h("p", { class: "section-desc" }, "The generated .resc. It is also written next to the project when you save."),
      h("div", { class: "run-toolbar" },
        h("button", { onclick: async () => { await navigator.clipboard.writeText(this.scriptText); toast("Copied"); } }, "Copy"),
        h("button", { onclick: () => this.exportResc() }, "Export .resc…"),
        h("button", { onclick: () => this.openProject() }, "Import .resc file…")),
      pre,
      h("h3", {}, "Import from text"),
      paste,
      h("div", { class: "list-actions" }, h("button", {
        onclick: async () => {
          if (!paste.value.trim() || !this.confirmDiscard()) return;
          try {
            const res = await api.post("/api/resc/import", { text: paste.value, name: this.project.name || "imported" });
            this.setProject(res.project, null, true);
            toast("Imported. Unrecognized commands were kept in Snippets.");
          } catch (e) { toast(e.message, "error"); }
        },
      }, "Import")));
  }

  async exportResc() {
    const path = await pickPath({ title: "Export .resc", accept: [".resc"], save: true,
      initial: `${(this.project.name || "simulation").replace(/[^\w-]+/g, "_")}.resc` });
    if (!path) return;
    try {
      const res = await api.post("/api/resc/export", { path, project: this.project });
      toast(`Exported ${res.path}`);
    } catch (e) { toast(e.message, "error"); }
  }

  // -- settings ---------------------------------------------------------------------------
  async renderSettings(main) {
    const res = await api.get("/api/settings");
    const data = res.settings;
    const previewCb = h("input", { type: "checkbox", checked: localStorage.getItem("renode-web-ui-preview") !== "hidden",
      onchange: (e) => localStorage.setItem("renode-web-ui-preview", e.target.checked ? "shown" : "hidden") });
    main.replaceChildren(h("div", {},
      h("h2", {}, "Settings"),
      h("p", { class: "section-desc" }, `Stored in ${res.file || "memory"}. Detected Renode: ${res.detected_renode || "not found"}.`),
      renderObject(res.schema, res.schema, data, () => {}, { app: this }, "settings"),
      h("div", { class: "field checkbox" }, previewCb, h("label", { class: "title" }, "Show the .resc preview next to the forms")),
      h("div", { class: "run-toolbar" }, h("button", {
        class: "primary",
        onclick: async () => {
          try {
            await api.put("/api/settings", data);
            toast("Settings saved");
            this.refreshRenodeInfo();
            this.$("brand-logo").src = `/branding/logo?v=${Date.now()}`; // pick up a new header logo
          } catch (e) { toast(e.message, "error"); }
        },
      }, "Save settings"))));
  }

  async refreshRenodeInfo() {
    try {
      const s = await api.get("/api/settings");
      this.$("renode-info").textContent = s.detected_renode ? `Renode: ${s.detected_renode}` : "Renode not found — set it in Settings.";
    } catch { /* ignore */ }
  }

  // -- peripherals -------------------------------------------------------------------------
  async detectPeripherals() {
    const btn = this.$("detect-periphs");
    btn.disabled = true;
    this.$("periph-info").textContent = "Asking Renode…";
    try {
      const res = await api.post("/api/platform/peripherals", { project: this.project, project_path: this.projectPath });
      this.setPeripherals(res.peripherals);
      toast(`${res.peripherals.length} peripherals found`);
    } catch (e) {
      this.$("periph-info").textContent = "Detection failed.";
      toast(e.message, "error");
    } finally { btn.disabled = false; }
  }

  setPeripherals(list) {
    this.peripherals = list;
    const kinds = new Set(["any", ...list.map((p) => p.kind)]);
    const holder = this.$("peripheral-lists");
    holder.replaceChildren(...[...kinds, "uart", "cpu", "ethernet"].map((k) => h("datalist", { id: `periph-${k}` },
      ...list.filter((p) => k === "any" || p.kind === k).map((p) => h("option", { value: p.path }, `${p.type}`)))));
    const byKind = {};
    list.forEach((p) => { byKind[p.kind] = (byKind[p.kind] || 0) + 1; });
    this.$("periph-info").textContent = `${list.length} peripherals: ` +
      Object.entries(byKind).map(([k, n]) => `${n} ${k}`).join(", ");
  }

  onRunStatus(d) {
    const pill = this.$("run-pill");
    pill.textContent = d.state.replace("_", " ");
    pill.className = `pill ${d.state}`;
    const running = ["starting", "running", "script_error"].includes(d.state);
    this.$("quick-run").disabled = running;
    this.$("quick-stop").disabled = !running;
  }
}

const app = new App();
window.renodeWebUi = app; // handy in the browser console
app.init();
