"""Small, dependency-free tokenizer and formatting helpers for Renode ``.resc`` scripts.

A ``.resc`` file is a list of Renode Monitor commands. This module splits it into
:class:`Statement` objects (one Monitor command each, multi-line ``\"\"\"`` strings
included) made of :class:`Token` objects, and provides helpers to *write* values
back in the syntax the Monitor expects (paths, strings, hex numbers).

It intentionally understands only the lexical level of the language: what a
command *means* is decided by the sections (see ``renode_web_ui/sections``).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

__all__ = [
    "Token",
    "Statement",
    "parse_statements",
    "quote",
    "path_literal",
    "normalize_path",
    "is_int_literal",
    "hex_literal",
]


@dataclass(frozen=True)
class Token:
    """One lexical element of a Monitor command.

    ``kind`` is one of:

    * ``word``   - bare identifier / number / operator (``sysbus``, ``0x1000``, ``?=``)
    * ``string`` - quoted string; ``value`` is the unquoted text
    * ``path``   - ``@path`` reference; ``value`` is the path without ``@``
    * ``var``    - ``$name`` reference; ``value`` is the name without ``$``
    * ``expr``   - backtick sub-command; ``value`` is the inner command text
    """

    kind: str
    value: str
    raw: str

    def __str__(self) -> str:  # pragma: no cover - debugging helper
        return self.raw


@dataclass
class Statement:
    """A single Monitor command (possibly spanning several lines)."""

    tokens: list[Token]
    raw: str
    line: int
    comment: str | None = None
    leading_comments: list[str] = field(default_factory=list)

    # -- convenience accessors -------------------------------------------------
    @property
    def words(self) -> list[str]:
        return [t.value for t in self.tokens]

    def word(self, index: int) -> str:
        return self.tokens[index].value if index < len(self.tokens) else ""

    def matches(self, *pattern: str | None) -> bool:
        """Case-insensitive prefix match on token values.

        ``None`` in the pattern matches any token. Example::

            stmt.matches(None, "LoadELF")   # "<anything> LoadELF ..."
        """
        if len(self.tokens) < len(pattern):
            return False
        for tok, pat in zip(self.tokens, pattern):
            if pat is not None and tok.value.lower() != pat.lower():
                return False
        return True

    def __len__(self) -> int:
        return len(self.tokens)


_WS = " \t\r"


def parse_statements(text: str) -> list[Statement]:
    """Split a ``.resc`` script into statements.

    Comments (``# ...``) at the end of a command are attached to it as
    ``comment``; full-line comments are attached to the *next* statement as
    ``leading_comments`` so that importers can keep them if they want.
    """
    statements: list[Statement] = []
    pending_comments: list[str] = []

    i = 0
    n = len(text)
    line = 1
    tokens: list[Token] = []
    start = 0
    start_line = 1
    comment: str | None = None
    comment_start = 0

    def flush(end: int) -> None:
        nonlocal tokens, comment, pending_comments
        if tokens:
            raw = text[start:end].strip()
            statements.append(
                Statement(tokens, raw, start_line, comment, pending_comments)
            )
            pending_comments = []
        elif comment is not None:
            pending_comments.append(comment)
        tokens = []
        comment = None

    while i < n:
        c = text[i]
        if c == "\n":
            # Renode lets a triple-quoted argument start on the next line:
            #   macro reset
            #   """ ... """
            if tokens and comment is None:
                k = i
                while k < n and text[k] in " \t\r\n":
                    k += 1
                if text.startswith('"""', k):
                    line += text.count("\n", i, k)
                    i = k
                    continue
            # End of statement; a trailing comment is not part of the raw text.
            flush(comment_start if comment is not None else i)
            line += 1
            i += 1
            start = i
            start_line = line
            continue
        if c in _WS:
            i += 1
            continue
        if not tokens and comment is None:
            start = i
            start_line = line
        if c == "#":
            comment_start = i
            j = text.find("\n", i)
            j = n if j == -1 else j
            comment = text[i + 1 : j].strip()
            i = j
            continue
        if text.startswith('"""', i):
            j = text.find('"""', i + 3)
            if j == -1:
                raise ValueError(f"line {line}: unterminated triple-quoted string")
            value = text[i + 3 : j]
            raw = text[i : j + 3]
            line += raw.count("\n")
            tokens.append(Token("string", value, raw))
            i = j + 3
            continue
        if c in "\"'":
            j = i + 1
            buf = []
            while j < n and text[j] != c:
                if text[j] == "\\" and j + 1 < n and text[j + 1] in (c, "\\"):
                    buf.append(text[j + 1])
                    j += 2
                    continue
                if text[j] == "\n":
                    raise ValueError(f"line {line}: unterminated string")
                buf.append(text[j])
                j += 1
            if j >= n:
                raise ValueError(f"line {line}: unterminated string")
            tokens.append(Token("string", "".join(buf), text[i : j + 1]))
            i = j + 1
            continue
        if c == "`":
            j = text.find("`", i + 1)
            if j == -1:
                raise ValueError(f"line {line}: unterminated backtick expression")
            tokens.append(Token("expr", text[i + 1 : j], text[i : j + 1]))
            i = j + 1
            continue
        if c == "@":
            if i + 1 < n and text[i + 1] == '"':
                j = text.find('"', i + 2)
                if j == -1:
                    raise ValueError(f"line {line}: unterminated quoted path")
                tokens.append(Token("path", text[i + 2 : j], text[i : j + 1]))
                i = j + 1
                continue
            j = i + 1
            while j < n and text[j] not in " \t\r\n#":
                j += 1
            tokens.append(Token("path", text[i + 1 : j], text[i:j]))
            i = j
            continue
        if c == "$":
            m = re.match(r"\$[A-Za-z_][\w.]*", text[i:])
            if m:
                tokens.append(Token("var", m.group(0)[1:], m.group(0)))
                i += len(m.group(0))
                continue
        # assignment operators ("$a ?= b", "$a=b") are always their own token
        for op in ("?=", "="):
            if text.startswith(op, i):
                tokens.append(Token("word", op, op))
                i += len(op)
                break
        else:
            op = None
        if op:
            continue
        # plain word: read until whitespace or a delimiter
        j = i
        while j < n and text[j] not in " \t\r\n\"'`#":
            j += 1
        if j == i:  # lone delimiter we do not understand; keep it as a word
            j = i + 1
        word = text[i:j]
        tokens.append(Token("word", word, word))
        i = j

    flush(comment_start if comment is not None else n)
    return statements


# -- writing helpers -----------------------------------------------------------

def quote(text: str) -> str:
    """Quote a string for the Monitor.

    Uses ``\"...\"`` when possible and falls back to ``\"\"\"...\"\"\"`` for
    multi-line text or text containing double quotes.
    """
    if "\n" in text or '"' in text:
        if '"""' in text:
            raise ValueError('text cannot contain three consecutive double quotes (""")')
        return f'"""{text}"""' if "\n" not in text else f'"""\n{text.strip(chr(10))}\n"""'
    return f'"{text}"'


def normalize_path(path: str) -> str:
    """Use forward slashes: Renode (.NET) accepts them on Windows too."""
    return path.strip().replace("\\", "/")


def path_literal(path: str) -> str:
    """Render ``@path``; paths with whitespace are wrapped as ``@"..."``."""
    p = normalize_path(path)
    if any(ch.isspace() for ch in p):
        return f'@"{p}"'
    return f"@{p}"


_INT_RE = re.compile(r"^(0[xX][0-9a-fA-F_]+|[0-9][0-9_]*)$")


def is_int_literal(text: str) -> bool:
    return bool(_INT_RE.match(text.strip()))


def hex_literal(text: str | int) -> str:
    """Normalize ``4096`` / ``0X1000`` to ``0x1000`` (hex digits are kept as written)."""
    if isinstance(text, int):
        return hex(text)
    t = text.strip().replace("_", "")
    if not is_int_literal(t):
        raise ValueError(f"not a number: {text!r}")
    if t[:2].lower() == "0x":  # keep the user's leading zeros (0x08000000)
        return "0x" + t[2:].lower()
    return hex(int(t, 10))
