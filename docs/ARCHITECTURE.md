# Architecture

```
Browser (plain ES modules, no build)                 Python (FastAPI, localhost only)
┌──────────────────────────────────────┐   REST    ┌────────────────────────────────────────────┐
│ app.js     tabs, project state,      │──────────▶│ server/app.py   API + static files + token │
│            preview, file actions     │           │                                            │
│ form.js    JSON schema → form        │           │ core/                                      │
│ widgets.js file picker, code, hex…   │           │   section.py   Section, Phase, contexts    │
│ run.js     Run tab                   │ WebSocket │   registry.py  built-ins + plugins         │
│ terminal.js UART / Monitor consoles  │◀─────────▶│   writer.py    project → .resc             │
│ ext: plugin ui_scripts               │           │   reader.py    .resc → project             │
└──────────────────────────────────────┘           │   resc.py      tokenizer / quoting         │
                                                   │   project.py   *.renode.json files         │
                                                   │ sections/      the built-in tabs           │
                                                   │ runtime/                                   │
                                                   │   session.py   one live run                │
                                                   │   renode.py    find + launch Renode.exe    │
                                                   │   monitor.py   telnet Monitor client       │
                                                   │   streams.py   UART sockets, log tail      │
                                                   │   hub.py       pub/sub to websockets       │
                                                   └──────────────┬─────────────────────────────┘
                                                                  │ --port N (Monitor), sockets, log file
                                                          ┌───────▼────────┐
                                                          │ Renode.exe     │
                                                          │ --disable-gui  │
                                                          └────────────────┘
```

## Data flow

1. **The project is the source of truth.** It is a JSON document `{name, sections: {id: data}}`. The
   browser edits it in place, keeps a draft in `localStorage` and sends it to the backend.
2. **Generation** (`core/writer.py`): each section validates its data and emits `(phase, text)` lines and
   `$variables`. The writer sorts the lines by phase and section order and prints them under phase headers.
   The result is a normal `.resc` that also works without the GUI (`renode script.resc`).
3. **Import** (`core/reader.py`): the tokenizer splits a script into statements. Assignments are collected
   first, so `$var` references can be resolved. Each statement is then offered to each section; the ones no
   section claims become Snippets at the same position.
4. **Run** (`runtime/session.py`):
   1. generate the script into `<workspace>/runs/<project>/`; if no log file is configured, a default one is added;
   2. start Renode with `--port <free port> --disable-gui --hide-log --plain`. Flags are detected from
      `--help` because they changed names over versions;
   3. connect to the Monitor and wait for its prompt, then send `include @script.resc`;
   4. start a `SocketBridge` for every `StreamSpec` (socket UARTs) and a `FileTail` on the log;
   5. all output goes through the `Hub` to every open websocket. Input from the browser goes back to the
      Monitor or to the right socket.
   6. Stop sends `quit`, then kills the process. On Windows, Renode is put in a Job Object, so it dies with the app.

## Why these choices

* **Sockets for UARTs.** Pseudo-terminals don't exist on Windows. `CreateServerSocketTerminal … false`
  (no telnet negotiation) works everywhere and other tools can connect to the same port.
* **Headless Renode plus a Monitor socket.** The GUI owns the user experience and Renode's windows stay
  out of the way. The generated script still runs in a normal Renode window.
* **Schema-driven forms.** Adding a feature means adding one Python file. The browser code is generic.
* **No frontend build.** Anyone can change the UI with a text editor; nothing to install besides Python.

## Security

The API can write files and run code in Renode: hooks and snippets execute Python. So:

* the server binds to `127.0.0.1` by default;
* every API call and the websocket need a random token, which is part of the URL the app opens;
* the file browser is a convenience for local use; do not expose the server on a network.

## Tests

* `tests/test_resc.py`: tokenizer and quoting.
* `tests/test_generate_import.py`: golden script (`UPDATE_GOLDEN=1 pytest` to regenerate), round trip,
  import of a real Renode demo script, validation.
* `tests/test_plugins.py`: plugin loading, overriding, unknown data preservation.
* `tests/test_runtime.py` and `tests/test_api.py`: live runs against `tools/fake_renode.py`, a small stand-in
  that speaks the Monitor protocol and serves socket terminals. With it, the whole stack is tested without
  Renode installed.
