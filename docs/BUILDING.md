# Building from source

Renode Web UI is a Python application with a plain HTML/JS frontend. **Nothing needs compiling**:
"building" means creating a Python environment with the dependencies. Optionally you can then package
everything as a wheel or as a single Windows `.exe`.

| You want to…                               | Section |
|--------------------------------------------|---------|
| run it from a checkout                     | [1](#1-run-from-source) |
| install through a corporate proxy          | [2](#2-behind-a-proxy) |
| run the tests / work on the code           | [3](#3-development-and-tests) |
| build `renode-web-ui.exe` for users        | [4](#4-windows-executable-exe) |
| build a wheel to install with `pip`        | [5](#5-wheel) |

## Prerequisites

* **Python 3.10 or newer**, on `PATH`. On Windows, tick "Add python.exe to PATH" in the installer, and check with
  `python --version`. If that opens the Microsoft Store, turn off the `python.exe` alias in
  *Settings → Apps → Advanced app settings → App execution aliases*.
* **Git**, or download the repository as a zip.
* **Renode**, to run real simulations ([releases](https://github.com/renode/renode/releases)). It is not
  needed to build, to run the tests, or to try the UI: `tools/fake_renode.py` stands in for it.

Dependency files (versions the test suite passed with):

| File | Contents |
|------|----------|
| `requirements.txt` | runtime: FastAPI, Uvicorn, Pydantic |
| `requirements-dev.txt` | runtime + pytest, pytest-asyncio, httpx |
| `requirements-package.txt` | runtime + PyInstaller |

## 1. Run from source

**Windows, one step:** double-click `run.bat`, or run it from a terminal. The first run creates `.venv` and
installs `requirements.txt`; every run starts the server and opens the browser. Arguments are passed through,
e.g. `run.bat --renode "D:\renode\renode.exe" --port 9000`.

**By hand** (any OS; on Linux/macOS use `.venv/bin/python` instead of `.venv\Scripts\python`):

```bat
python -m venv .venv
```

```bat
.venv\Scripts\python -m pip install -r requirements.txt
```

```bat
.venv\Scripts\python -m renode_web_ui
```

Run the last command from the repository root, so that Python finds the `renode_web_ui` package. To use the
`renode-web-ui` command from any folder instead, also install the package itself:
`.venv\Scripts\python -m pip install -e .`

Without Renode:

```bat
.venv\Scripts\python -m renode_web_ui --renode tools\fake_renode.py
```

## 2. Behind a proxy

pip needs to reach `pypi.org` and `files.pythonhosted.org`. Pick **one** of these ways to give it the proxy
(add `user:password@` before the host if your proxy needs a login):

* **On the command line**, for one install:

  ```bat
  .venv\Scripts\python -m pip install --proxy http://proxy.company.com:8080 -r requirements.txt
  ```

* **For the current terminal.** `run.bat` and `build_windows.ps1` then work unchanged:

  ```bat
  set PIP_PROXY=http://proxy.company.com:8080
  ```

  (PowerShell: `$env:PIP_PROXY = "http://proxy.company.com:8080"`.) `HTTPS_PROXY` works too.

* **Permanently, for your user**, in `%APPDATA%\pip\pip.ini` (Linux/macOS: `~/.config/pip/pip.conf`):

  ```ini
  [global]
  proxy = http://proxy.company.com:8080
  ```

`packaging\build_windows.ps1 -Proxy http://proxy.company.com:8080` passes the proxy to pip for you.

**The proxy inspects HTTPS** (errors like `CERTIFICATE_VERIFY_FAILED`): give pip your company's root
certificate. Ask IT for the `.pem` file, then use `--cert C:\certs\company-ca.pem`, or `cert = C:\certs\company-ca.pem`
in `pip.ini`. Avoid `--trusted-host`: it turns off certificate checks.

**No internet at all on the target PC.** Download the wheels on a machine that has access (same Python version
and OS), copy the folder, and install offline:

```bat
python -m pip download -r requirements.txt -d wheels
```

```bat
python -m pip install --no-index --find-links wheels -r requirements.txt
```

## 3. Development and tests

```bat
.venv\Scripts\python -m pip install -r requirements-dev.txt
```

```bat
.venv\Scripts\python -m pytest
```

The tests start the whole application against `tools/fake_renode.py`; Renode is not needed.
Frontend files (`renode_web_ui/static/`) are served as they are: edit and reload the page.
See [MODIFYING.md](MODIFYING.md) for worked examples.

## 4. Windows executable (.exe)

**Double-click `build.bat`** in the repository root (or run it in a terminal). Options are passed through:

```bat
build.bat -Proxy http://proxy.company.com:8080
```

```bat
build.bat -Clean
```

`-Clean` deletes `build\` and `dist\` first. `PIP_PROXY`, `HTTPS_PROXY` and `pip.ini` work as in section 2.
`build.bat` runs `packaging\build_windows.ps1` with the execution policy bypassed for that script only. That script:

1. creates `.venv` if needed and checks it is Python 3.10+;
2. installs `requirements-package.txt` (the runtime dependencies and PyInstaller);
3. runs PyInstaller with `packaging\renode-web-ui.spec`;
4. runs `packaging\make_release.py`.

The result, in `dist\`:

| File | What |
|------|------|
| `renode-web-ui.exe` | the application, one file (about 25 MB), with the Renode icon and version details (*Properties → Details*) |
| `renode-web-ui-<version>-windows.zip` | **what you give to users**: the `.exe`, [USER_GUIDE.md](USER_GUIDE.md), the example configuration, and `renode-web-ui.settings.example.json` |

The `.exe` starts the server in a console window, opens the browser, and stops when the window is closed. It accepts
the same options as `python -m renode_web_ui`, plus a configuration file to open
(`renode-web-ui.exe board.renode.json`, which is also what happens when a file is dropped on it). On an error at
start-up, the window stays open so the message can be read.

**Before you distribute it.** Change `__version__` in `renode_web_ui/__init__.py`: it names the zip and is shown in
*Properties → Details* and by `--version`. Configurations saved by users are plain JSON (`"format": 1`), and fields
that are added later get their default values, so old configurations keep opening in new versions.

**Preconfigure it for your company** (no rebuild needed): put `renode-web-ui.settings.json` next to the `.exe`
(it gives new users their starting settings, e.g. the Renode path), a `renode\` folder with Renode, or a
`renode-web-ui-data\` folder for portable use. See [USER_GUIDE.md, section 6](USER_GUIDE.md#6-for-administrators).

On other systems, the same spec file builds a native executable (without the icon and version details, which are
Windows-only):

```bash
.venv/bin/python -m pip install -r requirements-package.txt
```

```bash
.venv/bin/python -m PyInstaller --noconfirm packaging/renode-web-ui.spec
```

```bash
.venv/bin/python packaging/make_release.py
```

Notes:

* The executable contains Python and the frontend; Renode itself is **not** included. Users install
  Renode, or point *Settings → Renode executable* at it, or you ship it in a `renode\` folder next to the `.exe`.
* Plugins are not bundled: add plugin folders in *Settings → Plugin folders* (or in the preset file), or pass `--plugins DIR`.
* The `.exe` is not signed, so Windows SmartScreen warns on first start ("More info → Run anyway"). To sign it,
  run `signtool sign /fd SHA256 /a dist\renode-web-ui.exe` with your company's code-signing certificate, before `make_release.py`.
* A one-file executable unpacks itself to `%TEMP%` at start-up. Some antivirus products flag or slow this down;
  ask IT to allow the file, or build a folder instead of a single file. In the spec, replace `a.binaries, a.datas,` in `EXE(...)`
  by `[], exclude_binaries=True,` and add `coll = COLLECT(exe, a.binaries, a.datas, name="renode-web-ui")`.
* The icon is `packaging/renode-web-ui.ico`. Replace it to rebrand the `.exe` (the header logo is in Settings).
* PyInstaller builds for the OS it runs on: build the Windows `.exe` on Windows.

## 5. Wheel

```bat
.venv\Scripts\python -m pip install build
```

```bat
.venv\Scripts\python -m build --wheel
```

This produces `dist\renode_web_ui-0.1.0-py3-none-any.whl`. The wheel works on any OS. Install it in any
environment with `python -m pip install renode_web_ui-0.1.0-py3-none-any.whl` (it pulls the dependencies
through your proxy settings), then start it with `renode-web-ui`.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `No module named renode_web_ui` | Run from the repository root, or `pip install -e .` / install the wheel. |
| `No module named fastapi` | The dependencies are not in the Python you are using: run `.venv\Scripts\python`, not `python`. |
| pip times out or `ProxyError` | Section 2. Check the proxy address with your browser settings or IT. |
| `CERTIFICATE_VERIFY_FAILED` | Section 2, "The proxy inspects HTTPS". |
| Port 8765 already in use | `--port 9000`. |
| Page loads but says "Cannot reach the backend" / 401 | Open the full URL printed in the console: it contains the access token. |
| `run.bat` failed once and keeps failing | It deletes `.venv` after a failed install; fix the cause (often the proxy) and run it again. |
| `build.bat`: "PyInstaller failed" / missing module | `build.bat -Clean`. If `.venv` was made with another Python version, delete `.venv` too. |
| The built `.exe` closes at once | Run it from a Command Prompt to read the error. |
