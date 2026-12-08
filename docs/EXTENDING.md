# Extending Renode Web UI

> To change the application itself (existing tabs, the Run tab, the API, the look), see
> [MODIFYING.md](MODIFYING.md).

Everything the GUI configures is a **section**: one Python class plus one pydantic model.
The browser builds the section's form from the model's JSON schema, so most extensions
need **no JavaScript and no change to the existing code**.

| You want to…                                   | Do this                                                                       |
|------------------------------------------------|-------------------------------------------------------------------------------|
| Add a new tab that writes `.resc` commands     | Write a `Section` in a plugin file ([1](#1-write-a-section))                  |
| Recognize its commands when opening a `.resc`  | Implement `import_statement` ([3](#3-importing-existing-scripts))             |
| Bridge a socket your script opens to the UI    | Implement `streams` ([4](#4-live-streams))                                    |
| Use a special input (color, slider…)           | Register a widget from a `ui_script` ([6](#6-frontend-code-ui_script))       |
| Add a whole custom page (LEDs, plots…)         | `registerTab` from a `ui_script` ([6](#6-frontend-code-ui_script))            |
| Change how a built-in section behaves          | Plugin with the **same `id`** replaces it ([7](#7-replacing-a-built-in-section)) |
| Ship a plugin to your team                     | Plugin folder, or a pip package with an entry point ([8](#8-loading-plugins)) |

Working examples: [`examples/plugins/network.py`](../examples/plugins/network.py) (Python only) and
[`examples/plugins/led_panel/`](../examples/plugins/led_panel) (with frontend code). Every built-in tab in
[`renode_web_ui/sections/`](../renode_web_ui/sections) is written the same way and is a good template.

---

## 1. Write a section

```python
# my_plugins/sensor.py
from pydantic import BaseModel, Field
from renode_web_ui.core import Phase, Section, WriteContext, quote

class SensorConfig(BaseModel):                       # 1) the data (and the form)
    enabled: bool = Field(True, title="Enable the sensor feed")
    peripheral: str = Field("sysbus.i2c1.bme280", title="Sensor",
                            json_schema_extra={"ui": {"widget": "peripheral", "kind": "i2c"}})
    temperature: float = Field(21.5, title="Temperature (°C)")

class SensorSection(Section[SensorConfig]):          # 2) the behaviour
    id = "sensor"                                    # key in the project file
    title = "Sensor"                                 # tab title
    description = "Initial value of the simulated BME280."
    order = 65                                       # tab position (built-ins use 10..95)
    model = SensorConfig

    def emit(self, cfg: SensorConfig, ctx: WriteContext) -> None:
        if cfg.enabled:
            ctx.add(Phase.POST_LOAD, f"{cfg.peripheral} Temperature {cfg.temperature}")

    def validate(self, cfg: SensorConfig, ctx: WriteContext) -> None:
        if not -40 <= cfg.temperature <= 85:
            ctx.warn("The BME280 only measures -40..85 °C")
```

Start the app with `--plugins my_plugins` (or add the folder in *Settings → Plugin folders*) and a
**Sensor** tab appears, with its form, its lines in the live preview, and its warnings in the issue list.

### Where lines go: phases

`ctx.add(phase, text, comment=None)` places a command. Lines are sorted by phase, then by
section `order`, then in emission order:

| Phase         | Typical content                                                   |
|---------------|-------------------------------------------------------------------|
| `VARIABLES`   | (filled by `ctx.var`)                                             |
| `PRE_MACHINE` | `include @Peripheral.cs`, `emulation CreateSwitch`                |
| `MACHINE`     | `mach create`                                                     |
| `PLATFORM`    | `machine LoadPlatformDescription`                                 |
| `PRE_LOAD`    | anything that needs the platform but not the firmware             |
| `FIRMWARE`    | `LoadELF` / `macro reset`                                         |
| `POST_LOAD`   | settings that need the firmware loaded                            |
| `CONFIG`      | quantum, performance                                              |
| `LOGGING`     | `logFile`, `logLevel`, `LogPeripheralAccess`                      |
| `INTERFACES`  | socket terminals, `connector Connect`                             |
| `HOOKS`       | `AddHook`, `AddWatchpointHook`                                    |
| `DEBUG`       | `StartGdbServer`                                                  |
| `PRE_START`, `START`, `POST_START` | around `start`                               |

### `WriteContext` API

| Call | Purpose |
|------|---------|
| `ctx.add(phase, text, comment=None)` | emit a command (may be multi-line) |
| `ctx.var("fw", "@C:/x.elf")` → `"$fw"` | declare an overridable `$fw ?= …` variable; names are made unique |
| `ctx.warn(msg)` / `ctx.error(msg)` | issues shown in the UI; **errors block Run** |
| `ctx.section("machine")` | read another section's model (e.g. the machine name) |
| `ctx.runtime` | `RuntimeInfo` during a live run (e.g. `default_log_file`), `None` when exporting |
| `ctx.path(p)` | wrap every **input** file path with it: during a run, a relative path that exists next to the configuration file becomes absolute (`path_literal(ctx.path(cfg.file))`) |

Helpers in `renode_web_ui.core`: `quote()` (picks `"…"` or `"""…"""`), `path_literal()` (`@path`,
Windows backslashes converted), `hex_literal()`, `is_int_literal()`.

## 2. Shape the form with UI hints

Without hints, a field's widget is chosen from its type:

| Python type                          | Widget                                       |
|--------------------------------------|----------------------------------------------|
| `bool`                               | checkbox                                     |
| `int`, `float` (`| None` → may be empty) | number box (honours `ge`/`le`)           |
| `str`                                | text box                                     |
| `Literal["a", "b"]`, `Enum`          | drop-down                                    |
| `list[str]`                          | list of text boxes with add / move / remove  |
| `list[SomeModel]`                    | list of cards (or a table, see `columns`)    |
| nested `BaseModel`                   | fieldset                                     |

`title` and `description` of `Field(...)` become the label and help text. Hints go in
`json_schema_extra={"ui": {...}}` (or use the `ui()` helper from `renode_web_ui/sections/_ui.py`):

| Hint | Applies to | Effect |
|------|------------|--------|
| `widget: "file"` (+ `accept: [".elf"]`, `save`, `directory`) | `str` | path box + server-side file browser (real Windows paths) |
| `widget: "files"` | `list[str]` | list of file pickers |
| `widget: "code"` (+ `rows`) | `str` | monospace editor, Tab inserts spaces |
| `widget: "peripheral"` (+ `kind: uart/cpu/ethernet/i2c/spi/gpio/any`) | `str` | completion from *Detect peripherals* |
| `widget: "hex"` | `str` | validates `0x…` numbers |
| `widget: "textarea"`, `"password"` | `str` | as named |
| `placeholder` | text inputs | placeholder text |
| `columns: ["a", "b"]` | `list[Model]` | table with these columns; other fields behind a "⋯" button |
| `item_widget: "peripheral"` | `list[str]` | widget for each item |

## 3. Importing existing scripts

When a user opens a `.resc`, each command is offered to each section (in tab order) through
`import_statement(stmt, ctx)`. Return `True` if you recognized it, after recording it in
`ctx.model(self)`. Commands nobody claims are **kept verbatim in Snippets**, so a section that does not
implement import still works; it just won't turn those commands into form fields.

```python
def import_statement(self, stmt, ctx):
    if stmt.matches(None, "Temperature") and len(stmt) == 3:   # "<anything> Temperature <value>"
        cfg = ctx.model(self)
        cfg.peripheral = stmt.word(0)
        cfg.temperature = float(ctx.value(stmt, 2).value)     # ctx.value resolves $variables
        return True
    return False
```

| `Statement` | |
|---|---|
| `stmt.tokens` | `Token(kind, value, raw)`; kinds: `word`, `string`, `path`, `var`, `expr` (backticks) |
| `stmt.matches("sysbus", None, "x")` | case-insensitive prefix match, `None` = any |
| `stmt.word(i)`, `stmt.raw`, `stmt.leading_comments` | |

| `ImportContext` | |
|---|---|
| `ctx.model(self)` | the model being filled |
| `ctx.value(stmt, i)` | token *i* with `$variables` substituted |
| `ctx.scratch(self)` | dict to pair commands (e.g. a terminal and its `connector Connect`) |
| `ctx.advance(phase)` | tell the importer where the script is (positions snippets) |
| `ctx.leave_unclaimed(stmt)` | give a statement back (from `finish_import`) |

`finish_import(ctx)` runs once at the end (see `interfaces.py`, which gives back terminals that were
never connected). A test that checks `generate(import(generate(p))) == generate(p)` is the easiest
way to make sure export and import agree (see `tests/test_generate_import.py`).

## 4. Live streams

If your commands open a TCP server, e.g. a socket-based bridge to a SPI or CAN peripheral, return it from
`streams()` and the Run tab shows a terminal for it, with two-way traffic over the websocket:

```python
from renode_web_ui.core import StreamSpec

def streams(self, cfg, ctx):
    return [StreamSpec(channel="uart:can0", port=cfg.port, label="CAN bridge")]
```

## 5. Settings and project data

* Project files (`*.renode.json`) store each section's model under its `id`. Data of a section whose
  plugin is not installed is **kept** when saving, so projects can travel between machines safely.
* Add fields with defaults when you evolve a model; old projects then still load. Renaming a field needs a
  `model_validator(mode="before")` that migrates old data.

## 6. Frontend code (`ui_script`)

Set `ui_script = Path(__file__).with_name("panel.js")` on the section. The file is served as an ES module
and its default export receives the extension API:

```js
export default function setup({ registerWidget, registerTab, api, live, h, toast, app, onProjectChange }) {
  registerWidget("color", (fc) => {             // fc = {schema, ui, value, set(v), path, ...}
    const inp = h("input", { type: "color", value: fc.value });
    inp.oninput = () => fc.set(inp.value);
    return inp;
  });
  registerTab({ id: "leds", title: "LEDs", render(container, app) { /* build DOM */ } });
  live.on("uart:term_usart2", (text) => { /* raw UART data */ });
}
```

| API | |
|---|---|
| `registerWidget(name, fn)` | used by fields with `ui.widget == name` |
| `registerTab({id, title, render})` | adds a page below the sections |
| `api.get/post/put(url, body)` | REST calls; e.g. `api.post("/api/run/command", {command})` |
| `live.on(channel, fn)` | `status`, `monitor`, `log`, `uart:<name>`, or `*` |
| `live.send({type: "send", channel, data})` | write to a stream; `{type: "command", data}` runs a Monitor command |
| `app.project`, `app.run.status`, `onProjectChange(fn)` | current state |
| `h(tag, attrs, ...children)`, `toast(msg)` | DOM helpers from `static/js/dom.js` |

The whole frontend is plain ES modules with no build step. Edit `renode_web_ui/static/` and reload the page.
Colours and spacing are CSS variables at the top of `static/css/app.css`. `static/js/terminal.js` is the
single place to swap in xterm.js if you need full VT100 support.

## 7. Replacing a built-in section

A plugin section with the same `id` as a built-in one replaces it, which is useful for a
company-specific Firmware tab. The quickest way is to subclass:

```python
from renode_web_ui.core import Phase
from renode_web_ui.sections.firmware import FirmwareSection

class OurFirmware(FirmwareSection):
    id = "firmware"   # repeat the id: plugin discovery only picks classes that define one
    title = "Firmware (ACME)"

    def emit(self, cfg, ctx):
        super().emit(cfg, ctx)
        ctx.add(Phase.POST_LOAD, "sysbus.cpu VectorTableOffset 0x08010000")  # our bootloader layout
```

## 8. Loading plugins

Sources, in order (later ones override earlier ones with the same `id`):

1. built-ins (`renode_web_ui/sections/__init__.py: BUILTIN_SECTIONS`)
2. installed packages declaring the entry point group `renode_web_ui.sections`:
   ```toml
   [project.entry-points."renode_web_ui.sections"]
   sensor = "my_package.sensor"          # a module, a Section class, or a register(registry) callable
   ```
3. plugin folders: *Settings → Plugin folders* and `--plugins DIR` (repeatable). Each `*.py` file or package
   folder is imported. It either defines `register(registry)` or just defines `Section` subclasses.

Plugin errors are shown in the UI (and printed in the console) and never stop the app.
