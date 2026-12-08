"""Communication interfaces: how each UART is exposed to the host."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from ..core.resc import Statement, path_literal, quote
from ..core.section import ImportContext, Phase, Section, StreamSpec, WriteContext
from ._ui import ui

Backend = Literal["socket", "analyzer", "file"]


class UartInterface(BaseModel):
    peripheral: str = Field(
        "sysbus.uart0",
        title="UART",
        json_schema_extra=ui("peripheral", kind="uart"),
    )
    backend: Backend = Field(
        "socket",
        title="Expose as",
        description=(
            "socket: raw TCP server, shown as a terminal in the Run tab and reachable by any tool "
            "(PuTTY 'Raw', Python...). analyzer: Renode window (only when Renode runs with its GUI). "
            "file: write the output to a file."
        ),
    )
    port: int | None = Field(
        None,
        title="TCP port",
        ge=1,
        le=65535,
        description="For 'socket'. Leave empty to pick one automatically (from 4321).",
    )
    path: str = Field("", title="Output file", description="For 'file'.", json_schema_extra=ui("file"))
    telnet: bool = Field(
        False,
        title="Telnet negotiation",
        description="Only for interactive telnet clients; keep off for programs.",
    )


class InterfacesConfig(BaseModel):
    uarts: list[UartInterface] = Field(
        default_factory=list,
        title="UARTs",
        json_schema_extra=ui(columns=["peripheral", "backend", "port", "path"]),
    )
    base_port: int = Field(4321, title="First automatic port", ge=1024, le=65000)


def terminal_name(peripheral: str) -> str:
    return "term_" + re.sub(r"\W", "_", peripheral.split(".")[-1])


def resolved_ports(cfg: InterfacesConfig) -> list[int | None]:
    """Explicit ports, and automatic ones for sockets without a port."""
    used = {u.port for u in cfg.uarts if u.backend == "socket" and u.port}
    nxt = cfg.base_port
    out: list[int | None] = []
    for u in cfg.uarts:
        if u.backend != "socket":
            out.append(None)
        elif u.port:
            out.append(u.port)
        else:
            while nxt in used:
                nxt += 1
            used.add(nxt)
            out.append(nxt)
    return out


class InterfacesSection(Section[InterfacesConfig]):
    id = "interfaces"
    title = "Interfaces"
    description = "Connect UARTs to the host: TCP sockets (default, works on Windows), Renode analyzer windows or files."
    order = 30
    model = InterfacesConfig

    def emit(self, cfg: InterfacesConfig, ctx: WriteContext) -> None:
        for u, port in zip(cfg.uarts, resolved_ports(cfg)):
            if u.backend == "socket":
                name = terminal_name(u.peripheral)
                telnet = "true" if u.telnet else "false"
                ctx.add(
                    Phase.INTERFACES,
                    f"emulation CreateServerSocketTerminal {port} {quote(name)} {telnet}",
                )
                ctx.add(Phase.INTERFACES, f"connector Connect {u.peripheral} {name}")
            elif u.backend == "analyzer":
                ctx.add(Phase.INTERFACES, f"showAnalyzer {u.peripheral}")
            elif u.backend == "file" and u.path.strip():
                ctx.add(Phase.INTERFACES, f"{u.peripheral} CreateFileBackend {path_literal(u.path)} true")

    def validate(self, cfg: InterfacesConfig, ctx: WriteContext) -> None:
        seen: dict[int, str] = {}
        periphs: set[str] = set()
        for u, port in zip(cfg.uarts, resolved_ports(cfg)):
            if u.peripheral in periphs:
                ctx.error(f"{u.peripheral} is configured twice.")
            periphs.add(u.peripheral)
            if port is not None:
                if port in seen:
                    ctx.error(f"Port {port} is used by both {seen[port]} and {u.peripheral}.")
                seen[port] = u.peripheral
            if u.backend == "file" and not u.path.strip():
                ctx.error(f"{u.peripheral}: choose an output file.")
            if u.backend == "analyzer":
                ctx.warn(
                    f"{u.peripheral}: analyzer windows are not visible when Renode runs headless "
                    "from this GUI; use 'socket' to see the output in the Run tab."
                )
        gdb = ctx.section("debug")
        if gdb is not None and getattr(gdb, "enabled", False) and getattr(gdb, "port", None) in seen:
            ctx.error(f"Port {gdb.port} is used by both GDB and {seen[gdb.port]}.")  # type: ignore[attr-defined]

    def streams(self, cfg: InterfacesConfig, ctx: WriteContext) -> list[StreamSpec]:
        return [
            StreamSpec(channel=f"uart:{terminal_name(u.peripheral)}", port=port, label=u.peripheral)
            for u, port in zip(cfg.uarts, resolved_ports(cfg))
            if u.backend == "socket" and port and not u.telnet
        ]

    # -- import ---------------------------------------------------------------------
    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: InterfacesConfig = ctx.model(self)
        terms = ctx.scratch(self).setdefault("terminals", {})
        if stmt.matches("emulation", "CreateServerSocketTerminal") and len(stmt) >= 4:
            port = ctx.value(stmt, 2)
            name = ctx.value(stmt, 3)
            telnet = ctx.value(stmt, 4)
            if port is None or name is None or not port.value.isdigit():
                return False
            terms[name.value] = {
                "port": int(port.value),
                "telnet": telnet is None or telnet.value.lower() != "false",
                "stmt": stmt,
                "phase": ctx.phase,
            }
            return True
        if stmt.matches("connector", "Connect") and len(stmt) == 4:
            periph, name = ctx.value(stmt, 2), ctx.value(stmt, 3)
            if periph is None or name is None or name.value not in terms or terms[name.value].get("used"):
                return False
            t = terms[name.value]
            t["used"] = True
            cfg.uarts.append(
                UartInterface(peripheral=periph.value, backend="socket", port=t["port"], telnet=t["telnet"])
            )
            ctx.advance(Phase.INTERFACES)
            return True
        if stmt.matches("showAnalyzer") and len(stmt) == 2:
            cfg.uarts.append(UartInterface(peripheral=stmt.word(1), backend="analyzer"))
            ctx.advance(Phase.INTERFACES)
            return True
        if stmt.matches(None, "CreateFileBackend") and len(stmt) >= 3:
            path = ctx.value(stmt, 2)
            if path is None:
                return False
            cfg.uarts.append(UartInterface(peripheral=stmt.word(0), backend="file", path=path.value))
            ctx.advance(Phase.INTERFACES)
            return True
        return False

    def finish_import(self, ctx: ImportContext) -> None:
        # a terminal created but never connected (or connected to something that
        # is not a UART) is kept verbatim
        for t in ctx.scratch(self).get("terminals", {}).values():
            if not t.get("used"):
                ctx.leave_unclaimed(t["stmt"], t["phase"])
