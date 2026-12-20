"""Launcher for the rvt-mcp server: python mcp/rvt_mcp_server.py [serve | compile ... | hot-reload ...]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from rvt_mcp.__main__ import main  # noqa: E402

sys.exit(main())
