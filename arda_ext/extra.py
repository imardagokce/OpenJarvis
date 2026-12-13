"""News, page reading, Claude Code bridge and desktop control (PLAN steps 7-9).

Anything that changes something is not in core.READ_ONLY, so it asks first.
"""

from __future__ import annotations

import base64
import json
import os
import queue
import shutil
import subprocess
import threading
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote_plus

import httpx

from openjarvis.core.types import ToolResult
from openjarvis.tools._stubs import BaseTool, ToolSpec

NEWS_URL = "https://news.google.com/rss"
NEWS_REGION = "hl=tr&gl=TR&ceid=TR:tr"
VISION_MODEL = os.environ.get("ARDA_VISION_MODEL", "gemma4:12b")
WORKSPACE = Path(os.environ.get("ARDA_CLAUDE_DIR") or Path.home() / "JarvisProjects")

# Finished background jobs; the talk/type session reads these out.
notices: queue.Queue = queue.Queue()
background = False  # the session turns this on; one-shot "ask" waits instead


class Tool(BaseTool):
    """A function with string arguments, all required unless listed optional."""

    def __init__(self, name, description, run, args=(), timeout=30.0):
        self.tool_id = name
        self._run = run
        self._spec = ToolSpec(
            name=name,
            description=description,
            parameters={
                "type": "object",
                "properties": {
                    key: {"type": "string", "description": text} for key, text in args
                },
                "required": [key for key, text in args if "isteğe bağlı" not in text],
            },
            timeout_seconds=timeout,
        )

    @property
    def spec(self) -> ToolSpec:
        return self._spec

    def execute(self, **params) -> ToolResult:
        try:
            content, success = self._run(**params), True
        except Exception as exc:  # the model gets the reason and can say it
            content, success = f"Hata: {type(exc).__name__}: {exc}", False
        return ToolResult(tool_name=self.tool_id, content=content, success=success)


def news(topic: str = "") -> str:
    url = f"{NEWS_URL}/search?q={quote_plus(topic)}&{NEWS_REGION}" if topic else (
        f"{NEWS_URL}?{NEWS_REGION}"
    )
    response = httpx.get(url, timeout=15, follow_redirects=True)
    response.raise_for_status()
    items = ET.fromstring(response.content).findall("./channel/item")[:12]
    return "\n".join(
        f"- {item.findtext('title')} | {item.findtext('link')}" for item in items
    )


def read_page(url: str) -> str:
    from openjarvis.tools.web_search import WebSearchTool

    return WebSearchTool._fetch_url(url, max_chars=8000)  # checks private addresses


def _claude(exe: str, prompt: str) -> str:
    """Run `claude -p`; raise if it could not do the job (limit, error)."""
    from desktop import known_folder

    command = [exe, "-p", "--output-format", "json",
               "--permission-mode", "acceptEdits",
               "--allowedTools", "Read,Glob,Grep,Edit,Write,WebSearch,WebFetch"]
    for name in ("Desktop", "Personal"):
        command += ["--add-dir", str(known_folder(name))]
    # Claude Code uses its own login; our API keys are not handed to it.
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    done = subprocess.run(
        command,
        input=prompt,
        cwd=WORKSPACE,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=900,
    )
    try:
        reply = json.loads(done.stdout)
    except ValueError:
        reply = {"is_error": True, "result": done.stderr or done.stdout}
    if done.returncode or reply.get("is_error"):
        raise RuntimeError(str(reply.get("result"))[:300])
    return str(reply.get("result", ""))[-4000:]


def backup_agent(prompt: str) -> str:
    """NVIDIA, or local Gemma if that fails, writing only inside WORKSPACE."""
    from desktop import resolve
    from fallback import FallbackEngine
    from openjarvis.agents.orchestrator import OrchestratorAgent

    def inside(path: str) -> Path:
        target = resolve(path, base=WORKSPACE)
        if not target.is_relative_to(WORKSPACE.resolve()):
            raise PermissionError(f"Yalnız {WORKSPACE} içinde çalışabilirim.")
        return target

    def write(path: str, content: str) -> str:
        target = inside(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Yazıldı: {target}"

    path = ("path", "Proje klasörüne göre yol")
    tools = [
        Tool("oku", "Dosya okur.",
             lambda path: inside(path).read_text(encoding="utf-8")[:20000], [path]),
        Tool("listele", "Proje dosyalarını sayar.",
             lambda: "\n".join(str(p.relative_to(WORKSPACE))
                               for p in list(WORKSPACE.rglob("*"))[:200])),
        Tool("yaz", "Dosya yazar.", write, [path, ("content", "Dosyanın tamamı")]),
    ]
    agent = OrchestratorAgent(
        FallbackEngine(), "arda", tools=tools, max_turns=20, max_tokens=8000,
        system_prompt="Sen bir yazılımcısın. İstenen işi yaz aracıyla dosyalara "
        "yazarak tamamla, sonunda Türkçe kısa özet ver. Komut çalıştıramazsın.",
    )
    return agent.run(prompt).content or "Yedek model cevap vermedi."


def claude_code(prompt: str, model: str = "") -> str:
    """Claude Code first; the backup models when it cannot, or when asked."""
    WORKSPACE.mkdir(parents=True, exist_ok=True)
    exe = shutil.which("claude")

    def work() -> str:
        reason = "kullanıcı yedek model istedi"
        if exe and model != "yedek":
            try:
                return _claude(exe, prompt)
            except Exception as exc:
                reason = str(exc) or type(exc).__name__
        elif not exe:
            reason = "claude komutu yok"
        print(f"  (Claude kullanılmadı: {reason}. Yedek model çalışıyor.)", flush=True)
        return backup_agent(prompt)

    if not background:
        return work()

    def job() -> None:
        try:
            result = work()
        except Exception as exc:
            result = f"{type(exc).__name__}: {exc}"
        notices.put(f"Görev bitti. {result}")

    threading.Thread(target=job, daemon=True).start()
    return f"İş arka planda başladı, bitince haber vereceğim. Klasör: {WORKSPACE}"


def look_at_screen(question: str, monitor: str = "1") -> str:
    """Describe a screenshot with the local model; the image stays on this PC."""
    import mss
    import mss.tools

    with mss.mss() as screen:
        index = min(max(int(monitor or 1), 1), len(screen.monitors) - 1)
        shot = screen.grab(screen.monitors[index])
        png = mss.tools.to_png(shot.rgb, shot.size)
    response = httpx.post(
        "http://localhost:11434/api/chat",
        json={
            "model": VISION_MODEL,
            "stream": False,
            "messages": [
                {
                    "role": "user",
                    "content": question,
                    "images": [base64.b64encode(png).decode()],
                }
            ],
        },
        timeout=170,
    )
    response.raise_for_status()
    return response.json()["message"]["content"]


def click(x: str, y: str) -> str:
    import pyautogui

    pyautogui.click(int(x), int(y))
    return "Tıklandı."


def type_text(text: str) -> str:
    """Paste, because simulated typing drops Turkish letters."""
    import pyautogui
    import pyperclip

    pyperclip.copy(text)
    pyautogui.hotkey("ctrl", "v")
    return "Yazıldı."


def press(keys: str) -> str:
    import pyautogui

    pyautogui.hotkey(*[key.strip().lower() for key in keys.split("+")])
    return f"Basıldı: {keys}"


def move_window(direction: str = "right") -> str:
    """Send the active window to the other monitor."""
    import pyautogui

    side = "left" if direction.lower() in ("left", "sol") else "right"
    pyautogui.hotkey("win", "shift", side)
    return "Aktif pencere diğer ekrana taşındı."


def tools() -> dict[str, BaseTool]:
    made = [
        Tool("haberler", "Güncel haber başlıkları (Türkiye).", news,
             [("topic", "Konu, isteğe bağlı")]),
        Tool("sayfa_oku", "Bir web adresindeki sayfanın metnini okur.", read_page,
             [("url", "https:// ile başlayan adres")]),
        Tool("claude_kodu",
             "Kod, proje, araştırma, dosya düzenleme gibi her işi Claude Code'a "
             "yaptırır. Öncelikli araç budur.", claude_code,
             [("prompt", "Verilecek görevin tamamı, ayrıntılı"),
              ("model", "Kullanıcı başka model isterse 'yedek', isteğe bağlı")],
             timeout=1800),
        Tool("ekrani_gor", "Ekrana bakıp soruyu cevaplar.", look_at_screen,
             [("question", "Ekranda ne aranıyor"),
              ("monitor", "1 veya 2, isteğe bağlı")], timeout=180),
        Tool("tikla", "Ekranda verilen noktaya tıklar.", click,
             [("x", "Yatay piksel"), ("y", "Dikey piksel")]),
        Tool("yaz", "Aktif pencereye metin yazar.", type_text, [("text", "Metin")]),
        Tool("tus", "Klavye kısayoluna basar.", press,
             [("keys", "Örneğin ctrl+t veya enter")]),
        Tool("pencere_tasi", "Aktif pencereyi diğer monitöre taşır.", move_window,
             [("direction", "left veya right, isteğe bağlı")]),
    ]
    return {tool.tool_id: tool for tool in made}
