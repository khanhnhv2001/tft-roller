"""Bảng điều khiển nổi và phím tắt toàn cục."""

import ctypes
import time
from ctypes import wintypes

from PyQt6.QtCore import QAbstractNativeEventFilter, QSettings, Qt
from PyQt6.QtWidgets import (
    QApplication, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget,
)

from . import config
from .controls import GameWindow, WindowError
from .layout import GameLayout
from .vision import ShopMatcher, TemplateError, load_templates, parse_names
from .worker import RollWorker, StopReason

_user32 = ctypes.WinDLL("user32", use_last_error=True)

START_STYLE = "background:#1f7a4d; color:white; font-weight:600; padding:8px;"
STOP_STYLE = "background:#b3372f; color:white; font-weight:600; padding:8px;"

# Giây. Bỏ qua cú bấm nút ngay sau khi worker dừng (xem _on_button).
BUTTON_COOLDOWN = 0.5


class GlobalHotkey(QAbstractNativeEventFilter):
    """Phím tắt hoạt động cả khi game đang ở phía trước.

    RegisterHotKey gửi WM_HOTKEY vào hàng đợi của luồng giao diện, nên
    callback chạy ngay trên luồng này và an toàn với Qt.
    """

    _WM_HOTKEY = 0x0312
    _MOD_NOREPEAT = 0x4000  # giữ phím không gây bật/tắt liên tục
    _ID = 1

    def __init__(self, vk, callback):
        super().__init__()
        self._callback = callback
        self.registered = bool(
            _user32.RegisterHotKey(None, self._ID, self._MOD_NOREPEAT, vk))
        QApplication.instance().installNativeEventFilter(self)

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == self._WM_HOTKEY and msg.wParam == self._ID:
                self._callback()
                return True, 0
        return False, 0

    def close(self):
        if self.registered:
            _user32.UnregisterHotKey(None, self._ID)
            self.registered = False
        QApplication.instance().removeNativeEventFilter(self)


class ControlPanel(QWidget):
    def __init__(self):
        super().__init__()
        self._worker = None
        self._ended_at = float("-inf")
        self._settings = QSettings(str(config.SETTINGS_FILE),
                                   QSettings.Format.IniFormat)

        self.setWindowTitle("TFT Roller")
        self.setWindowFlags(Qt.WindowType.Window
                            | Qt.WindowType.WindowStaysOnTopHint
                            | Qt.WindowType.WindowCloseButtonHint
                            | Qt.WindowType.WindowMinimizeButtonHint)
        self.setFixedWidth(280)

        # Ghép lại bằng dấu phẩy vì QSettings đọc chuỗi có dấu phẩy có thể
        # trả về danh sách, tùy cách file ini được ghi.
        saved = self._settings.value("names", "")
        if isinstance(saved, list):
            saved = ", ".join(saved)
        self.names_input = QLineEdit(saved)
        self.names_input.setPlaceholderText("Jinx, Vi, Ekko")
        self.names_input.returnPressed.connect(self.toggle)
        self.button = QPushButton()
        self.button.setMinimumHeight(36)
        self.button.pressed.connect(self._on_button)
        self.counts = QLabel()
        self.status = QLabel("Sẵn sàng.")
        self.status.setWordWrap(True)
        # Chừa sẵn chỗ cho thông báo dài nhất, để nó không ép các ô khác.
        self.status.setMinimumHeight(4 * self.status.fontMetrics().lineSpacing())
        self.status.setAlignment(Qt.AlignmentFlag.AlignTop)

        column = QVBoxLayout(self)
        column.addWidget(QLabel("Tướng cần tìm (cách nhau bởi dấu phẩy)"))
        column.addWidget(self.names_input)
        column.addWidget(self.button)
        column.addWidget(self.counts)
        column.addWidget(self.status)

        self._show_counts(0)
        self._set_running(False)

        self.hotkey = GlobalHotkey(config.HOTKEY_VK, self.toggle)
        if not self.hotkey.registered:
            self._show_status(
                f"Phím {config.HOTKEY_NAME} đang bị ứng dụng khác dùng. "
                "Hãy đổi HOTKEY_VK trong config.py.", "error")

        # Góc phải trên: xa cửa hàng và hàng chờ, để không che vùng quét.
        self.adjustSize()
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 20, area.top() + 20)

    # ------------------------------------------------------------ Bật / tắt
    def _on_button(self):
        # Bấm vào panel làm game mất focus, nên worker có thể tự dừng ngay
        # trước khi cú bấm "Dừng lại" tới đây. Không có khoảng chờ này, cú bấm
        # đó sẽ bị hiểu thành "Bắt đầu". F1 không đổi focus nên không cần.
        if not self._worker and time.monotonic() - self._ended_at < BUTTON_COOLDOWN:
            return
        self.toggle()

    def toggle(self):
        if self._worker:
            self._show_status("Đang dừng...")
            self._worker.request_stop()
        else:
            self._start()

    def _start(self):
        try:
            names = parse_names(self.names_input.text())
            if not names:
                raise TemplateError("Hãy nhập ít nhất một tướng.")
            templates = load_templates(names)
            window = GameWindow.find()
            region = window.usable_rect()
            layout = GameLayout(region.w, region.h)
            matcher = ShopMatcher(templates, layout)
        except (TemplateError, WindowError, ValueError) as error:
            self._show_status(str(error), "error")
            return

        self._settings.setValue("names", self.names_input.text())
        self._worker = RollWorker(window, region, layout, matcher, self)
        self._worker.status.connect(self._show_status)
        self._worker.counted.connect(self._show_counts)
        self._worker.stopped.connect(self._on_stopped)
        self._worker.finished.connect(self._on_finished)
        self._show_counts(0)
        self._show_status(f"Đang chạy ở {region.w}x{region.h}.")
        self._set_running(True)
        window.activate()  # bấm nút trên panel làm game mất focus, nên trả lại
        self._worker.start()

    def _on_stopped(self, reason, message):
        if reason is StopReason.USER:
            self._show_status(message)
        else:
            good = (StopReason.TARGET_FOUND, StopReason.BENCH_FULL)
            self._show_status(message, "done" if reason in good else "error")
            QApplication.beep()

    def _on_finished(self):
        self._worker.deleteLater()
        self._worker = None
        self._ended_at = time.monotonic()
        self._set_running(False)

    # ------------------------------------------------------------- Hiển thị
    def _set_running(self, running):
        self.button.setText(
            f"{'Dừng lại' if running else 'Bắt đầu'} ({config.HOTKEY_NAME})")
        self.button.setStyleSheet(STOP_STYLE if running else START_STYLE)
        self.names_input.setEnabled(not running)

    def _show_counts(self, rolls):
        self.counts.setText(f"Đã roll: {rolls}")

    def _show_status(self, text, kind="info"):
        color = {"info": "", "done": "color:#1f9d61;", "error": "color:#d9534f;"}[kind]
        self.status.setStyleSheet(color)
        self.status.setText(text)

    def closeEvent(self, event):
        self.hotkey.close()
        if self._worker:
            self._worker.request_stop()
            self._worker.wait(2000)
        super().closeEvent(event)
