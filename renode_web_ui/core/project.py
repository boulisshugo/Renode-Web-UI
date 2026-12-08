"""Project files (``*.renode.json``): the GUI's source of truth.

A project is ``{"format": 1, "name": ..., "sections": {section_id: {...}}}``.
Data of sections that are not installed (e.g. a plugin missing on this machine)
is kept untouched so that saving never loses it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

from .registry import Registry

FORMAT_VERSION = 1


@dataclass
class Project:
    name: str = "simulation"
    models: dict[str, BaseModel] = field(default_factory=dict)
    unknown: dict[str, Any] = field(default_factory=dict)

    def to_json(self) -> dict[str, Any]:
        sections = dict(self.unknown)
        sections.update({sid: m.model_dump(mode="json") for sid, m in self.models.items()})
        return {"format": FORMAT_VERSION, "name": self.name, "sections": sections}


class ProjectError(ValueError):
    def __init__(self, errors: dict[str, Any]):
        super().__init__("invalid project: " + "; ".join(f"{k}: {v}" for k, v in errors.items()))
        self.errors = errors


def default_project(registry: Registry, name: str = "simulation") -> Project:
    return Project(name, {s.id: s.default() for s in registry.sections()})


def project_from_json(registry: Registry, data: dict[str, Any]) -> Project:
    sections_data = data.get("sections", {}) or {}
    project = Project(name=data.get("name") or "simulation")
    errors: dict[str, Any] = {}
    for section in registry.sections():
        raw = sections_data.get(section.id)
        try:
            project.models[section.id] = (
                section.default() if raw is None else section.model.model_validate(raw)
            )
        except ValidationError as exc:
            errors[section.id] = exc.errors(include_url=False)
    for sid, raw in sections_data.items():
        if sid not in registry:
            project.unknown[sid] = raw
    if errors:
        raise ProjectError(errors)
    return project


def load_project_file(registry: Registry, path: str | Path) -> Project:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return project_from_json(registry, data)


def save_project_file(project: Project, path: str | Path) -> None:
    Path(path).write_text(json.dumps(project.to_json(), indent=2) + "\n", encoding="utf-8")
