// Tiny syntax highlighter for .resc text (comments, strings, @paths, $vars, commands).

import { escapeHtml } from "./dom.js";

const TOKEN = /("""[\s\S]*?"""|"(?:[^"\\\n]|\\.)*")|(#[^\n]*)|(@"[^"]*"|@[^\s#]+)|(\$[A-Za-z_][\w.]*)|(\b0x[0-9a-fA-F]+\b|\b\d+\b)|(^[ \t]*[A-Za-z_][\w.]*)/gm;

export function highlightResc(text) {
  let out = "";
  let last = 0;
  for (const m of text.matchAll(TOKEN)) {
    out += escapeHtml(text.slice(last, m.index));
    const [all, str, comment, path, v, num, cmd] = m;
    const cls = str ? "hl-string" : comment ? "hl-comment" : path ? "hl-path" : v ? "hl-var" : num ? "hl-num" : cmd ? "hl-cmd" : "";
    out += cls ? `<span class="${cls}">${escapeHtml(all)}</span>` : escapeHtml(all);
    last = m.index + all.length;
  }
  return out + escapeHtml(text.slice(last));
}
