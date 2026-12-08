"""Ask Renode which peripherals a platform has (to fill the UI's drop-downs)."""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass

_LINE = re.compile(r"^(?P<prefix>[\s│├└─|`+\-]*?)(?P<name>[A-Za-z_][\w]*) \((?P<type>[^()]+)\)\s*$")

_KINDS = [
    ("uart", re.compile(r"uart|usart|serial|sercom|lpsci", re.I)),
    ("cpu", re.compile(r"cpu|cortex|riscv|arm|xtensa|ppc|sparc|x86|^core\d*$", re.I)),
    ("ethernet", re.compile(r"ethernet|\beth|emac|gem\b|enet|macb", re.I)),
    ("spi", re.compile(r"spi", re.I)),
    ("i2c", re.compile(r"i2c|twi", re.I)),
    ("gpio", re.compile(r"gpio", re.I)),
    ("memory", re.compile(r"memory|flash|ram\b", re.I)),
]


@dataclass
class PeripheralInfo:
    path: str
    name: str
    type: str
    kind: str

    def to_json(self) -> dict:
        return asdict(self)


def classify(name: str, type_: str) -> str:
    # the type is the most reliable hint; fall back to the instance name
    for text in (type_, name):
        for kind, rx in _KINDS:
            if rx.search(text):
                return kind
    return "other"


def parse_peripherals(text: str) -> list[PeripheralInfo]:
    """Parse the tree printed by the Monitor's ``peripherals`` command."""
    out: list[PeripheralInfo] = []
    stack: list[tuple[int, str]] = []
    for raw in text.splitlines():
        m = _LINE.match(raw.rstrip())
        if not m:
            continue
        col = len(m.group("prefix"))
        name, type_ = m.group("name"), m.group("type").strip()
        while stack and stack[-1][0] >= col:
            stack.pop()
        path = f"{stack[-1][1]}.{name}" if stack else name
        stack.append((col, path))
        if path == "sysbus":
            continue
        out.append(PeripheralInfo(path, name, type_, classify(name, type_)))
    return out
