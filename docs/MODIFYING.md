# Modifying Renode Web UI: worked examples

This cookbook shows how to change the application itself. To add a feature **without touching the code**
(a new tab shipped as a plugin), read [EXTENDING.md](EXTENDING.md) first. It is often the better choice.

The code of recipes 1, 2, 5 and 6 below was applied to a copy of this repository and checked with
`pytest` (and in the browser for recipe 5) before it was written here.

## Where things are

| I want to change…                               | File(s)                                              |
|-------------------------------------------------|------------------------------------------------------|
| what a tab contains or which commands it writes | `renode_web_ui/sections/<tab>.py`                    |
| the order/phases of the generated script        | `renode_web_ui/core/section.py` (`Phase`), `core/writer.py` |
| how `.resc` files are read                      | `core/resc.py` (tokenizer), `core/reader.py`         |
| how Renode is started / which flags             | `runtime/renode.py`                                  |
| talking to the Monitor (prompt, errors)         | `runtime/monitor.py`, Settings tab                   |
| the Run tab                                     | `static/js/run.js`, `static/js/terminal.js`          |
| forms, widgets, file picker                     | `static/js/form.js`, `static/js/widgets.js`          |
| header, layout, colours, logo                   | `static/index.html`, `static/css/app.css`, Settings → Header logo |
| REST / websocket API                            | `renode_web_ui/server/app.py`                        |
| settings (stored per user)                      | `runtime/settings.py`                                |
| recent configurations, file given at start-up    | `runtime/recent.py`, `server/app.py` (`/api/project/...`), `__main__.py` |
| the `.exe` (icon, version details, release zip)  | `packaging/` (`renode-web-ui.spec`, `make_release.py`), `build.bat` |

Setup for development:

```bash
python -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements-dev.txt
```

```bash
.venv/bin/python -m renode_web_ui --renode tools/fake_renode.py
```

On Windows use `.venv\Scripts\...`. Frontend files are served straight from `renode_web_ui/static/`: edit
and reload the page, nothing to build. Python changes need a restart of the server.

---

## 1. Add a field to a built-in tab

**Goal:** Firmware gets a "Load symbols from" file, which writes `sysbus LoadSymbolsFrom @app.elf`. This is useful
when the image is a HEX file but you want symbol names in hooks and logs.

`renode_web_ui/sections/firmware.py`:

1. **The field.** Adding it to the model is enough to get it in the form. Insert it before `reload_on_reset`:

   ```python
   class FirmwareConfig(BaseModel):
       ...
       symbols_from: str = Field(
           "",
           title="Load symbols from",
           description="ELF whose symbols are loaded without its code (sysbus LoadSymbolsFrom), e.g. for a HEX image.",
           json_schema_extra=ui("file", accept=[".elf", ".axf", ".out"]),
       )
       reload_on_reset: bool = Field(...)
   ```

   The default (`""`) keeps old project files loading unchanged.

2. **Write it**: in `emit`, before the vector table line:

   ```python
           if cfg.symbols_from.strip():
               body.append(f"sysbus LoadSymbolsFrom {ctx.var('symbols', path_literal(cfg.symbols_from))}")
           if cfg.vector_table_offset:
               ...
   ```

3. **Read it back** when a `.resc` is opened: at the **top** of `_apply`. It must come before the
   `sysbus Load…` branch, which rejects unknown `sysbus` commands.

   ```python
       def _apply(self, stmt, ctx, cfg) -> bool:
           if stmt.matches("sysbus", "LoadSymbolsFrom") and len(stmt) == 3:
               cfg.symbols_from = ctx.value(stmt, 2).value
               return True
           ...
   ```

4. **Test it** (`tests/test_generate_import.py`):

   ```python
   def test_load_symbols_from_round_trip(registry):
       p = default_project(registry)
       p.models["machine"].platforms = ["a.repl"]
       p.models["firmware"].images = [FirmwareImage(kind="hex", path="C:/fw/app.hex")]
       p.models["firmware"].symbols_from = "C:/fw/app.elf"
       text = generate(registry, p).text
       assert "sysbus LoadSymbolsFrom $symbols" in text
       imported, _ = import_resc(registry, text)
       assert imported.models["firmware"].symbols_from == "C:/fw/app.elf"
       assert imported.models["snippets"].items == []   # recognized, not left as a snippet
   ```

Run `pytest`. If you changed what *existing* projects generate, `test_golden_script` fails on purpose:
review the difference, then accept it with `UPDATE_GOLDEN=1 pytest` and commit `tests/golden/full_project.resc`.

## 2. Add a choice to an existing option

**Goal:** a fourth way to expose a UART: `pty`, a pseudo-terminal (Linux/macOS), using
`emulation CreateUartPtyTerminal`.

`renode_web_ui/sections/interfaces.py`:

```python
Backend = Literal["socket", "analyzer", "file", "pty"]          # the drop-down gets the new value
```

In `InterfacesSection.emit`, a new branch:

```python
            elif u.backend == "pty" and u.path.strip():
                name = terminal_name(u.peripheral)
                ctx.add(Phase.INTERFACES, f"emulation CreateUartPtyTerminal {quote(name)} {quote(u.path)}")
                ctx.add(Phase.INTERFACES, f"connector Connect {u.peripheral} {name}")
```

In `validate`, reuse the "Output file" field and warn Windows users:

```python
            if u.backend in ("file", "pty") and not u.path.strip():
                ctx.error(f"{u.peripheral}: choose an output file.")
            if u.backend == "pty":
                ctx.warn(f"{u.peripheral}: pseudo-terminals do not exist on Windows.")
```

In `import_statement`, remember the terminal, then build the interface when it is connected:

```python
        if stmt.matches("emulation", "CreateUartPtyTerminal") and len(stmt) == 4:
            name, path = ctx.value(stmt, 2), ctx.value(stmt, 3)
            terms[name.value] = {"backend": "pty", "path": path.value, "stmt": stmt, "phase": ctx.phase}
            return True
        if stmt.matches("connector", "Connect") and len(stmt) == 4:
            ...
            if t.get("backend") == "pty":
                cfg.uarts.append(UartInterface(peripheral=periph.value, backend="pty", path=t["path"]))
            else:
                cfg.uarts.append(UartInterface(peripheral=periph.value, backend="socket", port=t["port"], telnet=t["telnet"]))
```

Also update the `description` of the `backend` field: it is the help text users see.
Test with `generate` then `import_resc`, as in recipe 1.

## 3. A new tab: built-in or plugin?

* **Plugin** (`examples/plugins/`, a folder in Settings, or a pip package): specific to your board, team
  or company, or optional. No change to this repository; see [EXTENDING.md](EXTENDING.md).
* **Built-in**: useful to every Renode user. Create `renode_web_ui/sections/my_tab.py` (copy
  `debug.py`, the smallest one), then add the class to `BUILTIN_SECTIONS` in
  `renode_web_ui/sections/__init__.py`. The list is explicit so packaging tools see the import.
  Choose `order` to place the tab (built-ins use 10–95). Add tests in `tests/`.

Both kinds use exactly the same `Section` API, so moving a plugin into the core later is a copy.

## 4. Change the look

* **Logo:** *Settings → Header logo* accepts any SVG/PNG. No code change; the page reloads it after Save.
  To change the default for everyone, replace `renode_web_ui/static/img/renode-logo.svg`. It is served
  by `GET /branding/logo` in `server/app.py`.
* **Colours, fonts, spacing:** the CSS variables at the top of `static/css/app.css`:

  ```css
  :root {
    --accent: #2f6fde;      /* buttons, active tab */
    --code-bg: #0f1420;     /* preview, terminals */
    --sans: "Segoe UI", system-ui, sans-serif;
  }
  ```

* **Title and header text:** `static/index.html` (`<title>` and the `.brand` element).
* **Hide the preview by default:** in `static/js/app.js`, `showTab()` reads `localStorage` key
  `renode-web-ui-preview`; treat a missing value as `"hidden"`.

## 5. Add a button to the Run tab

**Goal:** a "Show PC" button that prints the program counter.

`renode_web_ui/static/js/run.js`, in the `buttons` object of the `RunPanel` constructor:

```js
      pc: h("button", { title: "Print the program counter in the Monitor", onclick: () => this.cmd("sysbus.cpu PC") }, "Show PC"),
```

The order of the keys is the order of the buttons. In `onStatus`, add `"pc"` to the list of buttons
that are only enabled while Renode runs:

```js
    for (const k of ["stop", "pause", "resume", "reset", "step", "pc"]) this.buttons[k].disabled = !running;
```

`this.cmd(command)` sends any Monitor command through `POST /api/run/command`. The command and its output
appear in the Monitor console, and a failure shows a red toast. Reload the page to see the button.

## 6. Add a backend endpoint

**Goal:** `GET /api/run/script` returns the script exactly as the running Renode received it.

`renode_web_ui/server/app.py`, inside `create_app` with the other `/api/run/...` routes:

```python
    @app.get("/api/run/script", dependencies=auth)
    def run_script() -> dict[str, Any]:
        """The script of the current (or last) run, exactly as Renode received it."""
        path = state.session.script_path
        if path is None or not path.exists():
            raise HTTPException(404, "No simulation has been started yet")
        return {"path": str(path), "text": path.read_text(encoding="utf-8")}
```

* `dependencies=auth` makes the route require the access token, like every `/api` route. Only skip it for
  things an `<img>` or `<script>` tag must load (see `/branding/logo`).
* `state` gives access to the registry, the settings, the running `session` and the `hub` (websocket
  broadcast: `state.hub.publish("my-channel", data)`, received in the browser with
  `live.on("my-channel", fn)`).

Test (`tests/test_api.py` already has the `client` fixture and the fake Renode):

```python
def test_run_script_endpoint(client):
    assert client.get("/api/run/script").status_code == 404
    client.post("/api/run/start", json={"project": sample_project(client)})
    try:
        assert "mach create" in client.get("/api/run/script").json()["text"]
    finally:
        client.post("/api/run/stop")
```

From the browser: `api.get("/api/run/script")` (`static/js/api.js`).

## 7. Adapt to your Renode version

| Symptom | Where to look |
|---|---|
| Renode starts with a window, or refuses an option | `runtime/renode.py`: `detect_flags()` reads `--help`; `build_launch()` builds the command line. Extra options: *Settings → Extra Renode arguments*. |
| Commands hang until the timeout | the Monitor prompt regex `_PROMPT` in `runtime/monitor.py`; try *Settings → Monitor line ending*. |
| A failing command is shown as OK, or the reverse | *Settings → Monitor error patterns* (defaults in `runtime/settings.py`). |
| `logFile` is rejected | *Logging → Flush after each write* off (drops the `true` argument). |
| Peripheral detection finds nothing | `parse_peripherals()` in `runtime/introspect.py` parses the output of `peripherals`. Add a sample of your output to `tests/test_runtime.py`. |

## 8. Work without Renode: extend the fake

`tools/fake_renode.py` answers like the Monitor, so the UI and the tests run anywhere. When you add a
feature that depends on a command's output, teach the fake to answer it, in `FakeRenode.execute()`:

```python
        if cmd.endswith(".cpu") and len(words) == 2 and words[1] == "PC":
            return "0x8000184"
```

Use it from the UI with `--renode tools/fake_renode.py`, or in tests through the `fake_settings` fixture
(`tests/conftest.py`).

## 9. Regenerate the screenshots

After a visual change, update `docs/images/*.png` (Node.js and Playwright needed):

```bash
node tools/screenshots.js
```

The script starts the server with the fake Renode, opens `examples/projects/stm32f4_demo.renode.json`, and
captures the Hooks tab, the Script tab and the Run tab. Set `PYTHON` if `python3`/`python` is not
the interpreter where the app is installed, for example `PYTHON=.venv/bin/python node tools/screenshots.js`.

## Before you open a pull request

* `pytest` passes; new behaviour has a test.
* A change to what scripts contain → golden file updated on purpose (`UPDATE_GOLDEN=1 pytest`).
* New fields have defaults (old project files must still open).
* UI change → screenshots regenerated if they no longer match.
