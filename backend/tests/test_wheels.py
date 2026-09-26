"""The local wheels every environment test installs from (Phase 8C): valid
wheels uv accepts offline, built with zipfile — no setuptools, no network."""

import shutil
import subprocess
import sys
import zipfile

from tests.wheels import build_test_index, build_wheel


def test_a_built_wheel_has_metadata_wheel_and_record(tmp_path):
    wheel = build_wheel(tmp_path, "tinyprint", "1.0", requires=["needsdep"])
    assert wheel.name == "tinyprint-1.0-py3-none-any.whl"
    names = set(zipfile.ZipFile(wheel).namelist())
    assert {"tinyprint/__init__.py", "tinyprint-1.0.dist-info/METADATA",
            "tinyprint-1.0.dist-info/WHEEL", "tinyprint-1.0.dist-info/RECORD"} <= names
    metadata = zipfile.ZipFile(wheel).read("tinyprint-1.0.dist-info/METADATA").decode()
    assert "Requires-Dist: needsdep" in metadata


def test_uv_installs_the_index_offline_into_a_fresh_venv(tmp_path):
    index = build_test_index(tmp_path / "wheels")
    uv = shutil.which("uv")
    assert uv, "uv is in the image (the worker extra)"
    venv = tmp_path / "venv"
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "UV_CACHE_DIR": str(tmp_path / "cache"),
           "UV_NO_CONFIG": "1", "UV_OFFLINE": "1", "UV_NO_INDEX": "1", "UV_FIND_LINKS": str(index)}
    subprocess.run([uv, "venv", str(venv), "--python", sys.executable], check=True, env=env)
    subprocess.run([uv, "pip", "install", "--python", str(venv / "bin/python"), "needsdep"],
                   check=True, env=env)
    out = subprocess.run([str(venv / "bin/python"), "-c", "import tinyprint; print(tinyprint.VERSION)"],
                         check=True, capture_output=True, text=True, env=env)
    assert out.stdout.strip() == "2.0"
