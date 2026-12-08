"""Monitor client, peripheral parsing and a live session against tools/fake_renode.py."""

from __future__ import annotations

import asyncio

import pytest

from renode_web_ui.core import default_project
from renode_web_ui.runtime.hub import Hub
from renode_web_ui.runtime.introspect import parse_peripherals
from renode_web_ui.runtime.monitor import clean_text, strip_telnet
from renode_web_ui.runtime.session import SessionError, SimulationSession, probe_platform
from renode_web_ui.sections.interfaces import UartInterface

PERIPHERALS = """Available peripherals:
  sysbus (SystemBus)
  │
  ├── cpu (CortexM)
  │     Slot: 0
  ├── usart2 (UART.STM32_UART)
  │     <0x40004400, 0x400047FF>
  ├── eth (Network.SynopsysEthernetMAC)
  └── gpioPortA (STM32F4GPIOPort)
        │
        └── led (LED)
"""


def test_parse_peripherals():
    items = {p.path: p.kind for p in parse_peripherals(PERIPHERALS)}
    assert items == {
        "sysbus.cpu": "cpu",
        "sysbus.usart2": "uart",
        "sysbus.eth": "ethernet",
        "sysbus.gpioPortA": "gpio",
        "sysbus.gpioPortA.led": "other",
    }


def test_strip_telnet_across_chunks():
    state: dict = {}
    a = strip_telnet(b"hi\xff\xfb", state)
    b = strip_telnet(b"\x01there\xff\xff", state)
    assert a + b == b"hithere\xff"


def test_clean_text():
    assert clean_text("\x1b[32mok\x1b[0m\r\nab\bc") == "ok\nac"


def make_project(registry, port):
    p = default_project(registry, "test run")
    p.models["machine"].platforms = ["platforms/cpus/stm32f4.repl"]
    p.models["interfaces"].uarts = [UartInterface(peripheral="sysbus.usart2", port=port)]
    return p


def free_port():
    from renode_web_ui.runtime.renode import free_port as fp

    return fp()


async def test_live_session(registry, fake_settings):
    hub = Hub()
    q = hub.subscribe()
    session = SimulationSession(registry, lambda: fake_settings, hub)
    status = await session.start(make_project(registry, free_port()))
    try:
        assert status["state"] == "running", status
        assert status["streams"][0]["channel"] == "uart:term_usart2"

        res = await session.command("help")
        assert res.ok and "fake" in res.output
        bad = await session.command("fail")
        assert not bad.ok

        with pytest.raises(SessionError):
            await session.start(make_project(registry, free_port()))

        # UART: banner from the fake firmware, then our echo
        seen: dict[str, str] = {}

        async def wait_for(channel, needle, timeout=10.0):
            loop = asyncio.get_running_loop()
            end = loop.time() + timeout
            while needle not in seen.get(channel, ""):
                if loop.time() > end:
                    raise AssertionError(f"{needle!r} not seen on {channel}: {seen.get(channel)!r}")
                try:
                    msg = await asyncio.wait_for(q.get(), 0.5)
                except asyncio.TimeoutError:
                    continue
                if isinstance(msg["data"], str):
                    seen[msg["channel"]] = seen.get(msg["channel"], "") + msg["data"] + "\n"

        await wait_for("uart:term_usart2", "Booting")
        await session.send("uart:term_usart2", "ping\r\n")
        await wait_for("uart:term_usart2", "PING")
        await wait_for("log", "Starting emulation")
        assert [p.path for p in await session.peripherals()][:1] == ["sysbus.cpu"]
    finally:
        status = await session.stop()
    assert status["state"] == "idle"
    assert session.process is None


async def test_session_reports_missing_renode(registry, fake_settings, tmp_path):
    fake_settings.renode_path = str(tmp_path / "nope.exe")
    import renode_web_ui.runtime.renode as r

    orig = r.candidate_paths
    r.candidate_paths = lambda s: [tmp_path / "nope.exe"]
    try:
        session = SimulationSession(registry, lambda: fake_settings, Hub())
        with pytest.raises(SessionError, match="not found"):
            await session.start(make_project(registry, free_port()))
    finally:
        r.candidate_paths = orig


async def test_session_refuses_invalid_project(registry, fake_settings):
    session = SimulationSession(registry, lambda: fake_settings, Hub())
    with pytest.raises(SessionError) as exc:
        await session.start(default_project(registry))  # no platform
    assert exc.value.details[0]["section"] == "machine"


async def test_probe_platform(registry, fake_settings):
    items = await probe_platform(registry, fake_settings, make_project(registry, free_port()))
    assert {"sysbus.usart1", "sysbus.usart2"} <= {p.path for p in items if p.kind == "uart"}


def test_relative_renode_path_is_resolved(fake_settings, monkeypatch):
    from renode_web_ui.runtime.renode import find_renode

    from .conftest import FAKE_RENODE, ROOT

    monkeypatch.chdir(ROOT)
    fake_settings.renode_path = str(FAKE_RENODE.relative_to(ROOT))
    assert find_renode(fake_settings) == FAKE_RENODE


def test_python_renode_inside_frozen_app(monkeypatch, tmp_path):
    """In the PyInstaller exe, sys.executable is the app: a .py 'Renode' must use a real Python."""
    import sys

    from renode_web_ui.runtime import renode

    script = tmp_path / "fake.py"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(renode.shutil, "which", lambda name: "/usr/bin/python3" if name == "python3" else None)
    assert renode.base_command(script) == ["/usr/bin/python3", str(script)]
    assert renode.base_command(tmp_path / "Renode.exe") == [str(tmp_path / "Renode.exe")]
