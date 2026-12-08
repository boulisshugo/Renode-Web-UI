"""Hooks: Python executed by Renode when the CPU reaches an address, or on memory access."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from ..core.resc import Statement, hex_literal, is_int_literal, quote
from ..core.section import ImportContext, Phase, Section, WriteContext
from ._ui import ui

_SYMBOL_EXPR = re.compile(r'^\s*sysbus\s+GetSymbolAddress\s+"([^"]+)"\s*$', re.IGNORECASE)


class CpuHook(BaseModel):
    enabled: bool = Field(True, title="On")
    description: str = Field("", title="Description")
    target: str = Field(
        "main",
        title="Address or symbol",
        description="0x... address, or a symbol name from the loaded ELF (e.g. main, HardFault_Handler).",
    )
    cpu: str = Field("sysbus.cpu", title="CPU", json_schema_extra=ui("peripheral", kind="cpu"))
    code: str = Field(
        "self.DebugLog('reached ' + hex(self.PC.RawValue))",
        title="Python",
        description="Runs in Renode. 'self' is the CPU, 'addr' the hooked address. self.Pause() stops the CPU.",
        json_schema_extra=ui("code", language="python", rows=4),
    )


class Watchpoint(BaseModel):
    enabled: bool = Field(True, title="On")
    description: str = Field("", title="Description")
    address: str = Field("0x20000000", title="Address", json_schema_extra=ui("hex"))
    width: Literal["Byte", "Word", "DoubleWord", "QuadWord"] = Field("DoubleWord", title="Width")
    access: Literal["Read", "Write", "ReadAndWrite"] = Field("Write", title="Access")
    code: str = Field(
        "self.DebugLog('access at 0x%x: 0x%x' % (address, value))",
        title="Python",
        description="Runs in Renode with 'self', 'address', 'width' and 'value' defined.",
        json_schema_extra=ui("code", language="python", rows=4),
    )


class HooksConfig(BaseModel):
    cpu_hooks: list[CpuHook] = Field(default_factory=list, title="CPU hooks (cpu AddHook)")
    watchpoints: list[Watchpoint] = Field(default_factory=list, title="Memory watchpoints (sysbus AddWatchpointHook)")


def _target_expr(target: str) -> str:
    t = target.strip()
    if is_int_literal(t):
        return hex_literal(t)
    return f'`sysbus GetSymbolAddress "{t}"`'


class HooksSection(Section[HooksConfig]):
    id = "hooks"
    title = "Hooks"
    description = "Run Python inside Renode when the CPU reaches an address/symbol or when memory is accessed."
    order = 60
    model = HooksConfig

    def emit(self, cfg: HooksConfig, ctx: WriteContext) -> None:
        for h in cfg.cpu_hooks:
            if h.enabled and h.target.strip():
                ctx.add(
                    Phase.HOOKS,
                    f"{h.cpu} AddHook {_target_expr(h.target)} {quote(h.code.strip())}",
                    comment=h.description or None,
                )
        for w in cfg.watchpoints:
            if w.enabled:
                ctx.add(
                    Phase.HOOKS,
                    f"sysbus AddWatchpointHook {hex_literal(w.address)} {w.width} {w.access} {quote(w.code.strip())}",
                    comment=w.description or None,
                )

    def validate(self, cfg: HooksConfig, ctx: WriteContext) -> None:
        for h in cfg.cpu_hooks:
            if not h.enabled:
                continue
            if not h.target.strip():
                ctx.error("A CPU hook has no address or symbol.")
            elif not is_int_literal(h.target) and not re.match(r"^[A-Za-z_.$][\w.$]*$", h.target.strip()):
                ctx.error(f"'{h.target}' is neither an address nor a symbol name.")
            self._check_code(h.code, f"hook on {h.target}", ctx)
        for w in cfg.watchpoints:
            if w.enabled and not is_int_literal(w.address):
                ctx.error(f"Watchpoint address '{w.address}' is not a number.")
            if w.enabled:
                self._check_code(w.code, f"watchpoint at {w.address}", ctx)

    @staticmethod
    def _check_code(code: str, what: str, ctx: WriteContext) -> None:
        if not code.strip():
            ctx.error(f"The {what} has no Python code.")
            return
        if '"""' in code:
            ctx.error(f'The {what}: Python code cannot contain """ (use \'\'\' instead).')
            return
        try:
            compile(code, what, "exec")
        except SyntaxError as exc:
            ctx.error(f"The {what}: Python syntax error line {exc.lineno}: {exc.msg}")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: HooksConfig = ctx.model(self)
        desc = stmt.leading_comments[-1] if stmt.leading_comments else ""
        if stmt.matches(None, "AddHook") and len(stmt) == 4:
            target_tok, code = ctx.value(stmt, 2), ctx.value(stmt, 3)
            if target_tok is None or code is None or code.kind != "string":
                return False
            if target_tok.kind == "expr":
                m = _SYMBOL_EXPR.match(target_tok.value)
                if not m:
                    return False
                target = m.group(1)
            elif is_int_literal(target_tok.value):
                target = hex_literal(target_tok.value)
            else:
                return False
            cpu = stmt.word(0)
            cfg.cpu_hooks.append(
                CpuHook(
                    target=target,
                    cpu="sysbus.cpu" if cpu == "cpu" else cpu,
                    code=code.value.strip(),
                    description=desc,
                )
            )
            ctx.advance(Phase.HOOKS)
            return True
        if stmt.matches("sysbus", "AddWatchpointHook") and len(stmt) == 6:
            addr, width, access, code = (ctx.value(stmt, i) for i in range(2, 6))
            try:
                wp = Watchpoint(
                    address=hex_literal(addr.value),  # type: ignore[union-attr]
                    width=width.value,  # type: ignore[union-attr,arg-type]
                    access=access.value,  # type: ignore[union-attr,arg-type]
                    code=code.value.strip(),  # type: ignore[union-attr]
                    description=desc,
                )
            except (ValueError, AttributeError):
                return False
            cfg.watchpoints.append(wp)
            ctx.advance(Phase.HOOKS)
            return True
        return False
