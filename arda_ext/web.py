"""A Brave window that Jarvis drives with Playwright (PLAN step 7).

It has its own profile under ~/.openjarvis, so it is not logged in to your
accounts. Sync Playwright only works on the thread that created it, while the
agent runs each tool on a new thread, so every call goes through one worker.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import browser
from extra import Tool

from openjarvis.security.ssrf import check_ssrf

PROFILE = Path.home() / ".openjarvis" / "brave-jarvis"
_worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="playwright")
_state: dict = {}


def _page():
    page = _state.get("page")
    if page and not page.is_closed():
        return page
    if "playwright" not in _state:
        from playwright.sync_api import sync_playwright

        _state["playwright"] = sync_playwright().start()
    context = _state.get("context")
    try:
        _state["page"] = context.new_page()
    except Exception:  # first use, or the window was closed
        where = browser.second_monitor() or (0, 0)
        context = _state["playwright"].chromium.launch_persistent_context(
            str(PROFILE),
            executable_path=browser.find_brave(),
            headless=False,
            no_viewport=True,
            args=[f"--window-position={where[0]},{where[1]}", "--start-maximized"],
        )
        _state["context"] = context
        _state["page"] = context.pages[0] if context.pages else context.new_page()
    return _state["page"]


def on_page(function):
    """Run function(page, **arguments) on the Playwright thread."""
    return lambda **params: _worker.submit(
        lambda: function(_page(), **params)
    ).result(timeout=55)


def _open(page, url: str) -> str:
    problem = check_ssrf(url)
    if problem:
        return f"Açılmadı: {problem}"
    page.goto(url, wait_until="domcontentloaded", timeout=30000)
    return _read(page)


def _read(page) -> str:
    text = page.inner_text("body", timeout=10000)[:5000]
    names = page.eval_on_selector_all(
        "a, button, [role=button], [role=link], input, textarea",
        "els => els.filter(e => e.offsetParent).map(e => (e.innerText || e.placeholder"
        " || e.getAttribute('aria-label') || '').trim()).filter(t => t).slice(0, 60)",
    )
    return f"{page.title()}\n{page.url}\n\n{text}\n\nTıklanabilir: {' | '.join(names)}"


def _find(page, text: str):
    for locator in (
        page.get_by_role("button", name=text),
        page.get_by_role("link", name=text),
        page.get_by_label(text),
        page.get_by_placeholder(text),
        page.get_by_text(text),
    ):
        if locator.count():
            return locator.first
    raise LookupError(f"Sayfada bulunamadı: {text}")


def _click(page, text: str) -> str:
    _find(page, text).click(timeout=8000)
    page.wait_for_load_state("domcontentloaded")
    return f"Tıklandı: {text}. Şu an: {page.title()}"


def _fill(page, field: str, text: str, enter: str = "") -> str:
    box = _find(page, field) if field else page.get_by_role("textbox").first
    box.fill(text, timeout=8000)
    if enter:
        box.press("Enter")
    return "Yazıldı."


def _highlight(page, text: str) -> str:
    page.bring_to_front()
    element = _find(page, text)
    element.scroll_into_view_if_needed(timeout=8000)
    element.evaluate(
        "e => { const old = e.style.cssText;"
        " e.style.cssText += ';position:relative;z-index:2147483647;"
        "outline:4px solid #ffd400;box-shadow:0 0 0 9999px rgba(0,0,0,.65)';"
        " setTimeout(() => e.style.cssText = old, 6000); }"
    )
    return f"Sayfada aydınlattım: {text}"


def tools() -> dict:
    url = ("url", "https:// ile başlayan adres")
    name = ("text", "Sayfada görünen yazı")
    made = [
        Tool("web_ac", "Jarvis'in kendi Brave penceresinde sayfa açar ve okur.",
             on_page(_open), [url], timeout=60),
        Tool("web_oku", "O penceredeki sayfayı ve tıklanabilirleri okur.",
             on_page(_read), timeout=60),
        Tool("web_goster", "Sayfadaki bir yeri aydınlatıp gerisini karartır.",
             on_page(_highlight), [name], timeout=60),
        Tool("web_tikla", "Sayfada bir düğme veya bağlantıya tıklar.",
             on_page(_click), [name], timeout=60),
        Tool("web_yaz", "Sayfadaki bir alana yazı yazar.", on_page(_fill),
             [("field", "Alanın adı, boşsa ilk kutu"), ("text", "Yazılacak metin"),
              ("enter", "Enter'a basılacaksa 'evet', isteğe bağlı")], timeout=60),
    ]
    return {tool.tool_id: tool for tool in made}
