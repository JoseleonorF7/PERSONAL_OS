import ctypes
import time
from ctypes import wintypes

user32 = ctypes.WinDLL("user32", use_last_error=True)
kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

SW_RESTORE = 9
WM_CLOSE = 0x0010
CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

INPUT_MOUSE = 0
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
MOUSEEVENTF_LEFTDOWN = 0x0002
MOUSEEVENTF_LEFTUP = 0x0004

VK_RETURN = 0x0D
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_V = 0x56

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUT_UNION)]


kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p
kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p
user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


def copy_to_clipboard_fast(text: str) -> bool:
    if not text:
        return False
    data = (text + "\0").encode("utf-16-le")
    if not user32.OpenClipboard(None):
        return False
    h_mem = None
    try:
        user32.EmptyClipboard()
        h_mem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
        if not h_mem:
            return False
        ptr = kernel32.GlobalLock(h_mem)
        if not ptr:
            kernel32.GlobalFree(h_mem)
            return False
        ctypes.memmove(ptr, data, len(data))
        kernel32.GlobalUnlock(h_mem)
        if not user32.SetClipboardData(CF_UNICODETEXT, h_mem):
            kernel32.GlobalFree(h_mem)
            return False
        h_mem = None  # Propiedad transferida al sistema
        return True
    finally:
        user32.CloseClipboard()


def _get_window_title(hwnd: int) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    if length <= 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def list_visible_windows() -> list[tuple[int, str]]:
    found: list[tuple[int, str]] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def _cb(hwnd, _lparam):
        if user32.IsWindowVisible(hwnd):
            title = _get_window_title(hwnd)
            if title:
                found.append((int(hwnd), title))
        return True

    user32.EnumWindows(WNDENUMPROC(_cb), 0)
    return found


def list_visible_hwnds() -> set[int]:
    return {hwnd for hwnd, _ in list_visible_windows()}


def find_new_or_matching_window(
    title_hint: str = "",
    previous_hwnds: set[int] | None = None,
    timeout: float = 8.0,
) -> int | None:
    hint = title_hint.lower().strip()
    prev = previous_hwnds or set()
    deadline = time.monotonic() + timeout

    while time.monotonic() < deadline:
        windows = list_visible_windows()
        # 1. Priorizar ventana nueva que coincida con el título del sitio/app
        if hint:
            for hwnd, title in windows:
                if hwnd not in prev and hint in title.lower():
                    return hwnd
        # 2. Si abrió ventana nueva de Chrome aunque aún diga "Nueva pestaña"
        for hwnd, title in windows:
            if hwnd not in prev and ("chrome" in title.lower() or "nueva pestaña" in title.lower() or "new tab" in title.lower()):
                return hwnd
        # 3. Cualquier ventana visible cuyo título ya tenga el hint
        if hint:
            for hwnd, title in windows:
                if hint in title.lower():
                    return hwnd
        time.sleep(0.2)
    return None


def focus_window(hwnd: int) -> bool:
    if not hwnd or not user32.IsWindow(hwnd):
        return False
    if user32.IsIconic(hwnd):
        user32.ShowWindow(hwnd, SW_RESTORE)
    # Desbloqueo estándar de Windows para SetForegroundWindow
    _send_key_combo([VK_MENU])
    return bool(user32.SetForegroundWindow(hwnd))


def _send_key_combo(vks: list[int]) -> None:
    inputs = []
    for vk in vks:
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = KEYBDINPUT(wVk=vk, dwFlags=0)
        inputs.append(inp)
    for vk in reversed(vks):
        inp = INPUT(type=INPUT_KEYBOARD)
        inp.union.ki = KEYBDINPUT(wVk=vk, dwFlags=KEYEVENTF_KEYUP)
        inputs.append(inp)
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def send_ctrl_v() -> None:
    _send_key_combo([VK_CONTROL, VK_V])


def send_enter() -> None:
    _send_key_combo([VK_RETURN])


def click_relative(hwnd: int, rx: float, ry: float) -> None:
    rect = wintypes.RECT()
    if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return
    x = int(rect.left + (rect.right - rect.left) * rx)
    y = int(rect.top + (rect.bottom - rect.top) * ry)
    user32.SetCursorPos(x, y)
    time.sleep(0.08)
    down = INPUT(type=INPUT_MOUSE)
    down.union.mi = MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTDOWN)
    up = INPUT(type=INPUT_MOUSE)
    up.union.mi = MOUSEINPUT(dwFlags=MOUSEEVENTF_LEFTUP)
    arr = (INPUT * 2)(down, up)
    user32.SendInput(2, arr, ctypes.sizeof(INPUT))


def is_window_alive(hwnd: int) -> bool:
    return bool(hwnd and user32.IsWindow(hwnd))


def close_window_gracefully(hwnd: int) -> bool:
    if not is_window_alive(hwnd):
        return False
    return bool(user32.PostMessageW(hwnd, WM_CLOSE, 0, 0))


kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = ctypes.c_void_p


def read_from_clipboard_fast() -> str:
    if not user32.OpenClipboard(None):
        return ""
    try:
        h_data = user32.GetClipboardData(CF_UNICODETEXT)
        if not h_data:
            return ""
        ptr = kernel32.GlobalLock(h_data)
        if not ptr:
            return ""
        try:
            return ctypes.wstring_at(ptr) or ""
        finally:
            kernel32.GlobalUnlock(h_data)
    finally:
        user32.CloseClipboard()
