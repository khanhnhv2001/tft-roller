"""Chuẩn bị ảnh mẫu và kiểm tra tọa độ.

    python capture_templates.py             cắt ảnh tướng từ shop đang hiện
    python capture_templates.py --overlay   vẽ các vùng quét lên ảnh chụp game
"""

import argparse
import re
import sys
import time

import cv2
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QImage, QPixmap
from PyQt6.QtWidgets import (
    QApplication, QGridLayout, QLabel, QLineEdit, QPushButton, QWidget,
)

from tft_roller import config
from tft_roller.controls import GameWindow, WindowError
from tft_roller.layout import GameLayout
from tft_roller.vision import (
    ScreenGrabber, ShopDetector, ShopMatcher, TemplateError, bench_occupied, name_key,
    read_image, template_files, write_image,
)

COUNTDOWN = 3


def grab_game():
    region = GameWindow.find().usable_rect()
    grabber = ScreenGrabber(region)
    try:
        frame, layout = grabber.grab(), GameLayout(region.w, region.h)
    finally:
        grabber.close()
    return frame, layout, ShopDetector(layout).locate(frame)


# ----------------------------------------------------------- Cắt ảnh mẫu
def cut_art(frame, layout):
    """5 ảnh tranh tướng, đưa về đúng kích thước chuẩn 1920x1080."""
    size = (round(config.SHOP_ART[0][2] * config.BASE_W),
            round(config.SHOP_ART[0][3] * config.BASE_H))
    interpolation = cv2.INTER_AREA if layout.scale > 1 else cv2.INTER_CUBIC
    return [cv2.resize(r.crop(frame), size, interpolation=interpolation)
            for r in layout.shop_art]


def save_template(name, image, directory=None):
    """Lưu ảnh. Tướng đã có ảnh thì thêm _2, _3... thay vì ghi đè."""
    directory = directory or config.TEMPLATES_DIR
    stem = re.sub(r'[<>:"/\\|?*]', "", name).strip()
    path, number = directory / f"{stem}.png", 2
    while path.exists():
        path = directory / f"{stem}_{number}.png"
        number += 1
    write_image(path, image)
    return path


class CaptureWindow(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Cắt ảnh mẫu")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint)
        self._images = []
        self._seconds = 0
        self._timer = QTimer(self, interval=1000)
        self._timer.timeout.connect(self._tick)

        grid = QGridLayout(self)
        self.pictures = [QLabel("-") for _ in range(5)]
        self.inputs = [QLineEdit(placeholderText="Tên tướng") for _ in range(5)]
        for i in range(5):
            self.pictures[i].setFixedSize(168, 94)
            grid.addWidget(self.pictures[i], 0, i)
            grid.addWidget(self.inputs[i], 1, i)
        self.capture_button = QPushButton(f"Chụp sau {COUNTDOWN} giây")
        self.capture_button.clicked.connect(self.start_countdown)
        self.save_button = QPushButton("Lưu các ô đã điền tên")
        self.save_button.clicked.connect(self.save)
        self.save_button.setEnabled(False)
        grid.addWidget(self.capture_button, 2, 0, 1, 2)
        grid.addWidget(self.save_button, 2, 2, 1, 3)
        self.status = QLabel("Mở shop trong game, rồi bấm Chụp. Ô để trống sẽ bị bỏ qua.")
        self.status.setWordWrap(True)
        grid.addWidget(self.status, 3, 0, 1, 5)

    def start_countdown(self):
        self.capture_button.setEnabled(False)
        self._seconds = COUNTDOWN + 1
        self._timer.start()
        self._tick()

    def _tick(self):
        self._seconds -= 1
        if self._seconds:
            self.status.setText(f"Chụp sau {self._seconds}... "
                                "Đưa chuột ra khỏi shop, đừng để cửa sổ này che shop.")
            return
        self._timer.stop()
        self.capture_button.setEnabled(True)
        try:
            frame, layout, visible = grab_game()
            if not visible:
                self.status.setText("Không thấy shop. Hãy chụp lại khi shop đang hiện.")
                return
            self.show_images(cut_art(frame, layout))
        except (WindowError, ValueError) as error:
            self.status.setText(str(error))

    def show_images(self, images):
        self._images = images
        for image, picture, field in zip(images, self.pictures, self.inputs):
            h, w = image.shape[:2]
            qimage = QImage(image.tobytes(), w, h, 3 * w, QImage.Format.Format_BGR888)
            picture.setPixmap(QPixmap.fromImage(qimage))
            field.clear()
        self.save_button.setEnabled(True)
        self.status.setText("Điền tên tướng dưới từng ảnh rồi bấm Lưu.")

    def save(self):
        saved = [save_template(field.text(), image).name
                 for image, field in zip(self._images, self.inputs)
                 if name_key(field.text())]
        for field in self.inputs:
            field.clear()  # tránh lưu trùng khi bấm Lưu hai lần
        self.status.setText("Đã lưu: " + ", ".join(saved) if saved
                            else "Chưa có ô nào được điền tên.")


# ------------------------------------------------------- Kiểm tra tọa độ
def draw_overlay(frame, layout, matcher=None):
    """Vẽ vùng quét và kết quả nhận diện. Thước đo ghi theo chuẩn 1920x1080,
    nên có thể chép thẳng số đọc được vào config.py."""
    image = frame.copy()

    def box(rect, color, text=""):
        cv2.rectangle(image, (rect.x, rect.y),
                      (rect.x + rect.w, rect.y + rect.h), color, 2)
        cv2.putText(image, text, (rect.x, max(12, rect.y - 5)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.45, color, 1, cv2.LINE_AA)

    for base_x in range(0, config.BASE_W, 100):
        x = layout.rect((base_x / config.BASE_W, 0, 0, 0)).x
        cv2.line(image, (x, 0), (x, layout.height), (90, 90, 90), 1)
        cv2.putText(image, str(base_x), (x + 2, 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)
    for base_y in range(500, config.BASE_H, 50):
        y = layout.rect((0, base_y / config.BASE_H, 0, 0)).y
        cv2.line(image, (0, y), (layout.width, y), (90, 90, 90), 1)
        cv2.putText(image, str(base_y), (2, y - 2),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.4, (255, 255, 255), 1)

    for bar, body, busy in zip(layout.bench_bars, layout.bench_bodies,
                               bench_occupied(frame, layout)):
        color = (0, 0, 255) if busy else (0, 255, 0)
        box(bar, color, "co" if busy else "trong")
        box(body, color)
    for i, (slot, art) in enumerate(zip(layout.shop_slots, layout.shop_art)):
        best = matcher.best(frame, i) if matcher else None
        box(slot, (0, 200, 255))
        box(art, (255, 200, 0), f"{best.name} {best.score:.2f}" if best else "")
    box(layout.reroll, (255, 0, 255), "reroll")
    return image


def run_overlay():
    for left in range(COUNTDOWN, 0, -1):
        print(f"Chụp sau {left}... hãy chuyển sang game.")
        time.sleep(1)
    frame, layout, visible = grab_game()
    templates = {key: [read_image(p) for p in paths]
                 for key, paths in template_files().items()}
    matcher = ShopMatcher(templates, layout) if templates else None
    write_image(config.DEBUG_DIR / "frame.png", frame)  # ảnh gốc, để đo lại
    path = config.DEBUG_DIR / "overlay.png"
    write_image(path, draw_overlay(frame, layout, matcher))
    occupied = bench_occupied(frame, layout)
    print(f"Vùng game: {layout.width}x{layout.height}, tỷ lệ {layout.scale:.3f}")
    print(f"Shop: {'đang hiện' if visible else 'KHÔNG thấy'}, "
          f"lệch {layout.shop_dx} pixel so với trận thường")
    print(f"Hàng chờ: {sum(occupied)}/9 ô có tướng")
    print(f"Đã lưu: {path}")


def main():
    # Console Windows có thể dùng bảng mã không in được tiếng Việt.
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="Chuẩn bị ảnh mẫu cho TFT Roller")
    parser.add_argument("--overlay", action="store_true",
                        help="lưu ảnh kiểm tra tọa độ vào debug/overlay.png")
    args = parser.parse_args()
    # Tạo trước khi đo cửa sổ: Qt bật chế độ DPI để nhận đúng pixel vật lý.
    app = QApplication(sys.argv)
    if args.overlay:
        try:
            run_overlay()
        except (WindowError, TemplateError, ValueError) as error:
            return f"Lỗi: {error}"
        return 0
    window = CaptureWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
