"""Run the unittest suites that ship next to the scripts, so CI exercises them.
They use fakes only: no GPU, no network, no key."""
import importlib.util
import os
import shutil
import subprocess
import sys

import pytest

from conftest import SCRIPTS

REQUIRED = os.environ.get("LTN_REQUIRE_VIEWER_E2E") == "1"


@pytest.mark.parametrize("name, modules", [
    ("test_agy_model.py", []),           # wsl.exe and the API are fakes
    ("test_groq_resume.py", ["requests"]),
    ("test_no_audio_slides.py", []),
    ("test_no_gpu_route.py", []),        # skips its own end-to-end part without tools
])
def test_suite(name, modules):
    lacking = [m for m in modules if importlib.util.find_spec(m) is None]
    if lacking:
        pytest.skip(f"needs {lacking}")
    r = subprocess.run([sys.executable, "-B", os.path.join(SCRIPTS, name)],
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=600)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]


def test_the_audio_plus_pdf_route_really_ran():
    """In the CI job that installs the tools, the end-to-end part must not skip."""
    if not REQUIRED:
        pytest.skip("LTN_REQUIRE_VIEWER_E2E is not set")
    assert shutil.which("ffmpeg") and shutil.which("pandoc")
    assert importlib.util.find_spec("fitz") and importlib.util.find_spec("requests")
