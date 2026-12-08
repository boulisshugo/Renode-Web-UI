// "Run" tab: start/stop Renode, Monitor console, UART terminals and the log.

import { api, live } from "./api.js";
import { h, toast } from "./dom.js";
import { TextTerminal } from "./terminal.js";

const LEVEL = /\[(NOISY|DEBUG|INFO|WARNING|ERROR)\]/i;

export class RunPanel {
  constructor(app) {
    this.app = app;
    this.status = { state: "idle", streams: [] };
    this.connected = {};
    this.terminals = new Map(); // channel -> TextTerminal
    this.activeStream = null;
    this.logFilter = "";

    this.monitor = new TextTerminal({
      placeholder: "Monitor command (e.g. sysbus.cpu PC, pause, help)…",
      history: true,
      onSubmit: (cmd) => {
        if (!cmd.trim()) return;
        live.send({ type: "command", data: cmd });
      },
    });
    this.log = new TextTerminal({});
    this.streamTabs = h("div", { class: "panel-tabs" });
    this.streamBody = h("div", { class: "term", style: { display: "flex" } });
    this.message = h("div", { class: "run-message hidden" });
    this.pill = h("span", { class: "pill" }, "idle");
    this.buttons = {
      run: h("button", { class: "primary", onclick: () => this.start() }, "Run"),
      stop: h("button", { onclick: () => this.stop() }, "Stop"),
      pause: h("button", { onclick: () => this.cmd("pause") }, "Pause"),
      resume: h("button", { onclick: () => this.cmd("start") }, "Resume"),
      reset: h("button", { onclick: () => this.cmd("machine Reset") }, "Reset"),
      step: h("button", { title: "Pause first. Executes one instruction.", onclick: () => this.cmd("sysbus.cpu Step") }, "Step"),
      periphs: h("button", { onclick: () => this.app.detectPeripherals() }, "List peripherals"),
    };
    this.info = h("span", { class: "muted small-text" });

    const logFilterInput = h("input", { type: "text", placeholder: "filter log…", style: { width: "180px" } });
    logFilterInput.oninput = () => { this.logFilter = logFilterInput.value.toLowerCase(); };

    this.el = h("div", {},
      h("h2", {}, "Run"),
      h("p", { class: "section-desc" }, "Generates the script, starts Renode headless and connects to its Monitor. Socket UARTs appear as terminals."),
      h("div", { class: "run-toolbar" }, this.pill, ...Object.values(this.buttons), this.info),
      this.message,
      h("div", { class: "run-grid" },
        h("div", { class: "panel" }, this.streamTabs, this.streamBody),
        h("div", { class: "panel" },
          h("div", { class: "panel-tabs" }, h("button", { class: "active" }, "Monitor"), h("span", { style: { flex: 1 } })),
          this.monitor.el)));
    this.logTab = { label: "Log", channel: "log", term: this.log, extra: logFilterInput };

    live.on("status", (d) => this.onStatus(d));
    live.on("monitor", (text) => this.monitor.write(text));
    live.on("monitor_cmd", (cmd) => this.monitor.writeLine(`» ${cmd}`, "cmd-echo"));
    live.on("log", (line) => {
      if (this.logFilter && !line.toLowerCase().includes(this.logFilter)) return;
      const m = LEVEL.exec(line);
      this.log.writeLine(line, `log-line ${m ? "l-" + m[1].toLowerCase() : ""}`);
    });
    live.on("*", (data, msg) => {
      if (msg.channel.startsWith("uart:")) this.terminalFor(msg.channel).write(data);
    });
    this.renderStreams();
  }

  /** The terminal of a UART channel (created on first use). */
  terminalFor(channel) {
    if (!this.terminals.has(channel)) {
      this.terminals.set(channel, new TextTerminal({
        lineEndings: true,
        placeholder: "Type and press Enter to send to the UART…",
        onSubmit: (text) => live.send({ type: "send", channel, data: text }),
      }));
    }
    return this.terminals.get(channel);
  }

  renderStreams() {
    const streams = (this.status.streams || []).map((s) => ({ label: s.label, channel: s.channel, term: this.terminalFor(s.channel) }));
    const tabs = [...streams, this.logTab];
    if (!this.activeStream || !tabs.some((t) => t.channel === this.activeStream)) this.activeStream = tabs[0].channel;
    this.streamTabs.replaceChildren(...tabs.map((t) => h("button", {
      class: t.channel === this.activeStream ? "active" : "",
      onclick: () => { this.activeStream = t.channel; this.renderStreams(); },
    }, t.channel.startsWith("uart:") ? h("span", { class: `dot ${this.connected[t.channel] ? "on" : ""}` }) : null, t.label)),
    h("span", { style: { flex: 1 } }), ...(this.activeStream === "log" ? [this.logTab.extra] : []));
    const active = tabs.find((t) => t.channel === this.activeStream);
    this.streamBody.replaceChildren(active.term.el);
  }

  onStatus(d) {
    if (d.stream) { this.connected[d.stream] = d.connected; this.renderStreams(); return; }
    const prevStreams = JSON.stringify(this.status.streams || []);
    this.status = d;
    if (d.state === "starting") { this.log.clear(); this.monitor.clear(); this.terminals.forEach((t) => t.clear()); }
    this.pill.textContent = d.state.replace("_", " ");
    this.pill.className = `pill ${d.state}`;
    const running = ["starting", "running", "script_error"].includes(d.state);
    this.buttons.run.disabled = running;
    for (const k of ["stop", "pause", "resume", "reset", "step"]) this.buttons[k].disabled = !running;
    this.info.textContent = d.pid ? `pid ${d.pid} · ${d.script || ""}` : "";
    const showMsg = d.message && ["failed", "script_error", "exited"].includes(d.state);
    this.message.textContent = showMsg ? d.message : "";
    this.message.classList.toggle("hidden", !showMsg);
    if (JSON.stringify(d.streams || []) !== prevStreams) {
      if (d.streams?.length && this.activeStream === "log") this.activeStream = d.streams[0].channel;
      this.renderStreams();
    }
    this.app.onRunStatus(d);
  }

  async start() {
    try {
      this.app.showTab("run");
      await api.post("/api/run/start", { project: this.app.project, project_path: this.app.projectPath });
    } catch (e) { toast(e.message, "error"); }
  }

  async stop() {
    try { await api.post("/api/run/stop"); } catch (e) { toast(e.message, "error"); }
  }

  async cmd(command) {
    try {
      const r = await api.post("/api/run/command", { command });
      if (!r.ok) toast(r.output || `'${command}' failed`, "error");
    } catch (e) { toast(e.message, "error"); }
  }
}
