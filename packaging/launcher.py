"""Entry script for PyInstaller (it cannot freeze a package's __main__ with relative imports)."""

from renode_web_ui.__main__ import main

raise SystemExit(main())
