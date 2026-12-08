import pytest

from renode_web_ui.core.resc import hex_literal, parse_statements, path_literal, quote


def kinds(stmt):
    return [(t.kind, t.value) for t in stmt.tokens]


def test_basic_tokens():
    [s] = parse_statements('sysbus LoadELF @C:/fw/app.elf')
    assert kinds(s) == [("word", "sysbus"), ("word", "LoadELF"), ("path", "C:/fw/app.elf")]


def test_assignment_with_and_without_spaces():
    a, b = parse_statements('$name ?= "mcu"\n$bin?=@fw.elf')
    assert kinds(a) == [("var", "name"), ("word", "?="), ("string", "mcu")]
    assert kinds(b) == [("var", "bin"), ("word", "?="), ("path", "fw.elf")]


def test_comments_are_attached():
    stmts = parse_statements("# heading\nstart # go\n")
    assert len(stmts) == 1
    assert stmts[0].leading_comments == ["heading"]
    assert stmts[0].comment == "go"
    assert stmts[0].raw == "start"


def test_triple_quoted_string_on_next_line():
    text = 'macro reset\n"""\n    sysbus LoadELF $bin\n"""\nrunMacro $reset\n'
    a, b = parse_statements(text)
    assert a.words[:2] == ["macro", "reset"]
    assert a.tokens[2].kind == "string" and "LoadELF" in a.tokens[2].value
    assert b.line == 5


def test_backtick_expression_and_quoted_path():
    [s] = parse_statements('cpu AddHook `sysbus GetSymbolAddress "main"` "print(1)"')
    assert s.tokens[2] == s.tokens[2].__class__("expr", 'sysbus GetSymbolAddress "main"', '`sysbus GetSymbolAddress "main"`')
    [p] = parse_statements('logFile @"C:/My Files/log.txt"')
    assert p.tokens[1].value == "C:/My Files/log.txt"


def test_matches_is_case_insensitive_with_wildcards():
    [s] = parse_statements("sysbus.cpu PC 0x1000")
    assert s.matches(None, "pc")
    assert not s.matches("cpu")


def test_unterminated_string_raises():
    with pytest.raises(ValueError):
        parse_statements('echo "oops')


def test_writers():
    assert quote("abc") == '"abc"'
    assert quote('a "b"') == '"""a "b\""""'
    assert quote("a\nb").startswith('"""\n')
    assert path_literal(r"C:\a\b.elf") == "@C:/a/b.elf"
    assert path_literal("C:/My Files/b.elf") == '@"C:/My Files/b.elf"'
    assert hex_literal("0x08000000") == "0x08000000"
    assert hex_literal("4096") == "0x1000"
    assert hex_literal("0XAB") == "0xab"
    with pytest.raises(ValueError):
        hex_literal("main")
