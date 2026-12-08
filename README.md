# Renode Web UI

A browser GUI for [Renode](https://renode.io) that builds `.resc` scripts from forms and runs them
live, with UART terminals, the Renode Monitor and the log in the same page.

![Editing hooks with the live .resc preview](docs/images/editor.png)

* **Forms instead of hand-written scripts**: machine and `.repl` platforms, custom C# peripherals,
  firmware (`LoadELF` / `LoadHEX` / `LoadBinary`, vector table, PC, reload on reset), communication
  interfaces, logging, hooks, GDB, timing options, variables and free-form snippets.
* **Live `.resc` preview** next to the form, with validation (errors block Run, warnings don't).
* **Open existing `.resc` files**: known commands fill the forms and everything else is kept in Snippets.
* **Run**: starts Renode headless, shows each socket UART as a two-way terminal, plus a Monitor console
  (Pause / Resume / Reset / Step / any command) and the live log.
* **Peripheral detection**: asks Renode for the platform's peripherals and offers them as completions.
* **Easy to extend**: each tab is one Python class; the form is generated from its pydantic model.
  Plugins add tabs, replace built-in ones, add widgets or whole pages. See [docs/EXTENDING.md](docs/EXTENDING.md).
* Windows first (paths, sockets instead of PTYs, no orphan Renode processes), but it runs on Linux and macOS too.

The generated script is plain Renode: `renode my_project.resc` works without the GUI.

## Quick start (Windows)

Requirements: Python 3.10+ and [Renode](https://github.com/renode/renode/releases) (the `.msi` installer or the portable zip).

```bat
git clone https://github.com/boulisshugo/renode-web-ui
cd renode-web-ui
run.bat
```

`run.bat` creates a virtual environment from `requirements.txt` on first use, starts the server and
opens the browser. **Behind a proxy**, run `set PIP_PROXY=http://proxy.company.com:8080` first.
If Renode is not in `C:\Program Files\Renode` or on `PATH`, set its location in **Settings**
(or start with `run.bat --renode "D:\tools\renode\renode.exe"`).

By hand, on any OS (`.venv\Scripts\python` on Windows):

```bash
python -m venv .venv
```

```bash
.venv/bin/python -m pip install -r requirements.txt
```

```bash
.venv/bin/python -m renode_web_ui
```

Everything about building (proxies and HTTPS inspection, offline installs, the `.exe`, wheels,
troubleshooting) is in **[docs/BUILDING.md](docs/BUILDING.md)**.

To try the UI **without Renode**, point it at the bundled stand-in (it is not a simulator, it only
answers like one):

```bash
python -m renode_web_ui --renode tools/fake_renode.py
```

Then **Open…** `examples/projects/stm32f4_demo.renode.json`, a ready-made project for Renode's
STM32F4 Discovery board with a socket UART, two hooks and GDB.

### Command line

```
renode-web-ui [--port 8765] [--no-browser] [--renode PATH] [--plugins DIR]... [--settings FILE]
```

The server listens on `127.0.0.1` only. The URL it prints contains an access token, because hooks and
snippets can run arbitrary Python inside Renode.

### Single `.exe`

```powershell
.\packaging\build_windows.ps1     # -> dist\renode-web-ui.exe   (-Proxy http://host:port if needed)
```

It uses PyInstaller with `packaging/renode-web-ui.spec`; see [docs/BUILDING.md](docs/BUILDING.md#4-single-executable-pyinstaller).

## Using it

1. **Machine**: add your `.repl` file(s) and, if any, the custom peripheral `.cs` files.
   Click **Detect peripherals** (bottom left) to get completion for UART/CPU names.
2. **Firmware**: add images. For `.hex`/`.bin` on Cortex-M, set the vector table offset.
3. **Interfaces**: choose how each UART is exposed:
   * *socket* (default): a raw TCP port, shown as a terminal in the Run tab. Any tool can connect to it as
     well, e.g. PuTTY in "Raw" mode on `localhost:4321`, or a Python script.
   * *file*: write the output to a file.
   * *analyzer*: a Renode window (only visible if Renode is not headless, see Settings).
4. **Logging / Hooks / Debug / Simulation**: optional.
5. **Run** (top right). **Save** writes `name.renode.json` (the project) and `name.resc` (the script) side by side.

**Open…** accepts project files and any `.resc`. Commands the GUI does not model stay in **Snippets**
at the same place in the script, so nothing is lost.

![Run tab: UART terminal and Renode Monitor](docs/images/run.png)

*Screenshots made with the bundled fake Renode (`node tools/screenshots.js` regenerates them), so the UART
shows its demo output rather than real firmware.*

## Customizing

* **Without changing the code:** Settings (Renode path, extra arguments, header logo, plugin folders) and
  plugins: one Python file adds a tab. See [docs/EXTENDING.md](docs/EXTENDING.md), and the examples in
  `examples/plugins/`.
* **Changing the code:** [docs/MODIFYING.md](docs/MODIFYING.md) is a cookbook with tested, step-by-step examples:
  * add a field to a tab;
  * add a UART backend;
  * restyle the page or change the logo;
  * add a Run-tab button;
  * add an API endpoint;
  * adapt to your Renode version;
  * extend the fake Renode;
  * regenerate the screenshots.

## Project layout

```
renode_web_ui/
  core/        tokenizer, Section API, registry/plugins, writer, reader, project files
  sections/    built-in tabs (each one is an example of a plugin)
  runtime/     Renode process, Monitor client, UART/log bridges, settings
  server/      FastAPI app (REST + websocket)
  static/      frontend: plain HTML/CSS/ES modules, no build step
examples/plugins/   network.py (Python only), led_panel/ (with a custom tab and widget)
examples/projects/  stm32f4_demo.renode.json (sample project)
tools/fake_renode.py  Monitor stand-in for tests and UI work
docs/          ARCHITECTURE.md, EXTENDING.md, MODIFYING.md, images/
```

## Development

```bash
python -m pip install -r requirements-dev.txt
```

```bash
python -m pytest
```

The tests run the whole stack (process, Monitor, sockets, websocket) against `tools/fake_renode.py`.
After an intended change to the generated script, update the golden file with `UPDATE_GOLDEN=1 pytest`.

## Status and known limits

* Tested end to end against the fake Renode. The Renode-specific details to check against your Renode
  version are all in one place:
  * the command-line flags (auto-detected from `--help`, see `runtime/renode.py`);
  * the Monitor line ending and the error patterns (configurable in Settings);
  * `logFile @path true` (turn off "Flush after each write" in Logging if your version rejects the second argument).
* Paths containing spaces are written as `@"C:/My Files/x.elf"`.
* One simulation at a time per server; one machine per project. Multi-machine setups can go in Snippets for now.

## Credits

Renode is developed by [Antmicro](https://antmicro.com). The logo in `renode_web_ui/static/img/renode-logo.svg`
is Renode's icon, unmodified, from the [Renode repository](https://github.com/renode/renode)
(`tools/packaging/linux/icons/scalable/apps/renode.svg`, MIT license, © Antmicro). Renode and its logo are
trademarks of Antmicro. This project is an independent front end and is not affiliated with Antmicro.
`tests/golden/renode_stm32f4_discovery.resc` is Renode's `scripts/single-node/stm32f4_discovery.resc`, used
as an import test.
