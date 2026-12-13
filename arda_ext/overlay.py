"""Darken all monitors except one rectangle. Usage: overlay.py x y w h seconds

A separate process, because tkinter cannot share a thread with the microphone
loop. Click the dark area to close it early.
"""

import ctypes
import sys
import tkinter as tk

HOLE = "#ff00fe"  # this color becomes fully transparent


def main() -> None:
    x, y, width, height, seconds = map(int, sys.argv[1:6])
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    metric = ctypes.windll.user32.GetSystemMetrics
    left, top, total_w, total_h = (metric(i) for i in (76, 77, 78, 79))  # all screens

    root = tk.Tk()
    root.overrideredirect(True)
    root.geometry(f"{total_w}x{total_h}+{left}+{top}")
    root.attributes("-topmost", True)
    root.attributes("-alpha", 0.7)
    root.attributes("-transparentcolor", HOLE)
    canvas = tk.Canvas(root, bg="black", highlightthickness=0)
    canvas.pack(fill="both", expand=True)
    pad = 8
    x0, y0 = x - left - pad, y - top - pad
    box = (x0, y0, x0 + width + 2 * pad, y0 + height + 2 * pad)
    canvas.create_rectangle(*box, fill=HOLE, outline="#ffd400", width=6)
    canvas.bind("<Button-1>", lambda event: root.destroy())
    root.after(seconds * 1000, root.destroy)
    root.mainloop()


if __name__ == "__main__":
    main()
