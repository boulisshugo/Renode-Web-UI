// A light text terminal: output pane + input line. Good enough for UART consoles
// and the Monitor; swap for xterm.js here if you need full VT100 support.

import { h } from "./dom.js";

const ANSI = /\x1b\[[0-9;?]*[ -/]*[@-~]/g;
const MAX_CHARS = 400_000;

export class TextTerminal {
  /**
   * @param {object} opts
   * @param {(text:string)=>void} opts.onSubmit   called with the typed line
   * @param {boolean} opts.lineEndings  show a CR/LF selector (UARTs)
   * @param {string} opts.placeholder
   * @param {boolean} opts.history  up/down arrow history (Monitor)
   */
  constructor({ onSubmit, lineEndings = false, placeholder = "", history = false } = {}) {
    this.out = h("pre", { class: "term-out" });
    this.input = h("input", { type: "text", placeholder, spellcheck: "false", autocomplete: "off" });
    this.eol = lineEndings
      ? h("select", { title: "Line ending sent after the text" },
        ...[["\r", "CR"], ["\n", "LF"], ["\r\n", "CR+LF"], ["", "none"]].map(([v, l]) => h("option", { value: v }, l)))
      : null;
    this.history = [];
    this.hpos = 0;
    this.pendingCR = false;
    const send = () => {
      const text = this.input.value;
      if (history && text.trim()) { this.history.push(text); this.hpos = this.history.length; }
      this.input.value = "";
      onSubmit?.(this.eol ? text + this.eol.value : text);
    };
    this.input.onkeydown = (e) => {
      if (e.key === "Enter") send();
      else if (history && e.key === "ArrowUp" && this.hpos > 0) { this.input.value = this.history[--this.hpos]; e.preventDefault(); }
      else if (history && e.key === "ArrowDown") { this.hpos = Math.min(this.history.length, this.hpos + 1); this.input.value = this.history[this.hpos] || ""; }
    };
    this.el = h("div", { class: "term" }, this.out,
      onSubmit ? h("div", { class: "term-in" }, this.input, this.eol, h("button", { class: "small", onclick: send }, "Send"),
        h("button", { class: "small", title: "Clear", onclick: () => this.clear() }, "Clear")) : null);
  }

  /** Append raw text (handles \r\n, lone \r and ANSI colours by stripping them). */
  write(text) {
    let t = text.replace(ANSI, "").replace(/\r\n/g, "\n");
    t = t.replace(/\r(?!\n)/g, "\n");
    this.appendNode(document.createTextNode(t));
  }

  /** Append a line with a CSS class (log levels, echoed commands...). */
  writeLine(text, cls = "") {
    this.appendNode(h("span", { class: cls }, text.replace(ANSI, "") + "\n"));
  }

  appendNode(node) {
    const stick = this.out.scrollTop + this.out.clientHeight >= this.out.scrollHeight - 30;
    this.out.append(node);
    while (this.out.textContent.length > MAX_CHARS && this.out.firstChild) this.out.firstChild.remove();
    if (stick) this.out.scrollTop = this.out.scrollHeight;
  }

  clear() { this.out.replaceChildren(); }
  focus() { this.input.focus(); }
}
