import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import browser  # noqa: E402


def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(browser, "find_brave", lambda: "brave.exe")
    monkeypatch.setattr(browser.subprocess, "Popen", calls.append)
    return calls


def test_search_opens_one_tab_with_the_query(monkeypatch):
    calls = launched(monkeypatch)
    browser.SearchTab().execute(query="dolar kuru & euro")
    assert calls == [["brave.exe", browser.SEARCH_URL + "dolar+kuru+%26+euro"]]


def test_only_web_addresses_are_opened(monkeypatch):
    calls = launched(monkeypatch)
    for url in ("file:///C:/Windows", "calc.exe", "--headless", "javascript:alert(1)"):
        browser.OpenTab().execute(url=url)
    assert not calls
