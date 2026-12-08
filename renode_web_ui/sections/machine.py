"""Machine & platform: ``mach create``, custom C# peripherals and ``.repl`` files."""

from __future__ import annotations

from pydantic import BaseModel, Field

from ..core.resc import Statement, path_literal, quote
from ..core.section import ImportContext, Phase, Section, WriteContext
from ._ui import ui


class MachineConfig(BaseModel):
    name: str = Field("mcu", title="Machine name", description="Name given to 'mach create'.")
    platforms: list[str] = Field(
        default_factory=list,
        title="Platform descriptions (.repl)",
        description="Loaded in order; later files can add or override peripherals.",
        json_schema_extra=ui("files", accept=[".repl"]),
    )
    platform_inline: str = Field(
        "",
        title="Extra platform lines",
        description="Inline .repl text loaded after the files (LoadPlatformDescriptionFromString).",
        json_schema_extra=ui("code", language="repl", rows=6),
    )
    custom_peripherals: list[str] = Field(
        default_factory=list,
        title="Custom peripherals (.cs)",
        description="C# peripheral models compiled with 'include' before the platform is loaded.",
        json_schema_extra=ui("files", accept=[".cs"]),
    )


class MachineSection(Section[MachineConfig]):
    id = "machine"
    title = "Machine"
    description = "Create the machine and describe its hardware with .repl platform files."
    order = 10
    model = MachineConfig

    def emit(self, cfg: MachineConfig, ctx: WriteContext) -> None:
        for i, cs in enumerate(cfg.custom_peripherals):
            ctx.add(Phase.PRE_MACHINE, f"include {ctx.var(f'peripheral{i}', path_literal(ctx.path(cs)))}")
        name = ctx.var("name", quote(cfg.name or "mcu"))
        ctx.add(Phase.MACHINE, f"mach create {name}")
        for i, repl in enumerate(cfg.platforms):
            var = ctx.var("platform" if i == 0 else f"platform{i}", path_literal(ctx.path(repl)))
            ctx.add(Phase.PLATFORM, f"machine LoadPlatformDescription {var}")
        if cfg.platform_inline.strip():
            ctx.add(
                Phase.PLATFORM,
                f"machine LoadPlatformDescriptionFromString {quote(cfg.platform_inline.strip())}",
            )

    def validate(self, cfg: MachineConfig, ctx: WriteContext) -> None:
        if not cfg.platforms and not cfg.platform_inline.strip():
            ctx.error("No platform: add a .repl file or inline platform lines.")
        for p in cfg.platforms:
            if not p.strip():
                ctx.error("A platform entry is empty.")
            elif not p.lower().endswith(".repl"):
                ctx.warn(f"'{p}' does not end with .repl")
        if not cfg.name.strip():
            ctx.warn("Machine name is empty; 'mcu' will be used.")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: MachineConfig = ctx.model(self)
        if stmt.matches("mach", "create"):
            tok = ctx.value(stmt, 2)
            if tok is not None:
                cfg.name = tok.value
            ctx.advance(Phase.MACHINE)
            return True
        if stmt.matches("machine", "LoadPlatformDescription"):
            tok = ctx.value(stmt, 2)
            if tok is None:
                return False
            cfg.platforms.append(tok.value)
            ctx.advance(Phase.PLATFORM)
            return True
        if stmt.matches("machine", "LoadPlatformDescriptionFromString"):
            tok = ctx.value(stmt, 2)
            if tok is None:
                return False
            cfg.platform_inline = (cfg.platform_inline + "\n" + tok.value.strip()).strip()
            ctx.advance(Phase.PLATFORM)
            return True
        if stmt.matches("include") and len(stmt) == 2:
            tok = ctx.value(stmt, 1)
            if tok and tok.kind == "path" and tok.value.lower().endswith(".cs"):
                cfg.custom_peripherals.append(tok.value)
                return True
        return False
