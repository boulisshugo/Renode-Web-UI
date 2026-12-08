"""The list of recently opened/saved configuration files (``recent.json``)."""

from __future__ import annotations

import json
import os
from pathlib import Path

LIMIT = 10


class RecentFiles:
    def __init__(self, path: Path | None, limit: int = LIMIT):
        self.path = path  # None: kept in memory only (tests, --settings without folder)
        self.limit = limit
        self._items: list[str] = self._load()

    def _load(self) -> list[str]:
        if self.path is None or not self.path.is_file():
            return []
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return [str(x) for x in data if isinstance(x, str)]
        except (OSError, ValueError):
            return []

    def _save(self) -> None:
        if self.path is None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._items, indent=2), encoding="utf-8")
        except OSError:
            pass  # a read-only settings folder must not break opening files

    @staticmethod
    def _key(path: str) -> str:
        return os.path.normcase(os.path.abspath(path))

    def add(self, path: Path | str) -> None:
        p = str(Path(path).resolve())
        self._items = [p] + [x for x in self._items if self._key(x) != self._key(p)]
        del self._items[self.limit:]
        self._save()

    def remove(self, path: Path | str) -> None:
        self._items = [x for x in self._items if self._key(x) != self._key(str(path))]
        self._save()

    def entries(self) -> list[dict[str, object]]:
        return [{"path": p, "name": Path(p).name, "exists": Path(p).is_file()} for p in self._items]
