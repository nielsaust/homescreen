from __future__ import annotations

from pathlib import Path
import tkinter as tk
from tkinter import font as tkfont

from PIL import Image, ImageOps, ImageTk


def title_lines(text, measure, width, max_lines=2):
    """Wrap even unbroken titles; cap the label without overflowing its tile."""
    remaining = " ".join(str(text).split())
    lines = []
    while remaining and len(lines) < max_lines:
        end = len(remaining)
        while end > 1 and measure(remaining[:end]) > width:
            end -= 1
        if end < len(remaining) and " " in remaining[:end]:
            end = remaining.rfind(" ", 0, end)
        line, remaining = remaining[:end].rstrip(), remaining[end:].lstrip()
        if remaining and len(lines) == max_lines - 1:
            while line and measure(line + "…") > width:
                line = line[:-1]
            line = line.rstrip() + "…"
        lines.append(line)
    return "\n".join(lines)


def artwork_background(source, size):
    """Keep the complete cover, padding mismatched aspect ratios before fading."""
    artwork = ImageOps.contain(source.convert("RGBA"), size, method=Image.Resampling.LANCZOS)
    image = Image.new("RGBA", size, (0, 0, 0, 255))
    image.alpha_composite(artwork, ((size[0]-artwork.width)//2, (size[1]-artwork.height)//2))
    width, height = size
    start = int(height * .35)
    alpha = Image.new("L", (1, height))
    alpha.putdata([int(238 * max(0, (y - start) / max(1, height - start - 1)) ** .8)
                   for y in range(height)])
    shade = Image.new("RGBA", size, (0, 0, 0, 0))
    shade.putalpha(alpha.resize((width, height)))
    return Image.alpha_composite(image, shade)


class ArtworkTile(tk.Canvas):
    """One event surface for artwork, gradient and caption (including swipes)."""

    def __init__(self, parent, title, kind, settings):
        # Grid owns the tile dimensions. A full-size requested canvas plus grid
        # padding would otherwise push the second column beyond the screen.
        super().__init__(parent, width=1, height=1,
                         bg="black", bd=0, highlightthickness=0,
                         highlightbackground=settings.button_color.get("down"))
        self.title, self.kind = title, kind
        self.title_font = tkfont.Font(self, family="Helvetica", size=-int(settings.menu_item_font_size), weight="bold")
        self.kind_font = tkfont.Font(self, family="Helvetica", size=-14)
        self._source = None
        self._draw_job = None
        self._last_size = None
        self._art = self.create_image(0, 0, anchor="nw")
        self._title = self.create_text(16, 0, anchor="sw", fill="white", font=self.title_font, justify="left")
        self._kind = self.create_text(16, 0, anchor="sw", fill="white", font=self.kind_font)
        self.bind("<Configure>", self._queue_draw)
        placeholder = Image.new("RGB", (360, 300), "#999999")
        with Image.open(Path(__file__).resolve().parents[3] / "images/buttons/music.png") as icon:
            icon = icon.convert("RGBA")
            placeholder.paste(icon, ((360-icon.width)//2, (300-icon.height)//2), icon)
        self.set_artwork(placeholder)

    def set_artwork(self, source):
        self._source = source.copy()
        self._last_size = None
        self._queue_draw()

    def _queue_draw(self, event=None):
        if self._draw_job is None:
            self._draw_job = self.after_idle(self._draw)

    def _draw(self):
        self._draw_job = None
        size = (self.winfo_width(), self.winfo_height())
        if min(size) < 2 or size == self._last_size:
            return
        self._last_size = size
        self.image = ImageTk.PhotoImage(artwork_background(self._source, size))
        self.itemconfigure(self._art, image=self.image)
        self.itemconfigure(self._title, text=title_lines(self.title, self.title_font.measure, max(1, size[0]-32)))
        self.coords(self._title, 16, size[1]-38)
        self.coords(self._kind, 16, size[1]-16)
        self.itemconfigure(self._kind, text=self.kind)

    def destroy(self):
        if self._draw_job is not None:
            self.after_cancel(self._draw_job)
            self._draw_job = None
        super().destroy()
