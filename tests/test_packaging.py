"""pyproject.toml must not drift from the requirements files or the changelog."""
import os
import re
import tomllib

from conftest import REPO


def _reqs(name):
    out = []
    with open(os.path.join(REPO, name), encoding="utf-8") as fh:
        for line in fh:
            line = line.split("#", 1)[0].strip()
            if line:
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
