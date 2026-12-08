"""Simulation options: timing and whether to start immediately."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..core.resc import Statement, quote
from ..core.section import ImportContext, Phase, Section, WriteContext
from ._ui import ui


class SimulationConfig(BaseModel):
    autostart: bool = Field(True, title="Start automatically", description="End the script with 'start'.")
    global_quantum: str = Field(
        "",
        title="Global quantum (s)",
        description="Synchronization quantum between CPUs/peripherals, e.g. 0.0001. Empty = Renode default.",
        json_schema_extra=ui(placeholder="0.0001"),
    )
    performance_mips: int | None = Field(
        None, title="CPU performance (MIPS)", ge=1, description="cpu PerformanceInMips. Empty = default."
    )
    cpu: str = Field("sysbus.cpu", title="CPU", json_schema_extra=ui("peripheral", kind="cpu"))


class SimulationSection(Section[SimulationConfig]):
    id = "simulation"
    title = "Simulation"
    description = "Virtual-time settings and automatic start."
    order = 80
    model = SimulationConfig

    def emit(self, cfg: SimulationConfig, ctx: WriteContext) -> None:
        if cfg.global_quantum.strip():
            ctx.add(Phase.CONFIG, f"emulation SetGlobalQuantum {quote(cfg.global_quantum.strip())}")
        if cfg.performance_mips:
            ctx.add(Phase.CONFIG, f"{cfg.cpu} PerformanceInMips {cfg.performance_mips}")
        if cfg.autostart:
            ctx.add(Phase.START, "start")

    def validate(self, cfg: SimulationConfig, ctx: WriteContext) -> None:
        if cfg.global_quantum.strip():
            try:
                float(cfg.global_quantum)
            except ValueError:
                ctx.error(f"Global quantum '{cfg.global_quantum}' is not a number.")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: SimulationConfig = ctx.model(self)
        scratch = ctx.scratch(self)
        if stmt.matches("start") and len(stmt) == 1:
            scratch["start"] = True
            ctx.advance(Phase.START)
            return True
        if stmt.matches("emulation", "SetGlobalQuantum") and len(stmt) == 3:
            cfg.global_quantum = stmt.tokens[2].value
            return True
        if stmt.matches(None, "PerformanceInMips") and len(stmt) == 3 and stmt.word(2).isdigit():
            cfg.cpu = "sysbus.cpu" if stmt.word(0) == "cpu" else stmt.word(0)
            cfg.performance_mips = int(stmt.word(2))
            return True
        return False

    def finish_import(self, ctx: ImportContext) -> None:
        ctx.model(self).autostart = bool(ctx.scratch(self).get("start"))
