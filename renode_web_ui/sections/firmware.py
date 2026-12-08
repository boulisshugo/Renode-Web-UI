"""Firmware images: ``LoadELF`` / ``LoadHEX`` / ``LoadBinary``, PC and vector table."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..core.resc import Statement, hex_literal, is_int_literal, parse_statements, path_literal
from ..core.section import ImportContext, Phase, Section, WriteContext
from ._ui import ui

LOADERS = {"elf": "LoadELF", "hex": "LoadHEX", "bin": "LoadBinary"}
KIND_BY_LOADER = {v.lower(): k for k, v in LOADERS.items()}


class FirmwareImage(BaseModel):
    kind: Literal["elf", "hex", "bin"] = Field("elf", title="Format")
    path: str = Field(
        "",
        title="File",
        json_schema_extra=ui("file", accept=[".elf", ".hex", ".ihex", ".bin", ".axf", ".out"]),
    )
    address: str | None = Field(
        None,
        title="Load address",
        description="Required for raw .bin images, e.g. 0x08000000.",
        json_schema_extra=ui("hex", placeholder="0x08000000"),
    )


class FirmwareConfig(BaseModel):
    images: list[FirmwareImage] = Field(
        default_factory=list,
        title="Images",
        description="Loaded in order (e.g. a bootloader then the application).",
        json_schema_extra=ui(columns=["kind", "path", "address"]),
    )
    cpu: str = Field(
        "sysbus.cpu",
        title="CPU",
        description="CPU used for the PC / vector table settings below.",
        json_schema_extra=ui("peripheral", kind="cpu"),
    )
    vector_table_offset: str | None = Field(
        None,
        title="Vector table offset (Cortex-M)",
        description="Needed for HEX/BIN images on Cortex-M so SP/PC are read from the vector table on reset.",
        json_schema_extra=ui("hex", placeholder="0x08000000"),
    )
    entry_pc: str | None = Field(
        None,
        title="Set PC",
        description="Force the program counter after loading (LoadELF already sets it from the entry point).",
        json_schema_extra=ui("hex", placeholder="0x08000000"),
    )
    reload_on_reset: bool = Field(
        True,
        title="Reload on reset",
        description="Wrap the loading commands in 'macro reset' (Renode convention) so 'machine Reset' reloads the firmware.",
    )


class FirmwareSection(Section[FirmwareConfig]):
    id = "firmware"
    title = "Firmware"
    description = "Images loaded into the machine's memory."
    order = 20
    model = FirmwareConfig

    def emit(self, cfg: FirmwareConfig, ctx: WriteContext) -> None:
        body: list[str] = []
        for i, img in enumerate(cfg.images):
            if not img.path.strip():
                continue
            var = ctx.var(f"fw{i}", path_literal(ctx.path(img.path)))
            cmd = f"sysbus {LOADERS[img.kind]} {var}"
            if img.kind == "bin":
                cmd += f" {_hex_or_raw(img.address or '0')}"
            body.append(cmd)
        if cfg.vector_table_offset:
            body.append(f"{cfg.cpu} VectorTableOffset {_hex_or_raw(cfg.vector_table_offset)}")
        if cfg.entry_pc:
            body.append(f"{cfg.cpu} PC {_hex_or_raw(cfg.entry_pc)}")
        if not body:
            return
        if cfg.reload_on_reset:
            inner = "\n".join("    " + b for b in body)
            ctx.add(Phase.FIRMWARE, f'macro reset\n"""\n{inner}\n"""')
            ctx.add(Phase.FIRMWARE, "runMacro $reset")
        else:
            for b in body:
                ctx.add(Phase.FIRMWARE, b)

    def validate(self, cfg: FirmwareConfig, ctx: WriteContext) -> None:
        if not any(img.path.strip() for img in cfg.images):
            ctx.warn("No firmware image selected.")
        for img in cfg.images:
            if img.kind == "bin" and not (img.address or "").strip():
                ctx.error(f"Binary image '{img.path}' needs a load address.")
            for label, value in (("address", img.address),):
                if value and not is_int_literal(value):
                    ctx.error(f"Invalid {label} '{value}' for '{img.path}'.")
            ext = img.path.lower().rsplit(".", 1)[-1] if "." in img.path else ""
            if ext in ("hex", "ihex") and img.kind != "hex" or ext == "elf" and img.kind != "elf":
                ctx.warn(f"'{img.path}' looks like a .{ext} file but is loaded as {img.kind}.")
        for label, value in (("vector table offset", cfg.vector_table_offset), ("PC", cfg.entry_pc)):
            if value and not is_int_literal(value):
                ctx.error(f"Invalid {label} '{value}'.")
        if any(img.kind == "hex" for img in cfg.images) and not cfg.vector_table_offset:
            ctx.warn("HEX image on Cortex-M: you probably need a vector table offset.")

    # -- import ---------------------------------------------------------------------
    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: FirmwareConfig = ctx.model(self)
        scratch = ctx.scratch(self)
        if stmt.matches("macro", "reset") and len(stmt) == 3:
            body = ctx.value(stmt, 2)
            if body is None or body.kind != "string":
                return False
            try:
                inner = parse_statements(body.value)
            except ValueError:
                return False
            snapshot = cfg.model_copy(deep=True)
            if inner and all(self._apply(s, ctx, cfg) for s in inner):
                cfg.reload_on_reset = True
                scratch["macro"] = True
                ctx.advance(Phase.FIRMWARE)
                return True
            ctx.models[self.id] = snapshot  # roll back partial changes
            return False
        if stmt.matches("runMacro") and len(stmt) == 2 and stmt.tokens[1].raw == "$reset":
            if scratch.get("macro"):
                return True
            return False
        if self._apply(stmt, ctx, cfg):
            if not scratch.get("macro"):
                cfg.reload_on_reset = False
            ctx.advance(Phase.FIRMWARE)
            return True
        return False

    def _apply(self, stmt: Statement, ctx: ImportContext, cfg: FirmwareConfig) -> bool:
        if len(stmt) >= 3 and stmt.word(0).lower() == "sysbus":
            kind = KIND_BY_LOADER.get(stmt.word(1).lower())
            if kind is None:
                return False
            path = ctx.value(stmt, 2)
            if path is None:
                return False
            address = None
            if kind == "bin":
                if len(stmt) < 4:
                    return False
                address = ctx.value(stmt, 3).value  # type: ignore[union-attr]
            elif len(stmt) > 3:
                return False  # extra loader options: keep as snippet
            cfg.images.append(FirmwareImage(kind=kind, path=path.value, address=address))
            return True
        if len(stmt) == 3 and stmt.word(1).lower() in ("vectortableoffset", "pc"):
            target = stmt.word(0)
            value = ctx.value(stmt, 2)
            if value is None or not is_int_literal(value.value):
                return False
            if target == "cpu":
                target = "sysbus.cpu"
            cfg.cpu = target
            if stmt.word(1).lower() == "pc":
                cfg.entry_pc = hex_literal(value.value)
            else:
                cfg.vector_table_offset = hex_literal(value.value)
            return True
        return False


def _hex_or_raw(value: str) -> str:
    return hex_literal(value) if is_int_literal(value) else value
