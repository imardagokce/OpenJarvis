"""The Jarvis window: the same session as the terminal, without a terminal."""

from __future__ import annotations

import ctypes
import queue
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter.scrolledtext import ScrolledText

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE / "voice")]

BG, PANEL, FG, ACCENT = "#111418", "#1b2027", "#e6e8eb", "#4aa3ff"


class Output:
    """Stands in for stdout/stderr and hands the text to the window."""

    def __init__(self, lines: queue.Queue):
        self.lines = lines

    def write(self, text: str) -> int:
        self.lines.put(text)
        return len(text)

    def flush(self) -> None:
        pass


def main() -> None:
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass
    said: queue.Queue = queue.Queue()  # what is typed or clicked
    shown: queue.Queue = queue.Queue()  # what the session prints
    sys.stdout = sys.stderr = Output(shown)

    root = tk.Tk()
    root.title("Jarvis")
    root.geometry("900x700")
    root.configure(bg=BG)
    log = ScrolledText(
        root, wrap="word", bg=BG, fg=FG, font=("Segoe UI", 11),
        relief="flat", padx=14, pady=10, state="disabled",
    )
    bar = tk.Frame(root, bg=PANEL, padx=10, pady=10)
    entry = tk.Entry(
        bar, bg=BG, fg=FG, insertbackground=FG, font=("Segoe UI", 12), relief="flat"
    )

    def send(text: str | None = None) -> None:
        line = (text or entry.get()).strip()
        if line:
            said.put(line)
            entry.delete(0, "end")

    def button(label: str, color: str, command) -> tk.Button:
        return tk.Button(
            bar, text=label, command=command, bg=color, fg="white",
            relief="flat", font=("Segoe UI", 10, "bold"), padx=14,
        )

    yes = button("Evet", "#2e7d32", lambda: send("evet"))
    no = button("Hayır", "#8b2e2e", lambda: send("hayır"))
    bar.pack(side="bottom", fill="x")
    log.pack(side="top", fill="both", expand=True)
    entry.pack(side="left", fill="x", expand=True, ipady=6, padx=(0, 8))
    button("Gönder", ACCENT, send).pack(side="left")
    entry.bind("<Return>", lambda event: send())
    entry.focus()

    def poll() -> None:
        chunks = []
        while not shown.empty():
            chunks.append(shown.get())
        if chunks:
            text = "".join(chunks)
            log.configure(state="normal")
            log.insert("end", text)
            log.configure(state="disabled")
            log.see("end")
            if "ONAY GEREKİYOR" in text:
                yes.pack(side="left", padx=(8, 0))
                no.pack(side="left", padx=(4, 0))
                root.attributes("-topmost", True)
                root.attributes("-topmost", False)
                root.deiconify()
            if "cevap:" in text:
                yes.pack_forget()
                no.pack_forget()
        root.after(100, poll)

    def session() -> None:
        try:
            import listen

            listen.main(said)
        except BaseException:  # show it in the window instead of dying silently
            print(traceback.format_exc())

    threading.Thread(target=session, daemon=True).start()
    poll()
    root.mainloop()


if __name__ == "__main__":
    main()
