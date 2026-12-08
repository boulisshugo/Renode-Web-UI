// Frontend part of the led_panel example plugin.
// A ui_script is an ES module whose default export receives the extension API:
//   registerWidget(name, fn), registerTab({id, title, render(container, app)}),
//   api (REST helpers), live (websocket channels), h (DOM helper), toast, app,
//   onProjectChange(fn)

export default function setup({ registerWidget, registerTab, api, h, app }) {
  // 1) a custom widget, used by the "color" field of the Python model
  registerWidget("color", (fc) => {
    const inp = h("input", { type: "color", value: fc.value || "#36c95f", style: { width: "60px", padding: "0" } });
    inp.oninput = () => fc.set(inp.value);
    return inp;
  });

  // 2) a custom tab
  registerTab({
    id: "leds",
    title: "LEDs",
    render(container) {
      const cfg = app.project.sections.led_panel || { leds: [], poll_ms: 300 };
      const lamps = cfg.leds.map((led) => {
        const dot = h("div", { style: { width: "34px", height: "34px", borderRadius: "50%", background: "#333",
          border: "2px solid #555", transition: "background .1s" } });
        return { led, dot, el: h("div", { style: { textAlign: "center" } }, dot, h("div", { class: "muted" }, led.label)) };
      });
      container.append(
        h("h2", {}, "LEDs"),
        h("p", { class: "section-desc" }, cfg.leds.length
          ? "Polled with '<led> State' through the Monitor while the simulation runs."
          : "Add LEDs in the 'LED panel' tab."),
        h("div", { style: { display: "flex", gap: "24px" } }, ...lamps.map((l) => l.el)));

      const timer = setInterval(async () => {
        if (!container.isConnected) return clearInterval(timer); // tab closed
        if (!["running"].includes(app.run.status.state)) return;
        for (const l of lamps) {
          try {
            const r = await api.post("/api/run/command", { command: `${l.led.peripheral} State` });
            const on = /true/i.test(r.output);
            l.dot.style.background = on ? l.led.color : "#333";
          } catch { /* not running */ }
        }
      }, cfg.poll_ms || 300);
    },
  });
}
