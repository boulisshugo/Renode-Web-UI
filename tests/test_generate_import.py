"""Script generation (golden file) and import of existing scripts."""

from __future__ import annotations

import os
from pathlib import Path

from renode_web_ui.core import default_project, generate, import_resc
from renode_web_ui.core.resc import parse_statements
from renode_web_ui.sections.firmware import FirmwareImage
from renode_web_ui.sections.hooks import CpuHook, Watchpoint
from renode_web_ui.sections.interfaces import UartInterface
from renode_web_ui.sections.logging import PeripheralLevel

GOLDEN = Path(__file__).parent / "golden"


def full_project(registry):
    p = default_project(registry, "golden")
    m = p.models
    m["machine"].name = "board"
    m["machine"].platforms = [r"C:\sim\platforms\board.repl"]
    m["machine"].custom_peripherals = [r"C:\sim\peripherals\MySensor.cs"]
    m["firmware"].images = [
        FirmwareImage(kind="bin", path="C:/fw/bootloader.bin", address="0x08000000"),
        FirmwareImage(kind="hex", path="C:/fw/app.hex"),
    ]
    m["firmware"].vector_table_offset = "0x08004000"
    m["interfaces"].uarts = [
        UartInterface(peripheral="sysbus.usart2"),
        UartInterface(peripheral="sysbus.usart1", port=5000),
        UartInterface(peripheral="sysbus.uart4", backend="file", path="C:/out/uart4.txt"),
    ]
    m["logging"].log_file = "C:/out/renode.log"
    m["logging"].peripheral_levels = [PeripheralLevel(peripheral="sysbus.spi1", level=-1)]
    m["logging"].access_logging = ["sysbus.spi1"]
    m["hooks"].cpu_hooks = [
        CpuHook(target="HardFault_Handler", description="Stop on hard fault",
                code="self.DebugLog('HardFault')\nself.Pause()"),
        CpuHook(target="0x08004100", code="self.DebugLog('init done')"),
        CpuHook(target="disabled_one", enabled=False),
    ]
    m["hooks"].watchpoints = [Watchpoint(address="0x20000100", access="ReadAndWrite", width="Word")]
    m["debug"].enabled = True
    m["debug"].port = 3333
    m["simulation"].global_quantum = "0.0001"
    m["simulation"].performance_mips = 100
    m["variables"].add("baudrate", "115200")
    m["snippets"].add("pre_start", "sysbus.usart2 BaudRate $baudrate", "custom setup")
    return p


def test_golden_script(registry):
    gen = generate(registry, full_project(registry))
    golden = GOLDEN / "full_project.resc"
    if os.environ.get("UPDATE_GOLDEN"):
        golden.write_text(gen.text, encoding="utf-8")
    assert gen.text == golden.read_text(encoding="utf-8")
    assert [i.message for i in gen.errors] == []
    assert [(s.channel, s.port) for s in gen.streams] == [("uart:term_usart2", 4321), ("uart:term_usart1", 5000)]


def test_generated_script_round_trips(registry):
    p = full_project(registry)
    text = generate(registry, p).text
    imported, issues = import_resc(registry, text, "golden")
    assert issues == []
    # Windows paths come back with forward slashes; disabled hooks are not in the script
    m = p.models["machine"]
    m.platforms = [x.replace("\\", "/") for x in m.platforms]
    m.custom_peripherals = [x.replace("\\", "/") for x in m.custom_peripherals]
    p.models["interfaces"].uarts[0].port = 4321  # automatic port becomes explicit
    p.models["hooks"].cpu_hooks = [h for h in p.models["hooks"].cpu_hooks if h.enabled]
    for sid, model in p.models.items():
        assert imported.models[sid] == model, sid
    assert generate(registry, imported).text == text


RENODE_DEMO = '''\
:name: STM32F4 Discovery
:description: This script runs Contiki on STM32F4 Discovery.

using sysbus
$name?="STM32F4_Discovery"
mach create $name
machine LoadPlatformDescription @platforms/boards/stm32f4_discovery-kit.repl

cpu PerformanceInMips 125

$bin?=@https://dl.antmicro.com/projects/renode/stm32f4discovery.elf

### Set up the UART output
showAnalyzer sysbus.usart2

macro reset
"""
    sysbus LoadELF $bin
"""

runMacro $reset
'''


def test_import_renode_demo(registry):
    p, issues = import_resc(registry, RENODE_DEMO, "demo")
    m = p.models
    assert issues == []
    assert m["machine"].name == "STM32F4_Discovery"
    assert m["machine"].platforms == ["platforms/boards/stm32f4_discovery-kit.repl"]
    assert [(i.kind, i.path) for i in m["firmware"].images] == [
        ("elf", "https://dl.antmicro.com/projects/renode/stm32f4discovery.elf")
    ]
    assert m["firmware"].reload_on_reset
    assert m["simulation"].performance_mips == 125
    assert m["simulation"].autostart is False  # the demo has no 'start'
    assert m["interfaces"].uarts[0].backend == "analyzer"
    # unrecognized lines are kept, in order, before 'mach create'
    [snippet] = m["snippets"].items
    assert snippet.position == "pre_machine"
    assert snippet.code.splitlines() == [
        ":name: STM32F4 Discovery",
        ":description: This script runs Contiki on STM32F4 Discovery.",
        "using sysbus",
    ]
    assert m["variables"].items == []  # $name and $bin were consumed


def test_import_keeps_every_unknown_command(registry):
    text = """
mach create "m"
machine LoadPlatformDescription @a.repl
sysbus LoadELF @a.elf
# my tweak
sysbus.gpioPortA.button Press
emulation CreateServerSocketTerminal 4000 "dangling" false
sysbus LoadELF @b.elf false true sysbus.cpu
$unused = 42
start
sysbus.cpu Step 10
"""
    p, _ = import_resc(registry, text)
    snippets = p.models["snippets"].items
    codes = "\n".join(s.code for s in snippets)
    for line in ("sysbus.gpioPortA.button Press", 'emulation CreateServerSocketTerminal 4000 "dangling" false',
                 "sysbus LoadELF @b.elf false true sysbus.cpu", "sysbus.cpu Step 10"):
        assert line in codes
    assert any(s.description == "my tweak" for s in snippets)
    assert [s.position for s in snippets if "Step" in s.code] == ["post_start"]
    assert p.models["variables"].items[0].name == "unused"
    assert p.models["firmware"].reload_on_reset is False
    # the regenerated script still contains every command of the original
    out = generate(registry, p).text
    for stmt in parse_statements(text):
        if not stmt.raw.startswith("$"):
            assert stmt.raw in out or stmt.words[0] in ("mach", "machine", "sysbus", "start"), stmt.raw


def test_validation_errors(registry):
    p = default_project(registry)
    p.models["firmware"].images = [FirmwareImage(kind="bin", path="x.bin")]
    p.models["interfaces"].uarts = [UartInterface(peripheral="sysbus.u1", port=3333),
                                    UartInterface(peripheral="sysbus.u2", port=3333)]
    p.models["hooks"].cpu_hooks = [CpuHook(target="main", code="if True print(1)")]
    p.models["debug"].enabled = True
    errors = {(i.section, i.message.split(":")[0]) for i in generate(registry, p).errors}
    sections = {s for s, _ in errors}
    assert {"machine", "firmware", "interfaces", "hooks"} <= sections


def test_runtime_log_file_is_used_when_none_configured(registry):
    from renode_web_ui.core import RuntimeInfo

    p = default_project(registry)
    p.models["machine"].platforms = ["a.repl"]
    text = generate(registry, p, RuntimeInfo(default_log_file="C:/ws/run.log")).text
    assert "logFile @C:/ws/run.log true" in text
    assert "logFile" not in generate(registry, p).text


def test_import_real_renode_script(registry):
    """tests/golden/renode_stm32f4_discovery.resc is scripts/single-node/stm32f4_discovery.resc
    from https://github.com/renode/renode (MIT license, (c) Antmicro)."""
    text = (GOLDEN / "renode_stm32f4_discovery.resc").read_text(encoding="utf-8")
    p, issues = import_resc(registry, text, "stm32f4")
    assert issues == []
    m = p.models
    assert m["machine"].platforms == ["platforms/boards/stm32f4_discovery-kit.repl"]
    assert m["interfaces"].uarts[0].peripheral == "sysbus.uart4"
    # the reset macro also writes IDs, so it is kept verbatim; $bin must survive
    assert [v.name for v in m["variables"].items] == ["bin"]
    code = "\n".join(s.code for s in m["snippets"].items)
    # `$id = `python ...`` must stay after the python lines it depends on
    assert code.index('python "rand = _random.Random()"') < code.index("$id1 = `python")
    assert code.index("$id3") < code.index("macro reset")
    out = generate(registry, p).text
    assert generate(registry, import_resc(registry, out, "stm32f4")[0]).text == out
