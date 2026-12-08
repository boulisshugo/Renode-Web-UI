"""Section registry and plugin discovery.

Sections come from three places, loaded in this order (a later section with the
same ``id`` replaces an earlier one, so a plugin can override a built-in):

1. built-in sections (``renode_web_ui.sections``)
2. installed packages exposing the ``renode_web_ui.sections`` entry point
3. ``*.py`` files / packages in the plugin folders listed in the settings

A plugin module either defines ``register(registry)`` or simply defines
:class:`~renode_web_ui.core.section.Section` subclasses (they are picked up
automatically).
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import inspect
import logging
import sys
from pathlib import Path
from types import ModuleType

from .section import Section

log = logging.getLogger(__name__)

ENTRY_POINT_GROUP = "renode_web_ui.sections"


class Registry:
    def __init__(self) -> None:
        self._sections: dict[str, Section] = {}
        self.load_errors: list[str] = []

    # -- registration ---------------------------------------------------------------
    def register(self, section: type[Section] | Section) -> None:
        inst = section() if isinstance(section, type) else section
        for attr in ("id", "title", "model"):
            if not hasattr(inst, attr):
                raise TypeError(f"{type(inst).__name__} must define '{attr}'")
        if inst.id in self._sections:
            log.info("section %r replaced by %s", inst.id, type(inst).__name__)
        self._sections[inst.id] = inst

    def unregister(self, section_id: str) -> None:
        self._sections.pop(section_id, None)

    # -- lookup ---------------------------------------------------------------------
    def get(self, section_id: str) -> Section:
        return self._sections[section_id]

    def __contains__(self, section_id: str) -> bool:
        return section_id in self._sections

    def sections(self) -> list[Section]:
        return sorted(self._sections.values(), key=lambda s: (s.order, s.id))

    # -- discovery ------------------------------------------------------------------
    def load_builtin(self) -> None:
        from .. import sections

        for cls in sections.BUILTIN_SECTIONS:
            self.register(cls)

    def load_entry_points(self) -> None:
        try:
            eps = importlib.metadata.entry_points(group=ENTRY_POINT_GROUP)
        except Exception as exc:  # pragma: no cover - very old importlib
            self.load_errors.append(f"entry points: {exc}")
            return
        for ep in eps:
            try:
                self._register_module_or_object(ep.load(), ep.name)
            except Exception as exc:
                self.load_errors.append(f"entry point {ep.name}: {exc}")
                log.exception("failed to load entry point %s", ep.name)

    def load_plugin_dir(self, folder: str | Path) -> None:
        folder = Path(folder)
        if not folder.is_dir():
            self.load_errors.append(f"plugin folder not found: {folder}")
            return
        for path in sorted(folder.iterdir()):
            if path.name.startswith(("_", ".")):
                continue
            if path.is_file() and path.suffix == ".py":
                target = path
            elif path.is_dir() and (path / "__init__.py").exists():
                target = path / "__init__.py"
            else:
                continue
            try:
                module = _import_file(target, path.stem)
                self._register_module_or_object(module, path.name)
            except Exception as exc:
                self.load_errors.append(f"plugin {path.name}: {exc}")
                log.exception("failed to load plugin %s", path)

    def _register_module_or_object(self, obj: object, name: str) -> None:
        if isinstance(obj, ModuleType):
            if hasattr(obj, "register"):
                obj.register(self)
                return
            found = [
                cls
                for _, cls in inspect.getmembers(obj, inspect.isclass)
                if issubclass(cls, Section)
                and cls is not Section
                and cls.__module__ == obj.__name__
                and "id" in cls.__dict__
            ]
            if not found:
                raise ValueError("no register() function and no Section subclass found")
            for cls in found:
                self.register(cls)
        elif inspect.isclass(obj) and issubclass(obj, Section):
            self.register(obj)
        elif callable(obj):
            obj(self)
        else:
            raise TypeError(f"{name}: unsupported entry point object {obj!r}")


def _import_file(path: Path, stem: str) -> ModuleType:
    mod_name = f"renode_web_ui_plugins.{stem}"
    sys.modules.setdefault("renode_web_ui_plugins", ModuleType("renode_web_ui_plugins"))
    spec = importlib.util.spec_from_file_location(
        mod_name, path, submodule_search_locations=[str(path.parent)] if path.name == "__init__.py" else None
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot import {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[mod_name] = module
    spec.loader.exec_module(module)
    return module


def default_registry(plugin_dirs: list[str | Path] | None = None) -> Registry:
    reg = Registry()
    reg.load_builtin()
    reg.load_entry_points()
    for d in plugin_dirs or []:
        reg.load_plugin_dir(d)
    return reg
