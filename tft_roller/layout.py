"""Đổi tọa độ chuẩn hóa (0.0-1.0 trên khung 16:9) sang pixel của game.

Giao diện game co giãn đều theo cạnh bị giới hạn, nên:
    scale = min(W / 1920, H / 1080)
Khung 16:9 sau khi co giãn có kích thước (1920*scale, 1080*scale), đặt như sau:
  * 21:9  - thừa chiều ngang: khung nằm GIỮA, bù đều hai bên.
  * 16:10 - thừa chiều dọc: khung neo xuống ĐÁY, vì shop bám cạnh dưới.
"""

from typing import NamedTuple

from . import config


class Rect(NamedTuple):
    x: int
    y: int
    w: int
    h: int

    @property
    def center(self):
        return self.x + self.w // 2, self.y + self.h // 2

    def crop(self, image):
        return image[self.y:self.y + self.h, self.x:self.x + self.w]


class GameLayout:
    """Các vùng quét tính bằng pixel, gốc (0, 0) là góc trái trên vùng game."""

    def __init__(self, width, height):
        if width < 640 or height < 360:
            raise ValueError(f"Vùng game quá nhỏ: {width}x{height}")
        self.width, self.height = width, height
        self.scale = min(width / config.BASE_W, height / config.BASE_H)
        self._frame_w = config.BASE_W * self.scale
        self._frame_h = config.BASE_H * self.scale
        self.offset_x = (width - self._frame_w) / 2
        self.offset_y = height - self._frame_h

        self.move_shop(0)
        self.bench_bars = [self.rect(r) for r in config.BENCH_BARS]
        self.bench_bodies = [self.rect(r) for r in config.BENCH_BODIES]
        self.reroll_icon = self.rect(config.REROLL_ICON)  # vị trí ở trận thường

    def move_shop(self, dx):
        """Dời mọi vùng của thanh shop sang ngang `dx` pixel so với trận thường."""
        def moved(normalized):
            r = self.rect(normalized)
            return r._replace(x=r.x + dx)

        self.shop_dx = dx
        self.shop_slots = [moved(r) for r in config.SHOP_SLOTS]
        self.shop_art = [moved(r) for r in config.SHOP_ART]
        self.shop_search = [self._padded(moved(r)) for r in config.SHOP_FACE]
        self.reroll = moved(config.REROLL_BUTTON)

    def rect(self, normalized):
        nx, ny, nw, nh = normalized
        return Rect(
            round(self.offset_x + nx * self._frame_w),
            round(self.offset_y + ny * self._frame_h),
            round(nw * self._frame_w),
            round(nh * self._frame_h),
        )

    def px(self, base_pixels):
        """Đổi một độ dài ở chuẩn 1080p sang pixel hiện tại (tối thiểu 1)."""
        return max(1, round(base_pixels * self.scale))

    def _padded(self, r):
        pad = self.px(config.SEARCH_PAD)
        left, top = max(0, r.x - pad), max(0, r.y - pad)
        right = min(self.width, r.x + r.w + pad)
        bottom = min(self.height, r.y + r.h + pad)
        return Rect(left, top, right - left, bottom - top)
