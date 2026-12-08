"""GDB server."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..core.resc import Statement
from ..core.section import ImportContext, Phase, Section, WriteContext


class DebugConfig(BaseModel):
    enabled: bool = Field(False, title="Start GDB server")
    port: int = Field(3333, title="Port", ge=1, le=65535)
    start_on_connect: bool = Field(
        False,
        title="Start simulation when GDB connects",
        description="Usually combined with 'Start automatically' off in Simulation, so the CPU waits for the debugger.",
    )


class DebugSection(Section[DebugConfig]):
    id = "debug"
    title = "Debug"
    description = "Expose a GDB remote target, e.g. arm-none-eabi-gdb app.elf -ex \"target remote :3333\"."
    order = 70
    model = DebugConfig

    def emit(self, cfg: DebugConfig, ctx: WriteContext) -> None:
        if cfg.enabled:
            extra = " true" if cfg.start_on_connect else ""
            ctx.add(Phase.DEBUG, f"machine StartGdbServer {cfg.port}{extra}")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        if stmt.matches("machine", "StartGdbServer") and len(stmt) in (3, 4):
            cfg: DebugConfig = ctx.model(self)
            port = ctx.value(stmt, 2)
            if port is None or not port.value.isdigit():
                return False
            cfg.enabled = True
            cfg.port = int(port.value)
            cfg.start_on_connect = len(stmt) == 4 and stmt.word(3).lower() == "true"
            ctx.advance(Phase.DEBUG)
            return True
        return False
