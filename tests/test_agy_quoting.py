"""The shell script that --via agy writes: a quote in the folder path, or a line in the prompt, must stay
data and never become shell code. wsl.exe is a fake that keeps the script instead of running it."""
import os
import shlex
import types

import pytest

import gemini_asr

GOOD = "[00:00] " + "a sentence of the talk. " * 20


def staged_script(monkeypatch, folder, prompt):
    seen = []

    def run(cmd, *a, **k):
        if "input" in k:                       # the call that stages the script
            seen.append(k["input"].decode("utf-8"))
        return types.SimpleNamespace(stdout=GOOD.encode())

    monkeypatch.setattr(gemini_asr.subprocess, "run", run)
    monkeypatch.setattr(gemini_asr, "require_network_allowed", lambda *a: None)
    gemini_asr.call_agy(os.path.join(folder, "c.mp3"), prompt)
    return seen[0]


@pytest.mark.parametrize("name", ["Dr. O'Brien's talk", "a';touch INJECTED;'b"])
def test_quote_in_the_folder_path_stays_one_word(monkeypatch, tmp_path, name):
    folder = str(tmp_path / name)
    lines = staged_script(monkeypatch, folder, "p").splitlines()
    wsl = gemini_asr._wsl(folder)
    assert shlex.split(next(x for x in lines if x.startswith("cd "))) == ["cd", wsl]
    words = shlex.split(next(x for x in lines if x.startswith("timeout ")))
    assert words[words.index("--add-dir") + 1] == wsl


def test_prompt_line_cannot_end_the_heredoc(monkeypatch, tmp_path):
    lines = staged_script(monkeypatch, str(tmp_path), "before\nPROMPT_EOF\nafter").splitlines()
    start = next(i for i, x in enumerate(lines) if "<<'" in x)
    word = lines[start].split("<<'")[1].rstrip("'")
    end = lines.index(word, start + 1)
    assert "after" in "\n".join(lines[start + 1:end])
