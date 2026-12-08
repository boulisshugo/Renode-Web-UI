"""User variables: ``$name ?= value`` lines usable from snippets and hooks."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from ..core.section import Section, WriteContext


class Variable(BaseModel):
    name: str = Field("myvar", title="Name", description="Without the $.")
    value: str = Field('"value"', title="Value", description='Monitor syntax: "text", @path/to/file, 0x1000...')


class VariablesConfig(BaseModel):
    items: list[Variable] = Field(
        default_factory=list,
        title="Variables",
        json_schema_extra={"ui": {"columns": ["name", "value"]}},
    )

    def add(self, name: str, value: str) -> None:
        self.items.append(Variable(name=name, value=value))


class VariablesSection(Section[VariablesConfig]):
    id = "variables"
    title = "Variables"
    description = "Script variables (declared with ?= so they can be overridden from the command line)."
    order = 90
    model = VariablesConfig

    def emit(self, cfg: VariablesConfig, ctx: WriteContext) -> None:
        for v in cfg.items:
            if v.name.strip():
                if v.name in ctx.variables and ctx.variables[v.name] != v.value:
                    ctx.error(f"${v.name} is already defined by another section.")
                    continue
                ctx.variables[v.name] = v.value

    def validate(self, cfg: VariablesConfig, ctx: WriteContext) -> None:
        for v in cfg.items:
            if not re.match(r"^[A-Za-z_]\w*$", v.name):
                ctx.error(f"Invalid variable name '{v.name}'.")
            if not v.value.strip():
                ctx.error(f"${v.name} has no value.")
