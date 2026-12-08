// Thin client for the backend REST + WebSocket API.

const params = new URLSearchParams(location.search);
if (params.get("token")) {
  sessionStorage.setItem("renode-web-ui-token", params.get("token"));
  history.replaceState(null, "", location.pathname); // keep the token out of the address bar
}
export const token = sessionStorage.getItem("renode-web-ui-token") || "";

export class ApiError extends Error {
  constructor(message, status, detail) {
    super(message);
    this.status = status;
    this.detail = detail;
  }
}

async function request(method, url, body) {
  const res = await fetch(url, {
    method,
    headers: { "Content-Type": "application/json", "X-Token": token },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    const d = data && data.detail;
    let msg = typeof d === "string" ? d : (d && d.message) || res.statusText;
    if (d && Array.isArray(d.details)) msg += "\n" + d.details.map((x) => x.message || x).join("\n");
    else if (d && typeof d.details === "string") msg += "\n" + d.details;
    throw new ApiError(msg, res.status, d);
  }
  return data;
}

export const api = {
  get: (url) => request("GET", url),
  post: (url, body) => request("POST", url, body ?? {}),
  put: (url, body) => request("PUT", url, body),
};

/** One shared WebSocket, re-connected automatically. Listeners subscribe per channel
 *  ("monitor", "log", "status", "uart:<name>", or "*" for everything). */
class LiveSocket {
  constructor() {
    this.listeners = new Map();
    this.ws = null;
    this.queue = [];
  }
  connect() {
    const proto = location.protocol === "https:" ? "wss" : "ws";
    this.ws = new WebSocket(`${proto}://${location.host}/ws?token=${encodeURIComponent(token)}`);
    this.ws.onmessage = (ev) => {
      const msg = JSON.parse(ev.data);
      for (const key of [msg.channel, "*"]) (this.listeners.get(key) || []).forEach((fn) => fn(msg.data, msg));
    };
    this.ws.onopen = () => { this.queue.splice(0).forEach((m) => this.ws.send(m)); this.emitLocal("socket", true); };
    this.ws.onclose = () => { this.emitLocal("socket", false); setTimeout(() => this.connect(), 1500); };
  }
  emitLocal(channel, data) { (this.listeners.get(channel) || []).forEach((fn) => fn(data, { channel, data })); }
  on(channel, fn) {
    if (!this.listeners.has(channel)) this.listeners.set(channel, []);
    this.listeners.get(channel).push(fn);
    return () => this.listeners.set(channel, this.listeners.get(channel).filter((f) => f !== fn));
  }
  send(obj) {
    const m = JSON.stringify(obj);
    if (this.ws && this.ws.readyState === WebSocket.OPEN) this.ws.send(m);
    else this.queue.push(m);
  }
}
export const live = new LiveSocket();
