#!/usr/bin/env python3
"""
mc-server-tester - Thin backward-compatible entrypoint.

Run without arguments (or with --gui) to open the modern PyQt6 GUI.
Run with CLI flags (-H, --check, -m, -c, -d, ...) for terminal mode (0 dependencies).
"""
import sys

from mc_server_tester.cli import main

if __name__ == "__main__":
    sys.exit(main())
