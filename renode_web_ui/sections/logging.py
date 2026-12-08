"""Logging and tracing: log level, log file, per-peripheral levels, MMIO access logs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..core.resc import Statement, path_literal
from ..core.section import ImportContext, Phase, Section, WriteContext
from ._ui import ui

# Renode levels: -1 Noisy, 0 Debug, 1 Info, 2 Warning, 3 Error
Level = Literal[-1, 0, 1, 2, 3]
LEVEL_HELP = "-1 Noisy, 0 Debug, 1 Info, 2 Warning, 3 Error"


class PeripheralLevel(BaseModel):
    peripheral: str = Field("sysbus.uart0", title="Peripheral", json_schema_extra=ui("peripheral", kind="any"))
    level: Level = Field(-1, title="Level", description=LEVEL_HELP)


class LoggingConfig(BaseModel):
    level: Level = Field(2, title="Global log level", description=LEVEL_HELP)
    log_file: str = Field(
        "",
        title="Log file",
        description="When empty, the GUI still logs to a file in its workspace while running so the Run tab can show it.",
        json_schema_extra=ui("file", save=True),
    )
    flush_each_write: bool = Field(
        True,
        title="Flush after each write",
        description="Adds 'true' to logFile so the Run tab shows log lines immediately.",
    )
    peripheral_levels: list[PeripheralLevel] = Field(
        default_factory=list,
        title="Per-peripheral log levels",
        json_schema_extra=ui(columns=["peripheral", "level"]),
    )
    access_logging: list[str] = Field(
        default_factory=list,
        title="Log peripheral accesses",
        description="Log every read/write the firmware does to these peripherals (sysbus LogPeripheralAccess).",
        json_schema_extra=ui(item_widget="peripheral", kind="any"),
    )


class LoggingSection(Section[LoggingConfig]):
    id = "logging"
    title = "Logging"
    description = "What Renode logs and where. Peripheral access logging is the quickest way to see what firmware does to a device."
    order = 50
    model = LoggingConfig

    def emit(self, cfg: LoggingConfig, ctx: WriteContext) -> None:
        log_file = cfg.log_file.strip() or (ctx.runtime.default_log_file if ctx.runtime else None)
        if log_file:
            flush = " true" if cfg.flush_each_write else ""
            ctx.add(Phase.LOGGING, f"logFile {path_literal(log_file)}{flush}")
        ctx.add(Phase.LOGGING, f"logLevel {cfg.level}")
        for pl in cfg.peripheral_levels:
            ctx.add(Phase.LOGGING, f"logLevel {pl.level} {pl.peripheral}")
        for p in cfg.access_logging:
            if p.strip():
                ctx.add(Phase.LOGGING, f"sysbus LogPeripheralAccess {p.strip()}")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: LoggingConfig = ctx.model(self)
        if stmt.matches("logFile") and len(stmt) in (2, 3):
            tok = ctx.value(stmt, 1)
            if tok is None:
                return False
            cfg.log_file = tok.value
            cfg.flush_each_write = len(stmt) == 3 and stmt.word(2).lower() == "true"
            return True
        if stmt.matches("logLevel") and len(stmt) in (2, 3):
            lvl = stmt.word(1)
            try:
                level = int(lvl)
            except ValueError:
                return False
            if level not in (-1, 0, 1, 2, 3):
                return False
            if len(stmt) == 2:
                cfg.level = level  # type: ignore[assignment]
            else:
                cfg.peripheral_levels.append(PeripheralLevel(peripheral=stmt.word(2), level=level))  # type: ignore[arg-type]
            return True
        if stmt.matches("sysbus", "LogPeripheralAccess") and len(stmt) in (3, 4):
            if len(stmt) == 4 and stmt.word(3).lower() != "true":
                return False
            cfg.access_logging.append(stmt.word(2))
            return True
        return False
