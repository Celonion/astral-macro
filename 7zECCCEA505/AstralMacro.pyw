"""
Astral Macro - бесплатный, удобный и красивый макрос для Roblox / Anime Adventures (Windows).
Один файл с кодом. Запуск: ярлык "Astral Macro" (или pythonw AstralMacro.pyw).

Структура папки:
  AstralMacro.pyw  - этот файл (макрос и интерфейс)
  settings.json    - настройки (режим, Lite-настройки, область капчи)
  macros/          - записи действий: lobby/ (путь до лобби), routes/ (маршруты по картам), custom/ (твои)
  scenarios/       - сценарии: Summer, Mist_Village (+ твои)
  templates/       - картинки для распознавания экранов: items/ (предметы), screens/ (кнопки и экраны)
  maps/            - эталонные скрины карт + index.json
  .runtime/        - служебное: окружение Python, скриншоты (shots), иконки, журнал падений

Режимы:
  Lite - Summer и Mist, пара настроек, один клик
  Dev  - все функции: записи макросов, сценарии, редактор карт, шаблоны, капча, настройки

Горячие клавиши:
  F1  окно Roblox 800x600 по центру
  F2  добавить шаг расстановки в текущий сценарий (позиция курсора + слот из окна)
  F3  угол области (дважды: левый верх и правый низ) - для шаблона или капчи
  F6  прочитать капчу с экрана и ввести её
  F7  скриншот окна игры в .runtime/shots
  F8  старт/стоп записи макроса
  F10 аварийная остановка всего
"""
import sys
import ctypes
import json
import math
import os
import queue
import re
import threading
import time
from ctypes import wintypes

IS_WIN = hasattr(ctypes, "windll")
if IS_WIN:
    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32
    kernel32 = ctypes.windll.kernel32
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        user32.SetProcessDPIAware()
    FUNCTYPE = ctypes.WINFUNCTYPE
else:  # для проверки логики вне Windows
    from unittest import mock
    user32 = gdi32 = kernel32 = mock.MagicMock()
    FUNCTYPE = ctypes.CFUNCTYPE

try:
    import cv2
    import numpy as np
    HAVE_CV = True
except Exception:
    cv2 = np = None
    HAVE_CV = False

APP_NAME = "Astral Macro"
APP_VERSION = "1.6.0-beta.1"
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MACROS_DIR = os.path.join(BASE_DIR, "macros")
SCEN_DIR = os.path.join(BASE_DIR, "scenarios")
TPL_DIR = os.path.join(BASE_DIR, "templates")
MAPS_DIR = os.path.join(BASE_DIR, "maps")
RUNTIME_DIR = os.path.join(BASE_DIR, ".runtime")
SHOTS_DIR = os.path.join(RUNTIME_DIR, "shots")
ASSETS_DIR = os.path.join(RUNTIME_DIR, "assets")
WINDOW_TITLE = "Roblox"
TARGET_W, TARGET_H = 800, 600
DEFAULT_DEBOUNCE_MS = 60

VK_F1, VK_F2, VK_F3, VK_F6, VK_F7, VK_F8, VK_F10 = 0x70, 0x71, 0x72, 0x75, 0x76, 0x77, 0x79
VK_RETURN = 0x0D
HOTKEYS = {VK_F1, VK_F2, VK_F3, VK_F6, VK_F7, VK_F8, VK_F10}
MOUSE_VK = {"left": 0x01, "right": 0x02}
MOUSEEVENTF = {
    ("left", "down"): 0x0002, ("left", "up"): 0x0004,
    ("right", "down"): 0x0008, ("right", "up"): 0x0010,
}
KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_SCANCODE = 0x0008

EXCLUDED_VK = (set(range(0x01, 0x08)) | {0x10, 0x11, 0x12, 0x5B, 0x5C, 0x5D, 0x5F, 0xE5, 0xFF}
               | HOTKEYS)
TRACKED_VK = [vk for vk in range(0x08, 0xFF) if vk not in EXCLUDED_VK]
EXTENDED_VK = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2C, 0x2D, 0x2E,
               0x6F, 0x90, 0xA3, 0xA5}

log_queue = queue.Queue()
ui_queue = queue.Queue()      # функции, которые надо выполнить в потоке интерфейса
STOP = threading.Event()      # общий сигнал остановки (кнопка "Стоп" и F10)


def log(msg):
    log_queue.put(str(msg))


class MacroError(Exception):
    pass


# ================= окно и ввод =================

def is_down(vk):
    return bool(user32.GetAsyncKeyState(vk) & 0x8000)


def find_window():
    hwnd = user32.FindWindowW(None, WINDOW_TITLE)
    if not hwnd:
        raise MacroError("Окно Roblox не найдено. Запусти игру и попробуй снова.")
    return hwnd


def client_rect(hwnd):
    """(x, y, w, h) рабочей области окна на экране."""
    pt = wintypes.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(pt))
    rect = wintypes.RECT()
    user32.GetClientRect(hwnd, ctypes.byref(rect))
    return pt.x, pt.y, rect.right, rect.bottom


def cursor_pos():
    pt = wintypes.POINT()
    user32.GetCursorPos(ctypes.byref(pt))
    return pt.x, pt.y


def key_name(vk):
    scan = user32.MapVirtualKeyW(vk, 0)
    lparam = (scan << 16) | ((1 << 24) if vk in EXTENDED_VK else 0)
    buf = ctypes.create_unicode_buffer(32)
    if user32.GetKeyNameTextW(lparam, buf, 32) and buf.value:
        return buf.value
    return f"VK{vk}"


def key_event(vk, up):
    scan = user32.MapVirtualKeyW(vk, 0)
    flags = KEYEVENTF_SCANCODE
    if vk in EXTENDED_VK:
        flags |= KEYEVENTF_EXTENDEDKEY
    if up:
        flags |= KEYEVENTF_KEYUP
    user32.keybd_event(vk, scan, flags, 0)


class Disconnected(BaseException):
    """Связь с игрой потеряна (окно 'Disconnected' или Roblox закрыт). Не Exception, чтобы её не глотали except Exception."""


WATCH = {"on": False, "next": 0.0, "every": 4.0, "busy": False}


def sleep_abortable(sec):
    end = time.perf_counter() + sec
    while True:
        if STOP.is_set() or is_down(VK_F10):
            STOP.set()
            raise KeyboardInterrupt
        if WATCH["on"]:
            watch_tick()
        left = end - time.perf_counter()
        if left <= 0:
            return
        time.sleep(min(0.01, left))


def tap_key(vk, hold=0.05):
    key_event(vk, False)
    sleep_abortable(hold)
    key_event(vk, True)


MOUSE = {"move_ms": 140, "hover_ms": 60, "step_ms": 8}   # плавность курсора (настраивается в сценарии: "mouse")
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000


def _abs_move(x, y):
    """Настоящее событие движения мыши (а не телепорт SetCursorPos): игра его видит."""
    vx, vy = user32.GetSystemMetrics(76), user32.GetSystemMetrics(77)
    vw, vh = user32.GetSystemMetrics(78), user32.GetSystemMetrics(79)
    nx = int((x - vx) * 65535 / max(1, vw - 1))
    ny = int((y - vy) * 65535 / max(1, vh - 1))
    user32.mouse_event(MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK, nx, ny, 0, 0)


def smooth_move(tx, ty, ms=None, hover_ms=None):
    """Плавно ведёт курсор в экранную точку (tx, ty) с замедлением в конце,
    потом шевелит на 1 px и ждёт, чтобы Roblox успел обновить позицию/подсветку."""
    ms = MOUSE["move_ms"] if ms is None else ms
    hover = MOUSE["hover_ms"] if hover_ms is None else hover_ms
    sx, sy = cursor_pos()
    dist = math.hypot(tx - sx, ty - sy)
    if dist >= 2 and ms > 0:
        steps = max(4, min(int(ms / MOUSE["step_ms"]), int(dist / 3) + 4))
        for i in range(1, steps + 1):
            k = i / steps
            e = k * k * (3 - 2 * k)  # плавный старт и финиш
            _abs_move(sx + (tx - sx) * e, sy + (ty - sy) * e)
            sleep_abortable(ms / 1000.0 / steps)
    _abs_move(tx + 1, ty)
    sleep_abortable(0.008)
    _abs_move(tx, ty)
    user32.SetCursorPos(int(tx), int(ty))
    sleep_abortable(hover / 1000.0)


def click_px(hwnd, x, y, button="left", hold=0.06, move_ms=None):
    """Клик в точку (x, y) в пикселях рабочей области окна (800x600), с плавным подводом курсора."""
    ox, oy, _, _ = client_rect(hwnd)
    smooth_move(int(ox + x), int(oy + y), move_ms)
    user32.mouse_event(MOUSEEVENTF[(button, "down")], 0, 0, 0, 0)
    sleep_abortable(hold)
    user32.mouse_event(MOUSEEVENTF[(button, "up")], 0, 0, 0, 0)


def wheel_notches(n, delay):
    """n > 0 - вверх (приближение), n < 0 - вниз (отдаление); по одному щелчку с паузой."""
    for _ in range(abs(int(n))):
        user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, (120 if n > 0 else -120) & 0xFFFFFFFF, 0)
        sleep_abortable(delay)


def rel_move(dx, dy):
    user32.mouse_event(MOUSEEVENTF_MOVE, int(dx) & 0xFFFFFFFF, int(dy) & 0xFFFFFFFF, 0, 0)


def camera_setup(sc, hwnd):
    """Вид сверху: курсор в центр, колесо вверх-вниз (сброс зума), ПКМ зажать и тянуть мышь вниз."""
    cam = sc.get("camera") or {}
    if not cam.get("enabled", True):
        return
    ox, oy, w, h = client_rect(hwnd)
    smooth_move(ox + w // 2, oy + h // 2, 150)
    wheel_notches(int(cam.get("zoom_in", 25)), float(cam.get("zoom_in_delay", 0.05)))
    wheel_notches(-int(cam.get("zoom_out", 25)), float(cam.get("zoom_out_delay", 0.075)))
    user32.mouse_event(MOUSEEVENTF[("right", "down")], 0, 0, 0, 0)
    try:
        sleep_abortable(0.05)
        for _ in range(int(cam.get("pitch_steps", 30))):
            rel_move(0, int(cam.get("pitch_dy", 10)))
            sleep_abortable(float(cam.get("drag_delay", 0.012)))
        sleep_abortable(0.1)
    finally:
        user32.mouse_event(MOUSEEVENTF[("right", "up")], 0, 0, 0, 0)
    sleep_abortable(0.3)
    log("Камера: вид сверху (если смотрит снизу, поставь pitch_dy отрицательным в сценарии)")


def reset_character():
    """Возврат на спавн: Esc -> R -> Enter (стандартный сброс персонажа Roblox)."""
    tap_key(0x1B)
    sleep_abortable(0.8)
    tap_key(ord("R"))
    sleep_abortable(0.5)
    tap_key(VK_RETURN)
    log("Сброс персонажа (Esc, R, Enter)")


def fit_window(hwnd=None):
    """Рабочая область окна Roblox = 800x600, окно по центру экрана."""
    hwnd = hwnd or find_window()
    user32.ShowWindow(hwnd, 9)  # SW_RESTORE
    outer = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(outer))
    _, _, cw, ch = client_rect(hwnd)
    w = TARGET_W + (outer.right - outer.left) - cw
    h = TARGET_H + (outer.bottom - outer.top) - ch
    work = wintypes.RECT()
    user32.SystemParametersInfoW(0x0030, 0, ctypes.byref(work), 0)  # SPI_GETWORKAREA
    x = work.left + ((work.right - work.left) - w) // 2
    y = work.top + ((work.bottom - work.top) - h) // 2
    user32.SetWindowPos(hwnd, 0, x, y, w, h, 0x0004)  # SWP_NOZORDER
    time.sleep(0.2)
    _, _, cw, ch = client_rect(hwnd)
    log(f"Окно Roblox: {cw}x{ch}, по центру экрана")
    if (cw, ch) != (TARGET_W, TARGET_H):
        log("  Не вышло ровно 800x600. Если игра в полном экране - выйди из него (F11).")


# ================= колесо мыши (низкоуровневый хук) =================

WH_MOUSE_LL = 14
WM_MOUSEWHEEL = 0x020A
WM_QUIT = 0x0012
MOUSEEVENTF_WHEEL = 0x0800
LRESULT = ctypes.c_ssize_t


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", wintypes.POINT), ("mouseData", wintypes.DWORD),
                ("flags", wintypes.DWORD), ("time", wintypes.DWORD),
                ("dwExtraInfo", ctypes.c_size_t)]


HOOKPROC = FUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)
if IS_WIN:
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.CallNextHookEx.restype = LRESULT
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]


class WheelHook:
    """Ловит прокрутку колеса. GetAsyncKeyState колесо не видит, поэтому нужен хук."""

    def __init__(self):
        self.items = []  # (perf_counter, delta, screen_x, screen_y)
        self.lock = threading.Lock()
        self.thread_id = None
        self.ready = threading.Event()
        self._proc = HOOKPROC(self._callback)  # держим ссылку, иначе соберёт GC

    def _callback(self, n_code, w_param, l_param):
        if n_code >= 0 and w_param == WM_MOUSEWHEEL:
            info = ctypes.cast(l_param, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
            delta = ctypes.c_short((info.mouseData >> 16) & 0xFFFF).value
            with self.lock:
                self.items.append((time.perf_counter(), delta, info.pt.x, info.pt.y))
        return user32.CallNextHookEx(None, n_code, w_param, l_param)

    def _run(self):
        self.thread_id = kernel32.GetCurrentThreadId()
        hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._proc, None, 0)
        self.ready.set()
        if not hook:
            log("Не удалось поставить хук колеса - колесо записываться не будет")
            return
        msg = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            pass  # хуку нужен цикл сообщений в этом потоке
        user32.UnhookWindowsHookEx(hook)

    def start(self):
        threading.Thread(target=self._run, daemon=True).start()
        self.ready.wait(2)

    def stop(self):
        if self.thread_id:
            user32.PostThreadMessageW(self.thread_id, WM_QUIT, 0, 0)

    def drain(self):
        with self.lock:
            out, self.items = self.items, []
        return out


# ================= захват экрана, шаблоны, OCR (нужен opencv) =================

class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
                ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD),
                ("biCompression", wintypes.DWORD), ("biSizeImage", wintypes.DWORD),
                ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
                ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD)]


if IS_WIN:
    _vp = ctypes.c_void_p
    user32.GetDC.argtypes, user32.GetDC.restype = [_vp], _vp
    user32.ReleaseDC.argtypes = [_vp, _vp]
    gdi32.CreateCompatibleDC.argtypes, gdi32.CreateCompatibleDC.restype = [_vp], _vp
    gdi32.CreateCompatibleBitmap.argtypes = [_vp, ctypes.c_int, ctypes.c_int]
    gdi32.CreateCompatibleBitmap.restype = _vp
    gdi32.SelectObject.argtypes, gdi32.SelectObject.restype = [_vp, _vp], _vp
    gdi32.BitBlt.argtypes = [_vp, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                             _vp, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
    gdi32.GetDIBits.argtypes = [_vp, _vp, wintypes.UINT, wintypes.UINT, _vp, _vp, wintypes.UINT]
    gdi32.DeleteObject.argtypes = [_vp]
    gdi32.DeleteDC.argtypes = [_vp]


def grab_screen(x, y, w, h):
    """Скриншот области экрана -> numpy BGR (h, w, 3)."""
    if not HAVE_CV:
        raise MacroError("Для работы с картинками установи: pip install opencv-python numpy")
    hdc = user32.GetDC(None)
    mdc = gdi32.CreateCompatibleDC(hdc)
    bmp = gdi32.CreateCompatibleBitmap(hdc, w, h)
    old = gdi32.SelectObject(mdc, bmp)
    gdi32.BitBlt(mdc, 0, 0, w, h, hdc, x, y, 0x00CC0020)  # SRCCOPY
    bi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    buf = ctypes.create_string_buffer(w * h * 4)
    gdi32.GetDIBits(mdc, bmp, 0, h, buf, ctypes.byref(bi), 0)
    gdi32.SelectObject(mdc, old)
    gdi32.DeleteObject(bmp)
    gdi32.DeleteDC(mdc)
    user32.ReleaseDC(None, hdc)
    arr = np.frombuffer(buf, dtype=np.uint8).reshape(h, w, 4)
    return np.ascontiguousarray(arr[:, :, :3])


def grab_client(hwnd, region=None):
    """Скриншот рабочей области окна Roblox; region = [x1, y1, x2, y2] в пикселях окна."""
    ox, oy, w, h = client_rect(hwnd)
    if region:
        x1, y1, x2, y2 = region
        return grab_screen(ox + x1, oy + y1, x2 - x1, y2 - y1)
    return grab_screen(ox, oy, w, h)


def imread_u(path):
    """Чтение картинки по пути с кириллицей (cv2.imread на Windows такие пути не открывает)."""
    try:
        return cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    except OSError:
        return None


def imwrite_u(path, img):
    ok, enc = cv2.imencode(os.path.splitext(path)[1] or ".png", img)
    if not ok:
        raise MacroError("Не удалось закодировать картинку")
    enc.tofile(path)


def walk_files(folder, ext):
    """{имя без расширения: полный путь} по папке и всем вложенным (скрытые папки пропускаем)."""
    out = {}
    for root, dirs, files in os.walk(folder):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for f in sorted(files):
            if f.lower().endswith(ext):
                out.setdefault(f[:-len(ext)], os.path.join(root, f))
    return out


def find_macro(name):
    """Путь к записи макроса по имени (ищет в macros/ и всех подпапках)."""
    return walk_files(MACROS_DIR, ".json").get(name)


_tpl_cache = {}
_tpl_index = {}


def template_path(name):
    """Путь к картинке-шаблону по имени (templates/items, templates/screens, ...). None, если нет."""
    stem = name[:-4] if name.lower().endswith(".png") else name
    p = _tpl_index.get(stem)
    if not (p and os.path.exists(p)):
        _tpl_index.clear()
        _tpl_index.update(walk_files(TPL_DIR, ".png"))
        p = _tpl_index.get(stem)
    return p


def load_template(name):
    stem = name[:-4] if name.lower().endswith(".png") else name
    if stem not in _tpl_cache:
        path = template_path(stem)
        if not path:
            raise MacroError(f"Нет шаблона {stem} (папка templates)")
        _tpl_cache[stem] = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    return _tpl_cache[stem]


def save_template(name, img):
    stem = name[:-4] if name.lower().endswith(".png") else name
    path = template_path(stem) or os.path.join(TPL_DIR, "screens", stem + ".png")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ok, enc = cv2.imencode(".png", img)
    enc.tofile(path)
    _tpl_cache.pop(stem, None)
    _tpl_index[stem] = path


def template_exists(name):
    return template_path(name) is not None


def match_score(name, frame):
    """(лучшее совпадение 0..1, центр (x, y) в пикселях окна) шаблона на кадре."""
    tpl = load_template(name)
    th, tw = tpl.shape[:2]
    if frame.shape[0] < th or frame.shape[1] < tw:
        return 0.0, None
    res = cv2.matchTemplate(frame, tpl, cv2.TM_CCOEFF_NORMED)
    _, mx, _, loc = cv2.minMaxLoc(res)
    return float(mx), (loc[0] + tw // 2, loc[1] + th // 2)


def find_template(name, hwnd, threshold=0.85, frame=None):
    """Ищет шаблон в окне Roblox. Возвращает центр (x, y) в пикселях окна или None."""
    if frame is None:
        frame = grab_client(hwnd)
    score, pos = match_score(name, frame)
    return pos if score >= threshold else None


SETTINGS_PATH = os.path.join(BASE_DIR, "settings.json")


def load_settings():
    try:
        with open(SETTINGS_PATH, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_settings(data):
    with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)


_rapid = None


def get_rapid():
    global _rapid
    if _rapid is None:
        from rapidocr_onnxruntime import RapidOCR
        _rapid = RapidOCR()
    return _rapid


def ocr_boxes(img, scale=2):
    """Весь текст на картинке: [(текст, (x1, y1, x2, y2), уверенность)] в координатах исходной картинки."""
    big = cv2.resize(img, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    try:
        result, _ = get_rapid()(big)
    except ImportError:
        raise MacroError("Автопоиск капчи требует rapidocr_onnxruntime (или задай область вручную)")
    out = []
    for box, text, score in (result or []):
        xs, ys = [p[0] / scale for p in box], [p[1] / scale for p in box]
        out.append((str(text), (int(min(xs)), int(min(ys)), int(max(xs)), int(max(ys))), float(score)))
    return out


def _ocr_variants(img):
    """Несколько вариантов предобработки: оригинал, чёрно-белая, чёрно-белая потоньше."""
    big = cv2.resize(img, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    gray = cv2.cvtColor(big, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    if bw.mean() < 127:      # светлый текст на тёмном -> делаем тёмный на светлом
        bw = 255 - bw
    bw = cv2.copyMakeBorder(bw, 25, 25, 25, 25, cv2.BORDER_CONSTANT, value=255)
    thin = cv2.erode(bw, np.ones((5, 5), np.uint8), iterations=1)
    return [("orig", big), ("bw", bw), ("thin", thin)]


def ocr_digits(img):
    c = ocr_candidates(img)
    return c[0] if c else ""


def ocr_candidates(img):
    """Варианты прочтения цифр, лучший первым. Несколько вариантов картинки и режимов,
    ответ - голосованием. Движок: rapidocr (лучше), иначе pytesseract."""
    from collections import Counter
    votes = []
    try:
        rapid = get_rapid()
        for name, im in _ocr_variants(img):
            if im.ndim == 2:
                im = cv2.cvtColor(im, cv2.COLOR_GRAY2BGR)
            result, _ = rapid(im)
            votes.append(re.sub(r"\D", "", "".join(r[1] for r in (result or []))))
    except ImportError:
        try:
            import pytesseract
        except ImportError:
            raise MacroError("Для капчи установи: pip install rapidocr_onnxruntime "
                             "(или pytesseract + Tesseract)")
        for name, im in _ocr_variants(img):
            if name == "orig":
                im = cv2.cvtColor(im, cv2.COLOR_BGR2GRAY)
            for psm in (7, 8, 13):
                txt = pytesseract.image_to_string(
                    im, config=f"--psm {psm} -c tessedit_char_whitelist=0123456789")
                votes.append(re.sub(r"\D", "", txt))
    votes = [v for v in votes if v]
    return [v for v, c in sorted(Counter(votes).items(), key=lambda vc: (-vc[1], -len(vc[0])))]


# ================= запись макроса =================

def record(name, stop_event, debounce_ms=DEFAULT_DEBOUNCE_MS):
    hwnd = find_window()
    fit_window(hwnd)
    debounce = debounce_ms / 1000.0
    log(f"Нажми F8 в игре, чтобы начать запись '{name}'")
    while not is_down(VK_F8):
        if stop_event.is_set():
            log("Запись отменена")
            return
        time.sleep(0.02)
    while is_down(VK_F8):
        time.sleep(0.02)
    log(f"ЗАПИСЬ ИДЁТ (дребезг мыши < {debounce_ms} мс склеивается). F8 - стоп и сохранить.")

    t0 = time.perf_counter()
    events = []
    m = {b: {"active": False, "t": 0.0, "x": 0.0, "y": 0.0, "last_up": -1.0, "last_ev": None}
         for b in MOUSE_VK}
    keys_down = {}
    wheel = WheelHook()
    wheel.start()
    wheel.drain()

    while not stop_event.is_set():
        if is_down(VK_F8):
            while is_down(VK_F8):
                time.sleep(0.02)
            break

        now = time.perf_counter() - t0
        in_game = user32.GetForegroundWindow() == hwnd

        for ts, delta, sx, sy in wheel.drain():
            if not in_game:
                continue
            ox, oy, w, h = client_rect(hwnd)
            fx, fy = (sx - ox) / w, (sy - oy) / h
            if 0 <= fx <= 1 and 0 <= fy <= 1:
                events.append({"type": "wheel", "delta": delta, "x": round(fx, 5),
                               "y": round(fy, 5), "t": round(ts - t0, 3)})
                log(f"  колесо {'вверх' if delta > 0 else 'вниз'} ({delta})")

        for b, vk in MOUSE_VK.items():
            st = m[b]
            pressed = is_down(vk)
            if pressed and not st["active"] and in_game:
                ox, oy, w, h = client_rect(hwnd)
                cx, cy = cursor_pos()
                fx, fy = (cx - ox) / w, (cy - oy) / h
                if not (0 <= fx <= 1 and 0 <= fy <= 1):
                    continue
                prev = st["last_ev"]
                if prev is not None and events and events[-1] is prev \
                        and now - st["last_up"] < debounce:
                    events.pop()
                    st["t"], st["x"], st["y"] = prev["t"], prev["x"], prev["y"]
                    log(f"  дребезг {b} ({(now - st['last_up']) * 1000:.0f} мс) - склеено")
                else:
                    st["t"], st["x"], st["y"] = now, round(fx, 5), round(fy, 5)
                st["active"] = True
            elif not pressed and st["active"]:
                st["active"] = False
                ev = {"type": "click", "button": b, "x": st["x"], "y": st["y"],
                      "t": round(st["t"], 3), "hold": round(now - st["t"], 3)}
                events.append(ev)
                st["last_ev"], st["last_up"] = ev, now
                log(f"  клик {b}: ({st['x']:.3f}, {st['y']:.3f}) удержание {ev['hold'] * 1000:.0f} мс")

        for vk in TRACKED_VK:
            down = is_down(vk)
            if down and vk not in keys_down and in_game:
                keys_down[vk] = now
                events.append({"type": "key", "vk": vk, "name": key_name(vk),
                               "action": "down", "t": round(now, 3)})
            elif not down and vk in keys_down:
                t_down = keys_down.pop(vk)
                events.append({"type": "key", "vk": vk, "name": key_name(vk),
                               "action": "up", "t": round(now, 3),
                               "hold": round(now - t_down, 3)})
                log(f"  клавиша {key_name(vk)} удержание {(now - t_down) * 1000:.0f} мс")
        time.sleep(0.004)

    wheel.stop()
    now = time.perf_counter() - t0
    for vk, t_down in keys_down.items():
        events.append({"type": "key", "vk": vk, "name": key_name(vk), "action": "up",
                       "t": round(now, 3), "hold": round(now - t_down, 3)})
    events.sort(key=lambda e: e["t"])

    path = find_macro(name) or os.path.join(MACROS_DIR, "custom", f"{name}.json")
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"version": 2, "window": WINDOW_TITLE, "size": [TARGET_W, TARGET_H],
                   "events": events}, f, indent=1, ensure_ascii=False)
    log(f"Сохранено событий: {len(events)} -> {os.path.relpath(path, BASE_DIR)}")


# ================= воспроизведение макроса =================

def build_actions(events):
    """Раскладывает события на элементарные действия с абсолютным временем."""
    acts, cum = [], 0.0
    for ev in events:
        if "t" in ev:
            t = ev["t"]
        else:  # старый формат (delay между событиями)
            cum += ev.get("delay", 0)
            t = cum
        typ = ev["type"]
        if typ == "click":
            acts.append((t, "mdown", ev))
            acts.append((t + ev["hold"], "mup", ev))
        elif typ == "wheel":
            acts.append((t, "wheel", ev))
        elif typ == "mouse":
            acts.append((t, "mdown" if ev["action"] == "down" else "mup", ev))
        elif typ == "key":
            vk = ev.get("vk")
            if vk is None:
                vk = 0x20 if ev["key"] == "space" else ord(ev["key"].upper())
            acts.append((t, "kdown" if ev["action"] == "down" else "kup", vk))
    acts.sort(key=lambda a: a[0])
    return acts


def run_macro(name, hwnd, speed=1.0):
    """Проигрывает один макрос. Прерывание (KeyboardInterrupt) пробрасывается наружу."""
    path = find_macro(name)
    if not path:
        raise MacroError(f"Макрос не найден: {name} (папка macros)")
    with open(path, encoding="utf-8") as f:
        actions = build_actions(json.load(f)["events"])
    held_keys, held_mouse = set(), set()
    start = time.perf_counter()
    try:
        for t, kind, data in actions:
            wait = start + t / speed - time.perf_counter()
            if wait > 0:
                sleep_abortable(wait)
            if kind == "mdown":
                ox, oy, w, h = client_rect(hwnd)
                smooth_move(int(ox + data["x"] * w), int(oy + data["y"] * h),
                            min(MOUSE["move_ms"], 90), min(MOUSE["hover_ms"], 40))
                user32.mouse_event(MOUSEEVENTF[(data["button"], "down")], 0, 0, 0, 0)
                held_mouse.add(data["button"])
            elif kind == "mup":
                user32.mouse_event(MOUSEEVENTF[(data["button"], "up")], 0, 0, 0, 0)
                held_mouse.discard(data["button"])
            elif kind == "wheel":
                ox, oy, w, h = client_rect(hwnd)
                smooth_move(int(ox + data["x"] * w), int(oy + data["y"] * h),
                            min(MOUSE["move_ms"], 90), min(MOUSE["hover_ms"], 40))
                user32.mouse_event(MOUSEEVENTF_WHEEL, 0, 0, data["delta"] & 0xFFFFFFFF, 0)
            elif kind == "kdown":
                key_event(data, False)
                held_keys.add(data)
            else:
                key_event(data, True)
                held_keys.discard(data)
    finally:
        for vk in held_keys:
            key_event(vk, True)
        for b in held_mouse:
            user32.mouse_event(MOUSEEVENTF[(b, "up")], 0, 0, 0, 0)


def play(name, speed=1.0, repeat=1):
    hwnd = find_window()
    fit_window(hwnd)
    user32.SetForegroundWindow(hwnd)
    log("Старт через 3 секунды. F10 - аварийная остановка.")
    try:
        sleep_abortable(3)
        for n in range(1, repeat + 1):
            if repeat > 1:
                log(f"Повтор {n}/{repeat}")
            run_macro(name, hwnd, speed)
        log("Готово.")
    except KeyboardInterrupt:
        log("Остановлено (F10).")


# ================= сценарии (расстановка юнитов) =================

def default_scenario():
    return {"version": 1, "place_url": "", "load_wait": 20, "pre_macro": "", "post_macro": "",
            "upgrade_key": "R", "start_wait": 5, "run_timeout": 900, "run_seconds": 120,
            "threshold": 0.85, "end_templates": [], "after_templates": [],
            "captcha": {"detect": "", "region": None, "confirm": None, "after_lobby": False},
            "place_timeout": 90,
            "start_click": None, "circle": None, "event_clicks": [], "item_priority": [], "item_screens": [],
            "route_macro": "", "camera": None, "reset_before_route": False, "spawn_wait": 4,
            "reset_macro": "", "maps": [], "map_scan_timeout": 45, "map_min_inliers": 25, "map_margin": 1.4,
            "mouse": None, "steps": []}


def load_scenario(name):
    with open(os.path.join(SCEN_DIR, f"{name}.json"), encoding="utf-8") as f:
        sc = default_scenario()
        sc.update(json.load(f))
        return sc


def save_scenario(name, sc):
    os.makedirs(SCEN_DIR, exist_ok=True)
    with open(os.path.join(SCEN_DIR, f"{name}.json"), "w", encoding="utf-8") as f:
        json.dump(sc, f, indent=1, ensure_ascii=False)


def list_files(folder, ext):
    """Имена файлов (без расширения) в папке и подпапках."""
    return sorted(walk_files(folder, ext), key=str.lower)


def parse_place_id(url):
    m = re.search(r"(\d{6,})", url or "")
    return m.group(1) if m else None


def ensure_game(sc):
    """Если Roblox не запущен - запускает игру по ссылке и ждёт окно."""
    pid = parse_place_id(sc.get("place_url"))
    if user32.FindWindowW(None, WINDOW_TITLE):
        if not (sc.get("join_on_start") and pid):
            if sc.get("join_on_start"):
                log("Включён вход по ссылке, но ссылка не указана - работаю в текущем окне")
            return find_window()
        log("Захожу в игру по ссылке (join_on_start)...")
        os.startfile(f"roblox://experiences/start?placeId={pid}")
        sleep_abortable(8)
        log(f"Жду загрузку игры {sc['load_wait']} с...")
        sleep_abortable(float(sc["load_wait"]))
        return find_window()
    if not pid:
        raise MacroError("Roblox не запущен, а ссылка на игру не указана в сценарии.")
    log(f"Запускаю игру (placeId {pid})...")
    os.startfile(f"roblox://experiences/start?placeId={pid}")
    for _ in range(180):
        sleep_abortable(1)
        if user32.FindWindowW(None, WINDOW_TITLE):
            break
    else:
        raise MacroError("Окно Roblox не появилось за 3 минуты.")
    log(f"Окно есть, жду загрузку игры {sc['load_wait']} с...")
    sleep_abortable(float(sc["load_wait"]))
    return find_window()


def captcha_cfg(sc):
    """Настройки капчи: из сценария, а если пусто - общие из settings.json, потом значения по умолчанию."""
    g = load_settings().get("captcha", {})
    c = sc.get("captcha") or {}
    return {"region": c.get("region") or g.get("region"),
            "confirm": c.get("confirm") or g.get("confirm") or [302, 381],   # кнопка подтверждения
            "input": c.get("input") or g.get("input") or [400, 330],         # текстбокс (последний клик маршрута)
            "enter": bool(c.get("enter", False)), "detect": c.get("detect", ""),
            "after_lobby": bool(c.get("after_lobby", False))}


def read_captcha(hwnd, region, tried=()):
    """Читает цифры из области; ждёт, пока два чтения подряд совпадут (защита от ошибок OCR).
    Значения из tried (уже не подошли) пропускает и берёт следующий по рейтингу вариант."""
    last, cands = "", []
    for _ in range(6):
        cands = ocr_candidates(grab_client(hwnd, region))
        top = cands[0] if cands else ""
        if top and top == last:
            break
        last = top or last
        sleep_abortable(0.25)
    for c in cands:
        if c not in tried:
            return c
    return cands[0] if cands else ""


def auto_find_captcha(hwnd):
    """Без заданной области: ищет на экране самое крупное число из 3-8 цифр. -> (цифры, область)."""
    frame = grab_client(hwnd)
    best = None
    for text, (x1, y1, x2, y2), score in ocr_boxes(frame, 2):
        s = re.sub(r"\s", "", text)
        if score >= 0.5 and re.fullmatch(r"\d{3,8}", s):
            area = (x2 - x1) * (y2 - y1)
            if best is None or area > best[0]:
                best = (area, s, (x1, y1, x2, y2))
    if not best:
        return "", None
    x1, y1, x2, y2 = best[2]
    pad = 6
    return best[1], [max(0, x1 - pad), max(0, y1 - pad), min(TARGET_W, x2 + pad), min(TARGET_H, y2 + pad)]


_last_captcha_region = None


def solve_captcha(sc, hwnd, type_it=True, retry=False, tried=None):
    """Читает цифры капчи, вводит их и нажимает подтверждение (по умолчанию 302, 381)."""
    global _last_captcha_region
    tried = tried if tried is not None else []
    cap = captcha_cfg(sc)
    if cap["region"]:
        _last_captcha_region = cap["region"]
        digits = read_captcha(hwnd, cap["region"], tried)
    else:
        digits, found = auto_find_captcha(hwnd)
        _last_captcha_region = found
        if found:
            log(f"Область капчи найдена автоматически: {found} (можно закрепить: Область капчи F3 x2)")
            if digits in tried:  # прошлый вариант не подошёл - берём следующий по рейтингу
                alt = [c for c in ocr_candidates(grab_client(hwnd, found)) if c not in tried]
                digits = alt[0] if alt else digits
    log(f"Капча распознана: '{digits}'")
    if not digits:
        return False
    tried.append(digits)
    if type_it:
        if retry:  # повторная попытка: снова в текстбокс и очистить старый ввод
            click_px(hwnd, *cap["input"])
            sleep_abortable(0.3)
            for _ in range(10):
                tap_key(0x08, 0.02)
        sleep_abortable(0.3)
        for ch in digits:
            tap_key(0x30 + int(ch), 0.04)
            sleep_abortable(0.08)
        sleep_abortable(0.3)
        if cap["enter"]:
            tap_key(VK_RETURN, 0.05)
            sleep_abortable(0.2)
        if cap["confirm"]:
            click_px(hwnd, *cap["confirm"])
            log(f"Капча введена, нажал подтверждение {cap['confirm']}")
        else:
            log("Капча введена")
    return True


def captcha_after_lobby(sc, hwnd):
    """Капча сразу после маршрута лобби (маршрут заканчивается кликом в текстбокс)."""
    cap = captcha_cfg(sc)
    if not cap["after_lobby"]:
        return
    tried = []
    for attempt in range(1, 4):
        log(f"Капча после лобби, попытка {attempt}/3")
        sleep_abortable(1.0)
        if not solve_captcha(sc, hwnd, retry=attempt > 1, tried=tried):
            log("Цифры не прочитаны")
            save_shot(hwnd)
            continue
        sleep_abortable(2.0)
        if cap["detect"] and template_exists(cap["detect"]):
            still = bool(find_template(cap["detect"], hwnd, float(sc["threshold"])))
        elif _last_captcha_region:  # без картинки-признака: цифры всё ещё видны в области = не приняли
            still = len(ocr_digits(grab_client(hwnd, _last_captcha_region))) >= 3
        else:
            still = False
        if still:
            log("Капча всё ещё на экране (код не принят), пробую другой вариант")
            continue
        log("Капча принята")
        return
    raise MacroError("Капча не введена за 3 попытки. Скриншоты в .runtime/shots.")


def maybe_captcha(sc, hwnd):
    """Если на экране виден шаблон капчи - решает её."""
    cap = captcha_cfg(sc)
    if not (HAVE_CV and cap.get("detect") and cap.get("region")):
        return
    if find_template(cap["detect"], hwnd, sc["threshold"]):
        log("Обнаружена капча")
        sleep_abortable(0.5)
        solve_captcha(sc, hwnd)
        sleep_abortable(1.0)


UPGRADE_TPLS = [f"upgrade-{i}" for i in range(5)]   # кнопка "Upgrade [N]"
MAX_TPL = "upgrade-max-button"                        # зелёная кнопка "Max"
MAX_LEVEL_SEEN = 4                                    # upgrade-4 = "Upgrade [4] (MAX)"


def key_to_vk(s, default="R"):
    """Название клавиши из настроек -> код: буква/цифра, F1-F12, SPACE, TAB, SHIFT, CTRL, ENTER, ESC."""
    s = str(s or "").strip().upper() or default
    if len(s) == 1 and s.isalnum():
        return ord(s)
    if s[0] == "F" and s[1:].isdigit() and 1 <= int(s[1:]) <= 12:
        return 0x6F + int(s[1:])
    return {"SPACE": 0x20, "TAB": 0x09, "SHIFT": 0x10, "CTRL": 0x11, "ENTER": 0x0D, "ESC": 0x1B}.get(s, ord(default))


def slot_vk(sc, slot):
    """Клавиша слота юнита: из sc['slot_keys'] (по умолчанию 1..6)."""
    keys = sc.get("slot_keys") or []
    if isinstance(keys, str):
        keys = [k.strip() for k in keys.split(",") if k.strip()]
    i = int(slot) - 1
    if 0 <= i < len(keys):
        return key_to_vk(keys[i], str(slot))
    return 0x30 + int(slot)


def goes_to_lobby(sc):
    """После раунда заходим на сервер заново (лобби): включено и есть ссылка на игру."""
    return bool(sc.get("rejoin_each_round")) and bool(parse_place_id(sc.get("place_url")))


def panel_ready():
    return HAVE_CV and template_exists("upgrade-0")


def detect_upgrade(sc, hwnd):
    """Смотрит панель юнита. -> (уровень или None, центр кнопки, это_Max).
    Цифры в шаблонах отличаются одним символом, поэтому берём лучшее совпадение, а не первое."""
    frame = grab_client(hwnd)
    thr = float(sc["threshold"])
    pos = find_template(MAX_TPL, hwnd, thr, frame) if template_exists(MAX_TPL) else None
    if pos:
        return None, pos, True
    best = (0.0, None, None)
    for lvl, name in enumerate(UPGRADE_TPLS):
        if template_exists(name):
            score, p = match_score(name, frame)
            if score > best[0]:
                best = (score, lvl, p)
    if best[0] >= thr:
        return best[1], best[2], False
    return None, None, False


def _spot_changed(before, after, x, y, r=18, frac=0.12, delta=25):
    """Изменилась ли картинка вокруг точки (r px): значит, там что-то появилось (юнит)."""
    h, w = before.shape[:2]
    x1, x2, y1, y2 = max(0, x - r), min(w, x + r), max(0, y - r), min(h, y + r)
    if x2 <= x1 or y2 <= y1 or after.shape != before.shape:
        return False
    a = cv2.cvtColor(before[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY).astype(np.int16)
    b = cv2.cvtColor(after[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY).astype(np.int16)
    return float((np.abs(a - b) > delta).mean()) >= frac


_dbg_count = [0]


def _dump_place_debug(before, after, x, y):
    """Сохраняет кадры неудачной проверки (до 12 штук) - по ним подбирается place_diff_frac."""
    if _dbg_count[0] >= 12:
        return
    _dbg_count[0] += 1
    d = SHOTS_DIR
    os.makedirs(d, exist_ok=True)
    a = cv2.cvtColor(before, cv2.COLOR_BGR2GRAY).astype(np.int16)
    b = cv2.cvtColor(after, cv2.COLOR_BGR2GRAY).astype(np.int16)
    r = 18
    box = (slice(max(0, y - r), y + r), slice(max(0, x - r), x + r))
    frac = float((np.abs(a[box] - b[box]) > 25).mean())
    tag = time.strftime("%H%M%S")
    imwrite_u(os.path.join(d, f"place_{tag}_{_dbg_count[0]}_x{x}y{y}_f{frac:.2f}_before.png"), before)
    imwrite_u(os.path.join(d, f"place_{tag}_{_dbg_count[0]}_x{x}y{y}_f{frac:.2f}_after.png"), after)
    log(f"  проверка не прошла: изменение вокруг точки {frac:.2f} (нужно {0.12}); кадры в .runtime/shots")


def try_place(sc, hwnd, slot, x, y):
    """Один клик-расстановка. True, только если юнит ДЕЙСТВИТЕЛЬНО стоит в точке.
    1) смотрит, изменилась ли картинка вокруг точки (мышь уводится в сторону, чтобы призрак не мешал);
    2) главное: кликает по точке - у настоящего юнита открывается панель (красные X и Sell).
    sc['place_verify']: 'auto' (по умолчанию) | 'none'; sc['place_verify_panel']: true/false."""
    mode = sc.get("place_verify", "auto")
    can_see = HAVE_CV and mode != "none"
    use_panel = can_see and sc.get("place_verify_panel", True) and not _panel_state["broken"]
    if use_panel:
        close_unit_panel(hwnd)               # чтобы старая панель не дала ложное подтверждение
    before = grab_client(hwnd) if can_see else None
    tap_key(slot_vk(sc, slot))
    sleep_abortable(0.15)
    click_px(hwnd, x, y)
    sleep_abortable(0.45)
    if not can_see:
        return True
    smooth_move(400, 40)
    sleep_abortable(0.3)
    frac = float(sc.get("place_diff_frac", 0.12))
    seen = _spot_changed(before, grab_client(hwnd), x, y, frac=frac)
    if not seen:
        sleep_abortable(0.35)                # юнит мог появиться чуть позже
        seen = _spot_changed(before, grab_client(hwnd), x, y, frac=frac)
    if not use_panel:
        return seen
    if confirm_unit(hwnd, x, y):
        _panel_state["fails"], _panel_state["confirmed"] = 0, True
        return True
    if seen and not _panel_state["confirmed"]:
        _panel_state["fails"] += 1
        if _panel_state["fails"] >= 10:      # панель ни разу не открылась - значит, распознавание не подходит
            _panel_state["broken"] = True
            log("  панель юнита не распознаётся - проверяю постановку только по картинке")
            return True
    if sc.get("place_debug"):
        _dump_place_debug(before, grab_client(hwnd), x, y)
    return False


# ==== Панель юнита внизу слева. Положение задано долями клиентской области (окно 800x600, F1),
# распознаётся по цвету красных кнопок X и Sell - не зависит от картинок-шаблонов.
UI_ROI = {"x": (0.320, 0.360, 0.370, 0.415), "sell": (0.095, 0.635, 0.165, 0.680),
          "level": (0.17, 0.395, 0.25, 0.428), "stats": (0.17, 0.43, 0.335, 0.60),
          "button": (0.259, 0.643)}
_panel_state = {"fails": 0, "confirmed": False, "broken": False}


def _crop(frame, roi):
    h, w = frame.shape[:2]
    x0, y0, x1, y1 = roi
    return frame[int(y0 * h):int(y1 * h), int(x0 * w):int(x1 * w)]


def _red_frac(img):
    if img.size == 0:
        return 0.0
    b, g, r = (img[..., i].astype(np.int16) for i in range(3))
    return float(((r > 190) & (g < 90) & (b < 90)).mean())


def unit_panel_open(frame):
    """Открыта ли панель выбранного юнита: красные кнопки X (справа сверху) и Sell."""
    return _red_frac(_crop(frame, UI_ROI["x"])) >= 0.10 and _red_frac(_crop(frame, UI_ROI["sell"])) >= 0.10


def _roi_changed(a, b, frac=0.015, delta=30):
    if a.shape != b.shape or a.size == 0:
        return False
    d = np.abs(cv2.cvtColor(a, cv2.COLOR_BGR2GRAY).astype(np.int16) - cv2.cvtColor(b, cv2.COLOR_BGR2GRAY).astype(np.int16))
    return float((d > delta).mean()) >= frac


def read_unit_level(frame):
    """Читает N из «UPG [N]» (OCR). None, если не удалось."""
    try:
        img = _crop(frame, UI_ROI["level"])
        img = cv2.resize(img, None, fx=4, fy=4, interpolation=cv2.INTER_CUBIC)
        digits = "".join(c for c in ocr_digits(img) if c.isdigit())
        return int(digits[-1]) if digits else None
    except Exception:
        return None


def close_unit_panel(hwnd):
    frame = grab_client(hwnd)
    if unit_panel_open(frame):
        x0, y0, x1, y1 = UI_ROI["x"]
        h, w = frame.shape[:2]
        click_px(hwnd, int((x0 + x1) / 2 * w), int((y0 + y1) / 2 * h))
        sleep_abortable(0.3)


def confirm_unit(hwnd, x, y):
    """Юнит реально стоит в точке, если клик по ней открывает панель юнита."""
    for _ in range(2):
        click_px(hwnd, x, y)
        sleep_abortable(0.5)
        if unit_panel_open(grab_client(hwnd)):
            return True
    return False


def upgrade_unit_ui(sc, st, hwnd):
    """Прокачка через панель юнита: выбрать юнита, жать бинд прокачки (по умолчанию R) и смотреть,
    что цифры в панели поменялись. Нет денег - ждёт. До уровня st['level'] (число или 'MAX')."""
    target = st.get("level", "MAX")
    want = None if str(target).upper() == "MAX" else int(target)
    key = key_to_vk(sc.get("upgrade_key"), "R")
    use_key = sc.get("upgrade_method", "key") == "key"
    deadline = time.perf_counter() + float(sc.get("upgrade_timeout", 45))
    for _ in range(4):                       # выбрать юнита
        click_px(hwnd, st["x"], st["y"])
        sleep_abortable(0.5)
        frame = grab_client(hwnd)
        if unit_panel_open(frame):
            break
    else:
        log("  апгрейд: панель юнита не открылась (юнита нет в этой точке?)")
        return
    level = read_unit_level(frame)
    done = level or 0
    stall = 0
    while time.perf_counter() < deadline:
        frame = grab_client(hwnd)
        if not unit_panel_open(frame):
            click_px(hwnd, st["x"], st["y"])
            sleep_abortable(0.5)
            continue
        if want is not None:
            cur = read_unit_level(frame)
            if cur is not None:
                done = cur
            if done >= want:
                return
        stats = _crop(frame, UI_ROI["stats"]).copy()
        if use_key:
            tap_key(key)
        else:
            h, w = frame.shape[:2]
            click_px(hwnd, int(UI_ROI["button"][0] * w), int(UI_ROI["button"][1] * h))
        sleep_abortable(0.7)
        after = grab_client(hwnd)
        if _roi_changed(stats, _crop(after, UI_ROI["stats"])):
            done += 1
            stall = 0
            log(f"  апгрейд: уровень {done}")
        else:
            stall += 1
            sleep_abortable(1.0)             # не хватило денег - ждём
    log("  апгрейд: не хватило денег или уровень максимальный, иду дальше")


def upgrade_unit(sc, st, hwnd):
    if HAVE_CV and sc.get("upgrade_mode", "ui") == "ui":
        return upgrade_unit_ui(sc, st, hwnd)
    return upgrade_unit_tpl(sc, st, hwnd)


def place_unit(sc, st, hwnd):
    """Слот -> клик в точку; повторяет только если юнит реально не появился (нет денег),
    но не больше place_max_tries раз и не дольше place_timeout."""
    deadline = time.perf_counter() + float(sc.get("place_timeout", 90))
    tries = 0
    while True:
        tries += 1
        if try_place(sc, hwnd, st["slot"], st["x"], st["y"]):
            return True
        if tries >= int(sc.get("place_max_tries", 10)) or time.perf_counter() > deadline:
            log("  юнит не появился, иду дальше")
            return False
        log("  юнит ещё не стоит (нет денег?), повторяю...")
        sleep_abortable(2.0)


def upgrade_unit_tpl(sc, st, hwnd):
    """Апгрейд до уровня st['level'] (число или 'MAX') нажатием кнопки Upgrade по картинке."""
    target = st.get("level", "MAX")
    if not panel_ready():  # запасной вариант: клавиша апгрейда, вслепую
        up_vk = key_to_vk(sc.get("upgrade_key"), "R")
        for _ in range(int(st.get("upgrades", 1))):
            click_px(hwnd, st["x"], st["y"])
            sleep_abortable(0.25)
            tap_key(up_vk)
            sleep_abortable(0.3)
        return
    click_px(hwnd, st["x"], st["y"])  # выбрать юнита
    for _ in range(18):
        sleep_abortable(0.4)
        lvl, pos, is_max = detect_upgrade(sc, hwnd)
        if is_max:
            return
        if pos is None:  # панель не открылась - выбираем юнита ещё раз
            click_px(hwnd, st["x"], st["y"])
            continue
        if target == "MAX":
            if lvl >= MAX_LEVEL_SEEN:
                return
        elif lvl >= int(target):
            return
        if sc.get("upgrade_method", "key") == "key":
            tap_key(key_to_vk(sc.get("upgrade_key"), "R"))     # юнит выбран - жмём бинд прокачки
        else:
            click_px(hwnd, *pos)
    log("  апгрейд: не дошёл до нужного уровня за 18 попыток")


def new_ctx():
    """Память раунда: где реально встали юниты (для круговой расстановки)."""
    _panel_state.update(fails=0, confirmed=False, broken=False)
    return {"pos": {}, "taken": []}


def circle_candidates(circle, idx, taken, min_gap=42, step_deg=15):
    """Точки-кандидаты для постановки: кольца от внешнего к центру, угол стартует со смещением,
    чтобы разные юниты не лезли в одно и то же место. Отсекаем края экрана (HUD) и занятые места."""
    cx, cy, r = circle["x"], circle["y"], circle["r"]
    out = []
    ks = (0.25, 0.4, 0.55, 0.7, 0.85, 1.0)          # "Center Out" как в исходном туле
    if circle.get("pattern", "center_out") != "center_out":
        ks = ks[::-1]
    side = str(circle.get("side", "right")).lower()  # с какой стороны круга начинать
    for k in ks:
        base = (idx * 47) % 360
        angles = [(base + a) % 360 for a in range(0, 360, step_deg)]
        if side in ("right", "left"):
            angles.sort(key=lambda a: 0 if (math.cos(math.radians(a)) >= 0) == (side == "right") else 1)
        for a in angles:
            ang = math.radians(a)
            x, y = int(cx + r * k * math.cos(ang)), int(cy + r * k * math.sin(ang))
            if not (30 <= x <= TARGET_W - 30 and 60 <= y <= TARGET_H - 100):
                continue
            if any((x - tx) ** 2 + (y - ty) ** 2 < min_gap ** 2 for tx, ty in taken):
                continue
            out.append((x, y))
    return out


def place_circle_unit(sc, st, hwnd, ctx):
    """Ставит юнита по кругу: не встал в точке - берёт следующую точку круга; точки круга кончились -
    ждёт (вдруг не хватало денег), пробует ещё раз и, если всё равно никак, увеличивает круг и идёт дальше."""
    base = st.get("circle") or sc.get("circle")
    if not base:
        raise MacroError("Для place_circle нужна область circle в сценарии")
    circle = dict(base)
    deadline = time.perf_counter() + float(sc.get("place_timeout", 90))
    grow = float(sc.get("circle_grow", 1.6))
    max_grow = int(sc.get("circle_max_grow", 4))
    tried, fails = set(), 0

    def attempt(x, y):
        if try_place(sc, hwnd, st["slot"], x, y):
            ctx["pos"][st.get("id", len(ctx["pos"]))] = (x, y)
            ctx["taken"].append((x, y))
            return True
        return False

    for level in range(max_grow + 1):
        cands = [c for c in circle_candidates(circle, len(ctx["pos"]), ctx["taken"]) if c not in tried]
        for x, y in cands:
            tried.add((x, y))
            if attempt(x, y):
                return True
            fails += 1
            if time.perf_counter() > deadline:
                log("  юнит не встал за отведённое время, иду дальше")
                return False
            if fails % 6 == 0:
                log("  не встаёт (нет денег или нет места), жду...")
                sleep_abortable(4.0)
        if level == max_grow:
            break
        # круг пройден: возможно, просто не было денег - даём ещё шанс первым точкам
        sleep_abortable(float(sc.get("circle_grow_wait", 4)))
        for x, y in cands[:3]:
            if attempt(x, y):
                return True
        circle["r"] = int(circle["r"] * grow)
        log(f"  круг заполнен - увеличиваю радиус до {circle['r']}")
    log("  юнит не встал даже на увеличенном круге, иду дальше")
    return False


def do_step(sc, st, hwnd, ctx=None):
    """Один шаг сценария: place / upgrade / place_circle / upgrade_ref."""
    ctx = ctx if ctx is not None else new_ctx()
    if float(st.get("wait", 0)) > 0:
        sleep_abortable(float(st["wait"]))
    maybe_captcha(sc, hwnd)
    if HAVE_CV and sc.get("start_click") and st.get("action", "place") in ("place", "place_circle"):
        if vote_visible(sc, grab_client(hwnd)):     # страховка от фальстарта
            log("  идёт голосование - жду начала игры...")
            wait_vote_gone(sc, hwnd, 120)
    act = st.get("action", "place")
    if act == "place_circle":
        if place_circle_unit(sc, st, hwnd, ctx):
            x, y = ctx["pos"][st.get("id", len(ctx["pos"]) - 1)]
            log(f"  поставил '{st.get('label', '')}': слот {st['slot']} по кругу -> ({x}, {y})")
        return
    if act == "upgrade_ref":
        pos = ctx["pos"].get(st["ref"])
        if not pos:
            log(f"  апгрейд '{st.get('label', '')}' пропущен: юнит не был поставлен")
            return
        upgrade_unit(sc, dict(st, x=pos[0], y=pos[1]), hwnd)
        log(f"  апгрейд '{st.get('label', '')}' ({pos[0]}, {pos[1]}) -> {st.get('level', 'MAX')}")
        return
    if act == "upgrade":
        upgrade_unit(sc, st, hwnd)
        log(f"  апгрейд '{st.get('label', '')}' ({st['x']}, {st['y']}) -> {st.get('level', 'MAX')}")
        return
    place_unit(sc, st, hwnd)
    if int(st.get("upgrades", 0)) > 0:  # старый формат: поставить и сразу апгрейдить
        upgrade_unit(sc, dict(st, level=int(st["upgrades"])), hwnd)
    log(f"  поставил '{st.get('label', '')}': слот {st['slot']} ({st['x']}, {st['y']})")


def vote_visible(sc, frame):
    """На экране окно голосования Vote start (Yes/No)?"""
    cfg = sc.get("start_click") or {}
    thr = float(cfg.get("threshold", 0.72))
    for name in (cfg.get("popup", "vote-start"), cfg.get("template", "vote-yes")):
        if template_exists(name) and match_score(name, frame)[0] >= thr:
            return True
    return False


def wait_vote_gone(sc, hwnd, timeout=120.0):
    """Ждёт, пока окно голосования пропадёт (и не вернётся 2 секунды) - значит, игра пошла."""
    if not (HAVE_CV and sc.get("start_click")):
        return
    end = time.perf_counter() + timeout
    gone_since = None
    while time.perf_counter() < end:
        if vote_visible(sc, grab_client(hwnd)):
            gone_since = None
        else:
            gone_since = gone_since or time.perf_counter()
            if time.perf_counter() - gone_since >= 2.0:
                return
        sleep_abortable(0.5)
    log("Голосование не закончилось за отведённое время, иду дальше")


def wait_game_start(sc, hwnd):
    """После Yes: ждём, пока голосование (Yes/No) закончится и матч начнётся - только потом маршрут и юниты."""
    cfg = sc.get("start_click")
    if not (cfg and HAVE_CV):
        return
    if vote_visible(sc, grab_client(hwnd)):
        log("Жду, пока закончится голосование и начнётся игра...")
    wait_vote_gone(sc, hwnd, float(cfg.get("start_timeout", 120)))
    sleep_abortable(float(cfg.get("after_vote_wait", 3)))


def click_start_vote(sc, hwnd):
    """Подтверждает старт матча («Yes» в окне Vote start). Ищет кнопку Yes, а если не нашёл - целое окно
    голосования (Yes у него слева внизу). Повторяет клик, если окно осталось."""
    cfg = sc.get("start_click")
    if not (cfg and HAVE_CV):
        return
    yes, popup = cfg.get("template", "vote-yes"), cfg.get("popup", "vote-start")
    thr = float(cfg.get("threshold", 0.72))
    end = time.perf_counter() + float(cfg.get("timeout", 90))
    log("Жду окно голосования за старт...")
    clicks = 0
    while time.perf_counter() < end:
        frame = grab_client(hwnd)
        target = None
        if template_exists(yes):
            s, p = match_score(yes, frame)
            if s >= thr:
                target = p
        if target is None and template_exists(popup):
            s, p = match_score(popup, frame)
            if s >= thr:
                target = (p[0] + int(cfg.get("popup_dx", -46)), p[1] + int(cfg.get("popup_dy", 21)))
        if target:
            click_px(hwnd, *target)
            clicks += 1
            log(f"Голосование за старт: Yes (клик {clicks})")
            sleep_abortable(1.5)
            if clicks >= 2:
                return
            frame2 = grab_client(hwnd)
            if not (template_exists(popup) and match_score(popup, frame2)[0] >= 0.9):
                return
            continue
        sleep_abortable(0.7)
    log("Окно голосования не появилось, иду дальше")


def handle_event_screens(sc, hwnd, frame):
    """Экраны подземелья/ивента: выбор предмета по приоритету и кнопки вроде Next.
    Один клик за проход. Возвращает True, если что-то нажали."""
    thr = float(sc["threshold"])
    screens = [n for n in (sc.get("item_screens") or []) if template_exists(n)]
    items_ok = not screens or any(find_template(n, hwnd, thr, frame) for n in screens)
    for key in (sc.get("item_priority") or []) if items_ok else []:
        name = f"{key}-name"
        if template_exists(name):
            pos = find_template(name, hwnd, thr, frame)
            if pos:
                click_px(hwnd, *pos)
                log(f"  выбрал предмет: {key}")
                sleep_abortable(1.2)
                return True
    for name in sc.get("event_clicks") or []:
        if template_exists(name):
            pos = find_template(name, hwnd, thr, frame)
            if pos:
                click_px(hwnd, *pos)
                log(f"  нажал {name}")
                sleep_abortable(1.2)
                return True
    return False


def save_shot(hwnd=None):
    """Скриншот окна игры в .runtime/shots."""
    hwnd = hwnd or find_window()
    img = grab_client(hwnd)
    os.makedirs(SHOTS_DIR, exist_ok=True)
    path = os.path.join(SHOTS_DIR, time.strftime("shot_%Y%m%d_%H%M%S.png"))
    ok, enc = cv2.imencode(".png", img)
    enc.tofile(path)
    log(f"Скриншот: {os.path.relpath(path, BASE_DIR)}")


def wait_round_end(sc, hwnd):
    """Ждёт конец раунда. Возвращает 'win' / 'lose' / 'timeout'."""
    ends = sc.get("end_templates") or []
    result = "timeout"
    if ends and HAVE_CV:
        t0 = time.perf_counter()
        log("Жду конец раунда по картинкам...")
        while time.perf_counter() - t0 < float(sc["run_timeout"]):
            maybe_captcha(sc, hwnd)
            frame = grab_client(hwnd)
            hit = next((n for n in ends if find_template(n, hwnd, sc["threshold"], frame)), None)
            if hit:
                result = "lose" if ("defeat" in hit or "death" in hit) else "win"
                log(f"Конец раунда: {'победа' if result == 'win' else 'поражение'} ({hit})")
                break
            if not handle_event_screens(sc, hwnd, frame):
                sleep_abortable(1.0)
        else:
            log("Таймаут раунда, иду дальше")
        sleep_abortable(1.0)
        # кнопки после раунда: ждём любую из списка (по приоритету) и жмём; после
        # "терминальной" (replay/retry/next...) раунд считается перезапущенным
        passive = ("reward-continue", "leaderboard-close")
        names = [] if goes_to_lobby(sc) else [n for n in (sc.get("after_templates") or []) if template_exists(n)]
        end = time.perf_counter() + 40
        last_click = None
        while names and time.perf_counter() < end:
            if last_click and time.perf_counter() - last_click > 5:
                break   # после «пассивных» кнопок больше ничего не появилось
            frame = grab_client(hwnd)
            hit = next(((n, p) for n in names
                        for p in [find_template(n, hwnd, sc["threshold"], frame)] if p), None)
            if hit:
                click_px(hwnd, *hit[1])
                log(f"Нажал {hit[0]}")
                last_click = time.perf_counter()
                sleep_abortable(1.5)
                if hit[0] not in passive:
                    break
            else:
                sleep_abortable(1.0)
    else:
        if ends:
            log("Нет opencv - картинки не работают, жду по таймеру")
        sleep_abortable(float(sc["run_seconds"]))
    if sc.get("post_macro") and not goes_to_lobby(sc):
        run_macro(sc["post_macro"], hwnd)
    return result


MAPDB_DIR = MAPS_DIR
MAP_ROI = (110, 200, 640, 445)       # область местности (без HUD по краям)
_mapdb = {"loaded": False, "refs": {}, "alias": {}}


def _map_feats(img):
    """SIFT-признаки местности (CLAHE для устойчивости к яркости)."""
    x1, y1, x2, y2 = MAP_ROI
    if img.shape[1] != 800 or img.shape[0] != 600:
        img = cv2.resize(img, (800, 600))
    g = cv2.cvtColor(img[y1:y2, x1:x2], cv2.COLOR_BGR2GRAY)
    g = cv2.createCLAHE(2.0, (8, 8)).apply(g)
    return cv2.SIFT_create(nfeatures=800).detectAndCompute(g, None)


def _map_inliers(fa, fb, ratio=0.7):
    ka, da = fa
    kb, db = fb
    if da is None or db is None or len(ka) < 8 or len(kb) < 8:
        return 0
    good = [m for m, n in cv2.BFMatcher().knnMatch(da, db, k=2) if m.distance < ratio * n.distance]
    if len(good) < 8:
        return 0
    src_pts = np.float32([ka[m.queryIdx].pt for m in good])
    dst_pts = np.float32([kb[m.trainIdx].pt for m in good])
    _, mask = cv2.estimateAffinePartial2D(src_pts, dst_pts, method=cv2.RANSAC, ransacReprojThreshold=3)
    return int(mask.sum()) if mask is not None else 0


def load_mapdb():
    """Грузит эталоны из maps/ один раз; считает признаки."""
    if _mapdb["loaded"]:
        return _mapdb
    _mapdb["loaded"] = True
    try:
        with open(os.path.join(MAPDB_DIR, "index.json"), encoding="utf-8") as f:
            index = json.load(f)
    except (OSError, ValueError):
        log("maps/index.json не найден - определение карты не работает")
        return _mapdb
    for rid, e in index.items():
        img = imread_u(os.path.join(MAPDB_DIR, e["file"]))
        if img is None:
            continue
        _mapdb["refs"][rid] = _map_feats(img)
        _mapdb["alias"][rid] = rid
        for al in e.get("aliases", []):
            _mapdb["alias"][al] = rid
    return _mapdb


def classify_map(frame, db=None):
    """Возвращает (id эталона, inliers, inliers второго места). Id уже без дублей."""
    db = db or load_mapdb()
    f = _map_feats(frame)
    sc = sorted(((_map_inliers(f, fb), rid) for rid, fb in db["refs"].items()), reverse=True)
    if not sc:
        return None, 0, 0
    return sc[0][1], sc[0][0], (sc[1][0] if len(sc) > 1 else 0)


def map_alignment(frame, rid, db=None):
    """Как живой кадр лежит относительно эталона карты: (масштаб, сдвиг x, сдвиг y) или None.
    Эталон и твои координаты записаны в одном виде камеры, так что это показывает, не уехала ли камера."""
    db = db or load_mapdb()
    fa, fb = _map_feats(frame), db["refs"].get(rid)
    if fb is None or fa[1] is None or fb[1] is None:
        return None
    ka, da = fb          # эталон -> кадр
    kb, dbb = fa
    good = [m for m, n in cv2.BFMatcher().knnMatch(da, dbb, k=2) if m.distance < 0.7 * n.distance]
    if len(good) < 8:
        return None
    p1 = np.float32([ka[m.queryIdx].pt for m in good])
    p2 = np.float32([kb[m.trainIdx].pt for m in good])
    M, mask = cv2.estimateAffinePartial2D(p1, p2, method=cv2.RANSAC, ransacReprojThreshold=3)
    if M is None:
        return None
    scale = float(math.hypot(M[0, 0], M[1, 0]))
    cx, cy = (MAP_ROI[2] - MAP_ROI[0]) / 2.0, (MAP_ROI[3] - MAP_ROI[1]) / 2.0
    nx, ny = M[0, 0] * cx + M[0, 1] * cy + M[0, 2], M[1, 0] * cx + M[1, 1] * cy + M[1, 2]
    return scale, float(nx - cx), float(ny - cy)


def save_overlay(sc, hwnd, tag="placement"):
    """Скрин окна с нарисованными точками расстановки/апгрейда и кругом - видно, куда попадут клики."""
    if not HAVE_CV:
        return
    try:
        img = grab_client(hwnd).copy()
        for st in sc.get("steps", []):
            if "x" in st and "y" in st:
                col = (0, 255, 0) if st.get("action", "place") == "place" else (0, 200, 255)
                cv2.circle(img, (int(st["x"]), int(st["y"])), 6, col, 2)
        c = sc.get("circle")
        if c:
            cv2.circle(img, (int(c["x"]), int(c["y"])), int(c["r"]), (255, 0, 255), 1)
        d = SHOTS_DIR
        os.makedirs(d, exist_ok=True)
        p = os.path.join(d, f"overlay_{tag}_{time.strftime('%H%M%S')}.png")
        imwrite_u(p, img)
        log(f"Скрин с точками расстановки: {p}")
    except Exception as e:
        log(f"overlay не сохранился: {e!r}")


def detect_map(sc, hwnd):
    """Определяет карту по местности (вид сверху, после настройки камеры).
    sc['maps']: [{key,label,ref: 'Group/Name' или список, route_macro, circle}].
    Возвращает запись карты или None."""
    maps = sc.get("maps") or []
    if not (maps and HAVE_CV and hasattr(cv2, "SIFT_create")):
        return None
    db = load_mapdb()
    by_id = {}
    for mp in maps:
        refs = mp.get("ref") or []
        for r in ([refs] if isinstance(refs, str) else refs):
            by_id[db["alias"].get(r, r)] = mp
    min_in = int(sc.get("map_min_inliers", 25))
    ratio = float(sc.get("map_margin", 1.4))
    end = time.perf_counter() + float(sc.get("map_scan_timeout", 45))
    log("Определяю карту по местности...")
    last = (None, 0, 0)
    while time.perf_counter() < end:
        rid, best, second = classify_map(grab_client(hwnd), db)
        last = (rid, best, second)
        if rid and best >= min_in and best >= ratio * max(second, 1):
            mp = by_id.get(rid)
            if mp:
                log(f"Карта: {mp.get('label', mp.get('key', rid))} (совпадений {best}, второе место {second})")
                al = map_alignment(grab_client(hwnd), rid, db)
                if al:
                    sc_, dx, dy = al
                    log(f"Камера относительно эталона: масштаб {sc_:.2f}, сдвиг {dx:+.0f},{dy:+.0f} px")
                    if abs(sc_ - 1) > 0.06 or abs(dx) > 25 or abs(dy) > 25:
                        log("  ВНИМАНИЕ: вид отличается от того, в котором записаны координаты - клики могут "
                            "попадать мимо. Подправь camera.zoom_in/zoom_out/pitch_steps в сценарии.")
                return mp
            log(f"Карта опознана как {rid}, но её нет в списке сценария - маршрут по умолчанию")
            return None
        sleep_abortable(1.0)
    log(f"Карта не определена (лучшее: {last[0]}, {last[1]} совпадений, второе {last[2]}), "
        "беру маршрут по умолчанию. Нажми F7 на этой карте и пришли скрин.")
    return None


def choose_mode(sc, hwnd):
    """Режимы (день/ночь): sc['modes'] = [{key,label,pre_macro,map,active_template?}].
    Ночь берётся, только если включён play_night и в лобби видна картинка active_template."""
    modes = sc.get("modes") or []
    if not modes:
        return None
    if sc.get("play_night"):
        for m in modes:
            tpl = m.get("active_template")
            if not tpl:
                continue
            if not template_exists(tpl):
                log(f"Ночь включена, но нет картинки '{tpl}' (Дев-режим -> Снять шаблон, "
                    "когда ночь активна) - считаю, что ночи нет")
            elif HAVE_CV:
                end = time.perf_counter() + float(sc.get("mode_wait", 3))   # окно может появиться не сразу
                while True:
                    if find_template(tpl, hwnd, float(sc.get("night_threshold", 0.8))):
                        log(f"Режим: {m.get('label', m['key'])} (активен)")
                        return m
                    if time.perf_counter() > end:
                        break
                    sleep_abortable(0.5)
                log(f"Признак '{tpl}' не найден - ночь не активна")
    day = next((m for m in modes if not m.get("active_template")), modes[0])
    log(f"Режим: {day.get('label', day['key'])}")
    return day


# ================= переподключение =================

def conn_state():
    """None - связь в порядке. Иначе строка-причина: окно Roblox пропало или на экране 'Disconnected'."""
    h = user32.FindWindowW(None, WINDOW_TITLE)
    if not h:
        return "окно Roblox закрыто"
    if not HAVE_CV:
        return None
    try:
        frame = grab_client(h)
        t, _ = match_score("conn-title", frame)
        r, _ = match_score("conn-reconnect", frame)
        if t < 0.80 and r < 0.85:
            return None
        why = "окно Disconnected"
        if match_score("conn-idle-278", frame)[0] >= 0.80:
            why += " (Error 278: простой 20 минут)"
        return why
    except Exception:
        return None


def watch_tick():
    """Раз в WATCH['every'] секунд проверяет связь. При обрыве (подтверждённом второй проверкой) - Disconnected."""
    now = time.perf_counter()
    if WATCH["busy"] or now < WATCH["next"]:
        return
    WATCH["next"] = now + WATCH["every"]
    WATCH["busy"] = True
    try:
        why = conn_state()
        if why:
            time.sleep(0.7)
            why = conn_state()
    finally:
        WATCH["busy"] = False
    if why:
        raise Disconnected(why)


def internet_ok(timeout=3.0):
    import socket
    for host in ("www.roblox.com", "1.1.1.1"):
        try:
            socket.create_connection((host, 443), timeout).close()
            return True
        except OSError:
            continue
    return False


def release_keys():
    """Отпустить зажатые клавиши движения (обрыв мог случиться посреди макроса)."""
    for vk in (0x57, 0x41, 0x53, 0x44, 0x20, 0x10, 0x11):
        try:
            key_event(vk, True)
        except Exception:
            pass


def close_roblox():
    """Закрывает зависшее окно Roblox (WM_CLOSE, затем принудительно)."""
    h = user32.FindWindowW(None, WINDOW_TITLE)
    if h:
        user32.PostMessageW(h, 0x0010, 0, 0)
        sleep_abortable(2)
    if user32.FindWindowW(None, WINDOW_TITLE):
        try:
            import subprocess
            subprocess.run(["taskkill", "/IM", "RobloxPlayerBeta.exe", "/F"], capture_output=True,
                           creationflags=0x08000000, timeout=15)
        except Exception:
            pass
        sleep_abortable(2)


def recover_connection(sc, why):
    """Возвращает в игру после обрыва: ждёт интернет, жмёт Reconnect, а если не вышло - перезаходит по ссылке.
    Настройки: sc['reconnect'] = {attempts, net_wait, click_wait, check_sec, max_drops}."""
    rc = sc.get("reconnect") or {}
    attempts = int(rc.get("attempts", 8))
    net_wait = float(rc.get("net_wait", 900))
    click_wait = float(rc.get("click_wait", 12))
    load_wait = float(sc.get("load_wait", 20))
    pid = parse_place_id(sc.get("place_url"))
    WATCH["on"] = False
    release_keys()
    presence_stage("Переподключается…")
    log(f"Потеряна связь с игрой: {why}. Переподключаюсь...")
    for a in range(1, attempts + 1):
        t0, warned = time.perf_counter(), False
        while not internet_ok():
            if not warned:
                log("Нет интернета - жду, пока появится...")
                warned = True
            if time.perf_counter() - t0 > net_wait:
                raise MacroError("Интернета нет слишком долго - остановился.")
            sleep_abortable(5)
        if warned:
            log("Интернет вернулся")
        log(f"Попытка переподключения {a}/{attempts}")
        ok = False
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if hwnd and a == 1 and HAVE_CV:      # сначала самый мягкий способ - кнопка Reconnect
            try:
                score, pos = match_score("conn-reconnect", grab_client(hwnd))
            except Exception:
                score, pos = 0.0, None
            if score >= 0.80 and pos:
                user32.SetForegroundWindow(hwnd)
                click_px(hwnd, *pos)
                log("Нажал Reconnect, жду загрузку...")
                sleep_abortable(click_wait + load_wait)
                ok = conn_state() is None
        if not ok:
            if not pid:
                if a == 1:
                    log("Ссылка на игру не указана - могу только нажимать Reconnect")
                sleep_abortable(min(60, 10 * a))
                continue
            close_roblox()
            log("Захожу в игру заново по ссылке...")
            try:
                os.startfile(f"roblox://experiences/start?placeId={pid}")
            except OSError as e:
                log(f"Не удалось открыть Roblox: {e}")
                sleep_abortable(min(60, 10 * a))
                continue
            for _ in range(90):
                sleep_abortable(1)
                if user32.FindWindowW(None, WINDOW_TITLE):
                    break
            sleep_abortable(load_wait)
            ok = conn_state() is None
        if ok:
            hwnd = find_window()
            fit_window(hwnd)
            user32.SetForegroundWindow(hwnd)
            log("Соединение восстановлено")
            return hwnd
        log("Не получилось, пробую ещё раз...")
        sleep_abortable(min(60, 10 * a))
    raise MacroError(f"Не удалось переподключиться за {attempts} попыток.")


# ================= конфиги .astral =================

ASTRAL_EXT = ".astral"
ASTRAL_FORMAT = "astral-config"
_ASTRAL_SETTINGS = ("mode", "topmost", "lite", "captcha", "custom_modes")
_PLACE_RE = re.compile(r"^(https?://(www\.)?roblox\.com/games/\d{6,}\S*|\d{6,})$", re.I)


def astral_export(path, settings, with_scenarios=True):
    """Сохраняет настройки (и сценарии) в файл .astral - обычный JSON. Возвращает список имён сценариев."""
    data = {"format": ASTRAL_FORMAT, "format_version": 1, "app": APP_NAME, "app_version": APP_VERSION,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            "settings": {k: v for k, v in (settings or {}).items() if k in _ASTRAL_SETTINGS},
            "scenarios": {}}
    if with_scenarios:
        for name, p in walk_files(SCEN_DIR, ".json").items():
            try:
                with open(p, encoding="utf-8") as f:
                    data["scenarios"][name] = json.load(f)
            except (OSError, ValueError):
                continue
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=1, ensure_ascii=False)
    return sorted(data["scenarios"])


def astral_read(path):
    """Читает и проверяет файл .astral. Бросает MacroError с понятным текстом."""
    try:
        if os.path.getsize(path) > 5_000_000:
            raise MacroError("Файл слишком большой для конфига (больше 5 МБ).")
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError as e:
        raise MacroError(f"Не удалось открыть файл: {e}")
    except ValueError:
        raise MacroError("Это не конфиг Astral Macro: файл не читается как JSON.")
    if not isinstance(data, dict) or data.get("format") != ASTRAL_FORMAT:
        raise MacroError("Это не конфиг Astral Macro (нет метки astral-config).")
    return data


def _clean_lite(v):
    out = {}
    if not isinstance(v, dict):
        return out
    if v.get("mode") in ("summer", "mist") or (isinstance(v.get("mode"), str) and re.match(r"^c:[\w-]{1,32}$", v["mode"])):
        out["mode"] = v["mode"]
    try:
        out["runs"] = str(max(1, min(9999, int(float(v.get("runs", 1))))))
    except (TypeError, ValueError):
        pass
    for k in ("night", "join", "reconnect"):
        if k in v:
            out[k] = bool(v[k])
    if isinstance(v.get("link"), str) and (not v["link"].strip() or _PLACE_RE.match(v["link"].strip())):
        out["link"] = v["link"].strip()
    if isinstance(v.get("upgrade_key"), str) and 0 < len(v["upgrade_key"].strip()) <= 8:
        out["upgrade_key"] = v["upgrade_key"].strip().upper()
    return out


def clean_custom_modes(v):
    """Свои режимы Lite: [{id, title, sub, scenario}] - только безопасные значения."""
    out, seen = [], set()
    for m in (v if isinstance(v, list) else [])[:12]:
        if not isinstance(m, dict):
            continue
        mid = re.sub(r"[^\w-]+", "", str(m.get("id", "")))[:32]
        title, scen = str(m.get("title", "")).strip()[:30], safe_name(str(m.get("scenario", "")))
        if mid and title and scen and mid not in seen:
            seen.add(mid)
            out.append({"id": mid, "title": title, "sub": str(m.get("sub", "")).strip()[:60], "scenario": scen})
    return out


def astral_import(path, apply_settings=True, apply_scenarios=True):
    """Применяет .astral: настройки сливаются с текущими, сценарии записываются в scenarios/.
    Перед этим старые настройки и сценарии копируются в .runtime/backup/<время>. Возвращает отчёт-словарь."""
    import shutil
    data = astral_read(path)
    rep_ = {"settings": False, "scenarios": [], "skipped": [], "backup": "", "newer": False}
    if int(data.get("format_version", 1)) > 1:
        rep_["newer"] = True
    stamp = os.path.join(RUNTIME_DIR, "backup", time.strftime("%Y%m%d-%H%M%S"))
    os.makedirs(stamp, exist_ok=True)
    if os.path.exists(SETTINGS_PATH):
        shutil.copy2(SETTINGS_PATH, os.path.join(stamp, "settings.json"))
    if os.path.isdir(SCEN_DIR):
        shutil.copytree(SCEN_DIR, os.path.join(stamp, "scenarios"), dirs_exist_ok=True)
    rep_["backup"] = stamp
    if apply_settings and isinstance(data.get("settings"), dict):
        cur = load_settings()
        new = data["settings"]
        if new.get("mode") in ("lite", "dev"):
            cur["mode"] = new["mode"]
        if "topmost" in new:
            cur["topmost"] = bool(new["topmost"])
        if "lite" in new:
            cur["lite"] = dict(cur.get("lite", {}), **_clean_lite(new["lite"]))
        if "custom_modes" in new:
            cur["custom_modes"] = clean_custom_modes(new["custom_modes"])
        if isinstance(new.get("captcha"), dict):
            reg = new["captcha"].get("region")
            if isinstance(reg, list) and len(reg) == 4 and all(isinstance(x, (int, float)) for x in reg):
                cur["captcha"] = dict(cur.get("captcha", {}), region=[int(x) for x in reg])
        save_settings(cur)
        rep_["settings"] = True
    if apply_scenarios and isinstance(data.get("scenarios"), dict):
        for name, sc in data["scenarios"].items():
            clean = safe_name(str(name))
            if not isinstance(sc, dict) or not isinstance(sc.get("steps", []), list):
                rep_["skipped"].append(f"{name}: неверный формат")
                continue
            sc = dict(sc)
            pu = sc.get("place_url", "")
            if pu and not (isinstance(pu, str) and _PLACE_RE.match(pu.strip())):
                sc["place_url"] = ""
                rep_["skipped"].append(f"{clean}: ссылка на игру убрана (не похожа на roblox.com/games/...)")
            save_scenario(clean, sc)
            rep_["scenarios"].append(clean)
    return rep_


# ================= автообновление с GitHub =================

UPDATE_REPO = "Celonion/astral-macro"        # владелец/репозиторий; в Dev-Mode++ можно изменить (settings.json: "update_repo")
UPDATE_ASSET = "AstralMacro-update.zip"      # файл в релизе: код без пользовательских данных
_UPDATE_HOSTS = ("api.github.com", "github.com", "objects.githubusercontent.com",
                 "release-assets.githubusercontent.com")
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


def parse_ver(v):
    """'v1.4.0-beta.2' -> ключ для сравнения (релиз новее своей беты). None, если не версия."""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.]+))?$", str(v or "").strip())
    if not m:
        return None
    nums = tuple(int(x) for x in m.groups()[:3])
    pre = m.group(4)
    if pre is None:
        return nums, (1,)
    return nums, (0, tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split(".")))


def update_repo():
    """Репозиторий для обновлений или '' (не задан / плейсхолдер)."""
    repo = str(load_settings().get("update_repo") or UPDATE_REPO).strip()
    repo = re.sub(r"^https?://github\.com/", "", repo).strip("/")
    return repo if _REPO_RE.match(repo) and "YOUR_NAME" not in repo else ""


def _http_get(url, timeout=20, limit=300_000_000):
    import urllib.request
    from urllib.parse import urlparse
    if urlparse(url).scheme != "https" or urlparse(url).hostname not in _UPDATE_HOSTS:
        raise MacroError("Обновление: адрес не из списка разрешённых.")
    req = urllib.request.Request(url, headers={"User-Agent": f"AstralMacro/{APP_VERSION}",
                                               "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        if urlparse(r.geturl()).hostname not in _UPDATE_HOSTS:
            raise MacroError("Обновление: переадресация на неразрешённый адрес.")
        data = r.read(limit + 1)
    if len(data) > limit:
        raise MacroError("Обновление: файл слишком большой.")
    return data


def check_update():
    """None - у тебя последняя версия. Иначе словарь {version, notes, url, sha_url, page}."""
    repo = update_repo()
    if not repo:
        raise MacroError("Репозиторий обновлений не задан (Dev -> Настройки -> Обновления).")
    try:
        data = json.loads(_http_get(f"https://api.github.com/repos/{repo}/releases?per_page=10").decode("utf-8"))
    except MacroError:
        raise
    except Exception as e:
        raise MacroError(f"Не удалось проверить обновления: {e}")
    best = None
    for r in data if isinstance(data, list) else []:
        v = parse_ver(r.get("tag_name"))
        if r.get("prerelease") and not load_settings().get("update_prerelease", True):
            continue
        if v and not r.get("draft") and (best is None or v > best[0]):
            best = (v, r)
    if not best or best[0] <= parse_ver(APP_VERSION):
        return None
    r = best[1]
    assets = {a.get("name"): a.get("browser_download_url") for a in r.get("assets", [])}
    return {"version": str(r["tag_name"]).lstrip("v"), "notes": (r.get("body") or "")[:1500],
            "url": assets.get(UPDATE_ASSET), "sha_url": assets.get(UPDATE_ASSET + ".sha256"),
            "page": r.get("html_url", "")}


def apply_update_zip(zpath):
    """Ставит обновление из zip: проверка структуры и синтаксиса, копия старого кода, замена файлов.
    macros/ и scenarios/ - только новые файлы (твои правки не трогаются), settings.json и .runtime (кроме assets) не трогаются."""
    import shutil
    import zipfile
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if not n.endswith("/")]
        for n in names:
            if n.startswith("/") or ".." in n.replace("\\", "/").split("/") or ":" in n:
                raise MacroError(f"Обновление повреждено или небезопасно: {n}")
        if "AstralMacro.pyw" not in names:
            raise MacroError("В архиве обновления нет AstralMacro.pyw.")
        try:
            compile(z.read("AstralMacro.pyw").decode("utf-8-sig"), "AstralMacro.pyw", "exec")
        except SyntaxError as e:
            raise MacroError(f"Код обновления с ошибкой ({e}) - не ставлю.")
        bk = os.path.join(RUNTIME_DIR, "backup", "update-" + APP_VERSION)
        os.makedirs(bk, exist_ok=True)
        cur = os.path.join(BASE_DIR, "AstralMacro.pyw")
        if os.path.exists(cur):
            shutil.copy2(cur, os.path.join(bk, "AstralMacro.pyw"))
        done = kept = 0
        for n in names:
            norm = n.replace("\\", "/")
            if norm == "settings.json":
                continue
            if norm.startswith(".runtime/") and not norm.startswith(".runtime/assets/"):
                continue
            dest = os.path.join(BASE_DIR, *norm.split("/"))
            if norm.split("/")[0] in ("macros", "scenarios") and os.path.exists(dest):
                kept += 1
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            tmp = dest + ".new"
            with open(tmp, "wb") as f:
                f.write(z.read(n))
            os.replace(tmp, dest)
            done += 1
    _tpl_cache.clear()
    _tpl_index.clear()
    return done, kept


def download_and_apply(info, say=log):
    import hashlib
    if not info.get("url"):
        raise MacroError(f"В релизе {info['version']} нет файла {UPDATE_ASSET}. Скачай установщик вручную: {info.get('page', '')}")
    os.makedirs(os.path.join(RUNTIME_DIR, "update"), exist_ok=True)
    zpath = os.path.join(RUNTIME_DIR, "update", f"{info['version']}.zip")
    say(f"Скачиваю обновление {info['version']}...")
    try:
        blob = _http_get(info["url"], timeout=60)
    except MacroError:
        raise
    except Exception as e:
        raise MacroError(f"Не удалось скачать обновление: {e}")
    if info.get("sha_url"):
        try:
            want = _http_get(info["sha_url"]).decode("utf-8", "ignore").split()[0].lower()
        except Exception:
            want = ""
        if want and hashlib.sha256(blob).hexdigest() != want:
            raise MacroError("Контрольная сумма обновления не совпала - не ставлю.")
    with open(zpath, "wb") as f:
        f.write(blob)
    done, kept = apply_update_zip(zpath)
    say(f"Обновление установлено: файлов {done}, твоих макросов/сценариев не тронуто {kept}.")
    return done, kept


# ================= Discord: активность (Rich Presence) =================

DISCORD_CLIENT_ID = "1576642937935372549"   # ID приложения Astral Macro; в Dev-Mode++ можно подставить свой (settings.json: discord_client_id)
DEFAULT_DETAILS = "{mode} · {stage}"
DEFAULT_STATE = "Побед {wins} · поражений {losses}"


def _rpc_frame(op, payload):
    import struct
    raw = json.dumps(payload).encode("utf-8")
    return struct.pack("<II", op, len(raw)) + raw


class _Safe(dict):
    def __missing__(self, k):
        return "{" + k + "}"


class DiscordRPC:
    """Показывает в Discord, что делает макрос: режим, стадию (лобби, бой, переподключение), прогресс раундов,
    победы/поражения, таймер, кнопки. Свой клиент IPC, без сторонних библиотек. Нужен Discord на этом же компьютере."""

    def __init__(self):
        self.on = False
        self.cid = ""
        self.repo = ""
        self.tpl_details = DEFAULT_DETAILS
        self.tpl_state = DEFAULT_STATE
        self.buttons = True
        self.ctx = {"mode": "Anime Adventures", "stage": "Ожидает запуска", "round": 0, "runs": 0,
                    "wins": 0, "losses": 0, "drops": 0, "start": None}
        self.status = "выключено"
        self._dirty = True
        self._stop = threading.Event()
        self._thread = None
        self._warned = False

    def configure(self, on, cid, repo="", details=None, state=None, buttons=True):
        self.cid = str(cid or "").strip()
        self.repo = repo
        self.tpl_details = (details or "").strip() or DEFAULT_DETAILS
        self.tpl_state = (state or "").strip() or DEFAULT_STATE
        self.buttons = bool(buttons)
        self.on = bool(on) and self.cid.isdigit()
        if on and not self.cid.isdigit():
            self.status = "не задан Client ID"
            if not self._warned:
                self._warned = True
                log("Discord: Client ID приложения неверный - активность не показывается")
        if self.on:
            self.status = "ищу Discord"
            self._dirty = True
            if not (self._thread and self._thread.is_alive()):
                self._stop.clear()
                self._thread = threading.Thread(target=self._loop, daemon=True)
                self._thread.start()
        else:
            self._stop.set()
            if not on:
                self.status = "выключено"

    def update(self, **kw):
        self.ctx.update(kw)
        self._dirty = True

    def _fmt(self, tpl, fallback):
        try:
            return tpl.format_map(_Safe(self.ctx)).strip() or fallback
        except (ValueError, IndexError, KeyError):
            return fallback

    def _read(self, f):
        import struct
        head = f.read(8)
        if len(head) < 8:
            raise OSError("pipe closed")
        _, ln = struct.unpack("<II", head)
        return json.loads(f.read(ln).decode("utf-8", "ignore") or "{}")

    def _open(self):
        for i in range(10):
            try:
                return open(r"\\?\pipe\discord-ipc-%d" % i, "r+b", buffering=0)
            except OSError:
                continue
        raise OSError("Discord не запущен")

    def activity(self):
        c = self.ctx
        running = bool(c.get("start"))
        if running:
            act = {"details": self._fmt(self.tpl_details, DEFAULT_DETAILS)[:120],
                   "state": self._fmt(self.tpl_state, DEFAULT_STATE)[:120],
                   "timestamps": {"start": int(c["start"])}}
            if c.get("runs", 0) > 0:
                act["party"] = {"id": "astral-run", "size": [max(1, min(int(c["round"]), int(c["runs"]))), int(c["runs"])]}
        else:
            act = {"details": "Astral Macro", "state": str(c.get("stage") or "Ожидает запуска")[:120]}
        act["assets"] = {"large_image": "astral", "large_text": f"Astral Macro {APP_VERSION}"}
        if self.buttons and self.repo:
            act["buttons"] = [{"label": "Скачать Astral Macro", "url": f"https://github.com/{self.repo}/releases/latest"},
                              {"label": "GitHub", "url": f"https://github.com/{self.repo}"}]
        return act

    def _cmd(self, clear=False):
        import uuid
        return {"cmd": "SET_ACTIVITY", "args": {"pid": os.getpid(), "activity": None if clear else self.activity()},
                "nonce": str(uuid.uuid4())}

    def _loop(self):
        while not self._stop.is_set():
            f = None
            try:
                f = self._open()
                f.write(_rpc_frame(0, {"v": 1, "client_id": self.cid}))
                self._read(f)
                self.status = "подключено"
                last = 0.0
                self._dirty = True
                while not self._stop.is_set():
                    if self._dirty and time.time() - last >= 15:   # лимит Discord: не чаще раза в 15 с
                        self._dirty = False
                        last = time.time()
                        f.write(_rpc_frame(1, self._cmd()))
                        self._read(f)
                    self._stop.wait(1.0)
                try:
                    f.write(_rpc_frame(1, self._cmd(clear=True)))
                    self._read(f)
                except OSError:
                    pass
            except (OSError, ValueError):
                self.status = "Discord не найден, пробую снова"
            finally:
                if f:
                    try:
                        f.close()
                    except OSError:
                        pass
            self._stop.wait(15.0)
        self.status = "выключено"


RPC = DiscordRPC()


def discord_apply(settings=None):
    """Применяет настройки Discord (вкл/выкл, Client ID, шаблоны, кнопки) из settings.json."""
    s = settings if settings is not None else load_settings()
    RPC.configure(s.get("discord", True), s.get("discord_client_id") or DISCORD_CLIENT_ID, update_repo(),
                  s.get("discord_details"), s.get("discord_state"), s.get("discord_buttons", True))


def presence(sc, n, runs, stats, start):
    if RPC.on:
        RPC.update(mode=sc.get("presence_label") or "Anime Adventures", round=n, runs=runs,
                   wins=stats["win"], losses=stats["lose"] + stats["timeout"], start=start,
                   stage="Готовится к раунду")


def presence_stage(text, **kw):
    if RPC.on:
        RPC.update(stage=text, **kw)


def presence_idle(stats=None, drops=0):
    if RPC.on:
        done = (stats["win"] + stats["lose"] + stats["timeout"]) if stats else 0
        RPC.update(start=None, stage=f"Сыграно раундов: {done}, побед: {stats['win']}" if done else "Ожидает запуска")


def rejoin_game(sc):
    """Заходит на сервер заново по ссылке на игру и ждёт загрузку (между раундами)."""
    pid = parse_place_id(sc.get("place_url"))
    if not pid:
        log("Перезаход включён, но ссылка на игру не указана - пропускаю")
        return find_window()
    log("Захожу на сервер заново...")
    os.startfile(f"roblox://experiences/start?placeId={pid}")
    sleep_abortable(8)
    log(f"Жду загрузку игры {sc['load_wait']} с...")
    sleep_abortable(float(sc["load_wait"]))
    hwnd = find_window()
    fit_window(hwnd)
    user32.SetForegroundWindow(hwnd)
    return hwnd


def play_round(sc, hwnd, n, runs):
    """Один раунд от лобби до экрана результата. Возвращает 'win' / 'lose' / 'timeout'."""
    _, _, cw_, ch_ = client_rect(hwnd)
    if (cw_, ch_) != (TARGET_W, TARGET_H):
        log(f"Окно {cw_}x{ch_} вместо {TARGET_W}x{TARGET_H} - все координаты съедут, подгоняю (F1)")
        fit_window(hwnd)
    if sc.get("pre_macro"):
        log(f"Путь в режим: макрос '{sc['pre_macro']}'")
        run_macro(sc["pre_macro"], hwnd)
    mode = choose_mode(sc, hwnd)   # окно выбора День/Ночь уже на экране
    if mode and mode.get("select_click"):
        click_px(hwnd, *mode["select_click"])
        sleep_abortable(1.2)
    after = (mode or {}).get("after_macro") or sc.get("after_select_macro")
    if after:
        log(f"После выбора режима: макрос '{after}'")
        run_macro(after, hwnd)
    if sc.get("pre_macro") or after:
        captcha_after_lobby(sc, hwnd)
    sleep_abortable(float(sc["start_wait"]))
    click_start_vote(sc, hwnd)
    wait_game_start(sc, hwnd)
    presence_stage("Идёт раунд")
    cam_on = bool(sc.get("camera")) and sc["camera"].get("enabled", True)
    if cam_on:
        camera_setup(sc, hwnd)
    mp = None
    if mode and mode.get("map"):   # одна карта на режим - угадывать не нужно
        mp = next((m for m in (sc.get("maps") or []) if m.get("key") == mode["map"]), None)
        if mp:
            log(f"Карта по режиму: {mp.get('label', mp['key'])}")
    else:
        mp = detect_map(sc, hwnd)
    rs = dict(sc)   # настройки этого раунда (с учётом найденной карты)
    if mp:
        rs["route_macro"] = mp.get("route_macro", "")
        if mp.get("circle"):
            rs["circle"] = mp["circle"]
        if mp.get("units"):
            rs["steps"] = units_to_steps(mp["units"])
            log(f"Конфиг карты: {len(mp['units'])} юнитов по твоим точкам")
    elif sc.get("maps"):
        rs["route_macro"] = ""   # карта не определена - стоим на месте, без сброса и маршрута
        log("Карта не определена: персонаж стоит на месте, расстановка с точки появления")
    if rs.get("route_macro"):
        if rs.get("reset_before_route"):
            if rs.get("reset_macro"):
                log(f"Возврат на спавн: макрос '{rs['reset_macro']}'")
                run_macro(rs["reset_macro"], hwnd)
            else:
                reset_character()
            sleep_abortable(float(rs.get("spawn_wait", 4)))
        log(f"Маршрут по карте: макрос '{rs['route_macro']}'")
        run_macro(rs["route_macro"], hwnd)
        sleep_abortable(1.0)
        if cam_on and rs["camera"].get("reapply_after_route", True):
            camera_setup(rs, hwnd)
    elif mp:
        log("Для этой карты маршрута нет, расстановка с места появления")
    save_overlay(rs, hwnd, mp.get("key", "nomap") if mp else "nomap")
    ctx = new_ctx()
    for st in rs["steps"]:
        do_step(rs, st, hwnd, ctx)
    return wait_round_end(rs, hwnd)


def run_scenario(sc, runs):
    stats = {"win": 0, "lose": 0, "timeout": 0}
    times = []
    drops = 0
    t_start = time.time()
    rc = sc.get("reconnect") or {}
    watch = HAVE_CV and bool(rc.get("enabled", True))
    max_drops = int(rc.get("max_drops", 20))
    try:
        hwnd = ensure_game(sc)
        fit_window(hwnd)
        user32.SetForegroundWindow(hwnd)
        MOUSE.update(sc.get("mouse") or {})
        log("Старт через 3 секунды. F10 - аварийная остановка.")
        sleep_abortable(3)
        WATCH.update(on=watch, every=float(rc.get("check_sec", 4)), next=0.0)
        if watch:
            log("Слежу за соединением: при вылете переподключусь сам")
        n = 1
        while n <= runs:
            t_round = time.perf_counter()
            try:
                log(f"=== Раунд {n}/{runs} ===")
                presence(sc, n, runs, stats, t_start)
                res = play_round(sc, hwnd, n, runs)
                presence_stage("Раунд завершён", wins=stats["win"] + (res == "win"),
                               losses=stats["lose"] + stats["timeout"] + (res != "win"))
                stats[res] += 1
                if goes_to_lobby(sc):
                    log(f"Раунд окончен ({'победа' if res == 'win' else 'поражение' if res == 'lose' else 'таймаут'}) - возвращаюсь в лобби")
                    WATCH["on"] = False    # окно во время перезахода пропадает - это не обрыв
                    hwnd = rejoin_game(sc)
                    WATCH["on"] = watch
                    WATCH["next"] = 0.0
            except Disconnected as d:
                drops += 1
                if drops > max_drops:
                    raise MacroError(f"Слишком много обрывов связи ({max_drops}) - остановился.")
                hwnd = recover_connection(sc, str(d))
                WATCH.update(on=watch, next=0.0)
                log(f"Обрыв #{drops}: раунд {n} начинаю заново")
                continue
            if not sc.get("post_macro") and not goes_to_lobby(sc) and sc.get("pre_macro") and n < runs:
                log("ВНИМАНИЕ: не задан макрос возврата в лобби (поле 'Макрос после'). "
                    "Следующий раунд начнётся с макроса лобби прямо с экрана результата.")
            times.append(time.perf_counter() - t_round)
            log(f"Раунд {n}: {res}, {times[-1]:.0f} с")
            n += 1
        log("Сценарий завершён.")
    except KeyboardInterrupt:
        log("Остановлено.")
    finally:
        WATCH["on"] = False
        presence_idle(stats)
        if times:
            log(f"ИТОГО: раундов {len(times)}, побед {stats['win']}, поражений {stats['lose']}, "
                f"таймаутов {stats['timeout']}, обрывов связи {drops}, среднее время {sum(times) / len(times):.0f} с")

# ================= конфиги по картам =================

# ================= конфиги по картам =================

def units_to_steps(units):
    """Юниты карты [{slot,x,y,level}] -> шаги сценария: сначала все постановки, потом апгрейды по порядку."""
    steps = []
    for i, u in enumerate(units, 1):
        steps.append({"label": f"юнит {i} (слот {u['slot']})", "action": "place", "slot": int(u["slot"]),
                      "x": int(u["x"]), "y": int(u["y"]), "upgrades": 0, "wait": 0})
    for i, u in enumerate(units, 1):
        lvl = str(u.get("level", "MAX")).upper()
        if lvl in ("0", "", "NONE"):
            continue
        steps.append({"label": f"апгрейд {i}", "action": "upgrade", "x": int(u["x"]), "y": int(u["y"]),
                      "level": "MAX" if lvl == "MAX" else int(lvl), "upgrades": 1, "wait": 0})
    return steps


def safe_name(t):
    return re.sub(r"[^\w\-]+", "_", t.strip(), flags=re.UNICODE).strip("_") or "map"


def add_user_map(scen_name, map_name, frame):
    """Сохраняет скрин карты (BGR 800x600) в maps/ и регистрирует. Возвращает id (ref)."""
    os.makedirs(MAPDB_DIR, exist_ok=True)
    if frame.shape[1] != 800 or frame.shape[0] != 600:
        frame = cv2.resize(frame, (800, 600))
    rid = f"{safe_name(scen_name)}/{safe_name(map_name)}"
    fn = f"{safe_name(scen_name)}__{safe_name(map_name)}.png"
    imwrite_u(os.path.join(MAPDB_DIR, fn), frame)
    p = os.path.join(MAPDB_DIR, "index.json")
    try:
        with open(p, encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, ValueError):
        idx = {}
    idx[rid] = {"file": fn, "name": safe_name(map_name), "group": safe_name(scen_name)}
    with open(p, "w", encoding="utf-8") as f:
        json.dump(idx, f, indent=1, ensure_ascii=False)
    _mapdb["loaded"] = False
    _mapdb["refs"].clear()
    _mapdb["alias"].clear()
    return rid


def remove_user_map(ref):
    p = os.path.join(MAPDB_DIR, "index.json")
    try:
        with open(p, encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, ValueError):
        return
    e = idx.pop(ref, None)
    if e:
        try:
            os.remove(os.path.join(MAPDB_DIR, e["file"]))
        except OSError:
            pass
        with open(p, "w", encoding="utf-8") as f:
            json.dump(idx, f, indent=1, ensure_ascii=False)
        _mapdb["loaded"] = False
        _mapdb["refs"].clear()
        _mapdb["alias"].clear()


def mapdb_image_path(ref):
    """Путь к эталонному скрину карты по ref ('Summer/WalledCitySummer'), с учётом дублей."""
    try:
        with open(os.path.join(MAPDB_DIR, "index.json"), encoding="utf-8") as f:
            idx = json.load(f)
    except (OSError, ValueError):
        return None
    for rid, e in idx.items():
        if ref == rid or ref in e.get("aliases", []):
            p = os.path.join(MAPDB_DIR, e["file"])
            return p if os.path.exists(p) else None
    return None


def open_map_editor(parent):
    """Окно редактора: выбираешь карту, кликаешь по скрину карты - ставятся юниты (слот, уровень),
    выбираешь маршрут. Сохраняется в scenarios/<конфиг>.json (maps[i].units / route_macro)."""
    import base64
    import tkinter as tk
    from tkinter import messagebox, ttk

    SC = 0.8   # масштаб холста: 800x600 -> 640x480
    from tkinter import filedialog, simpledialog
    names = list_files(SCEN_DIR, ".json")
    if not names:
        save_scenario("Custom", default_scenario())
        names = ["Custom"]
    start = getattr(parent, "scen_name", None)
    sc = load_scenario(start if start in names else names[0])
    maps = sc.setdefault("maps", [])
    scen_var = tk.StringVar(value=start if start in names else names[0])
    win = tk.Toplevel(parent)
    win.title("Astral Macro · Редактор карт")
    win.configure(bg=PAL["panel"])
    win.geometry("1130x560")
    state = {"idx": None, "img": None}

    left = ttk.Frame(win, padding=6)
    left.pack(side="left", fill="y")
    ttk.Label(left, text="Конфиг:").pack(anchor="w")
    scen_cb = ttk.Combobox(left, textvariable=scen_var, values=names, state="readonly", width=20)
    scen_cb.pack(fill="x", pady=(0, 6))
    lb = tk.Listbox(left, width=22, exportselection=False)
    lb.pack(fill="y", expand=True)
    center = ttk.Frame(win, padding=6)
    center.pack(side="left")
    canvas = tk.Canvas(center, width=int(800 * SC), height=int(600 * SC), bg=PAL["bg"], highlightthickness=0)
    canvas.pack()
    ttk.Label(center, text="ЛКМ - поставить юнита (слот и уровень справа), ПКМ - удалить ближайшего").pack()
    right = ttk.Frame(win, padding=6)
    right.pack(side="left", fill="both", expand=True)

    ttk.Label(right, text="Маршрут (макрос):").pack(anchor="w")
    route_var = tk.StringVar()
    macros = [""] + list_files(MACROS_DIR, ".json")
    ttk.Combobox(right, textvariable=route_var, values=macros, state="readonly").pack(fill="x")
    row = ttk.Frame(right)
    row.pack(fill="x", pady=6)
    ttk.Label(row, text="Слот:").pack(side="left")
    slot_var = tk.StringVar(value="1")
    ttk.Spinbox(row, from_=1, to=6, width=3, textvariable=slot_var).pack(side="left", padx=4)
    ttk.Label(row, text="Апгрейд:").pack(side="left", padx=(8, 0))
    level_var = tk.StringVar(value="MAX")
    ttk.Combobox(row, textvariable=level_var, values=["MAX", "0", "1", "2", "3", "4"], width=5).pack(side="left", padx=4)
    tree = ttk.Treeview(right, columns=("n", "slot", "x", "y", "lvl"), show="headings", height=12)
    for c, t, w in (("n", "#", 30), ("slot", "Слот", 50), ("x", "X", 50), ("y", "Y", 50), ("lvl", "Апгрейд", 70)):
        tree.heading(c, text=t)
        tree.column(c, width=w, anchor="center")
    tree.pack(fill="both", expand=True)

    def cur():
        return maps[state["idx"]] if state["idx"] is not None else None

    def units():
        m = cur()
        return m.setdefault("units", []) if m else []

    COLORS = ["#ff5555", "#55ff55", "#5599ff", "#ffcc00", "#ff66ff", "#33dddd"]

    def redraw():
        canvas.delete("all")
        if state["img"] is not None:
            canvas.create_image(0, 0, anchor="nw", image=state["img"])
        for i, u in enumerate(units(), 1):
            x, y = u["x"] * SC, u["y"] * SC
            col = COLORS[(int(u["slot"]) - 1) % len(COLORS)]
            canvas.create_oval(x - 9, y - 9, x + 9, y + 9, outline=col, width=2)
            canvas.create_text(x, y, text=str(i), fill="white", font=("Segoe UI", 9, "bold"))
        tree.delete(*tree.get_children())
        for i, u in enumerate(units(), 1):
            tree.insert("", "end", iid=str(i - 1), values=(i, u["slot"], u["x"], u["y"], u.get("level", "MAX")))

    def set_bg_from_bgr(img):
        if not HAVE_CV or img is None:
            state["img"] = None
            return
        small = cv2.resize(img, (int(800 * SC), int(600 * SC)))
        ok, buf = cv2.imencode(".png", small)
        state["img"] = tk.PhotoImage(data=base64.b64encode(buf.tobytes())) if ok else None

    def bg_reference():
        m = cur()
        refs = (m or {}).get("ref") or []
        for r in ([refs] if isinstance(refs, str) else refs):
            p = mapdb_image_path(r)
            if p and HAVE_CV:
                set_bg_from_bgr(imread_u(p))
                break
        else:
            state["img"] = None
        redraw()

    def bg_live():
        try:
            set_bg_from_bgr(grab_client(find_window()))
        except Exception as e:
            messagebox.showwarning("Игра", f"Не вижу окно Roblox: {e}")
        redraw()

    def refresh_list():
        sel = state["idx"]
        lb.delete(0, "end")
        for m in maps:
            n = len(m.get("units") or [])
            lb.insert("end", f"{'✓' if n else '·'} {m.get('label', m['key'])}" + (f"  ({n})" if n else ""))
        if sel is not None:
            lb.selection_set(sel)

    def on_pick(_=None):
        s_ = lb.curselection()
        if not s_:
            return
        if state["idx"] is not None and state["idx"] < len(maps):
            maps[state["idx"]]["route_macro"] = route_var.get()   # не потерять выбор маршрута
        state["idx"] = s_[0]
        route_var.set(cur().get("route_macro", ""))
        bg_reference()

    lb.bind("<<ListboxSelect>>", on_pick)

    def on_left(ev):
        if cur() is None:
            return
        try:
            slot = max(1, min(6, int(slot_var.get())))
        except ValueError:
            slot = 1
        units().append({"slot": slot, "x": int(ev.x / SC), "y": int(ev.y / SC),
                        "level": level_var.get().strip().upper() or "MAX"})
        redraw()
        refresh_list()

    def on_right(ev):
        us = units()
        if not us:
            return
        k = min(range(len(us)), key=lambda i: (us[i]["x"] * SC - ev.x) ** 2 + (us[i]["y"] * SC - ev.y) ** 2)
        if (us[k]["x"] * SC - ev.x) ** 2 + (us[k]["y"] * SC - ev.y) ** 2 < 20 ** 2:
            del us[k]
            redraw()
            refresh_list()

    canvas.bind("<Button-1>", on_left)
    canvas.bind("<Button-3>", on_right)

    def sel_unit():
        s_ = tree.selection()
        return int(s_[0]) if s_ else None

    def move(d):
        k, us = sel_unit(), units()
        if k is None or not 0 <= k + d < len(us):
            return
        us[k], us[k + d] = us[k + d], us[k]
        redraw()
        tree.selection_set(str(k + d))

    def delete_sel():
        k = sel_unit()
        if k is not None:
            del units()[k]
            redraw()
            refresh_list()

    def clear_all():
        if cur() and messagebox.askyesno("Очистить", "Удалить всех юнитов этой карты?"):
            units().clear()
            redraw()
            refresh_list()

    def save():
        if cur() is not None:
            cur()["route_macro"] = route_var.get()
        sc["maps"] = maps
        save_scenario(scen_var.get(), sc)
        refresh_list()
        log(f"Карты сохранены в конфиг '{scen_var.get()}'")

    def test_in_game():
        m = cur()
        if not (m and m.get("units")):
            return messagebox.showinfo("Тест", "У этой карты нет юнитов")
        save()
        rs = json.loads(json.dumps(sc))
        rs["steps"] = units_to_steps(m["units"])

        def job():
            try:
                STOP.clear()
                hwnd = find_window()
                fit_window(hwnd)
                user32.SetForegroundWindow(hwnd)
                MOUSE.update(rs.get("mouse") or {})
                log("Тест расстановки через 3 секунды (ты уже на карте, вид сверху). F10 - стоп.")
                sleep_abortable(3)
                ctx = new_ctx()
                for st in rs["steps"]:
                    do_step(rs, st, hwnd, ctx)
                log("Тест расстановки завершён.")
            except KeyboardInterrupt:
                log("Остановлено.")
            except Exception as e:
                log(f"Ошибка теста: {e}")
        threading.Thread(target=job, daemon=True).start()

    def switch_scen(_=None):
        nonlocal sc
        new = load_scenario(scen_var.get())
        sc.clear()
        sc.update(new)
        maps[:] = sc.get("maps") or []
        sc["maps"] = maps
        state["idx"] = None
        state["img"] = None
        route_var.set("")
        refresh_list()
        redraw()

    scen_cb.bind("<<ComboboxSelected>>", switch_scen)

    def new_map(from_file=False):
        name = simpledialog.askstring("Новая карта", "Название карты (например Walled City):", parent=win)
        if not name or not name.strip():
            return
        key = safe_name(name)
        if any(m.get("key") == key for m in maps):
            return messagebox.showwarning("Карта", "Карта с таким названием уже есть")
        if from_file:
            path = filedialog.askopenfilename(parent=win, title="Скрин карты",
                                              initialdir=SHOTS_DIR,
                                              filetypes=[("PNG/JPG", "*.png *.jpg *.jpeg")])
            if not path:
                return
            frame = imread_u(path)
            if frame is None:
                return messagebox.showwarning("Карта", "Не открывается картинка")
            finish_new(name, key, frame)
        else:
            capture_new(name, key)

    def finish_new(name, key, frame):
        rid = add_user_map(scen_var.get(), name, frame)
        maps.append({"key": key, "label": name.strip(), "ref": rid, "route_macro": "", "units": []})
        save()
        state["idx"] = len(maps) - 1
        refresh_list()
        lb.selection_clear(0, "end")
        lb.selection_set(state["idx"])
        on_pick()

    def capture_new(name, key):
        messagebox.showinfo("Скрин карты", "Нажми OK, потом за 5 секунд переключись в Roblox: "
                            "ты на карте, вид сверху, без окон поверх. Скрин снимется сам.")

        def job():
            try:
                time.sleep(5)
                frame = grab_client(find_window())
                win.after(0, lambda: finish_new(name, key, frame))
            except Exception as e:
                log(f"Не снялся скрин: {e}")
        threading.Thread(target=job, daemon=True).start()

    def recapture():
        m = cur()
        if not m:
            return
        if not messagebox.askyesno("Переснять", "Заменить скрин карты '%s' новым (через 5 с)?" % m.get("label", m["key"])):
            return

        def job():
            try:
                time.sleep(5)
                frame = grab_client(find_window())
                rid = add_user_map(scen_var.get(), m.get("label", m["key"]), frame)
                m["ref"] = rid
                win.after(0, lambda: (save(), bg_reference()))
            except Exception as e:
                log(f"Не снялся скрин: {e}")
        threading.Thread(target=job, daemon=True).start()

    def delete_map():
        m = cur()
        if not m or not messagebox.askyesno("Удалить", f"Удалить карту '{m.get('label', m['key'])}' и её юнитов?"):
            return
        refs = m.get("ref") or []
        for r in ([refs] if isinstance(refs, str) else refs):
            remove_user_map(r)
        del maps[state["idx"]]
        state["idx"] = None
        state["img"] = None
        save()
        refresh_list()
        redraw()

    mb = ttk.Frame(left)
    mb.pack(fill="x", pady=4)
    ttk.Button(mb, text="+ Карта (снять из игры)", command=lambda: new_map(False)).pack(fill="x", pady=1)
    ttk.Button(mb, text="+ Карта (из файла)", command=lambda: new_map(True)).pack(fill="x", pady=1)
    ttk.Button(mb, text="Переснять скрин", command=recapture).pack(fill="x", pady=1)
    ttk.Button(mb, text="Удалить карту", command=delete_map).pack(fill="x", pady=1)

    bar = ttk.Frame(right)
    bar.pack(fill="x", pady=4)
    for t, fn in (("↑", lambda: move(-1)), ("↓", lambda: move(1)), ("Удалить", delete_sel), ("Очистить", clear_all)):
        ttk.Button(bar, text=t, width=9, command=fn).pack(side="left", padx=2)
    bar2 = ttk.Frame(right)
    bar2.pack(fill="x", pady=2)
    ttk.Button(bar2, text="Фон: эталон", command=bg_reference).pack(side="left", padx=2)
    ttk.Button(bar2, text="Фон: из игры", command=bg_live).pack(side="left", padx=2)
    ttk.Button(right, text="Сохранить", command=save, style="Accent.TButton").pack(fill="x", pady=(8, 2))
    ttk.Button(right, text="Тест в игре (расставить юнитов)", command=test_in_game).pack(fill="x", pady=2)
    ttk.Label(right, wraplength=330, foreground="#666",
              text="Поток: макрос до лобби -> программа узнаёт карту по твоему скрину -> маршрут карты -> юниты по точкам, затем апгрейды. "
                   "Если карту не узнала - стоит на месте. "
                   "«Фон: из игры» - свежий скрин окна (800x600), если эталон не совпадает с твоим видом.").pack(anchor="w", pady=6)
    refresh_list()
    if maps:
        lb.selection_set(0)
        on_pick()



# ================= Astral Macro: интерфейс =================

import random

try:
    import tkinter as tk
    from tkinter import filedialog, messagebox, simpledialog, ttk
    from tkinter import font as tkfont
    HAVE_TK = True
except Exception:  # нет tkinter - работает только проверка из командной строки
    HAVE_TK = False

    class tk:  # заглушка, чтобы модуль всё равно импортировался
        Canvas = Frame = Tk = object
    ttk = messagebox = simpledialog = filedialog = tkfont = None

GAME_URL = "https://www.roblox.com/games/8304191830/Anime-Adventures"

PAL = {
    "bg": "#080814", "panel": "#0F0F1F", "card": "#15152B", "card2": "#1C1C3B",
    "line": "#2A2A52", "text": "#EEEBFF", "dim": "#9C9AC9", "mute": "#5F5D90",
    "violet": "#8B5CF6", "violet_hi": "#A78BFA", "violet_lo": "#6D3FE0",
    "cyan": "#22D3EE", "pink": "#F472B6", "green": "#34D399", "red": "#F87171",
    "amber": "#FBBF24", "sky": "#7DD3FC",
}
FONT = "Segoe UI"
UI = {"scale": 1.0}

LITE_MODES = [
    ("summer", "Summer", "Летний ивент", "☀", "amber"),
    ("mist", "Mist", "Mist Village · день и ночь", "☁", "sky"),
]
LITE_SCEN = {"summer": "Summer", "mist": "Mist_Village"}
DPP_WORD = "astral++"     # кодовое слово Dev-Mode++ (после 7 кликов по версии в Dev -> Настройки)
STANDARD_TEAM = [(1, "Elyssia (Abyssal)", 2000), (2, "Bulby", 800), (3, "C.E.O.", 550)]   # стандартная команда: слоты 1-2-3


def px(n):
    return int(round(n * UI["scale"]))


def font(size=10, weight="normal"):
    return (FONT, size, weight)


def _c(x):
    return PAL.get(x, x)


def _rgb(c):
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def mix(a, b, t):
    """Смесь двух цветов: t=0 -> a, t=1 -> b."""
    ra, ga, ba = _rgb(_c(a))
    rb, gb, bb = _rgb(_c(b))
    return "#%02x%02x%02x" % (int(ra + (rb - ra) * t), int(ga + (gb - ga) * t), int(ba + (bb - ba) * t))


def round_rect(cv, x1, y1, x2, y2, r, **kw):
    r = max(0, min(r, (x2 - x1) / 2, (y2 - y1) / 2))
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2, x2 - r, y2,
           x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


def asset(name):
    p = os.path.join(ASSETS_DIR, name)
    return p if os.path.exists(p) else None


# ---------- виджеты ----------

class GButton(tk.Canvas):
    """Круглая кнопка. style: primary / ghost / danger."""
    STYLES = {
        "primary": ("violet", "violet_hi", "violet_lo", "#ffffff"),
        "ghost": ("card2", "line", "violet_lo", "text"),
        "danger": ("#3A1B2C", "#55253F", "#6B2C4C", "red"),
    }

    def __init__(self, parent, text, command=None, style="ghost", width=None, height=34,
                 size=10, bg=None, radius=10):
        self._font = font(size, "bold")
        w = px(width) if width else tkfont.Font(font=self._font).measure(text) + px(40)
        super().__init__(parent, width=w, height=px(height), bg=bg or PAL["bg"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self._text, self._cmd, self._style, self._radius = text, command, style, radius
        self._hover = self._press = False
        self._enabled = True
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, press=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(press=True))
        self.bind("<ButtonRelease-1>", self._release)

    def _set(self, **kw):
        if "hover" in kw:
            self._hover = kw["hover"]
        if "press" in kw:
            self._press = kw["press"]
        self.redraw()

    def _release(self, _):
        fire = self._press and self._hover and self._enabled
        self._set(press=False)
        if fire and self._cmd:
            self._cmd()

    def set_text(self, text):
        self._text = text
        self.redraw()

    def set_enabled(self, flag):
        self._enabled = bool(flag)
        self.configure(cursor="hand2" if flag else "arrow")
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 6 or h < 6:
            return
        base, hover, press, fg = (_c(x) for x in self.STYLES[self._style])
        if not self._enabled:
            fill, fg = PAL["card"], PAL["mute"]
        else:
            fill = press if self._press else (hover if self._hover else base)
        round_rect(self, 1, 1, w - 1, h - 1, px(self._radius), fill=fill, outline=fill)
        self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font)


class Toggle(tk.Canvas):
    """Переключатель в стиле iOS, привязан к BooleanVar."""

    def __init__(self, parent, variable, command=None, bg=None):
        self._tw, self._th = px(46), px(26)
        super().__init__(parent, width=self._tw, height=self._th, bg=bg or PAL["card"],
                         highlightthickness=0, bd=0, cursor="hand2")
        self.var, self.command = variable, command
        self.bind("<Button-1>", self.flip)
        self.var.trace_add("write", lambda *a: self.redraw())
        self.redraw()

    def flip(self, _=None):
        self.var.set(not self.var.get())
        if self.command:
            self.command()

    def redraw(self):
        self.delete("all")
        w, h, on = self._tw, self._th, bool(self.var.get())
        round_rect(self, 1, 1, w - 1, h - 1, h / 2, fill=PAL["violet"] if on else PAL["line"], outline="")
        r = h / 2 - px(4)
        cx = w - h / 2 if on else h / 2
        self.create_oval(cx - r, h / 2 - r, cx + r, h / 2 + r, fill="#ffffff", outline="")


class Stepper(tk.Frame):
    """[-]  N  [+]"""

    def __init__(self, parent, variable, lo=1, hi=9999, bg=None):
        bg = bg or PAL["card"]
        super().__init__(parent, bg=bg)
        self.var, self.lo, self.hi = variable, lo, hi
        GButton(self, "−", lambda: self.bump(-1), width=34, height=32, size=12, bg=bg).pack(side="left")
        self.entry = tk.Entry(self, textvariable=variable, width=5, justify="center", bd=0, relief="flat",
                              bg=PAL["card2"], fg=PAL["text"], insertbackground=PAL["text"],
                              font=font(12, "bold"), highlightthickness=1,
                              highlightbackground=PAL["line"], highlightcolor=PAL["violet"])
        self.entry.pack(side="left", padx=px(6), ipady=px(5))
        GButton(self, "+", lambda: self.bump(1), width=34, height=32, size=12, bg=bg).pack(side="left")

    def bump(self, d):
        try:
            v = int(float(self.var.get()))
        except ValueError:
            v = self.lo
        self.var.set(str(max(self.lo, min(self.hi, v + d))))


class Pill(tk.Canvas):
    """Статус: ожидание / работает / ошибка."""
    KINDS = {"idle": ("mute", "Ожидание"), "run": ("green", "Работает"), "err": ("red", "Ошибка")}

    def __init__(self, parent, bg=None):
        self._tw, self._th = px(138), px(28)
        super().__init__(parent, width=self._tw, height=self._th, bg=bg or PAL["bg"], highlightthickness=0, bd=0)
        self.set("idle")

    def set(self, kind, text=None):
        col, label = self.KINDS[kind]
        col = _c(col)
        self.delete("all")
        w, h = self._tw, self._th
        round_rect(self, 1, 1, w - 1, h - 1, h / 2, fill=mix(PAL["bg"], col, 0.14), outline=mix(PAL["bg"], col, 0.45))
        r = px(4)
        self.create_oval(px(14) - r, h / 2 - r, px(14) + r, h / 2 + r, fill=col, outline="")
        self.create_text(px(26), h / 2, text=text or label, anchor="w", fill=col, font=font(9, "bold"))


class Header(tk.Canvas):
    """Шапка: градиент, звёзды, логотип, название и переключатель Lite / Dev."""

    def __init__(self, parent, on_mode):
        super().__init__(parent, height=px(112), bg=PAL["bg"], highlightthickness=0, bd=0)
        self.on_mode = on_mode
        self.options = [("lite", "Lite"), ("dev", "Dev")]
        self._pos = 0.0
        self._seg = None
        rnd = random.Random(7)
        self.stars = [(rnd.random(), rnd.random(), rnd.choice((1, 1, 1, 2)), rnd.random()) for _ in range(46)]
        self.logos = {}
        for key, name in (("big", "logo_64.png"), ("small", "logo_44.png")):
            p = asset(name)
            if p:
                try:
                    self.logos[key] = tk.PhotoImage(file=p)
                except Exception:
                    pass
        self.compact = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Button-1>", self._click)

    def set_compact(self, flag):
        self.compact = flag
        self.configure(height=px(78 if flag else 112))
        self.redraw()

    def set_mode(self, key, animate=True):
        idx = [k for k, _ in self.options].index(key)
        if not animate:
            self._pos = float(idx)
            self.redraw()
            return
        start = self._pos

        def tick(i=1):
            self._pos = start + (idx - start) * (i / 8)
            self.redraw()
            if i < 8:
                self.after(16, lambda: tick(i + 1))
        tick()

    def _click(self, ev):
        if not self._seg:
            return
        x1, y1, x2, y2 = self._seg
        if x1 <= ev.x <= x2 and y1 <= ev.y <= y2:
            idx = min(len(self.options) - 1, int((ev.x - x1) / ((x2 - x1) / len(self.options))))
            self.on_mode(self.options[idx][0])

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        n = 56
        for i in range(n):
            self.create_rectangle(w * i // n, 0, w * (i + 1) // n + 1, h,
                                  fill=mix("#1D1050", "#0B2B3E", i / (n - 1)), outline="")
        for fx, fy, sz, br in self.stars:
            col = mix("#3A3A78", "#FFFFFF", br)
            x, y = fx * w, fy * (h - px(6))
            self.create_oval(x, y, x + sz, y + sz, fill=col, outline="")
        for i in range(n):   # тонкая линия-градиент снизу
            self.create_rectangle(w * i // n, h - 2, w * (i + 1) // n + 1, h,
                                  fill=mix("violet", "cyan", i / (n - 1)), outline="")
        logo = self.logos.get("small" if self.compact else "big")
        x0 = px(20)
        if logo:
            self.create_image(x0, (h - 2) / 2, image=logo, anchor="w")
            x0 += logo.width() + px(14)
        ts = 17 if self.compact else 22
        f1 = font(ts, "bold")
        self._f = tkfont.Font(font=f1)
        ty = (h - 2) / 2 - (0 if self.compact else px(11))
        self.create_text(x0, ty, text="ASTRAL", anchor="w", fill="#FFFFFF", font=f1)
        self.create_text(x0 + self._f.measure("ASTRAL ") + px(2), ty, text="MACRO", anchor="w",
                         fill=PAL["cyan"], font=f1)
        if not self.compact:
            self.create_text(x0, (h - 2) / 2 + px(17), text="бесплатный   ·   удобный   ·   красивый",
                             anchor="w", fill=PAL["dim"], font=font(9))
        # переключатель Lite / Dev
        sw, sh = px(150), px(32)
        x2 = w - px(20)
        x1, y1 = x2 - sw, (h - 2) / 2 - sh / 2
        y2 = y1 + sh
        self._seg = (x1, y1, x2, y2)
        round_rect(self, x1, y1, x2, y2, sh / 2, fill=mix(PAL["bg"], "#000000", 0.2), outline=PAL["line"])
        seg_w = (sw - px(8)) / len(self.options)
        px0 = x1 + px(4) + seg_w * self._pos
        round_rect(self, px0, y1 + px(4), px0 + seg_w, y2 - px(4), (sh - px(8)) / 2, fill=PAL["violet"], outline="")
        for i, (_, label) in enumerate(self.options):
            active = abs(self._pos - i) < 0.5
            self.create_text(x1 + px(4) + seg_w * (i + 0.5), (y1 + y2) / 2, text=label,
                             fill="#FFFFFF" if active else PAL["dim"], font=font(9, "bold"))


class ModeCard(tk.Canvas):
    """Большая карточка режима (Summer / Mist)."""

    def __init__(self, parent, key, title, sub, glyph, accent, command, bg=None):
        super().__init__(parent, height=px(112), bg=bg or PAL["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.key, self.title, self.sub, self.glyph, self.accent = key, title, sub, glyph, _c(accent)
        self.command = command
        self.selected = self.hover = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self._hov(True))
        self.bind("<Leave>", lambda e: self._hov(False))
        self.bind("<Button-1>", lambda e: self.command(self.key))

    def _hov(self, v):
        self.hover = v
        self.redraw()

    def select(self, flag):
        self.selected = flag
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        sel = self.selected
        fill = mix(PAL["card"], self.accent, 0.16) if sel else (PAL["card2"] if self.hover else PAL["card"])
        round_rect(self, 2, 2, w - 2, h - 2, px(16), fill=fill, outline=self.accent if sel else PAL["line"],
                   width=2 if sel else 1)
        cx, cy, r = px(38), px(40), px(22)
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=mix(PAL["card"], self.accent, 0.30), outline="")
        self.create_text(cx, cy, text=self.glyph, fill=self.accent, font=("Segoe UI Symbol", 20))
        self.create_text(px(18), h - px(40), text=self.title, anchor="w", fill=PAL["text"], font=font(15, "bold"))
        self.create_text(px(18), h - px(18), text=self.sub, anchor="w", fill=PAL["dim"], font=font(8))
        if sel:
            bx, by, br = w - px(24), px(24), px(11)
            self.create_oval(bx - br, by - br, bx + br, by + br, fill=self.accent, outline="")
            self.create_text(bx, by, text="✓", fill="#0B0B1A", font=font(10, "bold"))


class SlimCard(tk.Canvas):
    """Узкая карточка режима (Другое… и свои режимы). plus=True рисует кнопку ＋ справа (Dev-Mode++)."""

    def __init__(self, parent, key, title, sub, glyph, accent, command, plus=False, on_plus=None, bg=None):
        super().__init__(parent, height=px(60), bg=bg or PAL["bg"], highlightthickness=0, bd=0, cursor="hand2")
        self.key, self.title, self.sub, self.glyph, self.accent = key, title, sub, glyph, _c(accent)
        self.command, self.plus, self.on_plus = command, plus, on_plus
        self.selected = self.hover = False
        self.bind("<Configure>", lambda e: self.redraw())
        self.bind("<Enter>", lambda e: self._hov(True))
        self.bind("<Leave>", lambda e: self._hov(False))
        self.bind("<Button-1>", self._click)

    def _hov(self, v):
        self.hover = v
        self.redraw()

    def _click(self, e):
        if self.plus and self.on_plus and e.x > self.winfo_width() - px(60):
            return self.on_plus()
        self.command(self.key)

    def select(self, flag):
        self.selected = flag
        self.redraw()

    def redraw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w < 20:
            return
        sel = self.selected
        fill = mix(PAL["card"], self.accent, 0.16) if sel else (PAL["card2"] if self.hover else PAL["card"])
        round_rect(self, 2, 2, w - 2, h - 2, px(14), fill=fill, outline=self.accent if sel else PAL["line"],
                   width=2 if sel else 1)
        cx, cy, r = px(32), h // 2, px(18)
        self.create_oval(cx - r, cy - r, cx + r, cy + r, fill=mix(PAL["card"], self.accent, 0.30), outline="")
        self.create_text(cx, cy, text=self.glyph, fill=self.accent, font=("Segoe UI Symbol", 14))
        self.create_text(px(62), cy - px(9), text=self.title, anchor="w", fill=PAL["text"], font=font(11, "bold"))
        self.create_text(px(62), cy + px(10), text=self.sub, anchor="w", fill=PAL["dim"], font=font(8))
        if self.plus:
            bx, br = w - px(32), px(16)
            self.create_oval(bx - br, cy - br, bx + br, cy + br, fill=PAL["violet"], outline="")
            self.create_text(bx, cy, text="+", fill="#FFFFFF", font=font(15, "bold"))
        elif sel:
            bx, br = w - px(26), px(10)
            self.create_oval(bx - br, cy - br, bx + br, cy + br, fill=self.accent, outline="")
            self.create_text(bx, cy, text="✓", fill="#0B0B1A", font=font(9, "bold"))


class Spotlight:
    """Рамка вокруг виджета - подсветка в обучении."""

    def __init__(self, root):
        self.root = root
        self.f = [tk.Frame(root, bg=PAL["cyan"]) for _ in range(4)]

    def show(self, w):
        self.root.update_idletasks()
        t = 3
        x = w.winfo_rootx() - self.root.winfo_rootx() - t
        y = w.winfo_rooty() - self.root.winfo_rooty() - t
        ww, hh = w.winfo_width() + 2 * t, w.winfo_height() + 2 * t
        for fr, (a, b, c, d) in zip(self.f, ((x, y, ww, t), (x, y + hh - t, ww, t), (x, y, t, hh), (x + ww - t, y, t, hh))):
            fr.place(x=a, y=b, width=c, height=d)
            fr.lift()

    def hide(self):
        for fr in self.f:
            fr.place_forget()


# Обучение: (виджет-цель, заголовок, текст, раздел памятки или None)
TOUR = [
    ("t_cards", "Режимы", "Здесь два режима. Summer - летний ивент, Mist - Mist Village (день и ночь). "
                          "Нажми на карточку, чтобы выбрать.", None),
    ("t_box", "Настройки", "Раундов - сколько раундов подряд сыграть. Клавиша прокачки - твой бинд улучшения юнита (по умолчанию R). "
                           "«Играть ночью» - для Mist. «Заходить в игру сам» - макрос сам запускает Roblox и возвращается в лобби. "
                           "Ниже: переподключение при вылете, Discord и автообновления.", None),
    ("t_conf", "Конфиги и памятка", "Импорт и экспорт .astral - сохрани настройки и сценарии или загрузи чужие. "
                                    "«Настройки игры» - памятка, что включить в Anime Adventures и Roblox.", None),
    ("start_btn", "Запуск", "Нажми ЗАПУСТИТЬ - через 3 секунды макрос начнёт играть. Окно Roblox подгоняется под 800×600 (клавиша F1).", None),
    ("t_stop", "Остановка", "Кнопка «Стоп» или клавиша F10 в любой момент останавливает макрос.", None),
    ("lite_log", "Журнал", "Здесь видно, что делает макрос: раунды, переподключения, ошибки. Если что-то не работает - пришли этот текст.", None),
    ("t_team", "Стандартная команда", "Макрос рассчитан на команду со слотами 1-2-3: Elyssia (Abyssal), Bulby, C.E.O. "
                                      "Собери в игре именно её (на скрине ниже), иначе юниты встанут не те.", "team"),
    (None, "Настройки игры: Anime Adventures",
     "Теперь подготовим игру. Настройки открываются только внутри матча: зайди в любой Stage, "
     "нажми Settings в игре и выставь переключатели так:", 0),
    (None, "Настройки Roblox",
     "Нажми Esc в игре → Settings и выставь:", 1),
    (None, "Готово!", "Всё настроено. Нажми ЗАПУСТИТЬ. Обучение можно пройти снова кнопкой «Обучение» внизу окна.", None),
]


class ScrollFrame(ttk.Frame):
    """Прокручиваемая область для длинных вкладок."""

    def __init__(self, parent):
        super().__init__(parent)
        self.cv = tk.Canvas(self, bg=PAL["panel"], highlightthickness=0, bd=0)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.cv.yview)
        self.inner = ttk.Frame(self.cv, padding=(14, 12))
        self.win = self.cv.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.cv.configure(scrollregion=self.cv.bbox("all")))
        self.cv.bind("<Configure>", lambda e: self.cv.itemconfigure(self.win, width=e.width))
        self.cv.configure(yscrollcommand=sb.set)
        self.cv.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.cv.bind("<Enter>", lambda e: self.cv.bind_all("<MouseWheel>", self._wheel))
        self.cv.bind("<Leave>", lambda e: self.cv.unbind_all("<MouseWheel>"))

    def _wheel(self, e):
        self.cv.yview_scroll(int(-e.delta / 120), "units")


def apply_theme(root):
    """Тёмная космическая тема для всех виджетов ttk и классических tk."""
    P = PAL
    for n in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont"):
        try:
            tkfont.nametofont(n).configure(family=FONT, size=10)
        except Exception:
            pass
    try:
        tkfont.nametofont("TkFixedFont").configure(family="Consolas", size=9)
    except Exception:
        pass
    root.configure(bg=P["bg"])
    for opt, val in (("*Listbox.background", P["card"]), ("*Listbox.foreground", P["text"]),
                     ("*Listbox.selectBackground", P["violet"]), ("*Listbox.selectForeground", "#ffffff"),
                     ("*Listbox.highlightThickness", 0), ("*Listbox.borderWidth", 0),
                     ("*Listbox.activestyle", "none"),
                     ("*Toplevel.background", P["panel"]),
                     ("*TCombobox*Listbox.background", P["card2"]), ("*TCombobox*Listbox.foreground", P["text"]),
                     ("*TCombobox*Listbox.selectBackground", P["violet"]),
                     ("*TCombobox*Listbox.selectForeground", "#ffffff"),
                     ("*TCombobox*Listbox.borderWidth", 0)):
        root.option_add(opt, val)
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except tk.TclError:
        pass
    st.configure(".", background=P["panel"], foreground=P["text"], fieldbackground=P["card2"],
                 bordercolor=P["line"], lightcolor=P["line"], darkcolor=P["line"], troughcolor=P["card"],
                 focuscolor=P["panel"], font=font(10))
    st.configure("TFrame", background=P["panel"])
    st.configure("TLabel", background=P["panel"], foreground=P["text"])
    st.configure("Dim.TLabel", foreground=P["dim"])
    st.configure("Hint.TLabel", foreground=P["mute"], font=font(9))
    st.configure("H.TLabel", foreground=P["cyan"], font=font(10, "bold"))
    st.configure("TButton", background=P["card2"], foreground=P["text"], borderwidth=0, relief="flat",
                 padding=(14, 7), focusthickness=0)
    st.map("TButton", background=[("pressed", P["violet_lo"]), ("active", P["line"]), ("disabled", P["card"])],
           foreground=[("disabled", P["mute"])])
    st.configure("Accent.TButton", background=P["violet"], foreground="#ffffff")
    st.map("Accent.TButton", background=[("pressed", P["violet_lo"]), ("active", P["violet_hi"])])
    for w in ("TEntry", "TCombobox", "TSpinbox"):
        st.configure(w, fieldbackground=P["card2"], foreground=P["text"], insertcolor=P["text"],
                     bordercolor=P["line"], lightcolor=P["line"], darkcolor=P["line"], padding=5,
                     arrowcolor=P["dim"], background=P["card2"], selectbackground=P["violet"],
                     selectforeground="#ffffff")
        st.map(w, bordercolor=[("focus", P["violet"])], lightcolor=[("focus", P["violet"])],
               darkcolor=[("focus", P["violet"])], fieldbackground=[("readonly", P["card2"])],
               foreground=[("readonly", P["text"])], selectbackground=[("readonly", P["card2"])],
               selectforeground=[("readonly", P["text"])])
    st.configure("TCheckbutton", background=P["panel"], foreground=P["text"], indicatorcolor=P["card2"],
                 indicatorbackground=P["card2"])
    st.map("TCheckbutton", indicatorcolor=[("selected", P["violet"])], background=[("active", P["panel"])])
    st.configure("TRadiobutton", background=P["panel"], foreground=P["text"], indicatorcolor=P["card2"])
    st.map("TRadiobutton", indicatorcolor=[("selected", P["violet"])], background=[("active", P["panel"])])
    st.configure("TNotebook", background=P["bg"], borderwidth=0, tabmargins=(0, 0, 0, 0))
    st.configure("TNotebook.Tab", background=P["card"], foreground=P["dim"], padding=(18, 9), borderwidth=0,
                 font=font(10, "bold"))
    st.map("TNotebook.Tab", background=[("selected", P["panel"])], foreground=[("selected", P["cyan"])])
    st.configure("Treeview", background=P["card"], fieldbackground=P["card"], foreground=P["text"],
                 rowheight=px(26), borderwidth=0)
    st.configure("Treeview.Heading", background=P["card2"], foreground=P["dim"], relief="flat",
                 font=font(9, "bold"), padding=5)
    st.map("Treeview", background=[("selected", P["violet"])], foreground=[("selected", "#ffffff")])
    st.map("Treeview.Heading", background=[("active", P["line"])])
    st.configure("Vertical.TScrollbar", background=P["line"], troughcolor=P["card"], arrowcolor=P["dim"],
                 bordercolor=P["card"], relief="flat", gripcount=0)
    st.map("Vertical.TScrollbar", background=[("active", P["violet_lo"])])
    st.configure("TLabelframe", background=P["panel"], bordercolor=P["line"], relief="solid")
    st.configure("TLabelframe.Label", background=P["panel"], foreground=P["cyan"], font=font(10, "bold"))
    st.configure("TSeparator", background=P["line"])


def log_tag(line):
    low = line.lower()
    if line.startswith("==="):
        return "step"
    if line.startswith("Ошибка") or "не найден" in low or "не удалось" in low or line.startswith("[!!]"):
        return "err"
    if line.startswith("ВНИМАНИЕ") or line.startswith("[! ]") or ": lose" in low or ": timeout" in low or "поражение" in low:
        return "warn"
    if line.startswith("ИТОГО") or "завершён" in low or ": win" in low or "победа" in low or line.startswith("[OK]"):
        return "ok"
    return ""


def make_log(parent, height=None, bg=None):
    box = tk.Text(parent, height=height or 8, state="disabled", wrap="word", bd=0, relief="flat",
                  bg=bg or "#0B0B1A", fg=PAL["dim"], insertbackground=PAL["text"], font=("Consolas", 9),
                  padx=10, pady=8, highlightthickness=1, highlightbackground=PAL["line"],
                  selectbackground=PAL["violet_lo"])
    box.tag_configure("step", foreground=PAL["violet_hi"], font=("Consolas", 9, "bold"))
    box.tag_configure("err", foreground=PAL["red"])
    box.tag_configure("warn", foreground=PAL["amber"])
    box.tag_configure("ok", foreground=PAL["green"])
    return box


def log_append(box, line):
    box.configure(state="normal")
    box.insert("end", line + "\n", (log_tag(line),) if log_tag(line) else ())
    if int(box.index("end-1c").split(".")[0]) > 600:
        box.delete("1.0", "100.0")
    box.see("end")
    box.configure(state="disabled")


# ---------- проверка установки ----------

REQUIRED_TEMPLATES = ["victory", "defeat", "replay", "retry", "next-level", "next-room",
                      "reward-continue", "vote-start", "leaderboard-close", "upgrade-0",
                      "upgrade-1", "upgrade-2", "upgrade-3", "upgrade-4", "upgrade-max-button",
                      "victory-title", "death-title", "next-label", "shop-title", "shrine-title",
                      "chests-title", "conn-title", "conn-reconnect"]


# Памятка по настройкам игры: (раздел, [(настройка, нужное состояние True=ВКЛ/False=ВЫКЛ, зачем)])
SETUP_GUIDE = [
    ("Anime Adventures · внутриигровые настройки", [
        ("Auto-Skip Waves", True, "волны пролистываются сами - раунд идёт быстрее"),
        ("Disable Auto-Open Upgrade UI", False, "оставь выключенным: панель юнита открывается сама, по ней макрос видит, что юнит поставлен"),
        ("Hide Damage Modifiers", True, "меньше надписей над врагами"),
        ("Hide Minimap", True, "меньше лишнего на экране"),
        ("Low Quality FX", True, "эффекты упрощены, меньше нагрузка"),
        ("Disable Kill Effects", True, "нет вспышек при убийстве врагов"),
        ("Disable Other Players' Effects", True, "не рисуются эффекты других игроков"),
        ("Disable Attack Effects", True, "нет эффектов атак - экран чистый, шаблоны находятся надёжнее"),
        ("Smooth Lighting", True, "включено, как на твоём фото"),
        ("Disable Textures", True, "текстуры отключены - ниже нагрузка"),
        ("Show Unit Health", False, "не нужно: меньше значков над юнитами"),
        ("Show Damage", False, "не нужно: цифры урона мешают распознаванию"),
        ("Show Overheads", False, "не нужно: надписи над головами"),
        ("Hide Other Players' Damage", False, "выключено, как на твоём фото"),
        ("Show Other Player's Overheads", False, "не нужно: чужие надписи над головами"),
        ("Depth-Of-Field", False, "размытие фона мешает распознаванию картинок"),
    ]),
    ("Roblox · настройки клиента (Esc → Settings)", [
        ("Graphics Mode", None, "Manual - чтобы выставить качество вручную"),
        ("Graphics Quality", None, "минимум (1-2) - меньше нагрузка и стабильнее кадры"),
        ("Полноэкранный режим (F11)", False, "выключен: макрос сам ставит окно 800x600 по центру (F1)"),
        ("Разрешение окна", None, "ставится автоматически 800x600, руками менять не надо"),
    ]),
]
SETUP_NOTE = ("Значения списка взяты с твоих скриншотов. Пункты Roblox ориентировочные - "
              "сверь с фото, если у тебя другая версия клиента.")


def run_checks():
    """Проверка установки: пишет в лог строки [OK] / [! ] / [!!]. Возвращает число ошибок."""
    fails = [0]

    def ok(m):
        log(f"[OK] {m}")

    def warn(m):
        log(f"[! ] {m}")

    def fail(m):
        fails[0] += 1
        log(f"[!!] {m}")

    log("--- Проверка установки ---")
    ok(f"Python {sys.version.split()[0]}") if sys.version_info >= (3, 9) else fail("Нужен Python 3.9+")
    ok("tkinter (окно программы)") if HAVE_TK else fail("tkinter не найден")
    if HAVE_CV:
        ok(f"opencv {cv2.__version__}, numpy {np.__version__}")
    else:
        fail("opencv/numpy не установлены - картинки и капча не работают. Запусти установщик ещё раз")
    if HAVE_CV:
        try:
            img = np.full((90, 260, 3), 255, np.uint8)
            cv2.putText(img, "4827", (15, 65), cv2.FONT_HERSHEY_SIMPLEX, 2.2, (0, 0, 0), 5, cv2.LINE_AA)
            got = ocr_digits(img)
            ok("OCR капчи работает") if got == "4827" else warn(f"OCR прочитал '{got}' вместо '4827'")
        except Exception as e:
            warn(f"OCR капчи недоступен ({e}). Остальное работает")
    missing = [n for n in REQUIRED_TEMPLATES if not template_path(n)]
    fail(f"Нет шаблонов: {missing}") if missing else ok(f"Шаблоны: все {len(REQUIRED_TEMPLATES)} на месте")
    try:
        with open(os.path.join(MAPS_DIR, "index.json"), encoding="utf-8") as f:
            map_ids = set(json.load(f))
    except Exception:
        map_ids = set()
    problems, need = [], set()
    scen = list_files(SCEN_DIR, ".json")
    for name in scen:
        try:
            sc = load_scenario(name)
            for key in ("pre_macro", "reset_macro", "route_macro", "post_macro", "after_select_macro"):
                if sc.get(key) and not find_macro(sc[key]):
                    problems.append(f"{name}: нет макроса {sc[key]}")
            for mp in sc.get("maps", []):
                if mp.get("route_macro") and not find_macro(mp["route_macro"]):
                    problems.append(f"{name}: нет макроса {mp['route_macro']}")
                refs = mp.get("ref") or []
                for r in ([refs] if isinstance(refs, str) else refs):
                    if r and r not in map_ids:
                        problems.append(f"{name}: нет эталона карты {r}")
            need.update(sc.get("end_templates", []) + sc.get("after_templates", []) + sc.get("event_clicks", []))
        except Exception as e:
            problems.append(f"{name}: {e!r}")
    absent = sorted(n for n in need if not template_path(n))
    if absent:
        problems.append(f"нет картинок: {absent}")
    fail(f"Сценарии: {problems[:3]}") if problems else ok(f"Сценарии ({len(scen)}), макросы и карты ({len(map_ids)}): всё связано")
    if IS_WIN:
        try:
            admin = bool(ctypes.windll.shell32.IsUserAnAdmin())
            log(f"[..] Права: {'администратор' if admin else 'обычный пользователь'} "
                "(если Roblox запущен от администратора - запусти и Astral Macro так же)")
        except Exception:
            pass
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            warn("Окно Roblox не найдено (нормально, если игра ещё не запущена)")
        else:
            _, _, w, h = client_rect(hwnd)
            ok(f"Окно Roblox: {w}x{h}") if (w, h) == (TARGET_W, TARGET_H) else warn(f"Окно Roblox {w}x{h}: нажми F1, будет 800x600")
    log("Итог: всё готово к работе." if not fails[0] else f"Итог: есть проблемы ({fails[0]}).")
    return fails[0]


# ---------- главное окно ----------

class App(tk.Tk):
    def __init__(self):
        super().__init__()
        UI["scale"] = max(1.0, self.winfo_fpixels("1i") / 96.0)
        self.settings = load_settings()
        self.title(f"{APP_NAME}")
        ico = asset("astral.ico")
        if ico:
            try:
                self.iconbitmap(ico)
            except Exception:
                pass
        apply_theme(self)
        self.busy = False
        self.corner = None          # первый угол области
        self.pick = None            # ("template", имя) или ("captcha", None)
        self.scen_name = None
        self.scen = default_scenario()
        self.mode = None
        lite = self.settings.get("lite", {})
        cm = clean_custom_modes(self.settings.get("custom_modes"))
        self.settings["custom_modes"] = cm
        ok_keys = set(LITE_SCEN) | {"c:" + m["id"] for m in cm}
        self.lite_key = lite.get("mode") if lite.get("mode") in ok_keys else "summer"
        self._vc, self._vt = 0, 0.0
        self.dpp_tab = None
        self.lite_runs = tk.StringVar(value=str(lite.get("runs", 1)))
        self.lite_night = tk.BooleanVar(value=bool(lite.get("night", False)))
        self.lite_join = tk.BooleanVar(value=bool(lite.get("join", True)))
        self.lite_link = tk.StringVar(value=lite.get("link") or GAME_URL)
        self.lite_upkey = tk.StringVar(value=lite.get("upgrade_key") or "R")
        self.lite_reconnect = tk.BooleanVar(value=bool(lite.get("reconnect", True)))
        self.lite_discord = tk.BooleanVar(value=bool(self.settings.get("discord", True)))
        self.lite_autoupd = tk.BooleanVar(value=bool(self.settings.get("auto_update", True)))
        self.disc_status_var = tk.StringVar(value="")
        self.pills = []
        self.run_buttons = []

        self.header = Header(self, self.show_mode)
        self.header.pack(fill="x")
        self.body = tk.Frame(self, bg=PAL["bg"])
        self.body.pack(fill="both", expand=True)
        self.lite = tk.Frame(self.body, bg=PAL["bg"])
        self.dev = tk.Frame(self.body, bg=PAL["bg"])
        self.build_lite()
        self.build_dev()
        self.refresh_dpp()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.attributes("-topmost", bool(self.settings.get("topmost", False)))
        self.refresh()
        self.start_hotkeys()
        mode = self.settings.get("mode", "lite")
        self.show_mode(mode if mode in ("lite", "dev") else "lite", save=False, animate=False, first=True)
        log("F1 окно 800x600 · F10 аварийная остановка")
        if not HAVE_CV:
            log("opencv/numpy не найдены: картинки и капча отключены (запусти установщик ещё раз)")
        self.after(100, self.pump)
        self.after(50, self.update_coords)
        discord_apply(self.settings)
        self.after(900, self.first_run)
        self.after(3500, lambda: self.check_updates(False))
        arg = next((a for a in sys.argv[1:] if a.lower().endswith(ASTRAL_EXT)), None)
        if arg and os.path.exists(arg):
            self.after(600, lambda: self.import_astral(arg))

    # ---- режимы ----
    def show_mode(self, mode, save=True, animate=True, first=False):
        if mode == self.mode and not first:
            return
        self.mode = mode
        self.lite.pack_forget()
        self.dev.pack_forget()
        dev = mode == "dev"
        w, h = (1120, 800) if dev else (500, 1090)
        self.header.set_compact(dev)
        (self.dev if dev else self.lite).pack(fill="both", expand=True)
        self.resizable(dev, dev)
        self.minsize(px(1000 if dev else 500), px(700))
        if first:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            W, H = min(px(w), sw - 40), min(px(h), sh - 80)
            self.geometry(f"{W}x{H}+{(sw - W) // 2}+{max(10, (sh - H) // 3)}")
        else:
            sh = self.winfo_screenheight()
            self.geometry(f"{min(px(w), self.winfo_screenwidth() - 40)}x{min(px(h), sh - 80)}")
        self.header.set_mode(mode, animate=animate)
        if save:
            self.settings["mode"] = mode
            self.save_all()

    def save_all(self):
        self.settings["lite"] = {"mode": self.lite_key, "runs": self.lite_runs.get(),
                                 "night": bool(self.lite_night.get()), "join": bool(self.lite_join.get()),
                                 "link": self.lite_link.get().strip(),
                                 "upgrade_key": self.lite_upkey.get().strip() or "R",
                                 "reconnect": bool(self.lite_reconnect.get())}
        self.settings["discord"] = bool(self.lite_discord.get())
        self.settings["auto_update"] = bool(self.lite_autoupd.get())
        old = load_settings()
        old.update(self.settings)
        self.settings = old
        try:
            save_settings(old)
        except OSError as e:
            log(f"Ошибка: не удалось сохранить настройки ({e})")

    # ---- конфиги .astral и памятка ----
    def export_astral(self):
        self.save_all()
        path = filedialog.asksaveasfilename(
            parent=self, title="Экспорт конфига", defaultextension=ASTRAL_EXT,
            initialfile=time.strftime("astral-%Y%m%d") + ASTRAL_EXT,
            filetypes=[("Конфиг Astral Macro", "*" + ASTRAL_EXT), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            names = astral_export(path, self.settings)
        except OSError as e:
            return messagebox.showerror(APP_NAME, f"Не удалось сохранить: {e}")
        log(f"Конфиг сохранён: {path} (сценариев: {len(names)})")
        messagebox.showinfo(APP_NAME, f"Конфиг сохранён.\nСценариев внутри: {len(names)}\n\n{path}")

    def import_astral(self, path=None):
        if self.busy:
            return messagebox.showinfo(APP_NAME, "Сначала останови макрос (F10).")
        path = path or filedialog.askopenfilename(
            parent=self, title="Импорт конфига",
            filetypes=[("Конфиг Astral Macro", "*" + ASTRAL_EXT), ("Все файлы", "*.*")])
        if not path:
            return
        try:
            data = astral_read(path)
        except MacroError as e:
            return messagebox.showerror(APP_NAME, str(e))
        n = len(data.get("scenarios") or {})
        if not messagebox.askyesno(APP_NAME, f"Импортировать конфиг?\n\n{os.path.basename(path)}\n"
                                   f"Создан: {data.get('created', '?')} · версия {data.get('app_version', '?')}\n"
                                   f"Сценариев: {n}\n\nТекущие настройки и сценарии сохранятся в .runtime/backup.",
                                   parent=self):
            return
        try:
            r = astral_import(path)
        except (MacroError, OSError) as e:
            return messagebox.showerror(APP_NAME, f"Импорт не удался: {e}")
        self.settings = load_settings()
        lite = self.settings.get("lite", {})
        self.lite_runs.set(str(lite.get("runs", self.lite_runs.get())))
        self.lite_night.set(bool(lite.get("night", False)))
        self.lite_join.set(bool(lite.get("join", True)))
        self.lite_link.set(lite.get("link") or GAME_URL)
        self.lite_upkey.set(lite.get("upgrade_key") or "R")
        self.lite_reconnect.set(bool(lite.get("reconnect", True)))
        self.settings["custom_modes"] = clean_custom_modes(self.settings.get("custom_modes"))
        self.rebuild_other()
        if lite.get("mode") in LITE_SCEN or lite.get("mode") in self.mode_cards:
            self.lite_pick(lite["mode"])
        self.lite_sync()
        try:
            self.refresh()
        except Exception:
            pass
        msg = f"Импортировано: настройки {'да' if r['settings'] else 'нет'}, сценариев {len(r['scenarios'])}."
        log(msg)
        extra = ("\n\nПропущено:\n" + "\n".join(r["skipped"])) if r["skipped"] else ""
        if r["newer"]:
            extra += "\n\nКонфиг создан в более новой версии - часть полей могла не примениться."
        messagebox.showinfo(APP_NAME, msg + f"\nКопия старых данных: {r['backup']}" + extra)

    def guide_section(self, parent, title, rows, wrap=430, pad=18):
        tk.Label(parent, text=title.upper(), bg=PAL["bg"], fg=PAL["mute"], font=font(8, "bold")).pack(
            anchor="w", padx=px(pad), pady=(px(12), px(6)))
        box = tk.Frame(parent, bg=PAL["card"], highlightbackground=PAL["line"], highlightthickness=1)
        box.pack(fill="x", padx=px(pad))
        for i, (name, state, why) in enumerate(rows):
            if i:
                tk.Frame(box, bg=PAL["line"], height=1).pack(fill="x", padx=px(12))
            r = tk.Frame(box, bg=PAL["card"])
            r.pack(fill="x", padx=px(12), pady=px(7))
            txt, col = (("ВКЛ", PAL["green"]) if state else ("ВЫКЛ", PAL["red"])) if state is not None \
                else ("ВЫБРАТЬ", PAL["amber"])
            tk.Label(r, text=txt, bg=PAL["card"], fg=col, font=font(9, "bold"), width=8).pack(side="right")
            left = tk.Frame(r, bg=PAL["card"])
            left.pack(side="left", fill="x", expand=True)
            tk.Label(left, text=name, bg=PAL["card"], fg=PAL["text"], font=font(10, "bold"), anchor="w").pack(anchor="w")
            tk.Label(left, text=why, bg=PAL["card"], fg=PAL["dim"], font=font(8), anchor="w",
                     wraplength=px(wrap), justify="left").pack(anchor="w")

    def show_guide(self):
        win = tk.Toplevel(self)
        win.title(f"{APP_NAME} · Настройки игры")
        win.configure(bg=PAL["bg"])
        win.geometry(f"{px(620)}x{px(720)}")
        sf = ScrollFrame(win)
        sf.pack(fill="both", expand=True)
        body = sf.inner
        tk.Label(body, text="Подготовка игры", bg=PAL["bg"], fg=PAL["text"], font=font(16, "bold")).pack(
            anchor="w", padx=px(18), pady=(px(16), 0))
        tk.Label(body, text="Выставь эти настройки один раз - макрос будет работать стабильнее.",
                 bg=PAL["bg"], fg=PAL["dim"], font=font(9)).pack(anchor="w", padx=px(18), pady=(0, px(10)))
        for title, rows in SETUP_GUIDE:
            self.guide_section(body, title, rows)
        tk.Label(body, text=SETUP_NOTE, bg=PAL["bg"], fg=PAL["mute"], font=font(8), wraplength=px(560),
                 justify="left").pack(anchor="w", padx=px(18), pady=(px(12), px(18)))

    # ---- обучение ----
    def first_run(self):
        if self.settings.get("tutorial_done"):
            return
        self.settings["tutorial_done"] = True
        self.save_all()
        if messagebox.askyesno(APP_NAME, "Хотите пройти обучение?\n\nПокажу кнопки Lite-режима, затем помогу "
                                         "настроить Anime Adventures и Roblox.", parent=self):
            self.start_tour()

    def start_tour(self):
        if getattr(self, "tour_win", None):
            try:
                self.tour_win.destroy()
            except Exception:
                pass
        self.show_mode("lite")
        self.update_idletasks()
        spot = Spotlight(self)
        win = tk.Toplevel(self)
        self.tour_win = win
        win.title(f"{APP_NAME} · Обучение")
        win.configure(bg=PAL["bg"])
        win.transient(self)
        W, H = px(460), px(620)
        win.geometry(f"{W}x{H}+{self.winfo_rootx() + self.winfo_width() + px(12)}+{max(10, self.winfo_rooty())}")
        st = {"i": 0}
        content = tk.Frame(win, bg=PAL["bg"])
        nav = tk.Frame(win, bg=PAL["panel"])
        nav.pack(side="bottom", fill="x")
        content.pack(fill="both", expand=True)
        counter = tk.Label(nav, text="", bg=PAL["panel"], fg=PAL["mute"], font=font(9))
        counter.pack(side="left", padx=px(14))

        def close():
            spot.hide()
            win.destroy()

        def render():
            for w in content.winfo_children():
                w.destroy()
            target, title, text, section = TOUR[st["i"]]
            counter.config(text=f"{st['i'] + 1} / {len(TOUR)}")
            back.set_enabled(st["i"] > 0)
            nxt.set_text("Готово" if st["i"] == len(TOUR) - 1 else "Далее  →")
            tk.Label(content, text=title, bg=PAL["bg"], fg=PAL["text"], font=font(15, "bold"), wraplength=W - px(40),
                     justify="left").pack(anchor="w", padx=px(18), pady=(px(18), px(6)))
            tk.Label(content, text=text, bg=PAL["bg"], fg=PAL["dim"], font=font(10), wraplength=W - px(40),
                     justify="left").pack(anchor="w", padx=px(18))
            if section == "team":
                try:
                    self._team_img = tk.PhotoImage(file=asset("team.png"))
                    tk.Label(content, image=self._team_img, bg=PAL["bg"]).pack(anchor="w", padx=px(18), pady=px(12))
                except Exception:
                    pass
            elif section is not None:
                sf = ScrollFrame(content)
                sf.pack(fill="both", expand=True, pady=(px(6), 0))
                ttl, rows = SETUP_GUIDE[section]
                self.guide_section(sf.inner, ttl, rows, wrap=px(250), pad=14)
                if section == 1:
                    tk.Label(sf.inner, text=SETUP_NOTE, bg=PAL["bg"], fg=PAL["mute"], font=font(8),
                             wraplength=W - px(50), justify="left").pack(anchor="w", padx=px(14), pady=px(10))
            if target:
                spot.show(getattr(self, target))
            else:
                spot.hide()

        def go(d):
            i = st["i"] + d
            if i >= len(TOUR):
                return close()
            st["i"] = max(0, i)
            render()

        skip = GButton(nav, "Пропустить", close, style="ghost", height=30, size=9, bg=PAL["panel"])
        skip.pack(side="right", padx=(0, px(10)), pady=px(8))
        nxt = GButton(nav, "Далее  →", lambda: go(1), style="primary", height=30, size=9, bg=PAL["panel"])
        nxt.pack(side="right", padx=px(6), pady=px(8))
        back = GButton(nav, "←  Назад", lambda: go(-1), style="ghost", height=30, size=9, bg=PAL["panel"])
        back.pack(side="right", pady=px(8))
        win.protocol("WM_DELETE_WINDOW", close)
        render()

    # ---- обновления, Discord ----
    def on_updates_cfg(self):
        self.save_all()

    def on_discord_cfg(self):
        self.save_all()
        discord_apply(self.settings)

    # ---- Dev-Mode++ ----
    def ver_click(self, e=None):
        """Скрытый вход: 7 быстрых кликов по версии в Dev -> Настройки, затем кодовое слово."""
        now = time.time()
        if now - self._vt > 2.0:
            self._vc = 0
        self._vt = now
        self._vc += 1
        if self._vc >= 7:
            self._vc = 0
            self.dpp_unlock()

    def dpp_unlock(self):
        if self.dpp():
            return messagebox.showinfo(APP_NAME, "Dev-Mode++ уже включён (вкладка Dev++).", parent=self)
        w = simpledialog.askstring(APP_NAME, "Dev-Mode++ открывает опасные настройки.\nВведи кодовое слово:",
                                   parent=self, show="*")
        if (w or "").strip().lower() != DPP_WORD:
            return
        self.settings["dpp"] = True
        self.save_all()
        self.refresh_dpp()
        log("Dev-Mode++ включён")

    def dpp_off(self):
        self.settings["dpp"] = False
        self.save_all()
        self.refresh_dpp()
        log("Dev-Mode++ выключен")

    def refresh_dpp(self):
        on = self.dpp()
        self.title(APP_NAME + (" ++" if on else ""))
        if on and self.dpp_tab is None:
            self.dpp_tab = self.build_dpp_tab(self.dev_tabs)
        elif not on and self.dpp_tab is not None:
            try:
                self.dev_tabs.forget(self.dpp_tab)
            except Exception:
                pass
            self.dpp_tab = None
        if hasattr(self, "other_box"):
            self.rebuild_other()

    def build_dpp_tab(self, tabs):
        sf = ScrollFrame(tabs)
        tabs.add(sf, text="Dev++")
        tab = sf.inner
        S = self.settings
        ttk.Label(tab, text="Dev-Mode++: меняй осторожно. Неверные значения могут сломать обновления и Discord.",
                  style="Hint.TLabel", wraplength=520, justify="left").pack(anchor="w", pady=(0, 8))
        self.upd_repo_var = tk.StringVar(value=S.get("update_repo") or UPDATE_REPO)
        self.upd_pre_var = tk.BooleanVar(value=bool(S.get("update_prerelease", True)))
        self.disc_id_var = tk.StringVar(value=S.get("discord_client_id") or DISCORD_CLIENT_ID)
        self.disc_det_var = tk.StringVar(value=S.get("discord_details") or DEFAULT_DETAILS)
        self.disc_st_var = tk.StringVar(value=S.get("discord_state") or DEFAULT_STATE)
        self.disc_btn_var = tk.BooleanVar(value=bool(S.get("discord_buttons", True)))

        g = ttk.LabelFrame(tab, text="Обновления", padding=10)
        g.pack(fill="x")
        ttk.Label(g, text="Репозиторий GitHub").grid(row=0, column=0, sticky="w")
        ttk.Entry(g, textvariable=self.upd_repo_var, width=34).grid(row=0, column=1, sticky="ew", padx=(8, 0))
        ttk.Checkbutton(g, text="Включать бета-версии", variable=self.upd_pre_var).grid(
            row=1, column=0, columnspan=2, sticky="w", pady=(6, 0))
        g.columnconfigure(1, weight=1)

        g = ttk.LabelFrame(tab, text="Discord", padding=10)
        g.pack(fill="x", pady=(10, 0))
        for i, (label, var) in enumerate((("Client ID", self.disc_id_var), ("Верхняя строка", self.disc_det_var),
                                          ("Нижняя строка", self.disc_st_var))):
            ttk.Label(g, text=label).grid(row=i, column=0, sticky="w", pady=2)
            ttk.Entry(g, textvariable=var, width=34).grid(row=i, column=1, sticky="ew", padx=(8, 0), pady=2)
        ttk.Checkbutton(g, text="Кнопки «Скачать» и «GitHub» в профиле", variable=self.disc_btn_var).grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(g, style="Hint.TLabel", wraplength=520, justify="left",
                  text="Подстановки: {mode} режим, {stage} стадия, {round} раунд, {runs} всего раундов, "
                       "{wins} победы, {losses} поражения.").grid(row=4, column=0, columnspan=2, sticky="w", pady=(4, 0))
        ttk.Label(g, textvariable=self.disc_status_var, style="Hint.TLabel").grid(row=5, column=0, columnspan=2, sticky="w")
        g.columnconfigure(1, weight=1)
        brow = ttk.Frame(tab)
        brow.pack(fill="x", pady=(8, 0))
        ttk.Button(brow, text="Применить", command=self.save_dpp).pack(side="left")
        ttk.Button(brow, text="Сбросить к стандартным", command=self.reset_dpp).pack(side="left", padx=6)
        ttk.Button(brow, text="Проверить обновления", command=lambda: self.check_updates(True)).pack(side="left")

        g = ttk.LabelFrame(tab, text="Свои режимы Lite", padding=10)
        g.pack(fill="x", pady=(10, 0))
        ttk.Button(g, text="Добавить режим…", command=self.add_mode_dialog).pack(anchor="w")
        ttk.Label(g, style="Hint.TLabel", wraplength=520, justify="left",
                  text="Режим = готовый сценарий из папки scenarios. Удалить режим: правый клик по его карточке в Lite.").pack(
            anchor="w", pady=(4, 0))

        g = ttk.LabelFrame(tab, text="Редактор JSON (настройки и сценарии)", padding=10)
        g.pack(fill="x", pady=(10, 0))
        self.json_combo = ttk.Combobox(g, state="readonly", width=30)
        self.json_combo.pack(anchor="w")
        self.json_combo["values"] = ["settings.json"] + [n + ".json" for n in list_files(SCEN_DIR, ".json")]
        self.json_text = tk.Text(g, height=16, wrap="none", bg=PAL["card2"], fg=PAL["text"], insertbackground=PAL["text"],
                                 font=("Consolas", 9), relief="flat")
        self.json_text.pack(fill="x", pady=6)
        r = ttk.Frame(g)
        r.pack(anchor="w")
        ttk.Button(r, text="Загрузить", command=self.json_load).pack(side="left")
        ttk.Button(r, text="Сохранить", command=self.json_save).pack(side="left", padx=6)

        ttk.Button(tab, text="Выключить Dev-Mode++", command=self.dpp_off).pack(anchor="w", pady=(12, 0))
        return sf

    def save_dpp(self):
        S = self.settings
        repo = self.upd_repo_var.get().strip()
        S["update_repo"] = "" if repo == UPDATE_REPO else repo
        S["update_prerelease"] = bool(self.upd_pre_var.get())
        cid = self.disc_id_var.get().strip()
        S["discord_client_id"] = "" if cid == DISCORD_CLIENT_ID else cid
        S["discord_details"] = "" if self.disc_det_var.get().strip() == DEFAULT_DETAILS else self.disc_det_var.get().strip()
        S["discord_state"] = "" if self.disc_st_var.get().strip() == DEFAULT_STATE else self.disc_st_var.get().strip()
        S["discord_buttons"] = bool(self.disc_btn_var.get())
        self.save_all()
        discord_apply(self.settings)
        log("Dev++: настройки обновлений и Discord применены")

    def reset_dpp(self):
        for k in ("update_repo", "update_prerelease", "discord_client_id", "discord_details", "discord_state", "discord_buttons"):
            self.settings.pop(k, None)
        old = load_settings()
        for k in ("update_repo", "update_prerelease", "discord_client_id", "discord_details", "discord_state", "discord_buttons"):
            old.pop(k, None)
        save_settings(old)
        self.upd_repo_var.set(UPDATE_REPO)
        self.upd_pre_var.set(True)
        self.disc_id_var.set(DISCORD_CLIENT_ID)
        self.disc_det_var.set(DEFAULT_DETAILS)
        self.disc_st_var.set(DEFAULT_STATE)
        self.disc_btn_var.set(True)
        discord_apply(self.settings)
        log("Dev++: возвращены стандартные значения")

    def _json_path(self):
        name = self.json_combo.get()
        if not name:
            return None
        return SETTINGS_PATH if name == "settings.json" else os.path.join(SCEN_DIR, name)

    def json_load(self):
        p = self._json_path()
        if not p:
            return
        try:
            with open(p, encoding="utf-8") as f:
                txt = f.read()
        except OSError as e:
            return messagebox.showerror(APP_NAME, str(e), parent=self)
        self.json_text.delete("1.0", "end")
        self.json_text.insert("1.0", txt)

    def json_save(self):
        p = self._json_path()
        if not p:
            return
        txt = self.json_text.get("1.0", "end")
        try:
            data = json.loads(txt)
        except ValueError as e:
            return messagebox.showerror(APP_NAME, f"Это не JSON: {e}", parent=self)
        if not isinstance(data, dict):
            return messagebox.showerror(APP_NAME, "Должен быть объект { ... }", parent=self)
        import shutil
        bk = os.path.join(RUNTIME_DIR, "backup", "json-" + time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(bk, exist_ok=True)
        if os.path.exists(p):
            shutil.copy2(p, bk)
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, ensure_ascii=False)
        if p == SETTINGS_PATH:
            self.settings = load_settings()
            discord_apply(self.settings)
        log(f"Сохранено: {os.path.basename(p)} (копия: {bk})")

    def add_mode_dialog(self):
        win = tk.Toplevel(self)
        win.title("Новый режим")
        win.configure(bg=PAL["panel"])
        win.transient(self)
        win.geometry(f"{px(440)}x{px(330)}")
        pad = dict(padx=px(16))
        name, sub = tk.StringVar(), tk.StringVar()
        tk.Label(win, text="Название режима", bg=PAL["panel"], fg=PAL["dim"], font=font(9)).pack(anchor="w", pady=(px(14), 2), **pad)
        ttk.Entry(win, textvariable=name).pack(fill="x", **pad)
        tk.Label(win, text="Описание (необязательно)", bg=PAL["panel"], fg=PAL["dim"], font=font(9)).pack(anchor="w", pady=(px(10), 2), **pad)
        ttk.Entry(win, textvariable=sub).pack(fill="x", **pad)
        tk.Label(win, text="Сценарий (конфиг)", bg=PAL["panel"], fg=PAL["dim"], font=font(9)).pack(anchor="w", pady=(px(10), 2), **pad)
        combo = ttk.Combobox(win, state="readonly", values=list_files(SCEN_DIR, ".json"))
        combo.pack(fill="x", **pad)

        def import_scen():
            path = filedialog.askopenfilename(parent=win, title="Сценарий",
                                              filetypes=[("Сценарий или .astral", "*.json *" + ASTRAL_EXT)])
            if not path:
                return
            try:
                if path.lower().endswith(ASTRAL_EXT):
                    astral_import(path, apply_settings=False)
                else:
                    with open(path, encoding="utf-8-sig") as f:
                        sc = json.load(f)
                    if not isinstance(sc, dict) or not isinstance(sc.get("steps", []), list):
                        raise MacroError("В файле не сценарий")
                    pu = sc.get("place_url", "")
                    if pu and not _PLACE_RE.match(str(pu).strip()):
                        sc["place_url"] = ""
                    save_scenario(safe_name(os.path.splitext(os.path.basename(path))[0]), sc)
            except (MacroError, OSError, ValueError) as e:
                return messagebox.showerror(APP_NAME, f"Не получилось: {e}", parent=win)
            combo["values"] = list_files(SCEN_DIR, ".json")

        def add():
            t, sc = name.get().strip(), combo.get()
            if not t or not sc:
                return messagebox.showinfo(APP_NAME, "Укажи название и выбери сценарий.", parent=win)
            ids = {m["id"] for m in self.settings.get("custom_modes", [])}
            mid, k = safe_name(t).lower()[:24] or "mode", 2
            base = mid
            while mid in ids:
                mid, k = f"{base}-{k}", k + 1
            self.settings.setdefault("custom_modes", []).append({"id": mid, "title": t[:30], "sub": sub.get().strip()[:60], "scenario": sc})
            self.save_all()
            self.rebuild_other()
            win.destroy()
            log(f"Добавлен режим «{t}» (сценарий {sc})")

        row = tk.Frame(win, bg=PAL["panel"])
        row.pack(fill="x", pady=px(16), **pad)
        GButton(row, "Импорт сценария…", import_scen, style="ghost", height=32, size=9, bg=PAL["panel"]).pack(side="left")
        GButton(row, "Добавить", add, style="primary", height=32, size=9, bg=PAL["panel"]).pack(side="right")

    def del_mode(self, mid):
        if not self.dpp():
            return
        m = next((x for x in self.settings.get("custom_modes", []) if x["id"] == mid), None)
        if m and messagebox.askyesno(APP_NAME, f"Удалить режим «{m['title']}»? Сам сценарий останется.", parent=self):
            self.settings["custom_modes"] = [x for x in self.settings["custom_modes"] if x["id"] != mid]
            if self.lite_key == "c:" + mid:
                self.lite_key = "summer"
            self.save_all()
            self.rebuild_other()
            self.lite_sync()

    def check_updates(self, manual=False):
        if not manual:
            if not self.settings.get("auto_update", True) or not update_repo():
                return
            if time.time() - float(self.settings.get("last_update_check", 0)) < 6 * 3600:
                return

        def job():
            info, err = None, ""
            try:
                info = check_update()
            except MacroError as e:
                err = str(e)
            ui_queue.put(lambda: self.on_update_result(info, err, manual))

        if manual:
            log("Проверяю обновления...")
        threading.Thread(target=job, daemon=True).start()

    def on_update_result(self, info, err, manual):
        if not err:
            self.settings["last_update_check"] = time.time()
            self.save_all()
        if err:
            log(err)
            if manual:
                messagebox.showwarning(APP_NAME, err, parent=self)
        elif not info:
            if manual:
                messagebox.showinfo(APP_NAME, f"У тебя последняя версия ({APP_VERSION}).", parent=self)
        else:
            notes = ("\n\n" + info["notes"][:600]) if info["notes"] else ""
            if messagebox.askyesno(APP_NAME, f"Доступна версия {info['version']} (у тебя {APP_VERSION}).{notes}\n\n"
                                   "Установить сейчас? Программа перезапустится. Твои настройки, макросы и "
                                   "сценарии сохранятся.", parent=self):
                self.install_update(info)

    def install_update(self, info):
        if self.busy:
            return messagebox.showinfo(APP_NAME, "Сначала останови макрос (F10).")

        def job():
            err = ""
            try:
                download_and_apply(info)
            except Exception as e:
                err = str(e) or repr(e)
            ui_queue.put(lambda: self.after_update(err))

        threading.Thread(target=job, daemon=True).start()

    def after_update(self, err):
        if err:
            log(f"Обновление не удалось: {err}")
            return messagebox.showerror(APP_NAME, f"Обновление не удалось:\n{err}", parent=self)
        import subprocess
        messagebox.showinfo(APP_NAME, "Обновление установлено. Перезапускаю Astral Macro.", parent=self)
        try:
            subprocess.Popen([sys.executable, os.path.join(BASE_DIR, "AstralMacro.pyw")], cwd=BASE_DIR)
        except OSError as e:
            messagebox.showwarning(APP_NAME, f"Не удалось перезапустить: {e}\nЗапусти программу вручную.")
        self.on_close()

    def on_close(self):
        self.save_all()
        STOP.set()
        RPC.configure(False, "")
        self.destroy()

    # ---- Lite ----
    def build_lite(self):
        f, pad, bg, card = self.lite, px(22), PAL["bg"], PAL["card"]
        tk.Label(f, text="ВЫБЕРИ РЕЖИМ", bg=bg, fg=PAL["mute"], font=font(8, "bold")).pack(
            anchor="w", padx=pad, pady=(px(18), px(8)))
        row = tk.Frame(f, bg=bg)
        row.pack(fill="x", padx=pad)
        self.t_cards = row
        row.columnconfigure(0, weight=1, uniform="m")
        row.columnconfigure(1, weight=1, uniform="m")
        self.mode_cards = {}
        for i, (key, title, sub, glyph, accent) in enumerate(LITE_MODES):
            c = ModeCard(row, key, title, sub, glyph, accent, self.lite_pick, bg=bg)
            c.grid(row=0, column=i, sticky="ew", padx=(0, px(6)) if i == 0 else (px(6), 0))
            self.mode_cards[key] = c
        self.other_box = tk.Frame(f, bg=bg)
        self.other_box.pack(fill="x", padx=pad, pady=(px(8), 0))
        self.t_team = tk.Frame(f, bg=card, highlightbackground=PAL["line"], highlightthickness=1)
        self.t_team.pack(fill="x", padx=pad, pady=(px(10), 0))
        tk.Label(self.t_team, text="Стандартная команда (слоты 1-2-3)", bg=card, fg=PAL["text"],
                 font=font(9, "bold")).pack(anchor="w", padx=px(14), pady=(px(8), 0))
        tk.Label(self.t_team, text="   ·   ".join(f"{n}  {name}" for n, name, _ in STANDARD_TEAM), bg=card,
                 fg=PAL["dim"], font=font(8)).pack(anchor="w", padx=px(14), pady=(0, px(8)))
        self.rebuild_other()

        tk.Label(f, text="НАСТРОЙКИ", bg=bg, fg=PAL["mute"], font=font(8, "bold")).pack(
            anchor="w", padx=pad, pady=(px(18), px(8)))
        box = tk.Frame(f, bg=card, highlightbackground=PAL["line"], highlightthickness=1)
        box.pack(fill="x", padx=pad)
        self.t_box = box
        self.setting_row(box, "Раундов", "Сколько раундов подряд сыграть",
                         lambda p: Stepper(p, self.lite_runs, 1, 9999, bg=card), first=True)
        self.setting_row(box, "Клавиша прокачки", "Бинд улучшения юнита в твоей игре (по умолчанию R)",
                         lambda p: tk.Entry(p, textvariable=self.lite_upkey, width=5, justify="center", bd=0,
                                            relief="flat", bg=PAL["card2"], fg=PAL["text"],
                                            insertbackground=PAL["text"], font=font(12, "bold"),
                                            highlightthickness=1, highlightbackground=PAL["line"],
                                            highlightcolor=PAL["violet"]))
        self.row_night = self.setting_row(box, "Играть ночью", "Если ночь Mist Village активна",
                                          lambda p: Toggle(p, self.lite_night, bg=card))
        self.row_join = self.setting_row(box, "Заходить в игру сам", "При старте и после каждого раунда",
                                         lambda p: Toggle(p, self.lite_join, command=self.lite_sync, bg=card))
        self.row_reconnect = self.setting_row(box, "Переподключаться при вылете",
                                              "Кикнуло или пропал интернет - вернусь в игру и повторю раунд",
                                              lambda p: Toggle(p, self.lite_reconnect, bg=card))
        self.setting_row(box, "Активность в Discord", "Показывать в профиле, что ты играешь (режим и раунд)",
                         lambda p: Toggle(p, self.lite_discord, command=self.on_discord_cfg, bg=card))
        self.setting_row(box, "Автообновления", "Проверять новую версию на GitHub при запуске",
                         lambda p: Toggle(p, self.lite_autoupd, command=self.on_updates_cfg, bg=card))
        self.row_link = tk.Frame(box, bg=card)
        self.link_entry = tk.Entry(self.row_link, textvariable=self.lite_link, bd=0, relief="flat", bg=PAL["card2"],
                                   fg=PAL["text"], insertbackground=PAL["text"], font=font(10),
                                   highlightthickness=1, highlightbackground=PAL["line"],
                                   highlightcolor=PAL["violet"])
        self.link_entry.pack(fill="x", ipady=px(7))
        tk.Label(self.row_link, text="Вставь ссылку на игру (roblox.com/games/...)", bg=card, fg=PAL["mute"],
                 font=font(8)).pack(anchor="w", pady=(px(4), 0))

        crow = tk.Frame(f, bg=bg)
        crow.pack(fill="x", padx=pad, pady=(px(14), 0))
        self.t_conf = crow
        for i in range(3):
            crow.columnconfigure(i, weight=1, uniform="c")
        for i, (t, fn) in enumerate((("⬇  Импорт .astral", self.import_astral),
                                     ("⬆  Экспорт .astral", self.export_astral),
                                     ("📖  Настройки игры", self.show_guide))):
            GButton(crow, t, fn, style="ghost", height=32, size=9, bg=bg).grid(
                row=0, column=i, sticky="ew", padx=(0 if i == 0 else px(4), 0 if i == 2 else px(4)))

        self.start_btn = GButton(f, "▶   ЗАПУСТИТЬ", self.lite_start, style="primary", height=54, size=13,
                                 radius=16, bg=bg)
        self.start_btn.pack(fill="x", padx=pad, pady=(px(20), px(10)))
        self.run_buttons.append(self.start_btn)
        srow = tk.Frame(f, bg=bg)
        srow.pack(fill="x", padx=pad)
        pill = Pill(srow, bg=bg)
        pill.pack(side="left")
        self.pills.append(pill)
        self.t_stop = GButton(srow, "■  Стоп  (F10)", STOP.set, style="danger", height=30, size=9, bg=bg)
        self.t_stop.pack(side="right")
        self.lite_log = make_log(f, height=4)
        self.lite_log.pack(fill="both", expand=True, padx=pad, pady=(px(12), px(8)))
        links = tk.Frame(f, bg=bg)
        links.pack(pady=(0, px(2)))
        for t, fn in (("Обучение", self.start_tour), ("Проверить обновления", lambda: self.check_updates(True))):
            lb = tk.Label(links, text=t, bg=bg, fg=PAL["violet_hi"], font=font(9, "bold"), cursor="hand2")
            lb.pack(side="left", padx=px(10))
            lb.bind("<Button-1>", lambda e, fn=fn: fn())
        tk.Label(f, text=f"F1 окно 800×600   ·   F10 стоп   ·   {APP_NAME} v{APP_VERSION}   ·   бесплатно",
                 bg=bg, fg=PAL["mute"], font=font(8)).pack(pady=(0, px(10)))
        self.lite_pick(self.lite_key)
        self.lite_sync()

    def setting_row(self, parent, title, desc, make, first=False):
        card = PAL["card"]
        wrap = tk.Frame(parent, bg=card)
        wrap.pack(fill="x")
        if not first:
            tk.Frame(wrap, bg=PAL["line"], height=1).pack(fill="x", padx=px(16))
        r = tk.Frame(wrap, bg=card)
        r.pack(fill="x", padx=px(16), pady=px(8))
        left = tk.Frame(r, bg=card)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=title, bg=card, fg=PAL["text"], font=font(10, "bold"), anchor="w").pack(anchor="w")
        tk.Label(left, text=desc, bg=card, fg=PAL["dim"], font=font(8), anchor="w").pack(anchor="w")
        make(r).pack(side="right")
        return wrap

    def dpp(self):
        return bool(self.settings.get("dpp"))

    def scen_for(self, key):
        if key in LITE_SCEN:
            return LITE_SCEN[key]
        return next((m["scenario"] for m in self.settings.get("custom_modes", []) if "c:" + m["id"] == key), "")

    def mode_title(self, key):
        for k, t, *_ in LITE_MODES:
            if k == key:
                return t
        return next((m["title"] for m in self.settings.get("custom_modes", []) if "c:" + m["id"] == key), key)

    def mark_selected(self):
        for k, c in self.mode_cards.items():
            c.select(k == self.lite_key)

    def rebuild_other(self):
        """Карточка «Другое…» и свои режимы. В Dev-Mode++ у «Другое…» есть кнопка + для добавления конфига."""
        for w in self.other_box.winfo_children():
            w.destroy()
        for k in [k for k in self.mode_cards if k == "other" or k.startswith("c:")]:
            self.mode_cards.pop(k)
        bg, dpp = PAL["bg"], self.dpp()
        c = SlimCard(self.other_box, "other", "Другое…", "Свои конфиги: нажми + справа" if dpp else "Работа в процессе",
                     "…", "violet", self.lite_pick, plus=dpp, on_plus=self.add_mode_dialog, bg=bg)
        c.pack(fill="x")
        self.mode_cards["other"] = c
        for m in self.settings.get("custom_modes", []):
            c = SlimCard(self.other_box, "c:" + m["id"], m["title"], m.get("sub") or m["scenario"], "✦", "pink",
                         self.lite_pick, bg=bg)
            c.pack(fill="x", pady=(px(6), 0))
            c.bind("<Button-3>", lambda e, mid=m["id"]: self.del_mode(mid))
            self.mode_cards["c:" + m["id"]] = c
        ok_keys = set(LITE_SCEN) | {"c:" + m["id"] for m in self.settings.get("custom_modes", [])}
        if self.lite_key not in ok_keys:
            self.lite_key = "summer"
        self.mark_selected()

    def lite_pick(self, key):
        if key == "other":
            if self.dpp():
                return self.add_mode_dialog()
            return messagebox.showinfo(APP_NAME, "Свои режимы: работа в процессе. Скоро!", parent=self)
        self.lite_key = key
        self.mark_selected()
        self.lite_sync()

    def lite_sync(self):
        """Показать/спрятать зависимые настройки (ночь - только для Mist, ссылка - если включён вход)."""
        self.row_night.pack_forget()
        self.row_link.pack_forget()
        if self.lite_key == "mist":
            self.row_night.pack(fill="x", before=self.row_join)
        if self.lite_join.get():
            self.row_link.pack(fill="x", padx=px(16), pady=(0, px(12)), after=self.row_join)
            self.row_reconnect.pack_forget()
            self.row_reconnect.pack(fill="x", after=self.row_link)
        else:
            self.row_reconnect.pack_forget()
            self.row_reconnect.pack(fill="x", after=self.row_join)

    def lite_start(self):
        if self.busy:
            return
        name = self.scen_for(self.lite_key)
        try:
            sc = load_scenario(name)
        except (OSError, ValueError) as e:
            return messagebox.showerror(APP_NAME, f"Не открывается сценарий {name}: {e}")
        try:
            runs = max(1, int(float(self.lite_runs.get())))
        except ValueError:
            runs = 1
        self.lite_runs.set(str(runs))
        sc["play_night"] = bool(self.lite_night.get()) and self.lite_key == "mist"
        sc["upgrade_key"] = self.lite_upkey.get().strip() or "R"
        link = self.lite_link.get().strip()
        if self.lite_join.get():
            sc["place_url"] = link or GAME_URL
            sc["join_on_start"] = True
            sc["rejoin_each_round"] = True
        else:
            sc["join_on_start"] = False
            sc["rejoin_each_round"] = False
        sc["reconnect"] = dict(sc.get("reconnect") or {}, enabled=bool(self.lite_reconnect.get()))
        sc["presence_label"] = self.mode_title(self.lite_key)
        self.save_all()
        log(f"Режим: {self.mode_title(self.lite_key)}, раундов: {runs}")
        self.run_bg(run_scenario, sc, runs)

    # ---- Dev ----
    def build_dev(self):
        f, pad = self.dev, px(18)
        f.columnconfigure(0, weight=3)
        f.columnconfigure(1, weight=2, minsize=px(340))
        f.rowconfigure(0, weight=1)
        tabs = ttk.Notebook(f)
        self.dev_tabs = tabs
        tabs.grid(row=0, column=0, sticky="nsew", padx=(pad, px(8)), pady=pad)
        self.build_play_tab(tabs)
        self.build_scen_tab(tabs)
        self.build_dev_tab(tabs)
        self.build_settings_tab(tabs)
        right = tk.Frame(f, bg=PAL["bg"])
        right.grid(row=0, column=1, sticky="nsew", padx=(px(8), pad), pady=pad)
        GButton(right, "✦   Редактор карт", lambda: open_map_editor(self), style="primary", height=42,
                size=11, radius=12, bg=PAL["bg"]).pack(fill="x")
        srow = tk.Frame(right, bg=PAL["bg"])
        srow.pack(fill="x", pady=px(12))
        pill = Pill(srow, bg=PAL["bg"])
        pill.pack(side="left")
        self.pills.append(pill)
        GButton(srow, "■  Стоп  (F10)", STOP.set, style="danger", height=30, size=9, bg=PAL["bg"]).pack(side="right")
        self.dev_log = make_log(right, height=10)
        self.dev_log.pack(fill="both", expand=True)

    def build_play_tab(self, tabs):
        tab = ttk.Frame(tabs, padding=14)
        tabs.add(tab, text="Макросы")
        top = ttk.Frame(tab)
        top.pack(fill="x")
        ttk.Label(top, text="Поиск", style="Dim.TLabel").pack(side="left")
        self.macro_filter = tk.StringVar()
        ttk.Entry(top, textvariable=self.macro_filter).pack(side="left", fill="x", expand=True, padx=(10, 0))
        self.macro_filter.trace_add("write", lambda *a: self.fill_macros())
        self.macro_tree = ttk.Treeview(tab, columns=("name", "folder"), show="headings", selectmode="browse")
        self.macro_tree.heading("name", text="Макрос")
        self.macro_tree.heading("folder", text="Папка")
        self.macro_tree.column("name", width=260)
        self.macro_tree.column("folder", width=90, anchor="center")
        self.macro_tree.pack(fill="both", expand=True, pady=12)
        row = ttk.Frame(tab)
        row.pack(fill="x")
        ttk.Label(row, text="Скорость", style="Dim.TLabel").pack(side="left")
        self.speed_var = tk.StringVar(value="1.0")
        ttk.Spinbox(row, from_=0.25, to=4.0, increment=0.25, width=5, textvariable=self.speed_var).pack(
            side="left", padx=(6, 16))
        ttk.Label(row, text="Повторов", style="Dim.TLabel").pack(side="left")
        self.repeat_var = tk.StringVar(value="1")
        ttk.Spinbox(row, from_=1, to=9999, width=6, textvariable=self.repeat_var).pack(side="left", padx=6)
        row2 = tk.Frame(tab, bg=PAL["panel"])
        row2.pack(fill="x", pady=(12, 0))
        self.play_btn = GButton(row2, "▶  Воспроизвести  (F10 - стоп)", self.on_play, style="primary", height=38,
                                bg=PAL["panel"])
        self.play_btn.pack(side="left", fill="x", expand=True)
        self.run_buttons.append(self.play_btn)
        GButton(row2, "Удалить", self.on_delete, style="danger", height=38, bg=PAL["panel"]).pack(
            side="left", padx=(8, 0))
        ttk.Label(tab, style="Hint.TLabel", wraplength=520,
                  text="Папки макросов: lobby (путь до лобби), routes (маршруты по картам), custom (твои записи).").pack(
            anchor="w", pady=(10, 0))

    def field(self, parent, row, label, key, combo=False, width=30):
        ttk.Label(parent, text=label, style="Dim.TLabel").grid(row=row, column=0, sticky="w", pady=3)
        if combo:
            w = ttk.Combobox(parent, textvariable=self.sv[key], width=width)
            setattr(self, f"combo_{key}", w)
        else:
            w = ttk.Entry(parent, textvariable=self.sv[key], width=width + 3)
        w.grid(row=row, column=1, sticky="ew", padx=(12, 0), pady=3)
        parent.columnconfigure(1, weight=1)

    def build_scen_tab(self, tabs):
        sf = ScrollFrame(tabs)
        tabs.add(sf, text="Сценарии")
        tab = sf.inner
        top = ttk.Frame(tab)
        top.pack(fill="x")
        self.scen_combo = ttk.Combobox(top, state="readonly", width=22)
        self.scen_combo.pack(side="left")
        for t, fn in (("Открыть", self.scen_open), ("Новый", self.scen_new),
                      ("Сохранить", self.scen_save), ("Удалить", self.scen_delete)):
            ttk.Button(top, text=t, command=fn).pack(side="left", padx=(6, 0))

        self.sv = {k: tk.StringVar() for k in
                   ("place_url", "pre_macro", "post_macro", "route_macro", "upgrade_key",
                    "start_wait", "run_seconds", "run_timeout", "end_templates", "reset_macro",
                    "after_templates", "captcha_detect", "load_wait", "spawn_wait", "captcha_confirm",
                    "slot_keys", "upgrade_method")}
        self.bv = {"camera": tk.BooleanVar(value=False), "reset": tk.BooleanVar(value=False),
                   "captcha_after": tk.BooleanVar(value=False),
                   "play_night": tk.BooleanVar(value=False), "join": tk.BooleanVar(value=False),
                   "rejoin": tk.BooleanVar(value=False), "reconnect": tk.BooleanVar(value=True)}

        g1 = ttk.LabelFrame(tab, text="Макросы и маршруты", padding=10)
        g1.pack(fill="x", pady=(12, 0))
        for i, (label, key) in enumerate((("Лобби → режим", "pre_macro"),
                                          ("Маршрут по карте", "route_macro"),
                                          ("Возврат на спавн (иначе Esc-R-Enter)", "reset_macro"),
                                          ("Макрос после раунда", "post_macro"))):
            self.field(g1, i, label, key, combo=True)
        g2 = ttk.LabelFrame(tab, text="Тайминги", padding=10)
        g2.pack(fill="x", pady=(10, 0))
        for i, (label, key) in enumerate((("Пауза перед расстановкой, с", "start_wait"),
                                          ("Ждать раунд без картинок, с", "run_seconds"),
                                          ("Таймаут раунда, с", "run_timeout"),
                                          ("Ждать загрузку игры, с", "load_wait"),
                                          ("Пауза после сброса на спавн, с", "spawn_wait"))):
            self.field(g2, i, label, key)
        gb = ttk.LabelFrame(tab, text="Бинды", padding=10)
        gb.pack(fill="x", pady=(10, 0))
        self.field(gb, 0, "Клавиша прокачки (R, T, F...)", "upgrade_key")
        self.field(gb, 1, "Клавиши слотов юнитов 1-6", "slot_keys")
        self.field(gb, 2, "Прокачка: key (бинд) / click (кнопка)", "upgrade_method", combo=True)
        self.combo_upgrade_method["values"] = ("key", "click")
        ttk.Label(gb, style="Hint.TLabel", text="Слоты по умолчанию: 1,2,3,4,5,6. Горячие клавиши макроса (F1-F10) не меняются.").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(4, 0))
        g3 = ttk.LabelFrame(tab, text="Картинки и капча", padding=10)
        g3.pack(fill="x", pady=(10, 0))
        for i, (label, key) in enumerate((("Конец раунда (через запятую)", "end_templates"),
                                          ("Кнопки после раунда", "after_templates"),
                                          ("Картинка-признак капчи", "captcha_detect"),
                                          ("Подтверждение капчи: x, y", "captcha_confirm"))):
            self.field(g3, i, label, key)
        g4 = ttk.LabelFrame(tab, text="Игра и опции", padding=10)
        g4.pack(fill="x", pady=(10, 0))
        self.field(g4, 0, "Ссылка на игру", "place_url")
        for text, key in (("Камера: вид сверху перед раундом", "camera"),
                          ("Сброс на спавн перед маршрутом", "reset"),
                          ("Капча сразу после маршрута лобби (ввод + подтверждение)", "captcha_after"),
                          ("Заходить в игру по ссылке при старте", "join"),
                          ("Перезаходить на сервер после каждого раунда", "rejoin"),
                          ("Переподключаться при вылете / обрыве интернета", "reconnect"),
                          ("Играть ночь, если активна (выкл - только день)", "play_night")):
            ttk.Checkbutton(g4, text=text, variable=self.bv[key]).grid(
                column=0, columnspan=2, sticky="w", pady=2, row=g4.grid_size()[1])

        g5 = ttk.LabelFrame(tab, text="Шаги расстановки", padding=10)
        g5.pack(fill="x", pady=(10, 0))
        cols = ("n", "label", "slot", "x", "y", "up", "wait")
        self.tree = ttk.Treeview(g5, columns=cols, show="headings", height=7)
        for c, t, w in (("n", "#", 28), ("label", "Имя", 110), ("slot", "Слот", 42),
                        ("x", "x", 45), ("y", "y", 45), ("up", "Апгр.", 50), ("wait", "Пауза", 50)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="center")
        self.tree.pack(fill="x", pady=(0, 6))
        self.tree.bind("<Double-1>", self.step_edit)
        row = ttk.Frame(g5)
        row.pack(fill="x")
        ttk.Label(row, text="Слот для F2", style="Dim.TLabel").pack(side="left")
        self.slot_var = tk.StringVar(value="1")
        ttk.Spinbox(row, from_=1, to=9, width=3, textvariable=self.slot_var).pack(side="left", padx=4)
        self.act_var = tk.StringVar(value="place")
        ttk.Combobox(row, textvariable=self.act_var, values=("place", "upgrade"), width=8,
                     state="readonly").pack(side="left")
        self.level_var = tk.StringVar(value="MAX")
        ttk.Entry(row, textvariable=self.level_var, width=5).pack(side="left", padx=4)
        ttk.Button(row, text="Шаг (F2)", command=self.add_step_here).pack(side="left", padx=4)
        ttk.Button(row, text="▲", width=3, command=lambda: self.step_move(-1)).pack(side="left")
        ttk.Button(row, text="▼", width=3, command=lambda: self.step_move(1)).pack(side="left", padx=(4, 0))
        ttk.Button(row, text="Убрать", command=self.step_del).pack(side="left", padx=4)
        ttk.Label(g5, text="Двойной клик по строке - изменить слот / апгрейды / паузу / имя",
                  style="Hint.TLabel").pack(anchor="w", pady=(6, 0))

        row2 = tk.Frame(tab, bg=PAL["panel"])
        row2.pack(fill="x", pady=(14, 4))
        ttk.Label(row2, text="Раундов", style="Dim.TLabel").pack(side="left")
        self.runs_var = tk.StringVar(value="1")
        ttk.Spinbox(row2, from_=1, to=9999, width=6, textvariable=self.runs_var).pack(side="left", padx=8)
        self.run_btn = GButton(row2, "▶  Запустить сценарий  (F10 - стоп)", self.on_run_scen,
                               style="primary", height=38, bg=PAL["panel"])
        self.run_btn.pack(side="left", fill="x", expand=True)
        self.run_buttons.append(self.run_btn)

    def build_dev_tab(self, tabs):
        sf = ScrollFrame(tabs)
        tabs.add(sf, text="Инструменты")
        tab = sf.inner
        self.coords_var = tk.StringVar(value="Курсор: -")
        ttk.Label(tab, textvariable=self.coords_var, font=("Consolas", 12), foreground=PAL["cyan"]).pack(anchor="w")
        ttk.Label(tab, text="Позиция курсора в окне Roblox: пиксели и доли", style="Hint.TLabel").pack(
            anchor="w", pady=(0, 10))

        g = ttk.LabelFrame(tab, text="Запись макроса", padding=10)
        g.pack(fill="x")
        ttk.Label(g, text="Название нового макроса", style="Dim.TLabel").pack(anchor="w")
        self.name_var = tk.StringVar(value="macro1")
        ttk.Entry(g, textvariable=self.name_var).pack(fill="x", pady=(2, 6))
        drow = ttk.Frame(g)
        drow.pack(fill="x", pady=(0, 6))
        ttk.Label(drow, text="Защита от дребезга мыши, мс", style="Dim.TLabel").pack(side="left")
        self.debounce_var = tk.StringVar(value=str(DEFAULT_DEBOUNCE_MS))
        ttk.Spinbox(drow, from_=0, to=300, increment=10, width=5, textvariable=self.debounce_var).pack(
            side="left", padx=8)
        row = tk.Frame(g, bg=PAL["panel"])
        row.pack(fill="x")
        self.rec_btn = GButton(row, "●  Запись  (потом F8 в игре)", self.on_record, style="primary",
                               height=36, bg=PAL["panel"])
        self.rec_btn.pack(side="left", fill="x", expand=True)
        self.run_buttons.append(self.rec_btn)
        GButton(row, "■  Стоп", STOP.set, style="danger", height=36, bg=PAL["panel"]).pack(side="left", padx=(8, 0))
        ttk.Label(g, style="Hint.TLabel", wraplength=520, justify="left",
                  text="Маршрут лобби → режим: встань на спавн, назови запись route_lobby, жми «Запись», "
                       "затем F8 в игре, пройди WASD и кликни по меню до начала матчмейкинга, снова F8. "
                       "Потом выбери этот макрос в сценарии.").pack(anchor="w", pady=(8, 0))

        g2 = ttk.LabelFrame(tab, text="Окно и камера", padding=10)
        g2.pack(fill="x", pady=(10, 0))
        ttk.Button(g2, text="Окно Roblox 800x600 по центру  (F1)",
                   command=lambda: self.run_bg(fit_window, lock=False)).pack(fill="x", pady=2)
        ttk.Button(g2, text="Скриншот окна игры  (F7)",
                   command=lambda: self.run_bg(save_shot, lock=False)).pack(fill="x", pady=2)
        ttk.Button(g2, text="Тест камеры: вид сверху (через 3 с)", command=self.on_test_camera).pack(fill="x", pady=2)

        box = ttk.LabelFrame(tab, text="Картинки и капча (нужен opencv)", padding=10)
        box.pack(fill="x", pady=(10, 0))
        r = ttk.Frame(box)
        r.pack(fill="x")
        ttk.Label(r, text="Имя шаблона", style="Dim.TLabel").pack(side="left")
        self.tpl_var = tk.StringVar(value="victory")
        ttk.Entry(r, textvariable=self.tpl_var, width=16).pack(side="left", padx=8)
        ttk.Button(r, text="Снять шаблон (F3 ×2)", command=self.pick_template).pack(side="left")
        r2 = ttk.Frame(box)
        r2.pack(fill="x", pady=(8, 0))
        ttk.Button(r2, text="Область капчи (F3 ×2)", command=self.pick_captcha).pack(side="left")
        ttk.Button(r2, text="Прочитать капчу (F6 вводит)", command=self.test_captcha).pack(side="left", padx=8)
        self.region_var = tk.StringVar(value="Область капчи: не задана")
        ttk.Label(box, textvariable=self.region_var, style="Hint.TLabel").pack(anchor="w", pady=(6, 0))

    def build_settings_tab(self, tabs):
        sf = ScrollFrame(tabs)
        tabs.add(sf, text="Настройки")
        tab = sf.inner
        g = ttk.LabelFrame(tab, text="Запуск", padding=10)
        g.pack(fill="x")
        self.startup_var = tk.StringVar(value=self.settings.get("mode", "lite"))
        for text, val in (("Открывать в режиме Lite", "lite"), ("Открывать в режиме Dev", "dev")):
            ttk.Radiobutton(g, text=text, value=val, variable=self.startup_var,
                            command=self.on_startup_mode).pack(anchor="w", pady=2)
        self.top_var = tk.BooleanVar(value=bool(self.settings.get("topmost", False)))
        ttk.Checkbutton(g, text="Окно Astral Macro всегда поверх", variable=self.top_var,
                        command=self.on_topmost).pack(anchor="w", pady=(6, 0))

        g1 = ttk.LabelFrame(tab, text="Конфиг .astral", padding=10)
        g1.pack(fill="x", pady=(10, 0))
        ttk.Button(g1, text="Импорт .astral", command=self.import_astral).pack(side="left")
        ttk.Button(g1, text="Экспорт .astral", command=self.export_astral).pack(side="left", padx=6)
        ttk.Button(g1, text="Настройки игры (памятка)", command=self.show_guide).pack(side="left")
        ttk.Label(tab, style="Hint.TLabel", justify="left",
                  text="В .astral сохраняются настройки Lite/Dev и все сценарии (расстановки, бинды, ссылка).\n"
                       "Перед импортом старые настройки копируются в .runtime/backup.").pack(anchor="w", pady=(4, 0))

        gu = ttk.LabelFrame(tab, text="Обновления и Discord", padding=10)
        gu.pack(fill="x", pady=(10, 0))
        ttk.Checkbutton(gu, text="Проверять обновления при запуске", variable=self.lite_autoupd,
                        command=self.on_updates_cfg).grid(row=0, column=0, columnspan=2, sticky="w")
        ttk.Checkbutton(gu, text="Активность в Discord", variable=self.lite_discord,
                        command=self.on_discord_cfg).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(gu, textvariable=self.disc_status_var, style="Hint.TLabel").grid(row=2, column=0, columnspan=2, sticky="w", pady=(4, 0))
        brow = ttk.Frame(gu)
        brow.grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Button(brow, text="Проверить обновления", command=lambda: self.check_updates(True)).pack(side="left")
        ttk.Button(brow, text="Пройти обучение", command=self.start_tour).pack(side="left", padx=6)

        g2 = ttk.LabelFrame(tab, text="Папки", padding=10)
        g2.pack(fill="x", pady=(10, 0))
        for i, (text, path) in enumerate((("Макросы", MACROS_DIR), ("Сценарии", SCEN_DIR),
                                          ("Шаблоны", TPL_DIR), ("Карты", MAPS_DIR),
                                          ("Скриншоты", SHOTS_DIR), ("Папка программы", BASE_DIR))):
            ttk.Button(g2, text=text, command=lambda p=path: self.open_folder(p)).grid(
                row=i // 3, column=i % 3, sticky="ew", padx=3, pady=3)
            g2.columnconfigure(i % 3, weight=1)

        g3 = ttk.LabelFrame(tab, text="Диагностика", padding=10)
        g3.pack(fill="x", pady=(10, 0))
        ttk.Button(g3, text="Проверить установку", command=lambda: self.run_bg(run_checks, lock=False)).pack(anchor="w")
        ttk.Label(g3, style="Hint.TLabel", text="Результат появится в журнале справа.").pack(anchor="w", pady=(6, 0))

        g4 = ttk.LabelFrame(tab, text="О программе", padding=10)
        g4.pack(fill="x", pady=(10, 0))
        self.ver_lbl = ttk.Label(g4, text=f"{APP_NAME} v{APP_VERSION}", font=font(12, "bold"))
        self.ver_lbl.pack(anchor="w")
        self.ver_lbl.bind("<Button-1>", self.ver_click)
        ttk.Label(g4, style="Dim.TLabel", justify="left",
                  text="Бесплатный макрос для Anime Adventures: удобный и красивый.\n"
                       "Lite - два режима в один клик, Dev - все функции и настройки.").pack(anchor="w", pady=(4, 0))

    def on_startup_mode(self):
        self.settings["mode"] = self.startup_var.get()
        self.save_all()

    def on_topmost(self):
        self.settings["topmost"] = bool(self.top_var.get())
        self.attributes("-topmost", self.settings["topmost"])
        self.save_all()

    def open_folder(self, path):
        os.makedirs(path, exist_ok=True)
        try:
            os.startfile(path)
        except Exception as e:
            log(f"Ошибка: не удалось открыть папку ({e})")

    # ---- служебное ----
    def fill_macros(self):
        q = self.macro_filter.get().strip().lower()
        self.macro_tree.delete(*self.macro_tree.get_children())
        for stem, path in sorted(walk_files(MACROS_DIR, ".json").items(), key=lambda kv: kv[0].lower()):
            folder = os.path.basename(os.path.dirname(path))
            if q and q not in stem.lower() and q not in folder.lower():
                continue
            self.macro_tree.insert("", "end", iid=stem, values=(stem, folder))

    def refresh(self):
        self.fill_macros()
        self.scen_combo["values"] = list_files(SCEN_DIR, ".json")
        macros = [""] + list_files(MACROS_DIR, ".json")
        for k in ("pre_macro", "post_macro", "route_macro", "reset_macro"):
            getattr(self, f"combo_{k}")["values"] = macros

    def pump(self):
        try:
            while True:
                line = log_queue.get_nowait()
                for box in (self.lite_log, self.dev_log):
                    log_append(box, line)
        except queue.Empty:
            pass
        try:
            while True:
                ui_queue.get_nowait()()
        except queue.Empty:
            pass
        try:
            self.disc_status_var.set("Discord: " + RPC.status)
        except Exception:
            pass
        self.after(100, self.pump)

    def update_coords(self):
        if self.mode == "dev":
            hwnd = user32.FindWindowW(None, WINDOW_TITLE)
            if hwnd:
                ox, oy, w, h = client_rect(hwnd)
                cx, cy = cursor_pos()
                px_, py_ = cx - ox, cy - oy
                if w and h and 0 <= px_ <= w and 0 <= py_ <= h:
                    self.coords_var.set(f"Курсор: {px_:4d},{py_:4d} px   {px_ / w:.3f}, {py_ / h:.3f}")
                else:
                    self.coords_var.set("Курсор: вне окна Roblox")
            else:
                self.coords_var.set("Окно Roblox не найдено")
        self.after(80, self.update_coords)

    def start_hotkeys(self):
        actions = {VK_F1: lambda: fit_window(),
                   VK_F2: lambda: ui_queue.put(self.add_step_here),
                   VK_F3: lambda: ui_queue.put(self.on_corner),
                   VK_F6: lambda: self.bg_captcha(),
                   VK_F7: lambda: save_shot()}

        def loop():
            was = {vk: False for vk in actions}
            while True:
                for vk, fn in actions.items():
                    down = is_down(vk)
                    if down and not was[vk]:
                        try:
                            fn()
                        except Exception as e:
                            log(f"Ошибка: {e}")
                    was[vk] = down
                time.sleep(0.03)
        threading.Thread(target=loop, daemon=True).start()

    def set_busy(self, flag):
        self.busy = flag
        for b in self.run_buttons:
            b.set_enabled(not flag)
        for p in self.pills:
            p.set("run" if flag else "idle")

    def run_bg(self, fn, *args, lock=True):
        if lock:
            if self.busy:
                return
            STOP.clear()
            self.set_busy(True)

        def worker():
            failed = False
            try:
                fn(*args)
            except KeyboardInterrupt:
                log("Остановлено.")
            except Exception as e:
                failed = True
                log(f"Ошибка: {e}")
            finally:
                if lock:
                    ui_queue.put(lambda: self.done(failed))
        threading.Thread(target=worker, daemon=True).start()

    def done(self, failed=False):
        self.set_busy(False)
        if failed:
            for p in self.pills:
                p.set("err")
        self.refresh()

    # ---- макросы ----
    def selected_macro(self):
        sel = self.macro_tree.selection()
        return sel[0] if sel else None

    def on_record(self):
        name = safe_name(self.name_var.get())
        if not self.name_var.get().strip():
            return messagebox.showwarning("Имя", "Введи название макроса")
        try:
            debounce = max(0, int(self.debounce_var.get()))
        except ValueError:
            debounce = DEFAULT_DEBOUNCE_MS
        self.run_bg(record, name, STOP, debounce)

    def on_play(self):
        name = self.selected_macro()
        if not name:
            return messagebox.showinfo("Макрос", "Выбери макрос в списке")
        try:
            speed = float(self.speed_var.get().replace(",", "."))
        except ValueError:
            speed = 1.0
        try:
            repeat = max(1, int(self.repeat_var.get()))
        except ValueError:
            repeat = 1
        self.run_bg(play, name, speed, repeat)

    def on_delete(self):
        name = self.selected_macro()
        if name and messagebox.askyesno("Удалить", f"Удалить макрос '{name}'?"):
            path = find_macro(name)
            if path:
                os.remove(path)
            self.refresh()

    # ---- сценарии ----
    def scen_to_form(self):
        s = self.scen
        for k in ("place_url", "pre_macro", "post_macro", "route_macro", "reset_macro", "upgrade_key",
                  "start_wait", "run_seconds", "run_timeout", "load_wait", "spawn_wait"):
            self.sv[k].set(str(s.get(k, "")))
        self.sv["slot_keys"].set(", ".join(s.get("slot_keys") or list("123456")))
        self.sv["upgrade_method"].set(s.get("upgrade_method", "key"))
        self.bv["camera"].set(bool(s.get("camera")) and s["camera"].get("enabled", True))
        self.bv["reset"].set(bool(s.get("reset_before_route")))
        cc = s["captcha"].get("confirm") or [302, 381]
        self.sv["captcha_confirm"].set(f"{cc[0]}, {cc[1]}")
        self.bv["captcha_after"].set(bool(s["captcha"].get("after_lobby")))
        self.bv["play_night"].set(bool(s.get("play_night")))
        self.bv["join"].set(bool(s.get("join_on_start")))
        self.bv["rejoin"].set(bool(s.get("rejoin_each_round")))
        self.bv["reconnect"].set(bool((s.get("reconnect") or {}).get("enabled", True)))
        self.sv["end_templates"].set(", ".join(s["end_templates"]))
        self.sv["after_templates"].set(", ".join(s["after_templates"]))
        self.sv["captcha_detect"].set(s["captcha"].get("detect", ""))
        reg = s["captcha"].get("region")
        self.region_var.set(f"Область капчи: {reg}" if reg else "Область капчи: не задана")
        self.fill_tree()

    def form_to_scen(self):
        s, v = self.scen, self.sv
        s["place_url"] = v["place_url"].get().strip()
        s["pre_macro"] = v["pre_macro"].get().strip()
        s["post_macro"] = v["post_macro"].get().strip()
        s["route_macro"] = v["route_macro"].get().strip()
        s["reset_macro"] = v["reset_macro"].get().strip()
        cam = dict(s.get("camera") or {})
        if self.bv["camera"].get():
            cam["enabled"] = True
            s["camera"] = cam
        else:
            s["camera"] = dict(cam, enabled=False) if cam else None
        s["reset_before_route"] = bool(self.bv["reset"].get())
        s["upgrade_key"] = v["upgrade_key"].get().strip() or "R"
        s["slot_keys"] = [x.strip() for x in v["slot_keys"].get().split(",") if x.strip()] or list("123456")
        s["upgrade_method"] = v["upgrade_method"].get().strip() or "key"
        for k, cast in (("start_wait", float), ("run_seconds", float), ("run_timeout", float),
                        ("load_wait", float), ("spawn_wait", float)):
            try:
                s[k] = cast(v[k].get().replace(",", "."))
            except ValueError:
                pass
        split = lambda t: [x.strip() for x in t.split(",") if x.strip()]
        s["end_templates"] = split(v["end_templates"].get())
        s["after_templates"] = split(v["after_templates"].get())
        s["captcha"]["detect"] = v["captcha_detect"].get().strip()
        try:
            cx, cy = (int(float(x)) for x in v["captcha_confirm"].get().replace(";", ",").split(","))
            s["captcha"]["confirm"] = [cx, cy]
        except ValueError:
            pass
        s["captcha"]["after_lobby"] = bool(self.bv["captcha_after"].get())
        s["play_night"] = bool(self.bv["play_night"].get())
        s["join_on_start"] = bool(self.bv["join"].get())
        s["rejoin_each_round"] = bool(self.bv["rejoin"].get())
        s["reconnect"] = dict(s.get("reconnect") or {}, enabled=bool(self.bv["reconnect"].get()))

    def fill_tree(self):
        self.tree.delete(*self.tree.get_children())
        for i, st in enumerate(self.scen["steps"], 1):
            act = st.get("action", "place")
            up = act in ("upgrade", "upgrade_ref")
            circ = act in ("place_circle", "upgrade_ref")
            self.tree.insert("", "end", iid=str(i - 1), values=(
                i, st.get("label", ""), "↑" if up else st.get("slot", ""),
                "○" if circ else st.get("x", ""), "○" if circ else st.get("y", ""),
                f"→{st.get('level', 'MAX')}" if up else st.get("upgrades", 0), st.get("wait", 0)))

    def scen_open(self):
        name = self.scen_combo.get()
        if not name:
            return
        self.scen = load_scenario(name)
        self.scen_name = name
        self.scen_to_form()
        log(f"Сценарий '{name}' открыт: шагов {len(self.scen['steps'])}")

    def scen_new(self):
        name = simpledialog.askstring("Новый сценарий", "Название:")
        if name:
            self.scen, self.scen_name = default_scenario(), safe_name(name)
            self.scen_to_form()
            self.form_to_scen()
            save_scenario(self.scen_name, self.scen)
            self.refresh()
            self.scen_combo.set(self.scen_name)

    def scen_save(self):
        if not self.scen_name:
            return messagebox.showinfo("Сценарий", "Сначала создай или открой сценарий")
        self.form_to_scen()
        save_scenario(self.scen_name, self.scen)
        log(f"Сценарий '{self.scen_name}' сохранён")
        self.refresh()

    def scen_delete(self):
        name = self.scen_combo.get()
        if name and messagebox.askyesno("Удалить", f"Удалить сценарий '{name}'?"):
            os.remove(os.path.join(SCEN_DIR, name + ".json"))
            self.scen_name = None
            self.refresh()
            self.scen_combo.set("")

    def add_step_here(self):
        if not self.scen_name:
            return log("Сначала создай или открой сценарий (вкладка Сценарии)")
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return log("Окно Roblox не найдено")
        ox, oy, w, h = client_rect(hwnd)
        cx, cy = cursor_pos()
        x, y = cx - ox, cy - oy
        if not (0 <= x <= w and 0 <= y <= h):
            return log("Курсор вне окна Roblox - шаг не добавлен")
        try:
            slot = int(self.slot_var.get())
        except ValueError:
            slot = 1
        n = len(self.scen["steps"]) + 1
        if self.act_var.get() == "upgrade":
            lv = self.level_var.get().strip().upper()
            level = "MAX" if lv == "MAX" or not lv.isdigit() else int(lv)
            self.scen["steps"].append({"label": f"up{n}", "action": "upgrade", "x": x, "y": y,
                                       "level": level, "upgrades": 1, "wait": 0})
            log(f"Шаг {n}: апгрейд до {level}, ({x}, {y})")
        else:
            self.scen["steps"].append({"label": f"unit{n}", "action": "place", "slot": slot,
                                       "x": x, "y": y, "upgrades": 0, "wait": 0.5})
            log(f"Шаг {n}: слот {slot}, ({x}, {y})")
        self.fill_tree()

    def selected_step(self):
        sel = self.tree.selection()
        return int(sel[0]) if sel else None

    def step_move(self, d):
        i = self.selected_step()
        steps = self.scen["steps"]
        if i is None or not 0 <= i + d < len(steps):
            return
        steps[i], steps[i + d] = steps[i + d], steps[i]
        self.fill_tree()
        self.tree.selection_set(str(i + d))

    def step_del(self):
        i = self.selected_step()
        if i is not None:
            del self.scen["steps"][i]
            self.fill_tree()

    def step_edit(self, event):
        i = self.selected_step()
        col = self.tree.identify_column(event.x)
        if i is None:
            return
        st = self.scen["steps"][i]
        is_up = st.get("action", "place") in ("upgrade", "upgrade_ref")
        key = {"#2": "label", "#3": None if is_up else "slot",
               "#6": "level" if is_up else "upgrades", "#7": "wait"}.get(col)
        if not key:
            return
        val = simpledialog.askstring("Изменить", f"{key}:", initialvalue=str(st.get(key, "")))
        if val is None:
            return
        try:
            if key == "label":
                st[key] = val
            elif key == "level":
                st[key] = "MAX" if val.strip().upper() == "MAX" else int(val)
            elif key in ("slot", "upgrades"):
                st[key] = int(val)
            else:
                st[key] = float(val.replace(",", "."))
        except ValueError:
            return
        self.fill_tree()

    def on_run_scen(self):
        if not self.scen_name:
            return messagebox.showinfo("Сценарий", "Сначала создай или открой сценарий")
        self.form_to_scen()
        save_scenario(self.scen_name, self.scen)
        if not self.scen["steps"] and not any(m.get("units") for m in self.scen.get("maps", [])):
            return messagebox.showinfo("Сценарий", "В сценарии нет шагов (F2 в игре) и нет карт с юнитами (Редактор карт)")
        try:
            runs = max(1, int(self.runs_var.get()))
        except ValueError:
            runs = 1
        sc_run = json.loads(json.dumps(self.scen))
        sc_run["presence_label"] = str(self.scen_name)
        self.run_bg(run_scenario, sc_run, runs)

    # ---- шаблоны и капча ----
    def pick_template(self):
        if not HAVE_CV:
            return messagebox.showinfo("opencv", "opencv/numpy не установлены - запусти установщик ещё раз")
        name = self.tpl_var.get().strip()
        if name:
            self.pick, self.corner = ("template", name), None
            log(f"Шаблон '{name}': наведи на левый верх области и нажми F3, потом на правый низ и F3")

    def pick_captcha(self):
        if not self.scen_name:
            return messagebox.showinfo("Сценарий", "Сначала создай или открой сценарий")
        self.pick, self.corner = ("captcha", None), None
        log("Капча: наведи на левый верх области капчи и нажми F3, потом на правый низ и F3")

    def on_corner(self):
        if not self.pick:
            return
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return log("Окно Roblox не найдено")
        ox, oy, w, h = client_rect(hwnd)
        cx, cy = cursor_pos()
        pt = (max(0, min(w, cx - ox)), max(0, min(h, cy - oy)))
        if self.corner is None:
            self.corner = pt
            return log(f"  левый верх: {pt}. Теперь правый низ + F3")
        x1, x2 = sorted((self.corner[0], pt[0]))
        y1, y2 = sorted((self.corner[1], pt[1]))
        kind, name = self.pick
        self.pick = self.corner = None
        if x2 - x1 < 4 or y2 - y1 < 4:
            return log("Область слишком маленькая, повтори")
        if kind == "template":
            try:
                save_template(name, grab_client(hwnd, [x1, y1, x2, y2]))
                log(f"Шаблон сохранён: {os.path.relpath(template_path(name), BASE_DIR)} ({x2 - x1}x{y2 - y1})")
            except Exception as e:
                log(f"Ошибка: {e}")
        else:
            self.scen["captcha"]["region"] = [x1, y1, x2, y2]
            st = load_settings()
            st.setdefault("captcha", {})["region"] = [x1, y1, x2, y2]   # общая для всех сценариев
            save_settings(st)
            self.settings = st
            self.region_var.set(f"Область капчи: {[x1, y1, x2, y2]}")
            log("Область капчи задана и сохранена для всех сценариев")

    def bg_captcha(self, type_it=True):
        hwnd = user32.FindWindowW(None, WINDOW_TITLE)
        if not hwnd:
            return log("Окно Roblox не найдено")
        self.form_to_scen()
        sc = json.loads(json.dumps(self.scen))
        if self.busy and type_it:
            return log("Идёт другое действие - дождись конца")
        self.run_bg(solve_captcha, sc, hwnd, type_it, lock=False)

    def on_test_camera(self):
        if self.scen_name:
            self.form_to_scen()
        sc = json.loads(json.dumps(self.scen))
        sc["camera"] = dict(sc.get("camera") or {}, enabled=True)

        def job():
            hwnd = find_window()
            fit_window(hwnd)
            user32.SetForegroundWindow(hwnd)
            log("Тест камеры через 3 секунды...")
            sleep_abortable(3)
            try:
                camera_setup(sc, hwnd)
            except KeyboardInterrupt:
                log("Остановлено.")
        STOP.clear()
        self.run_bg(job, lock=False)

    def test_captcha(self):
        self.bg_captcha(type_it=False)


def run_gui():
    App().mainloop()


def main():
    if "--check" in sys.argv:
        run_checks()
        while not log_queue.empty():
            print(log_queue.get_nowait())
        return
    try:
        run_gui()
    except Exception:
        import traceback
        os.makedirs(RUNTIME_DIR, exist_ok=True)
        with open(os.path.join(RUNTIME_DIR, "crash.log"), "a", encoding="utf-8") as f:
            f.write(time.strftime("[%Y-%m-%d %H:%M:%S]\n") + traceback.format_exc() + "\n")
        try:
            messagebox.showerror(APP_NAME, "Astral Macro не смог запуститься.\n"
                                           f"Подробности: {os.path.join(RUNTIME_DIR, 'crash.log')}")
        except Exception:
            pass


if __name__ == "__main__":
    main()
