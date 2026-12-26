# SPDX-License-Identifier: MPL-2.0
"""Small Win32 notification icon and menu for the portable Windows launcher."""
from __future__ import annotations

import ctypes as ct
import logging
import struct
import time
from contextlib import contextmanager
from ctypes import wintypes as w
from pathlib import Path

from . import APP_NAME

user = ct.WinDLL("user32", use_last_error=True)
kernel = ct.WinDLL("kernel32", use_last_error=True)
shell = ct.WinDLL("shell32", use_last_error=True)

WM_CLOSE, WM_TIMER = 0x10, 0x113
WM_LBUTTONDBLCLK, WM_RBUTTONUP = 0x203, 0x205
WM_TRAY, WM_OPEN = 0x8001, 0x8002
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP = 1, 2, 4
MF_DISABLED, MF_SEPARATOR = 3, 0x800
TPM_RETURNCMD, TPM_RIGHTBUTTON = 0x100, 2
WNDPROC = ct.WINFUNCTYPE(w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class WindowClass(ct.Structure):
    _fields_ = [
        ("style", w.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ct.c_int),
        ("cbWndExtra", ct.c_int), ("hInstance", w.HINSTANCE), ("hIcon", w.HICON),
        ("hCursor", w.HANDLE), ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR), ("lpszClassName", w.LPCWSTR),
    ]


class NotifyIconData(ct.Structure):
    _fields_ = [
        ("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT), ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT), ("hIcon", w.HICON), ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD), ("dwStateMask", w.DWORD), ("szInfo", w.WCHAR * 256),
        ("uVersion", w.UINT), ("szInfoTitle", w.WCHAR * 64), ("dwInfoFlags", w.DWORD),
        ("guidItem", ct.c_byte * 16), ("hBalloonIcon", w.HICON),
    ]


def _api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype, fn.argtypes = result, args
    return fn


# Windows handles and message parameters are pointer-sized on 64-bit Python.
GetModuleHandle = _api(kernel, "GetModuleHandleW", w.HMODULE, w.LPCWSTR)
CreateMutex = _api(kernel, "CreateMutexW", w.HANDLE, w.LPVOID, w.BOOL, w.LPCWSTR)
CloseHandle = _api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
RegisterClass = _api(user, "RegisterClassW", w.ATOM, ct.POINTER(WindowClass))
UnregisterClass = _api(user, "UnregisterClassW", w.BOOL, w.LPCWSTR, w.HINSTANCE)
CreateWindow = _api(user, "CreateWindowExW", w.HWND, w.DWORD, w.LPCWSTR, w.LPCWSTR,
                    w.DWORD, ct.c_int, ct.c_int, ct.c_int, ct.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID)
DestroyWindow = _api(user, "DestroyWindow", w.BOOL, w.HWND)
FindWindow = _api(user, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
DefWindowProc = _api(user, "DefWindowProcW", w.LPARAM, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
PostMessage = _api(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
GetMessage = _api(user, "GetMessageW", ct.c_int, ct.POINTER(w.MSG), w.HWND, w.UINT, w.UINT)
DispatchMessage = _api(user, "DispatchMessageW", w.LPARAM, ct.POINTER(w.MSG))
SetTimer = _api(user, "SetTimer", w.WPARAM, w.HWND, w.WPARAM, w.UINT, w.LPVOID)
KillTimer = _api(user, "KillTimer", w.BOOL, w.HWND, w.WPARAM)
LoadImage = _api(user, "LoadImageW", w.HICON, w.HINSTANCE, w.LPCWSTR, w.UINT, ct.c_int, ct.c_int, w.UINT)
CreateIcon = _api(user, "CreateIconFromResourceEx", w.HICON, ct.c_char_p, w.DWORD,
                  w.BOOL, w.DWORD, ct.c_int, ct.c_int, w.UINT)
DestroyIcon = _api(user, "DestroyIcon", w.BOOL, w.HICON)
NotifyIcon = _api(shell, "Shell_NotifyIconW", w.BOOL, w.DWORD, ct.POINTER(NotifyIconData))
CreatePopupMenu = _api(user, "CreatePopupMenu", w.HMENU)
AppendMenu = _api(user, "AppendMenuW", w.BOOL, w.HMENU, w.UINT, w.WPARAM, w.LPCWSTR)
SetForegroundWindow = _api(user, "SetForegroundWindow", w.BOOL, w.HWND)
TrackPopupMenu = _api(user, "TrackPopupMenu", w.UINT, w.HMENU, w.UINT, ct.c_int, ct.c_int,
                      ct.c_int, w.HWND, w.LPVOID)
DestroyMenu = _api(user, "DestroyMenu", w.BOOL, w.HMENU)
TASKBAR_CREATED = user.RegisterWindowMessageW("TaskbarCreated")


def _checked(value):
    if not value:
        raise ct.WinError(ct.get_last_error())
    return value


@contextmanager
def single_instance(name: str, reopen: bool):
    handle = _checked(CreateMutex(None, False, "Local\\" + name))
    try:
        existing = ct.get_last_error() == 183  # ERROR_ALREADY_EXISTS
        if existing and reopen:
            # Two rapid double-clicks may arrive before the first window exists.
            for _ in range(100):
                hwnd = FindWindow(name, None)
                if hwnd and PostMessage(hwnd, WM_OPEN, 0, 0):
                    break
                time.sleep(0.1)
            else:
                raise RuntimeError("工作台正在启动或退出，请稍后再试。")
        yield not existing
    finally:
        CloseHandle(handle)


def _make_icon(low_spec: bool):
    path = Path(__file__).with_name("webui") / "chunchong.ico"
    icon = LoadImage(None, str(path), 1, 32, 32, 0x0010)  # IMAGE_ICON, LR_LOADFROMFILE
    if icon:
        return icon
    # Keep the old fallback for incomplete portable upgrades.
    # CreateIconFromResourceEx consumes a bottom-up 32-bit DIB followed by an AND mask.
    color = b"\xc0\x66\x21\xff" if low_spec else b"\x73\x82\x08\xff"
    pixels = bytearray()
    for y in reversed(range(32)):
        for x in range(32):
            corner = max(0, abs(x - 15.5) - 9) ** 2 + max(0, abs(y - 15.5) - 9) ** 2
            if corner > 42:
                pixels.extend(bytes(4))
            elif (7 <= x <= 9 and 7 <= y <= 24) or (13 <= x <= 26 - 1.6 * abs(y - 15.5)):
                pixels.extend(b"\xff" * 4)
            else:
                pixels.extend(color)
    header = struct.pack("<IiiHH6I", 40, 32, 64, 1, 32, 0, len(pixels), 0, 0, 0, 0)
    data = header + pixels + bytes(128)
    return _checked(CreateIcon(data, len(data), True, 0x30000, 32, 32, 0))


def _popup(hwnd, items: list[tuple[int, str]]) -> int:
    menu = _checked(CreatePopupMenu())
    try:
        for command, label in items:
            flags = 0 if command else (MF_DISABLED if label else MF_SEPARATOR)
            _checked(AppendMenu(menu, flags, command, label.replace("&", "&&")))
        cursor = w.POINT()
        _checked(user.GetCursorPos(ct.byref(cursor)))
        SetForegroundWindow(hwnd)
        selected = TrackPopupMenu(menu, TPM_RETURNCMD | TPM_RIGHTBUTTON, cursor.x, cursor.y, 0, hwnd, None)
        PostMessage(hwnd, 0, 0, 0)
        return selected
    finally:
        DestroyMenu(menu)


class TrayIcon:
    def __init__(self, name: str, low_spec: bool, controller):
        self.name = name
        self.low_spec = low_spec
        self.controller = controller
        self.running = True
        self.in_menu = False
        self.registered = False
        self.icon = NotifyIconData(ct.sizeof(NotifyIconData), None, 1, NIF_MESSAGE | NIF_ICON | NIF_TIP, WM_TRAY)

    def _refresh(self) -> None:
        summary = self.controller.status()
        if summary is None:
            self.running = False
            return
        # szTip has 128 UTF-16 code units, including the terminator.
        tip = summary.encode("utf-16-le", "replace")[:254].decode("utf-16-le", "ignore")
        if self.registered and self.icon.szTip == tip:
            return
        self.icon.szTip = tip
        # If Explorer is still coming up, retry on the next timer tick.
        action = NIM_MODIFY if self.registered else NIM_ADD
        self.registered = bool(NotifyIcon(action, ct.byref(self.icon)))
        if not self.registered and action == NIM_ADD:
            self.registered = bool(NotifyIcon(NIM_MODIFY, ct.byref(self.icon)))

    def _window_proc(self, hwnd, message, wparam, lparam):
        try:
            if message == WM_OPEN or (message == WM_TRAY and lparam == WM_LBUTTONDBLCLK):
                self.controller.open_webui()
            elif message == WM_TRAY and lparam == WM_RBUTTONUP and not self.in_menu:
                self.in_menu = True
                try:
                    action = _popup(hwnd, self.controller.menu())
                    if action:
                        self.controller.command(action)
                finally:
                    self.in_menu = False
                self._refresh()
            elif message == WM_CLOSE:
                self.controller.request_exit()
                self._refresh()
            elif message == WM_TIMER and not self.in_menu:
                self._refresh()
            elif message == TASKBAR_CREATED:
                self.registered = False
                self._refresh()
            else:
                return DefWindowProc(hwnd, message, wparam, lparam)
        except Exception:
            # Exceptions must never escape a ctypes window callback.
            logging.exception("Tray message %s failed", message)
        return 0

    def run(self, *, open_browser: bool) -> None:
        instance = GetModuleHandle(None)
        callback = WNDPROC(self._window_proc)
        cls = WindowClass(lpfnWndProc=callback, hInstance=instance, lpszClassName=self.name)
        _checked(RegisterClass(ct.byref(cls)))
        try:
            # A hidden top-level window also receives TaskbarCreated after Explorer restarts.
            self.icon.hWnd = _checked(CreateWindow(0, self.name, APP_NAME, 0,
                                                  0, 0, 0, 0, None, None, instance, None))
            self.icon.hIcon = _make_icon(self.low_spec)
            self._refresh()
            if not self.registered:
                raise RuntimeError("无法添加 Windows 托盘图标，请确认资源管理器正在运行。")
            _checked(SetTimer(self.icon.hWnd, 1, 1000, None))
            if open_browser:
                self.controller.open_webui()
            msg = w.MSG()
            while self.running:
                result = GetMessage(ct.byref(msg), None, 0, 0)
                if result == -1:
                    raise ct.WinError(ct.get_last_error())
                if not result:
                    break
                DispatchMessage(ct.byref(msg))
        finally:
            if self.icon.hWnd:
                KillTimer(self.icon.hWnd, 1)
                NotifyIcon(NIM_DELETE, ct.byref(self.icon))
                DestroyWindow(self.icon.hWnd)
            if self.icon.hIcon:
                DestroyIcon(self.icon.hIcon)
            UnregisterClass(self.name, instance)
