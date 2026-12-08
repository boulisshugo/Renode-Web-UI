"""The extension point of Renode Web UI: the :class:`Section`.

A *section* owns one part of the simulation configuration (for example "Firmware"
or "Hooks"). It declares:

* ``model``  - a pydantic model. Its JSON schema drives the generated form in the
  browser, so a new section gets a UI without writing any JavaScript.
* ``emit``   - how its configuration becomes ``.resc`` lines.
* ``import_statement`` (optional) - how to recognize its commands in an existing
  ``.resc`` so that hand-written scripts can be opened in the GUI.
* ``validate`` (optional) - warnings/errors shown in the UI.
* ``streams`` (optional) - TCP endpoints the runtime should bridge to the browser
  (used for UART terminals, but any socket-based peripheral bridge can use it).

See ``docs/EXTENDING.md`` for a walkthrough.
"""

from __future__ import annotations

import os

from dataclasses import dataclass, field
from enum import IntEnum
from pathlib import Path
from typing import TYPE_CHECKING, Any, ClassVar, Generic, TypeVar

from pydantic import BaseModel

from .resc import Statement, Token

if TYPE_CHECKING:  # pragma: no cover
    from .registry import Registry


class Phase(IntEnum):
    """Where a line goes in the generated script. Lines are sorted by phase,
    then by the section's ``order``, then by emission order."""

    VARIABLES = 10
    PRE_MACHINE = 15  # e.g. "include @MyPeripheral.cs", "emulation CreateSwitch"
    MACHINE = 20  # mach create
    PLATFORM = 30  # LoadPlatformDescription
    PRE_LOAD = 40
    FIRMWARE = 50
    POST_LOAD = 60
    CONFIG = 70  # quantum, performance, ...
    LOGGING = 80
    INTERFACES = 90
    HOOKS = 100
    DEBUG = 110
    PRE_START = 120
    START = 130
    POST_START = 140

    @property
    def label(self) -> str:
        return self.name.replace("_", " ").title()


# Phases a user snippet may be placed in (exposed in the Snippets section).
SNIPPET_PHASES: dict[str, Phase] = {
    "pre_machine": Phase.PRE_MACHINE,
    "pre_load": Phase.PRE_LOAD,
    "post_load": Phase.POST_LOAD,
    "pre_start": Phase.PRE_START,
    "post_start": Phase.POST_START,
}


@dataclass
class Line:
    phase: Phase
    text: str
    order: int
    seq: int


@dataclass
class Issue:
    section: str
    message: str
    severity: str = "warning"  # "warning" | "error"


@dataclass
class StreamSpec:
    """A TCP endpoint opened by the script that the runtime should bridge to the
    browser, e.g. a ``CreateServerSocketTerminal``.

    ``channel`` is the name used on the websocket (``uart:term_usart2``).
    ``mode`` tells the frontend how to display it: ``terminal`` (text) or ``hex``.
    """

    channel: str
    port: int
    label: str
    host: str = "127.0.0.1"
    mode: str = "terminal"


@dataclass
class RuntimeInfo:
    """Information available only when the script is generated for a live run."""

    default_log_file: str | None = None
    #: folder of the configuration file: relative paths that exist there are made absolute
    base_dir: str | None = None


class WriteContext:
    """Collects the lines emitted by every section."""

    def __init__(self, project: dict[str, BaseModel], runtime: RuntimeInfo | None = None):
        self.project = project
        self.runtime = runtime
        self.lines: list[Line] = []
        self.variables: dict[str, str] = {}
        self.issues: list[Issue] = []
        self._seq = 0
        self._section: Section | None = None

    # -- used by sections -------------------------------------------------------
    def add(self, phase: Phase, text: str, comment: str | None = None) -> None:
        """Add one Monitor command (``text`` may span several lines)."""
        order = self._section.order if self._section else 0
        if comment:
            for c in comment.splitlines():
                self._push(phase, f"# {c}".rstrip(), order)
        self._push(phase, text, order)

    def var(self, name: str, raw_value: str) -> str:
        """Declare ``$name ?= raw_value`` (overridable from the command line) and
        return ``$name`` for use in commands. Names are made unique."""
        base, i = name, 1
        while name in self.variables and self.variables[name] != raw_value:
            i += 1
            name = f"{base}{i}"
        self.variables[name] = raw_value
        return f"${name}"

    def path(self, path: str) -> str:
        """A file path as Renode should receive it. During a live run, a relative path that
        exists next to the configuration file becomes absolute, so configurations can be
        moved together with their firmware. Others (e.g. Renode's own ``platforms/...``)
        are kept as they are."""
        base = self.runtime.base_dir if self.runtime else None
        p = path.strip()
        if base and p and not os.path.isabs(p) and not p.startswith("$"):
            candidate = os.path.join(base, p)
            if os.path.exists(candidate):
                return os.path.normpath(candidate)
        return path

    def warn(self, message: str) -> None:
        self.issues.append(Issue(self._section_id, message, "warning"))

    def error(self, message: str) -> None:
        self.issues.append(Issue(self._section_id, message, "error"))

    def section(self, section_id: str) -> BaseModel | None:
        """Read another section's configuration (e.g. the machine name)."""
        return self.project.get(section_id)

    # -- internals ----------------------------------------------------------------
    @property
    def _section_id(self) -> str:
        return self._section.id if self._section else "core"

    def _push(self, phase: Phase, text: str, order: int) -> None:
        self._seq += 1
        self.lines.append(Line(phase, text, order, self._seq))


class ImportContext:
    """State shared while importing an existing ``.resc``."""

    def __init__(self, registry: Registry, variables: dict[str, Token]):
        self.registry = registry
        self.models: dict[str, BaseModel] = {}
        self.variables = variables
        self.used_variables: set[str] = set()
        self.phase = Phase.VARIABLES
        self.state: dict[str, dict[str, Any]] = {}
        self.issues: list[Issue] = []
        self.unclaimed: list[tuple[Phase, Statement]] = []

    def model(self, section: Section | str) -> Any:
        """The model being filled for ``section`` (created on first use)."""
        sid = section if isinstance(section, str) else section.id
        if sid not in self.models:
            self.models[sid] = self.registry.get(sid).model()
        return self.models[sid]

    def scratch(self, section: Section | str) -> dict[str, Any]:
        """Per-section scratch dict, e.g. to pair two related commands."""
        sid = section if isinstance(section, str) else section.id
        return self.state.setdefault(sid, {})

    def resolve(self, token: Token) -> Token:
        """Replace a ``$var`` token by the value it was assigned in the script."""
        seen = set()
        while token.kind == "var" and token.value in self.variables and token.value not in seen:
            seen.add(token.value)
            self.used_variables.add(token.value)
            token = self.variables[token.value]
        return token

    def value(self, stmt: Statement, index: int) -> Token | None:
        if index >= len(stmt.tokens):
            return None
        return self.resolve(stmt.tokens[index])

    def advance(self, phase: Phase) -> None:
        """Tell the importer the script has reached ``phase`` (used to place
        unrecognized commands as snippets at the right position)."""
        if phase > self.phase:
            self.phase = phase

    def leave_unclaimed(self, stmt: Statement, phase: Phase | None = None) -> None:
        """Give a statement back: it will be kept verbatim as a snippet."""
        self.unclaimed.append((phase or self.phase, stmt))

    def warn(self, message: str, section: str = "import") -> None:
        self.issues.append(Issue(section, message, "warning"))


M = TypeVar("M", bound=BaseModel)


class Section(Generic[M]):
    """Base class for all sections. Subclass it, set the class attributes and
    override what you need. Instances are stateless; all state is in models."""

    #: unique id; also the key in the project file. A plugin may reuse a built-in
    #: id to replace that section.
    id: ClassVar[str]
    #: tab title in the UI
    title: ClassVar[str]
    #: short help shown at the top of the tab
    description: ClassVar[str] = ""
    #: tab order; also orders lines of different sections inside one phase
    order: ClassVar[int] = 500
    #: pydantic model holding this section's configuration
    model: ClassVar[type[BaseModel]]
    #: optional ES module (served to the browser) that can register custom widgets
    ui_script: ClassVar[Path | None] = None

    def default(self) -> M:
        return self.model()  # type: ignore[return-value]

    def emit(self, cfg: M, ctx: WriteContext) -> None:
        """Add this section's lines with ``ctx.add(phase, text)``."""

    def validate(self, cfg: M, ctx: WriteContext) -> None:
        """Report problems with ``ctx.warn`` / ``ctx.error``."""

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        """Return True if ``stmt`` belongs to this section (and record it in
        ``ctx.model(self)``)."""
        return False

    def finish_import(self, ctx: ImportContext) -> None:
        """Called once all statements were offered to every section."""

    def streams(self, cfg: M, ctx: WriteContext) -> list[StreamSpec]:
        """Socket endpoints the runtime should bridge to the browser."""
        return []

    # -- helpers -------------------------------------------------------------------
    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "description": self.description,
            "order": self.order,
            "schema": self.model.model_json_schema(),
            "default": self.default().model_dump(mode="json"),
            "ui_script": f"/ext/{self.id}.js" if self.ui_script else None,
        }


@dataclass
class GeneratedScript:
    text: str
    issues: list[Issue] = field(default_factory=list)
    streams: list[StreamSpec] = field(default_factory=list)

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]
