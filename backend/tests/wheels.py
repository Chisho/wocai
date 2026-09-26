"""Tiny pure-Python wheels for offline environment tests (Phase 8C). A wheel
is a zip: the package, METADATA, WHEEL and a RECORD of urlsafe-base64
sha256 lines. Nothing here needs setuptools or the network."""

from __future__ import annotations

import base64
import hashlib
import zipfile
from collections.abc import Sequence
from pathlib import Path

DEFAULT_PACKAGES = ("numpy", "pandas", "openpyxl", "pillow", "pypdf")


def _record_line(name: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{name},sha256={digest},{len(data)}"


def build_wheel(folder: Path, name: str, version: str, requires: Sequence[str] = ()) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    module = name.replace("-", "_")
    info = f"{module}-{version}.dist-info"
    files = {
        f"{module}/__init__.py": f'VERSION = "{version}"\n'.encode(),
        f"{info}/METADATA": (
            "Metadata-Version: 2.1\n"
            f"Name: {name}\nVersion: {version}\n"
            + "".join(f"Requires-Dist: {req}\n" for req in requires)
        ).encode(),
        f"{info}/WHEEL": b"Wheel-Version: 1.0\nGenerator: wocai-tests\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    record = "\n".join(_record_line(path, data) for path, data in files.items())
    files[f"{info}/RECORD"] = (record + f"\n{info}/RECORD,,\n").encode()
    wheel = folder / f"{module}-{version}-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, data in files.items():
            zf.writestr(path, data)
    return wheel


def build_test_index(folder: Path) -> Path:
    """The default packages at 1.0; tinyprint at 1.0 and 2.0 (Update moves
    the pin); needsdep 1.0 requires tinyprint (resolution)."""
    for name in DEFAULT_PACKAGES:
        build_wheel(folder, name, "1.0")
    build_wheel(folder, "tinyprint", "1.0")
    build_wheel(folder, "tinyprint", "2.0")
    build_wheel(folder, "needsdep", "1.0", requires=["tinyprint"])
    return folder
