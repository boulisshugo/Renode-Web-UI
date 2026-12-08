#!/usr/bin/env python3
"""A tiny stand-in for Renode, for tests and for working on the UI without Renode.

It accepts the same command-line flags as Renode, serves a telnet-like Monitor on
``--port``, understands a handful of commands (``mach create``, ``include``,
``CreateServerSocketTerminal``, ``connector Connect``, ``logFile``, ``start``,
``pause``, ``peripherals``, ``quit``) and accepts everything else silently.
Connected socket terminals print a banner and a counter once started, and echo
what they receive in upper case.

Point Settings -> "Renode executable" at this file to try the GUI.
It is NOT a simulator.
"""

from __future__ import annotations

import argparse
import re
import shlex
import socket
import sys
import threading
import time
from pathlib import Path

IAC_NEGOTIATION = bytes([255, 251, 1, 255, 251, 3])  # WILL ECHO, WILL SGA

HELP = """Renode (fake) v0.0
  -P, --port            Listen for Monitor commands on the specified port.
  -p, --plain           Remove steering codes from output.
  --disable-gui         Disable the GUI.
  --hide-log            Do not show the log.
"""

PERIPHERALS = """Available peripherals:
  sysbus (SystemBus)
  │
  ├── cpu (CortexM)
  │     Slot: 0
  │
  ├── nvic (NVIC)
  │     <0xE000E000, 0xE000EFFF>
  │
  ├── usart1 (STM32_UART)
  │     <0x40011000, 0x400113FF>
  │
  ├── usart2 (STM32_UART)
  │     <0x40004400, 0x400047FF>
  │
  ├── uart4 (STM32_UART)
  │     <0x40004C00, 0x40004FFF>
  │
  └── gpioPortA (STM32F4GPIOPort)
        <0x40020000, 0x400203FF>
        │
        └── led (LED)
              GPIO: 12
"""


class FakeRenode:
    def __init__(self) -> None:
        self.machine = "monitor"
        self.running = False
        self.terminals: dict[str, dict] = {}
        self.log_file: Path | None = None
        self.quit = threading.Event()
        self.vars: dict[str, str] = {}

    def log(self, text: str) -> None:
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(f"{time.strftime('%H:%M:%S')}.000 [INFO] {self.machine}: {text}\n")

    # -- commands ---------------------------------------------------------------------
    def run_script(self, path: Path) -> str:
        out = []
        lines = path.read_text(encoding="utf-8").splitlines()
        i = 0
        while i < len(lines):
            line = lines[i].strip()
            i += 1
            if not line or line.startswith("#"):
                continue
            # skip multi-line strings (macro bodies, hooks)
            if line.count('"""') == 1:
                while i < len(lines) and '"""' not in lines[i]:
                    i += 1
                i += 1
            m = re.match(r"^\$(\w+)\s*(\??=)\s*(.+)$", line)
            if m:
                name, op, value = m.groups()
                if op == "=" or name not in self.vars:
                    self.vars[name] = value.strip().strip('"')
                continue
            res = self.execute(line)
            if res:
                out.append(res)
            if "error" in res.lower():
                break
        return "\n".join(out)

    def execute(self, line: str) -> str:
        try:
            words = shlex.split(line, posix=True)
        except ValueError:
            words = line.split()
        if not words:
            return ""
        words = [self.vars.get(w[1:], w) if w.startswith("$") else w for w in words]
        cmd = words[0]
        if cmd == "fail":
            return "There was an error executing command 'fail'"
        if cmd == "mach" and len(words) > 2 and words[1] == "create":
            self.machine = words[2]
            return ""
        if cmd == "include" and len(words) > 1:
            p = Path(words[1].lstrip("@"))
            if p.suffix == ".resc":
                if not p.exists():
                    return f"There was an error executing command: could not find file '{p}'"
                return self.run_script(p)
            return ""
        if cmd == "emulation" and len(words) > 3 and words[1] == "CreateServerSocketTerminal":
            port, name = int(words[2]), words[3]
            self.terminals[name] = {"port": port, "conns": []}
            threading.Thread(target=self.serve_terminal, args=(name,), daemon=True).start()
            return ""
        if cmd == "logFile" and len(words) > 1:
            self.log_file = Path(words[1].lstrip("@"))
            self.log_file.parent.mkdir(parents=True, exist_ok=True)
            self.log("log file opened")
            return ""
        if cmd == "start":
            self.running = True
            self.log("Starting emulation...")
            return "Starting emulation..."
        if cmd == "pause":
            self.running = False
            self.log("Pausing emulation...")
            return "Pausing emulation..."
        if cmd == "peripherals":
            return PERIPHERALS
        if cmd == "quit":
            self.quit.set()
            return ""
        if cmd == "help":
            return "Available commands: (fake) start pause peripherals quit include"
        self.log(f"executed: {line}")
        return ""

    # -- servers ----------------------------------------------------------------------
    def serve_terminal(self, name: str) -> None:
        term = self.terminals[name]
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", term["port"]))
        srv.listen(5)
        while not self.quit.is_set():
            conn, _ = srv.accept()
            threading.Thread(target=self.terminal_conn, args=(name, conn), daemon=True).start()

    def terminal_conn(self, name: str, conn: socket.socket) -> None:
        def writer() -> None:
            n = 0
            while not self.running and not self.quit.is_set():
                time.sleep(0.05)
            try:
                conn.sendall(f"*** Booting fake firmware on {name} ***\r\n".encode())
                while not self.quit.is_set():
                    if self.running:
                        n += 1
                        conn.sendall(f"[{name}] tick {n}\r\n".encode())
                    time.sleep(1.0)
            except OSError:
                pass

        threading.Thread(target=writer, daemon=True).start()
        try:
            while True:
                data = conn.recv(1024)
                if not data:
                    break
                conn.sendall(data.upper())
        except OSError:
            pass

    def serve_monitor(self, port: int) -> None:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind(("127.0.0.1", port))
        srv.listen(5)
        srv.settimeout(0.2)
        while not self.quit.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            threading.Thread(target=self.monitor_conn, args=(conn,), daemon=True).start()
        time.sleep(0.2)

    def monitor_conn(self, conn: socket.socket) -> None:
        conn.sendall(IAC_NEGOTIATION + b"Renode (fake), version 0.0\r\n\r\n")
        conn.sendall(f"({self.machine}) ".encode())
        buf = b""
        try:
            while not self.quit.is_set():
                data = conn.recv(1024)
                if not data:
                    break
                conn.sendall(data)  # echo, like the real Monitor
                buf += data
                while b"\r" in buf or b"\n" in buf:
                    idx = min(i for i in (buf.find(b"\r"), buf.find(b"\n")) if i != -1)
                    line, buf = buf[:idx], buf[idx + 1 :]
                    out = self.execute(line.decode("utf-8", "replace").strip())
                    if out:
                        conn.sendall(("\r\n" + out.replace("\n", "\r\n")).encode())
                    conn.sendall(f"\r\n({self.machine}) ".encode())
                    if self.quit.is_set():
                        conn.close()
                        return
        except OSError:
            pass


def main() -> int:
    ap = argparse.ArgumentParser(add_help=False)
    ap.add_argument("-P", "--port", type=int)
    ap.add_argument("--help", action="store_true")
    ap.add_argument("-v", "--version", action="store_true")
    ap.add_argument("script", nargs="?")
    args, _unknown = ap.parse_known_args()
    if args.help or args.version:
        print(HELP)
        return 0
    if not args.port:
        print("fake renode: only --port mode is supported", file=sys.stderr)
        return 2
    fake = FakeRenode()
    print(f"fake renode: monitor on port {args.port}", flush=True)
    fake.serve_monitor(args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
