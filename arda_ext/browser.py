"""Open tabs in the user's own Brave, visibly. Opening only: no reading, no clicking."""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import quote_plus, urlparse

from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

SEARCH_URL = "https://www.google.com/search?q="


def find_brave() -> str | None:
    exe = Path("BraveSoftware/Brave-Browser/Application/brave.exe")
    for variable in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)"):
        root = os.environ.get(variable)
        if root and (Path(root) / exe).exists():
            return str(Path(root) / exe)
    return shutil.which("brave")


def second_monitor() -> tuple[int, int] | None:
    import mss

    with mss.mss() as screen:
        if len(screen.monitors) < 3:
            return None
        return screen.monitors[2]["left"], screen.monitors[2]["top"]


def open_tab(url: str, second: bool = False) -> str:
    """New tab in Brave. Only web addresses, so nothing else can be launched."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        return f"Açılmadı, web adresi değil: {url}"
    brave = find_brave()
    if not brave:
        return "Brave bulunamadı."
    where = second_monitor() if second else None
    if where:
        position = f"--window-position={where[0]},{where[1]}"
        subprocess.Popen([brave, "--new-window", position, url])
        return "Brave'de ikinci ekranda yeni pencere açıldı."
    subprocess.Popen([brave, url])  # no shell: the url is one argument
    return "Brave'de yeni sekme açıldı."


def _spec(name: str, description: str, argument: str, meaning: str) -> ToolSpec:
    return ToolSpec(
        name=name,
        description=description,
        parameters={
            "type": "object",
            "properties": {argument: {"type": "string", "description": meaning}},
            "required": [argument],
        },
    )


class SearchTab(BaseTool):
    tool_id = "tarayicida_ara"

    @property
    def spec(self) -> ToolSpec:
        return _spec(
            self.tool_id,
            "Kullanıcının Brave tarayıcısında, gözünün önünde yeni sekmede arama "
            "yapar. Yalnız kullanıcı istediğinde kullan.",
            "query",
            "Arama kutusuna yazılacak metin",
        )

    def execute(self, **params) -> ToolResult:
        message = open_tab(SEARCH_URL + quote_plus(params["query"]))
        return ToolResult(tool_name=self.tool_id, content=message, success=True)


class OpenTab(BaseTool):
    tool_id = "tarayicida_ac"

    @property
    def spec(self) -> ToolSpec:
        spec = _spec(
            self.tool_id,
            "Brave tarayıcısında verilen web adresini yeni sekmede açar.",
            "url",
            "https:// ile başlayan adres",
        )
        spec.parameters["properties"]["second_monitor"] = {
            "type": "boolean",
            "description": "Kullanıcı ikinci ekranda isterse true",
        }
        return spec

    def execute(self, **params) -> ToolResult:
        message = open_tab(params["url"], bool(params.get("second_monitor")))
        return ToolResult(tool_name=self.tool_id, content=message, success=True)


TOOLS = {tool.tool_id: tool for tool in (SearchTab, OpenTab)}
