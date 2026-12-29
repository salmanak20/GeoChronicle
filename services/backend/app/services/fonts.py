"""Installed font families, read from Windows so that the list matches what libass can use."""
import ctypes
import logging
import os
import re
from functools import lru_cache

logger = logging.getLogger("geochronicle.fonts")

DEFAULT_FONT = "Segoe UI"
DEFAULT_LINE_HEIGHT = 1.33
_TRUETYPE = 4
_USABLE = re.compile(r"^[^@,;:{}\\\"'<>\x00-\x1f]{1,64}$")


class _LogFont(ctypes.Structure):
    _fields_ = [(name, ctypes.c_long) for name in ("height", "width", "escapement", "orientation", "weight")] + [
        (name, ctypes.c_ubyte) for name in ("italic", "underline", "strike", "charset", "out", "clip", "quality", "pitch")
    ] + [("face", ctypes.c_wchar * 32)]


class _TextMetric(ctypes.Structure):
    """NEWTEXTMETRICW. The last two sizes are in font units."""

    _fields_ = [(f"long{index}", ctypes.c_long) for index in range(11)] + [(f"char{index}", ctypes.c_wchar) for index in range(4)] + [
        (f"byte{index}", ctypes.c_ubyte) for index in range(5)
    ] + [("flags", ctypes.c_uint32), ("em", ctypes.c_uint), ("cell", ctypes.c_uint), ("average", ctypes.c_uint)]


@lru_cache(maxsize=1)
def installed() -> dict[str, float]:
    """Family names with their line height in ems, which is how libass and the preview relate font sizes."""
    if os.name != "nt":
        return {DEFAULT_FONT: DEFAULT_LINE_HEIGHT}
    found: dict[str, float] = {}

    def add(font, metric, kind, _):
        name = font.contents.face
        if kind & _TRUETYPE and metric.contents.em and _USABLE.match(name):
            found.setdefault(name, round(metric.contents.cell / metric.contents.em, 4))
        return 1

    prototype = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.POINTER(_LogFont), ctypes.POINTER(_TextMetric), ctypes.c_uint32, ctypes.c_ssize_t)
    user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
    user.GetDC.restype = ctypes.c_void_p
    user.GetDC.argtypes = [ctypes.c_void_p]
    user.ReleaseDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    gdi.EnumFontFamiliesExW.argtypes = [ctypes.c_void_p, ctypes.POINTER(_LogFont), prototype, ctypes.c_ssize_t, ctypes.c_uint32]
    screen = user.GetDC(None)
    try:
        every = _LogFont(charset=1)  # DEFAULT_CHARSET lists every family.
        gdi.EnumFontFamiliesExW(screen, ctypes.byref(every), prototype(add), 0, 0)
    finally:
        user.ReleaseDC(None, screen)
    if not found:
        logger.warning("Windows reported no installed fonts")
        return {DEFAULT_FONT: DEFAULT_LINE_HEIGHT}
    return dict(sorted(found.items(), key=lambda item: item[0].casefold()))


def is_installed(name: str) -> bool:
    wanted = name.casefold()
    return any(family.casefold() == wanted for family in installed())
