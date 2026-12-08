"""Free-form Monitor commands inserted at a chosen point of the script."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from ..core.section import SNIPPET_PHASES, Section, WriteContext
from ._ui import ui

Position = Literal["pre_machine", "pre_load", "post_load", "pre_start", "post_start"]


class Snippet(BaseModel):
    enabled: bool = Field(True, title="On")
    description: str = Field("", title="Description")
    position: Position = Field(
        "pre_start",
        title="Insert",
        description=(
            "pre_machine: before 'mach create'; pre_load: after the platform, before firmware; "
            "post_load: after firmware; pre_start: just before 'start'; post_start: after 'start'."
        ),
    )
    code: str = Field("", title="Monitor commands", json_schema_extra=ui("code", language="resc", rows=5))


class SnippetsConfig(BaseModel):
    items: list[Snippet] = Field(default_factory=list, title="Snippets")

    def add(self, position: str, code: str, description: str = "") -> Snippet:
        snippet = Snippet(position=position, code=code, description=description)  # type: ignore[arg-type]
        self.items.append(snippet)
        return snippet


class SnippetsSection(Section[SnippetsConfig]):
    id = "snippets"
    title = "Snippets"
    description = "Any Monitor command the other tabs do not cover. Imported scripts keep unrecognized commands here."
    order = 95
    model = SnippetsConfig

    def emit(self, cfg: SnippetsConfig, ctx: WriteContext) -> None:
        for s in cfg.items:
            if s.enabled and s.code.strip():
                ctx.add(SNIPPET_PHASES[s.position], s.code.strip("\n"), comment=s.description or None)
