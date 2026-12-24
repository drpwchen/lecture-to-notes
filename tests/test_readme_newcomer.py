"""What a newcomer copies out of the two READMEs: links that land, text that claims nothing for them."""
import os
import re

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
READMES = ("README.md", "README.zh-TW.md")


def _read(name):
    with open(os.path.join(REPO, name), encoding="utf-8") as fh:
        return fh.read()


def _blocks(text, lang):
    return re.findall(rf"```{lang}\n(.*?)```", text, re.S)


def _anchors(text):
    """GitHub's heading ids: lower case, punctuation dropped, spaces to hyphens."""
    prose = re.sub(r"```.*?```", "", text, flags=re.S)
    heads = re.findall(r"^#{1,6} (.+)$", prose, re.M)
    return {re.sub(r"[^\w\- ]", "", h.strip().lower()).replace(" ", "-") for h in heads}


@pytest.mark.parametrize("name", READMES)
def test_links_inside_the_readmes_land_on_a_heading(name):
    for target, anchor in re.findall(r"\]\((README[\w.\-]*\.md)?#([^)]+)\)", _read(name)):
        assert anchor in _anchors(_read(target or name)), (name, target, anchor)


@pytest.mark.parametrize("name", READMES)
def test_no_text_to_paste_declares_there_is_no_patient_information(name):
    """Only the person who has the recording can say so: it must be a blank they fill in."""
    text = _read(name)
    prompts = [b for b in _blocks(text, "text") + re.findall(r"^> .+$", text, re.M) if "SKILL.md" in b]
    assert len(prompts) == 2, "the practice text and the one for the reader's own lecture"
    for p in prompts:
        outside = re.sub(r"【.*?】|\[.*?\]", "", p)
        assert not re.search(r"沒有病人|no patient|there is none", outside), p
    assert re.search(r"病人資料：【|Patient information: \[", prompts[1])


@pytest.mark.parametrize("name", READMES)
def test_claude_code_is_installed_and_put_on_the_path(name):
    """The installer leaves PATH alone, so without these lines `claude` is not found."""
    text = _read(name)
    ps, sh = "".join(_blocks(text, "powershell")), "".join(_blocks(text, "bash"))
    assert ps.index("claude.ai/install.ps1") < ps.index("SetEnvironmentVariable('PATH'")
    assert ps.index("SetEnvironmentVariable('PATH'") < ps.index("git clone")
    assert sh.index("claude.ai/install.sh") < sh.index(">> ~/.zshrc") < sh.index("git clone")
