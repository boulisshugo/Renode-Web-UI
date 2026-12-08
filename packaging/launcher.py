"""Entry script for PyInstaller (it cannot freeze a package's __main__ with relative imports).

When the .exe is double-clicked, its console window closes as soon as the program ends:
on an error, keep it open so that the user can read the message.
"""

import sys
import traceback

from renode_web_ui.__main__ import main

try:
    code = main()
except SystemExit as exc:  # argparse --help / --version / bad options
    code = exc.code
except KeyboardInterrupt:
    code = 0
except Exception:
    traceback.print_exc()
    print("\nRenode Web UI stopped because of the error above.")
    try:
        input("Press Enter to close this window...")
    except (EOFError, KeyboardInterrupt):
        pass
    code = 1
sys.exit(code)
