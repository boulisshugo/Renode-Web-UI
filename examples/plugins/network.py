"""Example plugin: an Ethernet switch section.

Drop this file in a plugin folder (Settings -> Plugin folders, or
``python -m renode_web_ui --plugins examples/plugins``) and a "Network" tab
appears. No JavaScript needed: the form is generated from the pydantic model.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from renode_web_ui.core import ImportContext, Phase, Section, Statement, WriteContext, quote


class Switch(BaseModel):
    name: str = Field("switch0", title="Switch name")
    nics: list[str] = Field(
        default_factory=lambda: ["sysbus.ethernet"],
        title="Connected NICs",
        json_schema_extra={"ui": {"item_widget": "peripheral", "kind": "ethernet"}},
    )
    tap: str = Field(
        "",
        title="Host TAP interface",
        description="Bridge the switch to a host TAP (Windows: OpenVPN TAP driver). Empty = no host access.",
    )


class NetworkConfig(BaseModel):
    switches: list[Switch] = Field(default_factory=list, title="Switches")


class NetworkSection(Section[NetworkConfig]):
    id = "network"
    title = "Network"
    description = "Ethernet switches connecting NICs of the machine (and optionally the host)."
    order = 35  # right after Interfaces
    model = NetworkConfig

    def emit(self, cfg: NetworkConfig, ctx: WriteContext) -> None:
        for sw in cfg.switches:
            ctx.add(Phase.PRE_MACHINE, f"emulation CreateSwitch {quote(sw.name)}")
            for nic in sw.nics:
                ctx.add(Phase.INTERFACES, f"connector Connect {nic} {sw.name}")
            if sw.tap:
                ctx.add(Phase.INTERFACES, f'emulation CreateTap {quote(sw.tap)} "tap"')
                ctx.add(Phase.INTERFACES, f"connector Connect host.tap {sw.name}")

    def validate(self, cfg: NetworkConfig, ctx: WriteContext) -> None:
        names = [s.name for s in cfg.switches]
        if len(names) != len(set(names)):
            ctx.error("Two switches have the same name.")

    def import_statement(self, stmt: Statement, ctx: ImportContext) -> bool:
        cfg: NetworkConfig = ctx.model(self)
        by_name = {s.name: s for s in cfg.switches}
        if stmt.matches("emulation", "CreateSwitch") and len(stmt) == 3:
            cfg.switches.append(Switch(name=stmt.word(2), nics=[]))
            return True
        if stmt.matches("connector", "Connect") and len(stmt) == 4 and stmt.word(3) in by_name:
            if stmt.word(2) == "host.tap":
                return True  # recorded with CreateTap below
            by_name[stmt.word(3)].nics.append(stmt.word(2))
            return True
        if stmt.matches("emulation", "CreateTap") and len(stmt) >= 3 and cfg.switches:
            cfg.switches[-1].tap = stmt.word(2)
            return True
        return False
