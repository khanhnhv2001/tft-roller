"""Chụp vùng game và nhận diện cửa hàng, hàng chờ bằng OpenCV.

Trừ ScreenGrabber, mọi hàm ở đây chỉ nhận ảnh BGR và trả kết quả, nên có thể
kiểm thử mà không cần mở game.
"""

import re
import unicodedata
from typing import NamedTuple

import cv2
import mss
import numpy as np

from . import config


class TemplateError(Exception):
    """Ảnh mẫu thiếu hoặc không dùng được. Nội dung hiện thẳng cho người dùng."""


class Match(NamedTuple):
    slot: int
    name: str
    score: float


class ScreenGrabber:
    """Chụp vùng game. Phải tạo trong chính luồng sử dụng, do giới hạn của mss."""

    def __init__(self, region):
        self._region = {"left": region.x, "top": region.y,
                        "width": region.w, "height": region.h}
        self._sct = mss.MSS()

    def grab(self):
        bgra = np.asarray(self._sct.grab(self._region))
        return cv2.cvtColor(bgra, cv2.COLOR_BGRA2BGR)

    def close(self):
        self._sct.close()


# ---------------------------------------------------------------- Ảnh mẫu
def name_key(name):
    """Chuẩn hóa tên để so sánh: "Kai'Sa", "kai sa", "KAISA" -> "kaisa"."""
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    return "".join(c for c in decomposed if c.isalnum())


def parse_names(text):
    """Tách danh sách người dùng nhập, bỏ mục trống và tên trùng."""
    unique = {}
    for part in re.split(r"[,;\n]", text):
        if name_key(part):
            unique.setdefault(name_key(part), part.strip())
    return list(unique.values())


def template_files(directory=None):
    """{tên chuẩn hóa: [file, ...]}. `Jinx.png` và `Jinx_2.png` là một tướng."""
    files = {}
    for path in sorted((directory or config.TEMPLATES_DIR).glob("*.png")):
        files.setdefault(name_key(re.sub(r"_\d+$", "", path.stem)), []).append(path)
    return files


def read_image(path):
    # cv2.imread lỗi với đường dẫn có dấu trên Windows, nên đọc byte trước.
    data = np.fromfile(path, dtype=np.uint8)
    image = cv2.imdecode(data, cv2.IMREAD_COLOR) if data.size else None
    if image is None:
        raise TemplateError(f"Không đọc được ảnh mẫu: {path.name}")
    return image


def write_image(path, image):
    path.parent.mkdir(parents=True, exist_ok=True)
    ok, data = cv2.imencode(".png", image)
    if not ok:
        raise OSError(f"Không mã hóa được ảnh: {path}")
    data.tofile(path)


def load_templates(names, directory=None):
    """Chỉ nạp ảnh của các tướng trong `names`; báo rõ tướng nào thiếu ảnh."""
    files = template_files(directory)
    missing = [n for n in names if name_key(n) not in files]
    if missing:
        raise TemplateError("Chưa có ảnh mẫu cho: " + ", ".join(missing))
    return {n: [read_image(p) for p in files[name_key(n)]] for n in names}


# --------------------------------------------------------------- Cửa hàng
class ShopMatcher:
    """So khớp 5 ô cửa hàng với ảnh mẫu đã co giãn theo kích thước game."""

    def __init__(self, templates, layout, threshold=config.MATCH_THRESHOLD):
        self._layout = layout
        self._threshold = threshold
        # Ảnh mẫu cắt ở chuẩn 1080p. Co giãn một lần ở đây, không lặp lại
        # trong vòng quét.
        self._templates = {
            name: [self._resize(name, image) for image in images]
            for name, images in templates.items()
        }

    def _resize(self, name, image):
        image = image[:, round(image.shape[1] * config.ART_SKIP):]
        scale = self._layout.scale
        interpolation = cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC
        resized = cv2.resize(image, None, fx=scale, fy=scale,
                             interpolation=interpolation)
        # matchTemplate đòi ảnh mẫu không lớn hơn vùng tìm.
        smallest_h = min(r.h for r in self._layout.shop_search)
        smallest_w = min(r.w for r in self._layout.shop_search)
        if resized.shape[0] > smallest_h or resized.shape[1] > smallest_w:
            raise TemplateError(
                f"Ảnh mẫu {name} quá lớn ({image.shape[1]}x{image.shape[0]}). "
                "Hãy cắt lại bằng capture_templates.py.")
        return resized

    def best(self, frame, slot):
        """Tướng có điểm cao nhất ở một ô, kể cả khi dưới ngưỡng."""
        region = self._layout.shop_search[slot].crop(frame)
        # Ô trống gần như một màu, TM_CCOEFF_NORMED không có nghĩa ở đó.
        if region.std() < 4:
            return Match(slot, "", 0.0)
        result = Match(slot, "", 0.0)
        for name, variants in self._templates.items():
            for template in variants:
                scores = cv2.matchTemplate(region, template, cv2.TM_CCOEFF_NORMED)
                score = float(np.nan_to_num(scores, posinf=0, neginf=0).max())
                if score > result.score:
                    result = Match(slot, name, score)
        return result

    def scan(self, frame):
        """Các ô đang có tướng mục tiêu, từ trái sang phải."""
        matches = (self.best(frame, i) for i in range(len(self._layout.shop_search)))
        return [m for m in matches if m.score >= self._threshold]


class ShopDetector:
    """Tìm thanh shop qua biểu tượng trên nút Đổi Lại.

    Shop ẩn khi đi chợ, chọn Nâng Cấp, kéo tướng để bán... Khi shop hiện, vị
    trí ngang của nó tùy chế độ chơi, nên phải dò chứ không giả định cố định.
    """

    def __init__(self, layout):
        self._layout = layout
        self._icons = [
            cv2.resize(read_image(path), None, fx=layout.scale, fy=layout.scale,
                       interpolation=cv2.INTER_AREA)
            for path in config.REROLL_ICON_FILES
        ]
        # Dải ngang ở đúng độ cao của nút. Nút luôn nằm ở nửa trái thanh shop.
        icon, pad = layout.reroll_icon, layout.px(config.SEARCH_PAD)
        self._top, self._bottom = icon.y - pad, min(layout.height, icon.y + icon.h + pad)
        self._right = layout.width * 2 // 3

    def locate(self, frame):
        """Shop có đang hiện không? Nếu có thì chỉnh `layout` theo vị trí thật."""
        band = frame[self._top:self._bottom, :self._right]
        best_score, best_x = 0.0, 0
        for icon in self._icons:
            scores = np.nan_to_num(cv2.matchTemplate(band, icon, cv2.TM_CCOEFF_NORMED),
                                   posinf=0, neginf=0)
            _, score, _, (x, _) = cv2.minMaxLoc(scores)
            if score > best_score:
                best_score, best_x = score, x
        if best_score < config.ICON_THRESHOLD:
            return False
        dx = best_x - self._layout.reroll_icon.x
        # Lệch 1-2 pixel là sai số làm tròn, vùng tìm đã đủ rộng để bù.
        if abs(dx - self._layout.shop_dx) > 2:
            self._layout.move_shop(dx)
        return True


def shop_unchanged(before, after, layout):
    """True nếu cả 5 ô vẫn là thẻ cũ, tức là lần roll không có tác dụng."""
    for rect in layout.shop_art:
        a, b = rect.crop(before), rect.crop(after)
        if cv2.absdiff(a, b).mean() < 6:
            continue
        # Thẻ có thể sáng hoặc tối đi (thiếu vàng), nên so thêm tương quan,
        # vốn không phụ thuộc độ sáng.
        if min(a.std(), b.std()) < 4:
            return False
        if cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED)[0, 0] < 0.9:
            return False
    return True


# --------------------------------------------------------------- Hàng chờ
def bench_occupied(frame, layout):
    """Trả về 9 giá trị bool: ô hàng chờ nào đang có tướng.

    So ảnh nền của ô trống không đáng tin, vì sân đấu có nhiều skin. Có hai
    dấu hiệu khác, tùy giai đoạn của vòng đấu:
      * Chuẩn bị: tướng nào cũng có thanh máu màu xanh. Đây là dấu hiệu chắc
        nhất, nên hễ thấy ít nhất một thanh thì chỉ tin theo thanh máu.
      * Giao tranh: game ẩn thanh máu trên hàng chờ, nên phải tìm thân tướng.
    """
    bars = _health_bars(frame, layout)
    return bars if any(bars) else _bodies(frame, layout)


def _health_bars(frame, layout):
    """Tìm thanh máu ở từng ô.

      1. Lọc màu xanh của thanh máu trong HSV.
      2. Nối các đoạn bị vạch chia đen cắt rời.
      3. Giữ lại khối có kích thước của một thanh máu: dài và mỏng.
    """
    kernel = np.ones((1, layout.px(config.HEALTH_GAP) + 1), np.uint8)
    # Nới một pixel ở mỗi cận để sai số làm tròn không loại nhầm.
    min_w = layout.px(config.HEALTH_MIN_W) - 1
    max_w = layout.px(config.HEALTH_MAX_W) + 1
    min_h = max(1, layout.px(config.HEALTH_MIN_H) - 1)
    max_h = layout.px(config.HEALTH_MAX_H) + 1

    found = []
    for rect in layout.bench_bars:
        hsv = cv2.cvtColor(rect.crop(frame), cv2.COLOR_BGR2HSV)
        mask = cv2.inRange(hsv, config.HEALTH_HSV_LOW, config.HEALTH_HSV_HIGH)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        _, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
        found.append(any(
            min_w <= s[cv2.CC_STAT_WIDTH] <= max_w
            and min_h <= s[cv2.CC_STAT_HEIGHT] <= max_h
            for s in stats[1:]  # khối 0 là nền
        ))
    return found


def body_edges(frame, rect):
    """Tỷ lệ điểm ảnh là cạnh nét (0.0-1.0). Ô trống có ít cạnh hơn hẳn."""
    # Đưa về một cỡ cố định, vì độ nét của cạnh thay đổi theo độ phân giải.
    body = cv2.resize(rect.crop(frame), (48, 45), interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(body, cv2.COLOR_BGR2GRAY)
    strength = np.hypot(cv2.Sobel(gray, cv2.CV_32F, 1, 0),
                        cv2.Sobel(gray, cv2.CV_32F, 0, 1))
    return float((strength > config.BODY_EDGE_STRENGTH).mean())


def _bodies(frame, layout):
    return [body_edges(frame, rect) > config.BODY_MIN_EDGES
            for rect in layout.bench_bodies]
