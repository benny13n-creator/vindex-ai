"""Collect the dependency-free PWA DOM-unit contract in existing pytest CI."""
import shutil
import subprocess
from pathlib import Path


def test_pwa_install_dom_contract():
    node = shutil.which("node")
    assert node, "Node is required for the PWA install contract"
    root = Path(__file__).resolve().parents[1]
    result = subprocess.run(
        [node, "--test", str(root / "frontend-v2-ng/tests/pwa-install-contract.mjs")],
        cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=45,
    )
    assert result.returncode == 0, result.stdout + "\n" + result.stderr
