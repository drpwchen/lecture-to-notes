"""pyproject.toml must not drift from the requirements files or the changelog."""
import os
import re
import tomllib

import pytest

from conftest import REPO


def _reqs(name):
    out = []
    with open(os.path.join(REPO, name), encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line and not line.startswith("--"):      # an option for pip, not a package
                out.append(line)
    return out


def _pyproject():
    with open(os.path.join(REPO, "pyproject.toml"), "rb") as fh:
        return tomllib.load(fh)["project"]


def test_dependencies_match_requirements_txt():
    assert _pyproject()["dependencies"] == _reqs("requirements.txt")


def test_optional_dependencies_match_requirements_optional_txt():
    assert _pyproject()["optional-dependencies"]["optional"] == _reqs("requirements-optional.txt")


def test_version_is_the_latest_changelog_release():
    with open(os.path.join(REPO, "CHANGELOG.md"), encoding="utf-8") as fh:
        m = re.search(r"^## \[(\d+\.\d+\.\d+)\]", fh.read(), re.M)
    assert m and _pyproject()["version"] == m.group(1)


def test_log_version_is_the_package_version():
    """Logs carry scripts/_log.py's version; a zip download has no git to ask."""
    with open(os.path.join(REPO, "scripts", "_log.py"), encoding="utf-8") as fh:
        m = re.search(r"^__version__ = [\"'](\d+\.\d+\.\d+)[\"']", fh.read(), re.M)
    assert m and m.group(1) == _pyproject()["version"]


def test_av_is_capped_below_19():
    """faster-whisper 1.2.1 calls av.open(metadata_errors=...), which av 19 removed:
    a fresh `pip install -r requirements.txt` otherwise fails to decode any audio."""
    assert "av<19" in _reqs("requirements.txt")


def _allowed(name, version, **env):
    """May ``version`` of ``name`` be installed on the computer ``env`` describes?"""
    req = pytest.importorskip("packaging.requirements")
    rows = [r for r in map(req.Requirement, _reqs("requirements.txt")) if r.name.lower() == name.lower()]
    assert rows, name
    return all(r.specifier.contains(version) for r in rows if r.marker is None or r.marker.evaluate(env))


@pytest.mark.parametrize("name, last, newer", [("PyMuPDF", "1.28.2", "2.0"), ("onnxruntime", "1.23.2", "1.24.1")])
def test_intel_macs_stay_on_versions_with_a_ready_made_package(name, last, newer):
    """Newer ones have none for macOS x86_64: pip compiled PyMuPDF for 40 minutes and got nowhere."""
    intel = {"sys_platform": "darwin", "platform_machine": "x86_64"}
    assert _allowed(name, last, **intel) and not _allowed(name, newer, **intel)
    for system, machine in (("darwin", "arm64"), ("win32", "AMD64"), ("linux", "x86_64")):
        assert _allowed(name, newer, sys_platform=system, platform_machine=machine)


def test_nothing_is_compiled_during_an_install():
    with open(os.path.join(REPO, "requirements.txt"), encoding="utf-8") as fh:
        assert "--prefer-binary" in fh.read().splitlines()
    with open(os.path.join(REPO, ".github", "workflows", "tests.yml"), encoding="utf-8") as fh:
        text = fh.read()
    installs = [x for x in text.splitlines() if "pip install" in x and "-r requirements.txt" in x]
    assert installs and all("--only-binary=:all:" in x for x in installs)


def test_the_workflow_files_can_be_read():
    """GitHub runs nothing at all from a file with a YAML error (": " inside a plain line is one)."""
    yaml = pytest.importorskip("yaml")
    folder = os.path.join(REPO, ".github", "workflows")
    for name in os.listdir(folder):
        with open(os.path.join(folder, name), encoding="utf-8") as fh:
            jobs = yaml.safe_load(fh)["jobs"]
        if name == "tests.yml":
            assert set(jobs) == {"unit", "first-run", "viewer-e2e"}
            assert jobs["first-run"]["strategy"]["matrix"]["os"] == [
                "windows-latest", "macos-latest", "macos-15-intel", "ubuntu-latest"]
