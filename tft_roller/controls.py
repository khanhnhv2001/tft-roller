"""Cửa sổ game và bàn phím (Windows)."""

import ctypes
from ctypes import wintypes
from pathlib import PureWindowsPath

import pydirectinput

from . import config
from .layout import Rect

FailSafeException = pydirectinput.FailSafeException

# Tắt khoảng nghỉ cố định của thư viện: nó dùng time.sleep nên không ngắt được.
pydirectinput.PAUSE = 0

# Bộ gõ Telex (UniKey...) đổi "dd" thành "đ", rồi "đd" thành "dd": game mất một
# lần D, sau đó nhận hai lần D liền nhau và làm trôi mất một shop. Chèn một phím
# không phải chữ vào giữa thì bộ gõ quên chữ d trước đó. F24 không có trên bàn
# phím thường nên không trùng phím tắt nào của game.
_IME_RESET_KEY = "f24"
pydirectinput.KEYBOARD_MAPPING.setdefault(_IME_RESET_KEY, 0x76)

# Dùng bản WinDLL riêng để khai báo kiểu không ảnh hưởng tới pydirectinput.
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_user32.EnumWindows.argtypes = (_ENUM_PROC, wintypes.LPARAM)
_user32.IsWindowVisible.argtypes = (wintypes.HWND,)
_user32.IsIconic.argtypes = (wintypes.HWND,)
_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.SetForegroundWindow.argtypes = (wintypes.HWND,)
_user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
_user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
_user32.GetWindowThreadProcessId.argtypes = (
    wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
_kernel32.QueryFullProcessImageNameW.argtypes = (
    wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD))

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000


class WindowError(Exception):
    """Không dùng được cửa sổ game. Nội dung hiện thẳng cho người dùng."""


def _exe_name(hwnd):
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    process = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not process:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buffer = ctypes.create_unicode_buffer(size.value)
        if not _kernel32.QueryFullProcessImageNameW(
                process, 0, buffer, ctypes.byref(size)):
            return ""
        return PureWindowsPath(buffer.value).name.lower()
    finally:
        _kernel32.CloseHandle(process)


class GameWindow:
    def __init__(self, hwnd):
        self._hwnd = hwnd

    @classmethod
    def find(cls, exes=config.GAME_EXES):
        found = []

        @_ENUM_PROC
        def visit(hwnd, _):
            if _user32.IsWindowVisible(hwnd) and _exe_name(hwnd) in exes:
                found.append(cls(hwnd))
            return True

        _user32.EnumWindows(visit, 0)
        if not found:
            raise WindowError("Không tìm thấy cửa sổ game. Hãy vào trận trước.")
        # Một tiến trình có thể có cửa sổ phụ, nên lấy cửa sổ lớn nhất.
        return max(found, key=lambda window: window.rect().w * window.rect().h)

    def rect(self):
        """Vùng hiển thị của game (không gồm viền và thanh tiêu đề)."""
        client, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        _user32.GetClientRect(self._hwnd, ctypes.byref(client))
        _user32.ClientToScreen(self._hwnd, ctypes.byref(origin))
        return Rect(origin.x, origin.y, client.right, client.bottom)

    def usable_rect(self):
        """Như rect(), nhưng báo lỗi nếu không thể quét được."""
        if _user32.IsIconic(self._hwnd):
            raise WindowError("Cửa sổ game đang thu nhỏ. Hãy mở nó lên.")
        r = self.rect()
        left, top, width, height = (_user32.GetSystemMetrics(i) for i in (76, 77, 78, 79))
        if (r.x < left or r.y < top
                or r.x + r.w > left + width or r.y + r.h > top + height):
            raise WindowError("Một phần cửa sổ game nằm ngoài màn hình.")
        return r

    def is_foreground(self):
        return _user32.GetForegroundWindow() == self._hwnd

    def activate(self):
        _user32.SetForegroundWindow(self._hwnd)


class Keyboard:
    """Gửi phím. `stop` là threading.Event dùng để ngắt khoảng chờ.

    Chống kẹt phím: sau khi nhấn, việc nhả luôn nằm trong `finally`. Dù người
    dùng bấm Dừng hay có lỗi giữa chừng, phím vẫn được nhả.
    """

    def __init__(self, stop):
        self._stop = stop

    def press(self, key):
        if self._stop.is_set():
            return
        self._tap(_IME_RESET_KEY, hold=0)
        self._tap(key, hold=config.PRESS_HOLD)

    def _tap(self, key, hold):
        try:
            pydirectinput.keyDown(key, _pause=False)
            self._stop.wait(hold)
        finally:
            # Fail-safe ném lỗi khi chuột ở góc màn hình. Nếu nó chặn cả lệnh
            # nhả thì phím sẽ bị kẹt, nên tạm tắt riêng cho bước này.
            pydirectinput.FAILSAFE = False
            try:
                pydirectinput.keyUp(key, _pause=False)
            finally:
                pydirectinput.FAILSAFE = True
