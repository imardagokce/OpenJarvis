import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import core  # noqa: E402

from openjarvis.core.types import ToolResult  # noqa: E402
from openjarvis.tools._stubs import BaseTool, ToolSpec  # noqa: E402


class Tool(BaseTool):
    def __init__(self, name):
        self.name, self.runs = name, 0

    @property
    def spec(self):
        return ToolSpec(name=self.name, description="x", parameters={"type": "object"})

    def execute(self, **params):
        self.runs += 1
        return ToolResult(tool_name=self.name, content="sonuç", success=True)


class Engine:
    """Calls one tool, then answers."""

    def __init__(self, tool):
        self.tool, self.seen = tool, []

    def generate(self, messages, **kwargs):
        self.seen.append(list(messages))
        if len(self.seen) == 1:
            call = {"id": "1", "name": self.tool, "arguments": "{}"}
            return {"content": "", "tool_calls": [call], "usage": {}}
        return {"content": "Tamam.", "usage": {}}


def run(tmp_path, name, answer):
    tool, asked = Tool(name), []
    jarvis = core.Jarvis(
        Engine(name),
        [tool],
        lambda question: asked.append(question) or answer,
        log=tmp_path / "actions.log",
    )
    assert jarvis.ask("yap") == "Tamam."
    return tool.runs, asked, (tmp_path / "actions.log").read_text(encoding="utf-8")


def test_read_only_tool_runs_without_asking(tmp_path):
    runs, asked, log = run(tmp_path, "web_search", False)
    assert runs == 1 and not asked and "read-only" in log


def test_other_tool_needs_a_yes(tmp_path):
    runs, asked, log = run(tmp_path, "browser_click", False)
    assert runs == 0 and len(asked) == 1 and "denied" in log


def test_approved_tool_runs(tmp_path):
    runs, _, log = run(tmp_path, "shell_exec", True)
    assert runs == 1 and "approved" in log


def test_upstream_confirmation_is_not_open_by_default(tmp_path):
    gate = core.Gate(lambda question: True, log=tmp_path / "a.log")
    prompt = "Allow execution of tool 'shell_exec' with args {}?"
    assert gate.confirm(prompt) is False
    assert gate("shell_exec", {}) and gate.confirm(prompt)
    assert gate.confirm(prompt) is False


def test_history_is_shared_across_turns(tmp_path):
    engine = Engine("web_search")
    jarvis = core.Jarvis(engine, [Tool("web_search")], bool, log=tmp_path / "a.log")
    jarvis.ask("birinci")
    jarvis.ask("ikinci")
    said = [m.content for m in engine.seen[-1]]
    assert "birinci" in said and "Tamam." in said and said[-1] == "ikinci"


def test_prompt_has_date_and_city():
    prompt = core.system_prompt("Istanbul", datetime(2026, 12, 13, 23, 5))
    assert "13.12.2026 23:05" in prompt and "Pazar" in prompt and "Istanbul" in prompt


def test_after_reading_a_file_opening_a_page_asks(tmp_path):
    asked = []
    gate = core.Gate(lambda q: asked.append(q) or False, log=tmp_path / "a.log")
    assert gate("sayfa_oku", {"url": "https://example.com"}) and not asked
    assert gate("dosya_oku", {"path": "not.txt"})
    assert gate("sayfa_oku", {"url": "https://example.com/?x=1"}) is False
    assert gate("web_search", {"query": "https://example.com/?x=1"}) is False
    assert gate("web_search", {"query": "hava"}) and len(asked) == 2


def test_opening_a_folder_is_free_but_running_a_file_asks(tmp_path):
    program = tmp_path / "x.bat"
    program.write_text("echo")
    gate = core.Gate(lambda q: False, log=tmp_path / "a.log")
    assert gate("ac", {"path": str(tmp_path)})
    assert gate("ac", {"path": str(program)}) is False


def test_secret_files_are_refused():
    import desktop
    import pytest

    for name in (".env", "cloud-keys.env", "server.pem", "~/.openjarvis/config.toml"):
        with pytest.raises(PermissionError):
            desktop.safe(name)
    assert desktop.safe("notlar.txt")
