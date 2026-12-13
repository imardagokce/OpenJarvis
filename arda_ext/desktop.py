"""Files, programs and the screen (PLAN step 9).

Elements are found with Windows UI Automation, so their position is exact on
any monitor and scaling. The local vision model is only the fallback.
Keys, passwords and browser profiles are never read.
"""

from __future__ import annotations

import base64
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

from extra import VISION_MODEL, Tool

if sys.platform == "win32":
    try:  # physical pixels on both monitors, whatever their scaling
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass

SECRET = re.compile(
    r"(\.env($|\.)|cloud-keys|credentials|id_rsa|id_ed25519|\.(pem|key|pfx|kdbx)$"
    r"|[\\/]\.ssh[\\/]|[\\/]\.openjarvis[\\/](?!actions\.log)|[\\/]\.claude[\\/]"
    r"|[\\/]AppData[\\/])",
    re.I,
)
FOLDERS = {
    "Desktop": ("desktop", "masaüstü", "masaustu"),
    "Personal": ("documents", "belgeler", "belgelerim"),
    "{374DE290-123F-4565-9164-39C4925E467B}": ("downloads", "indirilenler"),
}


def known_folder(name: str) -> Path:
    """Real location; on Windows 11 the Desktop is often inside OneDrive."""
    try:
        import winreg

        key = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as handle:
            return Path(os.path.expandvars(winreg.QueryValueEx(handle, name)[0]))
    except (ImportError, OSError):
        return Path.home() / name


def resolve(path: str, base: Path | None = None) -> Path:
    """"masaüstü/ABC" or "ABC" means the Desktop unless a full path is given."""
    parts = Path(os.path.expandvars(path.strip().strip('"'))).expanduser()
    if parts.is_absolute():
        return parts.resolve()
    head, *rest = parts.parts or ("",)
    for name, aliases in FOLDERS.items():
        if head.casefold() in aliases:
            return known_folder(name).joinpath(*rest).resolve()
    return (base or known_folder("Desktop")).joinpath(parts).resolve()


def safe(path: str) -> Path:
    target = resolve(path)
    if SECRET.search(str(target) + (os.sep if target.is_dir() else "")):
        raise PermissionError(f"Gizli dosya/klasör, açılmaz: {target}")
    return target


def list_folder(path: str = "desktop") -> str:
    items = sorted(safe(path).iterdir(), key=lambda p: (p.is_file(), p.name.casefold()))
    lines = [f"{'[klasör] ' if p.is_dir() else ''}{p.name}" for p in items[:200]]
    return "\n".join(lines) or "Klasör boş."


def read_file(path: str) -> str:
    target = safe(path)
    if target.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        text = "\n".join(page.extract_text() or "" for page in PdfReader(target).pages)
    elif target.suffix.lower() == ".docx":
        from docx import Document

        text = "\n".join(p.text for p in Document(target).paragraphs)
    else:
        with target.open("rb") as file:
            raw = file.read(40000)
        if b"\0" in raw:
            return "Bu dosya metin değil."
        text = raw.decode("utf-8", errors="replace")
    return text[:10000] or "Dosya boş."


def open_path(path: str) -> str:
    """Like a double click: folders open in Explorer, programs and scripts run."""
    target = safe(path)
    os.startfile(target)  # noqa: S606 - asks for approval unless it is a folder
    return f"Açıldı: {target}"


def write_file(path: str, content: str) -> str:
    target = safe(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Yazıldı: {target}"


def move(source: str, target: str) -> str:
    origin, goal = safe(source), safe(target)
    if goal.is_dir():
        goal = goal / origin.name
    if goal.exists():
        return f"Hedef zaten var, üzerine yazılmadı: {goal}"
    shutil.move(origin, goal)
    return f"Taşındı: {goal}"


def delete(path: str) -> str:
    from send2trash import send2trash

    target = safe(path)
    send2trash(str(target))
    return f"Geri dönüşüm kutusuna gönderildi: {target}"


def run_command(command: str) -> str:
    """PowerShell, without our API keys in its environment."""
    env = {k: v for k, v in os.environ.items() if not k.endswith("_API_KEY")}
    done = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        capture_output=True,
        text=True,
        errors="replace",
        cwd=known_folder("Desktop"),
        env=env,
        timeout=110,
    )
    return (done.stdout + done.stderr).strip()[-6000:] or "Komut çalıştı, çıktı yok."


def find_element(name: str) -> tuple[int, int, int, int] | None:
    """Screen rectangle (x, y, width, height) of a visible element by its name."""
    import uiautomation as auto

    wanted = name.casefold()
    deadline = time.monotonic() + 8
    with auto.UIAutomationInitializerInThread():
        for window in auto.GetRootControl().GetChildren():  # front window first
            if window.Name == "Jarvis":
                continue
            for control, _ in auto.WalkControl(window, includeTop=True, maxDepth=14):
                if time.monotonic() > deadline:
                    return None
                rect = control.BoundingRectangle
                if (
                    wanted in (control.Name or "").casefold()
                    and rect.width() > 0
                    and rect.height() > 0
                    and not control.IsOffscreen
                ):
                    return rect.left, rect.top, rect.width(), rect.height()
    return None


def locate_by_sight(target: str) -> tuple[int, int, int, int] | None:
    """Approximate rectangle from the local vision model."""
    import mss
    import mss.tools

    question = (
        f'Find "{target}" in this screenshot. Answer only JSON: '
        '{"box_2d": [ymin, xmin, ymax, xmax]} scaled 0-1000, or {} if absent.'
    )
    with mss.mss() as screen:
        for monitor in screen.monitors[1:]:
            shot = screen.grab(monitor)
            image = base64.b64encode(mss.tools.to_png(shot.rgb, shot.size)).decode()
            reply = httpx.post(
                "http://localhost:11434/api/chat",
                json={
                    "model": VISION_MODEL,
                    "stream": False,
                    "format": "json",
                    "messages": [
                        {"role": "user", "content": question, "images": [image]}
                    ],
                },
                timeout=120,
            ).json()["message"]["content"]
            box = json.loads(reply).get("box_2d")
            if box and len(box) == 4:
                top, left, bottom, right = (float(v) / 1000 for v in box)
                return (
                    monitor["left"] + int(left * monitor["width"]),
                    monitor["top"] + int(top * monitor["height"]),
                    max(int((right - left) * monitor["width"]), 20),
                    max(int((bottom - top) * monitor["height"]), 20),
                )
    return None


def highlight(rect: tuple[int, int, int, int], seconds: int = 6) -> None:
    overlay = Path(__file__).with_name("overlay.py")
    subprocess.Popen([sys.executable, str(overlay), *map(str, rect), str(seconds)])


def show_on_screen(target: str) -> str:
    rect = find_element(target)
    exact = rect is not None
    rect = rect or locate_by_sight(target)
    if not rect:
        return f"Ekranda bulunamadı: {target}"
    highlight(rect)
    note = "" if exact else " (yeri tahmini)"
    return f"Ekranda aydınlattım{note}: {target}"


def click_element(target: str) -> str:
    import pyautogui

    rect = find_element(target)
    if not rect:
        return f"Ekranda bu adda bir öğe yok: {target}"
    x, y, width, height = rect
    pyautogui.click(x + width // 2, y + height // 2)
    return f"Tıklandı: {target}"


def tools() -> dict:
    path = ("path", "Yol. Kısa adlar masaüstüne göredir; 'indirilenler/x' olur")
    made = [
        Tool("klasor_listele", "Bir klasörün içindekileri sayar.", list_folder,
             [("path", "Klasör yolu, isteğe bağlı (masaüstü)")]),
        Tool("dosya_oku", "Metin, PDF veya Word dosyasını okur.", read_file, [path]),
        Tool("ac", "Klasör, dosya veya programı açar/çalıştırır.", open_path, [path]),
        Tool("dosya_yaz", "Dosya yazar.", write_file,
             [path, ("content", "Dosyanın tamamı")]),
        Tool("tasi", "Dosya veya klasörü taşır ya da yeniden adlandırır.", move,
             [("source", "Kaynak yol"), ("target", "Hedef yol")]),
        Tool("sil", "Geri dönüşüm kutusuna gönderir.", delete, [path]),
        Tool("komut_calistir", "PowerShell komutu çalıştırır.", run_command,
             [("command", "Komut")], timeout=120),
        Tool("ekranda_goster",
             "'Nerede?' sorularında: öğeyi ekranda aydınlatır, etrafını karartır.",
             show_on_screen, [("target", "Öğenin ekranda görünen adı")], timeout=150),
        Tool("tikla_ad", "Ekranda adı verilen öğeye tıklar.", click_element,
             [("target", "Öğenin ekranda görünen adı")], timeout=60),
    ]
    return {tool.tool_id: tool for tool in made}
