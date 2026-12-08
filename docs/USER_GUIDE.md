# Renode Web UI: user guide

Renode Web UI lets you set up and run a [Renode](https://renode.io) simulation from your browser. You fill in
forms (board, firmware, UARTs, hooks…), and the application writes the Renode script and runs it. Your settings
are saved in a **configuration file** that you can reopen later or give to a colleague.

## 1. Install

You need two things:

1. **Renode**: install it from <https://github.com/renode/renode/releases> (the `.msi`), or ask your IT team.
2. **Renode Web UI**: unzip `renode-web-ui-<version>-windows.zip` anywhere, for example in `C:\Tools\`. There is
   nothing to install. The zip contains:

   | File | What it is |
   |------|------------|
   | `renode-web-ui.exe` | the application |
   | `USER_GUIDE.md` | this guide |
   | `examples\stm32f4_demo.renode.json` | an example configuration |
   | `renode-web-ui.settings.example.json` | for administrators, see [section 6](#6-for-administrators) |

## 2. Start

Double-click **`renode-web-ui.exe`**. A console window opens and your browser shows the application.
**Keep the console window open**: closing it closes the application and stops a running simulation.

* The first time, Windows may show "Windows protected your PC", because the file is not signed. Click
  **More info**, then **Run anyway**. If your company blocks it, ask IT to allow the file.
* If the browser does not open, copy the address printed in the console (`http://127.0.0.1:8765/?token=…`)
  into your browser. Use the **whole** address: the `token` part is the key that lets your browser in.
* You can start the application several times: the second one uses the next free port (8766, …).

**Tell it where Renode is.** If Renode is installed in the usual folder (`C:\Program Files\Renode`), it is found
automatically. Otherwise open **Settings** (top right), set **Renode executable** to your `Renode.exe` and click
**Save**. The bottom left of the page shows which Renode is used.

## 3. Create a configuration

1. **New** starts an empty configuration. Give it a name in the box next to the logo.
2. Go through the tabs on the left:
   * **Machine**: the board description (`.repl` files). Renode's own boards work too, for example
     `platforms/cpus/stm32f4.repl`. Then click **Detect peripherals** (bottom left) to get the UART and CPU
     names as suggestions.
   * **Firmware**: your `.elf`, `.hex` or `.bin` file(s).
   * **Interfaces**: one line per UART. *socket* shows it as a terminal in the Run tab.
   * **Logging**, **Hooks**, **Debug** (GDB), **Simulation**, **Variables**, **Snippets**: optional.
3. The panel on the right shows the generated Renode script and any problems. Red problems must be fixed
   before running. Click a problem to go to its tab.
4. **Run** (top right) starts Renode. The Run tab shows the UART terminals, the Renode Monitor and the log.
   **Stop** ends the simulation.

## 4. Save and reopen your configuration

| To… | Do this |
|-----|---------|
| save | **Save** (or Ctrl+S). The first time, choose a folder and a name. |
| save a copy under another name | **Save as…** |
| reopen a configuration | **Open…**, then choose the `.renode.json` file |
| reopen one you used recently | **Recent ▾**: the last 10 configurations you opened or saved. **×** removes one from the list. |
| start the application with a configuration | drag the `.renode.json` file onto `renode-web-ui.exe` |
| use an existing Renode script | **Open…** a `.resc` file. Its commands fill the forms; commands the application does not know are kept in **Snippets**, so nothing is lost. |

**Save** writes two files side by side:

* `my_board.renode.json`: **the configuration**. This is the file you reopen, keep in version control and share.
* `my_board.resc`: the Renode script made from it. Renode can run it without this application
  (`renode my_board.resc`, from the configuration's folder).

The title shows `•` when there are unsaved changes. Your work in progress is also kept by the browser, so
an accidental refresh or close of the tab does not lose it. Save it to a file all the same.

**Shortcut that opens a configuration.** Right-click `renode-web-ui.exe` → *Show more options* → *Create shortcut*.
Then right-click the shortcut → *Properties*, and add the configuration's path after the target, in quotes:

```
"C:\Tools\renode-web-ui\renode-web-ui.exe" "D:\projects\board\board.renode.json"
```

### Share a configuration with a colleague

Put the configuration and the files it uses in one folder, and use **paths relative to that folder**:

```
board\
  board.renode.json
  board.repl
  firmware\app.elf
```

In the forms, write `board.repl` and `firmware/app.elf` instead of `D:\projects\board\...`. (The file
browser fills in full paths; you can shorten them by hand.) When you run, a relative path that exists next to the
configuration is used from there. Send the whole folder (zip it, or put it in Git): it works wherever it is unzipped.
Paths to Renode's own files, like `platforms/cpus/stm32f4.repl`, need no change.

Your colleague opens `board.renode.json` with **Open…** (or drags it onto the `.exe`). If Renode is in another
place on their PC, they only change *Settings → Renode executable*. This setting is personal: it is not saved
in the configuration.

## 5. Where your files are

| What | Where |
|------|-------|
| your configurations | wherever you saved them |
| settings and the Recent list | `%APPDATA%\renode-web-ui\` (`settings.json`, `recent.json`) |
| scripts and logs of the last runs | `%APPDATA%\renode-web-ui\workspace\runs\<name>\` (*Settings → Workspace folder* changes it) |

The console window prints the settings file in use when the application starts.
**Portable use** (e.g. on a USB stick): create a folder named `renode-web-ui-data` next to `renode-web-ui.exe`.
Settings, the Recent list and run files then stay in that folder, and nothing is written to `%APPDATA%`.

## 6. For administrators

To give every new user ready-made settings (for example, Renode in a non-standard folder), put a
**`renode-web-ui.settings.json`** file next to `renode-web-ui.exe`. Start from
`renode-web-ui.settings.example.json` in the zip:

```json
{
  "renode_path": "C:/Program Files/Renode/bin/Renode.exe",
  "plugin_dirs": ["plugins"]
}
```

* It is read only by users who have no settings of their own yet. Their *Settings → Save* then creates their own file.
* Relative paths in it are relative to the folder of the `.exe`. So a shared folder that contains
  `renode-web-ui.exe`, `renode-web-ui.settings.json`, `plugins\` and `renode\` works from any drive letter.
* A Renode copied into a `renode` folder next to the `.exe` (`renode\Renode.exe` or `renode\bin\Renode.exe`) is found
  without any setting.
* Any setting from the Settings tab can be preset; the names are those in `%APPDATA%\renode-web-ui\settings.json`
  after a user has saved their settings.

## 7. Problems

| Problem | What to do |
|---------|-----------|
| The console window closes at once | Open a Command Prompt in the folder and run `renode-web-ui.exe` there: the error stays on screen. |
| "Cannot reach the backend" in the browser | The console window was closed, or the address lacks the `?token=…` part. Start the `.exe` again. |
| "Renode was not found" | *Settings → Renode executable*: choose `Renode.exe`, then **Save**. |
| Run says the script failed | The Run tab's Monitor shows Renode's message. Often a file path is wrong: check it in the tab named in the error. |
| A configuration from a colleague does not find the firmware | Its paths are absolute paths from their PC. Change them, or ask for relative paths ([section 4](#share-a-configuration-with-a-colleague)). |
| The antivirus deletes or blocks the `.exe` | Ask IT to allow it. It is a Python application packed in one file; it unpacks itself to `%TEMP%` when it starts. |
| Port 8765 is used by another program | Start it with another port: `renode-web-ui.exe --port 9000`. |

Command line options: `renode-web-ui.exe --help`.
