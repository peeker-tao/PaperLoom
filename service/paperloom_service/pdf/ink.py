"""Where the ink is on a page.

A text box ends at the last glyph, and a drawing carries no text at all, so the
text layer cannot say where a picture stops. Two failures follow from that, both
seen in real papers:

- a crop that runs on past the drawing and swallows the table above it, or a
  third of a page of white space — the caption is there, but the text between
  the caption and the next paragraph was not extracted (appendix captions are
  routinely missed), so "nothing above" fell back to the page margin;
- a crop that stops inside the drawing, because the block above it ends there.

Ink answers both: the picture is the run of dark rows *touching* its caption, and
a blank band ends it. The measurements are kept per column band, because on a
two-column page the other column's paragraphs would otherwise look like ink
belonging to the figure.

This module only measures; `figures.py` decides. One small render per page, and
the result is cached, because a page usually holds a single caption.
"""

from __future__ import annotations

import importlib.util
import threading
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path

# Page width for the probe. Wide enough to separate a drawing from its
# neighbours, small enough that a whole page renders in a few milliseconds.
PROBE_WIDTH = 900
# A pixel counts as ink below this channel value on any channel (the same
# threshold the visual audits used, so the numbers in the comments match).
DARK_LEVEL = 235
# Column bands the page is cut into: a drawing's extent is measured to about
# 6pt, which is finer than any layout decision needs.
COLUMN_BANDS = 96
# Bounded so a long document cannot grow the cache without limit.
_CACHE_MAX = 16

_CACHE: OrderedDict[tuple, InkMap | None] = OrderedDict()
_CACHE_LOCK = threading.Lock()


def ink_available() -> bool:
    return importlib.util.find_spec("pypdfium2") is not None


@dataclass(frozen=True)
class InkMap:
    """Dark-pixel counts, as a grid of page rows by column bands."""

    grid: tuple[tuple[int, ...], ...]
    scale: float
    width_pt: float
    height_pt: float

    def rows_in(self, x0_pt: float, x1_pt: float) -> list[int]:
        """Dark-pixel count per row inside a horizontal range."""
        bands = len(self.grid[0])
        low = max(0, min(bands - 1, int(x0_pt / self.width_pt * bands)))
        high = max(0, min(bands - 1, int(x1_pt / self.width_pt * bands)))
        if high < low:
            low, high = high, low
        return [sum(row[low : high + 1]) for row in self.grid]

    def row_of(self, y_pt: float) -> int:
        """PDF y (origin bottom-left) to a row index (origin top-left)."""
        return round((self.height_pt - y_pt) * self.scale)

    def bottom_of(self, row: int) -> float:
        """The PDF y of a row's bottom edge."""
        return self.height_pt - (row + 1) / self.scale

    def top_of(self, row: int) -> float:
        """The PDF y of a row's top edge."""
        return self.height_pt - row / self.scale


def _cache_key(path: Path, page: int) -> tuple:
    try:
        stat = path.stat()
        stamp = (stat.st_mtime_ns, stat.st_size)
    except OSError:
        stamp = (0, 0)
    return (str(path), stamp, page)


def page_ink(path: Path | str, page: int) -> InkMap | None:
    """Measure one page, or None when it cannot be rendered."""
    if not ink_available():
        return None
    path = Path(path)
    key = _cache_key(path, page)
    with _CACHE_LOCK:
        if key in _CACHE:
            _CACHE.move_to_end(key)
            return _CACHE[key]
    try:
        measured = _measure(path, page)
    except Exception:  # noqa: BLE001 - a broken page must not stop the parse
        measured = None
    with _CACHE_LOCK:
        _CACHE[key] = measured
        _CACHE.move_to_end(key)
        while len(_CACHE) > _CACHE_MAX:
            _CACHE.popitem(last=False)
    return measured


def clear_cache() -> None:
    with _CACHE_LOCK:
        _CACHE.clear()


def _measure(path: Path, page: int) -> InkMap | None:
    import pypdfium2 as pdfium  # imported lazily: optional dependency

    from .render import _PDFIUM_LOCK  # one lock for every pdfium call

    with _PDFIUM_LOCK:
        document = pdfium.PdfDocument(str(path))
        try:
            if page < 1 or page > len(document):
                return None
            target = document[page - 1]
            width_pt, height_pt = target.get_size()
            if not width_pt or not height_pt:
                return None
            scale = PROBE_WIDTH / float(width_pt)
            bitmap = target.render(scale=scale).to_pil().convert("RGB")
        finally:
            document.close()

    pixels = bitmap.load()
    width, height = bitmap.size
    band_width = max(1.0, width / COLUMN_BANDS)
    grid: list[tuple[int, ...]] = []
    for y in range(height):
        bands = [0] * COLUMN_BANDS
        for x in range(width):
            r, g, b = pixels[x, y][:3]
            if r < DARK_LEVEL or g < DARK_LEVEL or b < DARK_LEVEL:
                bands[min(COLUMN_BANDS - 1, int(x / band_width))] += 1
        grid.append(tuple(bands))
    return InkMap(
        grid=tuple(grid),
        scale=scale,
        width_pt=float(width_pt),
        height_pt=float(height_pt),
    )


def provider(path: Path | str):
    """A ``page -> InkMap`` callable for one document, or None without pdfium."""
    if not ink_available():
        return None
    return lambda page: page_ink(path, page)
