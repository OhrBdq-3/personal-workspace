"""Linear-inspired native Windows title bar, without removing non-client controls.
DWM styling is best effort. An unsupported attribute never prevents opening a window.
"""
import ctypes
from ctypes import wintypes
import logging
import sys
import threading

PALETTES = {
    'light': {'caption': '#FFFFFF', 'text': '#272C34', 'border': '#E7E9ED'},
    'dark': {'caption': '#202124', 'text': '#E9EAEE', 'border': '#393B41'},
}

def colorref(hex_color):
    r, g, b = bytes.fromhex(hex_color.lstrip('#'))
    return r | (g << 8) | (b << 16)


def attributes(theme):
    palette = PALETTES[theme]
    # DWORD values; Windows 11 supports explicit colors and corner preference.
    return {20: int(theme == 'dark'), 34: colorref(palette['border']),
            35: colorref(palette['caption']), 36: colorref(palette['text']), 33: 2}


def apply_windows_chrome(hwnd, theme):
    if sys.platform != 'win32' or not hwnd:
        return {}
    dwm = ctypes.WinDLL('dwmapi', use_last_error=True)
    set_attr = dwm.DwmSetWindowAttribute
    set_attr.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
    set_attr.restype = ctypes.c_long
    results = {}
    for attr, raw in attributes(theme).items():
        value = wintypes.DWORD(raw)
        results[attr] = set_attr(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    # Older Windows 10 builds used 19 for immersive dark mode.
    if results.get(20) != 0:
        value = wintypes.DWORD(int(theme == 'dark'))
        results[19] = set_attr(hwnd, 19, ctypes.byref(value), ctypes.sizeof(value))
    return results


class WindowChrome:
    """Cache native HWND on the window lifecycle thread; update colors on preference changes."""
    def __init__(self, theme='light'):
        self.theme = theme if theme in PALETTES else 'light'
        self.hwnd = None
        self.lock = threading.RLock()

    def attach(self, window):
        if sys.platform != 'win32':
            return
        try:
            # pywebview exposes the WinForms object in the before_show event.
            handle = int(window.native.Handle.ToInt64())
            with self.lock:
                self.hwnd = handle
                self._apply()
        except Exception:
            logging.exception('Native title bar styling unavailable; retaining system frame.')

    def set_theme(self, theme):
        if theme not in PALETTES:
            return
        with self.lock:
            self.theme = theme
            self._apply()

    def _apply(self):
        try:
            if self.hwnd:
                apply_windows_chrome(self.hwnd, self.theme)
        except Exception:
            logging.exception('Title bar palette not available; retaining system frame.')
