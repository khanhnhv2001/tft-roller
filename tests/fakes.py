"""Game giả: vẽ shop và hàng chờ, phản hồi lại phím D."""

import cv2
import numpy as np

from tft_roller import config
from tft_roller.layout import Rect
from tft_roller.vision import read_image


def art(seed, w=168, h=94):
    """Tranh tướng giả: mảng màu ngẫu nhiên, cố định theo seed."""
    small = np.random.default_rng(seed).integers(0, 256, (6, 10, 3), np.uint8)
    return cv2.resize(small, (w, h), interpolation=cv2.INTER_CUBIC)


def draw_health_bar(frame, rect, layout):
    w, h = layout.px(64), layout.px(6)
    x, y = rect.x + (rect.w - w) // 2, rect.y + rect.h // 3
    frame[y:y + h, x:x + w] = (18, 255, 0)
    for i in range(1, 4):  # vạch chia màu đen
        tick = x + w * i // 4
        frame[y:y + h, tick:tick + layout.px(2)] = 0


class FakeGame:
    """Đóng cả ba vai: màn hình, bàn phím và cửa sổ."""

    def __init__(self, layout, shops, bench=0, gold=10_000, combat=False):
        self.layout = layout
        self.shops = [list(s) for s in shops]
        self.bench, self.gold = bench, gold
        self.combat = combat  # giao tranh: thanh máu trên hàng chờ bị ẩn
        self.foreground = True
        self.region = Rect(0, 0, layout.width, layout.height)
        self.keys = []
        self.shop_open = True
        self.flip_frames = []  # các khung hình trung gian khi thẻ đang lật
        self._flipping = []
        self.after_key = lambda: None

    # màn hình
    def grab(self):
        frame = np.full((self.layout.height, self.layout.width, 3), 40, np.uint8)
        shop = self._flipping.pop(0) if self._flipping else self.shops[0]
        if self.shop_open:
            icon = self.layout.rect(config.REROLL_ICON)
            frame[icon.y:icon.y + icon.h, icon.x:icon.x + icon.w] = cv2.resize(
                read_image(config.REROLL_ICON_FILES[0]), (icon.w, icon.h))
        for rect, seed in zip(self.layout.shop_art, shop):
            if seed is not None:
                frame[rect.y:rect.y + rect.h, rect.x:rect.x + rect.w] = art(
                    seed, rect.w, rect.h)
        for bar, body in list(zip(self.layout.bench_bars,
                                  self.layout.bench_bodies))[:self.bench]:
            x, y = body.x + body.w // 4, body.y
            frame[y:y + body.h, x:x + body.w // 2] = art(7, body.w // 2, body.h)
            if not self.combat:
                draw_health_bar(frame, bar, self.layout)
        return frame

    # bàn phím
    def press(self, key):
        self.keys.append(key)
        if self.gold >= 2 and len(self.shops) > 1:
            self.gold -= 2
            self.shops.pop(0)
            self._flipping = list(self.flip_frames)
        self.after_key()

    # cửa sổ
    def is_foreground(self):
        return self.foreground

    def rect(self):
        return self.region
