"""Check optional browser entry points without needing a browser in CI."""
import subprocess
import sys
import unittest
from pathlib import Path


class ToolImports(unittest.TestCase):
    def test_browser_modules_from_clean_checkout(self):
        root = Path(__file__).resolve().parents[1]
        # A new interpreter avoids the path adjustments in tests/__init__.py.
        code = """
import importlib
from pathlib import Path
import sys
from unittest.mock import MagicMock

sys.modules['playwright.sync_api'] = MagicMock()
for path in sorted(Path('scripts').glob('*smoke*.py')) + [Path('scripts/record_demo.py')]:
    importlib.import_module('scripts.' + path.stem)
"""
        subprocess.run([sys.executable, "-E", "-c", code], cwd=root, check=True)
