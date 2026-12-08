"""Helpers to attach UI hints to pydantic fields.

The browser renders every section from its JSON schema. Without hints a field gets
a widget chosen from its type (text box, number, checkbox, select for enums, list
editor for arrays). ``ui(...)`` lets a field ask for a specific widget::

    path: str = Field("", title="Firmware", json_schema_extra=ui("file", accept=[".elf"]))

Built-in widgets (see ``static/js/widgets.js``):

* ``file``       - text box + "Browse..." (server-side file picker); ``accept``: extensions
* ``files``      - like ``file`` for ``list[str]``
* ``code``       - multi-line monospace editor; ``language``: hint only
* ``peripheral`` - text box with completion from the loaded platform; ``kind``:
                   ``uart`` | ``cpu`` | ``ethernet`` | ``any``
* ``hex``        - text box validated as a number (``0x...``)
* ``password``/``textarea`` - as their names suggest

``columns`` on a list of objects shows those fields side by side in one row.
A plugin can register its own widgets from a ``ui_script`` (see docs/EXTENDING.md).
"""

from __future__ import annotations

from typing import Any


def ui(widget: str | None = None, **options: Any) -> dict[str, Any]:
    hint: dict[str, Any] = dict(options)
    if widget:
        hint["widget"] = widget
    return {"ui": hint}
