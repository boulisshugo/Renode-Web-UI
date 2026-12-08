"""Example plugin with its own frontend code.

It adds:
* a "LED panel" section (Python) listing LEDs to watch - it emits nothing into
  the script, it only stores configuration;
* ``panel.js`` (the section's ``ui_script``) which registers a "color" widget and
  a custom "LEDs" tab that polls the LED state through the Monitor while the
  simulation runs.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, Field

from renode_web_ui.core import Section


class Led(BaseModel):
    peripheral: str = Field(
        "sysbus.gpioPortA.led", title="LED", json_schema_extra={"ui": {"widget": "peripheral", "kind": "any"}}
    )
    label: str = Field("LD1", title="Label")
    color: str = Field("#36c95f", title="Color", json_schema_extra={"ui": {"widget": "color"}})


class LedPanelConfig(BaseModel):
    leds: list[Led] = Field(
        default_factory=list, title="LEDs", json_schema_extra={"ui": {"columns": ["peripheral", "label", "color"]}}
    )
    poll_ms: int = Field(300, title="Refresh period (ms)", ge=50)


class LedPanelSection(Section[LedPanelConfig]):
    id = "led_panel"
    title = "LED panel"
    description = "LEDs shown live in the 'LEDs' tab while the simulation runs."
    order = 85
    model = LedPanelConfig
    ui_script = Path(__file__).with_name("panel.js")
