"""Vòng lặp tự động và QThread chạy nó.

RollBot không phụ thuộc Qt hay game thật: nhận màn hình, điều khiển và cửa sổ
từ bên ngoài, nên kiểm thử được bằng đối tượng giả.
"""

import threading
import time
from enum import Enum

from PyQt6.QtCore import QThread, pyqtSignal

from . import config
from .controls import FailSafeException, Keyboard
from .vision import ScreenGrabber, ShopDetector, bench_occupied, shop_unchanged


class StopReason(Enum):
    USER = "Đã dừng."
    BENCH_FULL = "Hàng chờ đã đầy 9/9, đã dừng roll."
    TARGET_FOUND = ("Đã thấy {detail}. Mua xong, bấm "
                    + config.HOTKEY_NAME + " để roll tiếp.")
    ROLL_FAILED = "Shop không đổi sau khi bấm D: hết vàng, hoặc game không nhận phím."
    SHOP_HIDDEN = "Shop đang ẩn, đã dừng roll."
    FOCUS_LOST = "Cửa sổ game không còn ở phía trước, đã dừng."
    WINDOW_CHANGED = "Cửa sổ game đã di chuyển hoặc đổi kích thước. Hãy bắt đầu lại."
    FAILSAFE = "Đã ngắt khẩn cấp: chuột ở góc trái trên màn hình."
    ERROR = "Lỗi: {detail}"


class StopRun(Exception):
    """Thoát khỏi vòng lặp từ bất kỳ độ sâu nào."""

    def __init__(self, reason, detail=""):
        super().__init__(reason)
        self.reason = reason
        self.detail = detail

    @property
    def message(self):
        return self.reason.value.format(detail=self.detail)


class RollBot:
    """Bấm phím roll cho tới khi shop có tướng mục tiêu. Không tự mua."""

    def __init__(self, *, screen, keyboard, window, layout, matcher, stop,
                 on_status=lambda text: None, on_count=lambda rolls: None):
        self._screen = screen
        self._keyboard = keyboard
        self._window = window
        self._layout = layout
        self._matcher = matcher
        self._shop = ShopDetector(layout)
        self._stop = stop
        self._on_status = on_status
        self._on_count = on_count
        self._start_rect = window.rect()
        self.rolls = 0

    def run(self):
        """Chạy tới khi có lý do dừng, rồi trả về StopRun mô tả lý do đó."""
        try:
            self._wait_for_focus()
            self._on_status("Đang roll...")
            dead_rolls = 0
            while True:
                frame = self._settled_shop()
                # Xét tướng trước hàng chờ: thấy tướng cần thì luôn phải báo.
                self._stop_if_target(frame)
                self._stop_if_bench_full(frame)
                if self._roll(frame):
                    dead_rolls = 0
                else:
                    dead_rolls += 1
                    if dead_rolls >= config.MAX_DEAD_ROLLS:
                        raise StopRun(StopReason.ROLL_FAILED)
        except StopRun as stopped:
            return stopped
        except FailSafeException:
            return StopRun(StopReason.FAILSAFE)

    # ------------------------------------------------------ Các bước chính
    def _settled_shop(self):
        """Khung hình có shop đang hiện và thẻ đã đứng yên.

        Đây là chốt an toàn quan trọng nhất: nếu xét lúc thẻ còn đang lật thì
        có thể không nhận ra tướng, rồi bấm D làm trôi mất tướng đó.
        """
        deadline = time.monotonic() + config.SHOP_TIMEOUT
        previous, visible = self._look(), False
        while True:
            self._wait(config.SETTLE_DELAY)
            frame = self._look()
            visible = self._shop.locate(frame)
            if visible:
                self._stop_if_target(frame)  # thấy sớm thì dừng luôn
                if shop_unchanged(previous, frame, self._layout):
                    return frame
            if time.monotonic() >= deadline:
                if visible:  # thẻ có hiệu ứng lấp lánh nên không bao giờ đứng yên
                    return frame
                raise StopRun(StopReason.SHOP_HIDDEN)
            previous = frame

    def _stop_if_target(self, frame):
        matches = self._matcher.scan(frame)
        if matches:
            raise StopRun(StopReason.TARGET_FOUND, ", ".join(
                f"{m.name} (ô {m.slot + 1})" for m in matches))

    def _stop_if_bench_full(self, frame):
        if not all(bench_occupied(frame, self._layout)):
            return
        # Xác nhận bằng khung hình thứ hai, tránh dừng nhầm vì hiệu ứng.
        self._wait(config.BENCH_CONFIRM_DELAY)
        if all(bench_occupied(self._look(), self._layout)):
            raise StopRun(StopReason.BENCH_FULL)

    def _roll(self, before):
        """Roll một lần. Trả về False nếu shop không đổi."""
        self._check()
        self._keyboard.press(config.REROLL_KEY)
        self._wait(config.ROLL_DELAY)
        # Mạng chậm thì chờ thêm, thay vì bấm D tiếp và làm trôi mất một shop
        # chưa kịp xem.
        if not self._poll(config.ROLL_TIMEOUT - config.ROLL_DELAY,
                          lambda frame: not shop_unchanged(before, frame, self._layout)):
            return False
        self.rolls += 1
        self._on_count(self.rolls)
        return True

    # ------------------------------------------------------------- Tiện ích
    def _check(self):
        """Gọi trước mỗi thao tác: còn được phép chạy không?"""
        if self._stop.is_set():
            raise StopRun(StopReason.USER)
        # Không gõ phím vào ứng dụng khác khi người dùng Alt-Tab.
        if not self._window.is_foreground():
            raise StopRun(StopReason.FOCUS_LOST)
        if self._window.rect() != self._start_rect:
            raise StopRun(StopReason.WINDOW_CHANGED)

    def _wait(self, seconds):
        """Thay cho time.sleep: bị ngắt ngay khi người dùng bấm Dừng."""
        if self._stop.wait(seconds):
            raise StopRun(StopReason.USER)

    def _look(self):
        self._check()
        return self._screen.grab()

    def _poll(self, timeout, condition):
        deadline = time.monotonic() + timeout
        while True:
            if condition(self._look()):
                return True
            if time.monotonic() >= deadline:
                return False
            self._wait(config.POLL_INTERVAL)

    def _wait_for_focus(self):
        deadline = time.monotonic() + config.FOCUS_TIMEOUT
        while not self._window.is_foreground():
            if time.monotonic() >= deadline:
                raise StopRun(StopReason.FOCUS_LOST)
            self._wait(config.POLL_INTERVAL)


class RollWorker(QThread):
    """Chạy RollBot ở luồng riêng. Chỉ liên lạc với giao diện qua signal."""

    status = pyqtSignal(str)
    counted = pyqtSignal(int)           # số lần roll
    stopped = pyqtSignal(object, str)   # (StopReason, thông báo)

    def __init__(self, window, region, layout, matcher, parent=None):
        super().__init__(parent)
        self._stop = threading.Event()
        self._window = window
        self._region = region
        self._layout = layout
        self._matcher = matcher

    def request_stop(self):
        """Gọi được từ mọi luồng và trả về ngay."""
        self._stop.set()

    def run(self):
        screen = None
        try:
            # Tạo ở đây, không phải __init__, vì mss gắn với luồng tạo ra nó.
            screen = ScreenGrabber(self._region)
            result = RollBot(
                screen=screen,
                keyboard=Keyboard(self._stop),
                window=self._window,
                layout=self._layout,
                matcher=self._matcher,
                stop=self._stop,
                on_status=self.status.emit,
                on_count=self.counted.emit,
            ).run()
        except Exception as error:  # ranh giới luồng: lỗi phải tới được giao diện
            result = StopRun(StopReason.ERROR, f"{type(error).__name__}: {error}")
        finally:
            if screen:
                screen.close()
        self.stopped.emit(result.reason, result.message)
