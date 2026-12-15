"""Mọi giá trị có thể cần chỉnh: tọa độ, ngưỡng, độ trễ, phím.

Tọa độ được viết theo pixel trên khung chuẩn 1920x1080 cho dễ đo bằng mắt,
rồi `_norm` đổi ngay sang tỷ lệ 0.0-1.0. Code còn lại chỉ dùng tỷ lệ này.

Tọa độ được đo từ client TFT riêng (Unreal), cửa sổ 1366x768, tháng 12/2026.
Nếu giao diện game thay đổi, chạy `capture_templates.py --overlay` để đo lại.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES_DIR = ROOT / "templates"
# Nút Đổi Lại có hai dạng: trả vàng (vàng) và có lượt miễn phí (xanh).
REROLL_ICON_FILES = [Path(__file__).resolve().parent / "assets" / name
                     for name in ("reroll.png", "reroll_free.png")]
DEBUG_DIR = ROOT / "debug"
SETTINGS_FILE = ROOT / "settings.ini"

# ---------------------------------------------------------------- Tọa độ
BASE_W, BASE_H = 1920, 1080


def _norm(x, y, w=0, h=0):
    """Pixel trên khung 1920x1080 -> tỷ lệ 0.0-1.0 (x, y, rộng, cao)."""
    return (x / BASE_W, y / BASE_H, w / BASE_W, h / BASE_H)


# 5 ô cửa hàng (cả thẻ), cách đều nhau.
SHOP_PITCH = 201.8
SHOP_SLOTS = [_norm(547 + SHOP_PITCH * i, 928, 194, 145) for i in range(5)]

# Phần tranh của thẻ, dùng làm ảnh mẫu. Bỏ viền, tên và giá vì viền sáng lên
# khi sắp nâng sao, còn chữ thì tướng nào cũng có nền giống nhau.
SHOP_ART = [_norm(561 + SHOP_PITCH * i, 938, 168, 94) for i in range(5)]

# Game in tên tộc/hệ đè lên nửa trái của tranh, nên chỉ so phần bên phải (mặt
# tướng). Nhờ vậy ảnh không có chữ và ảnh cắt từ game đều dùng được.
ART_SKIP = 101 / 168       # bỏ chừng này chiều rộng, tính từ mép trái
SHOP_FACE = [(x + w * ART_SKIP, y, w * (1 - ART_SKIP), h)
             for x, y, w, h in SHOP_ART]

# Vùng tìm rộng hơn ảnh mẫu chừng này pixel (theo chuẩn 1080p) ở mỗi phía.
SEARCH_PAD = 6

# 9 ô hàng chờ, mỗi ô có hai vùng: THANH MÁU phía trên tướng và THÂN tướng.
# Tướng càng thấp thì thanh máu càng gần đáy vùng này.
BENCH_CENTERS_X = (423, 539, 655, 771, 887, 1003, 1119, 1235, 1351)
BENCH_BARS = [_norm(x - 52, 640, 104, 130) for x in BENCH_CENTERS_X]
BENCH_BODIES = [_norm(x - 34, 731, 68, 64) for x in BENCH_CENTERS_X]

REROLL_BUTTON = _norm(350, 1008, 180, 66)

# Biểu tượng mũi tên tròn trên nút Đổi Lại. Nó chỉ hiện khi shop đang mở, nên
# được dùng để biết có nên bấm phím roll hay không. Nó cũng cho biết thanh shop
# nằm ở đâu: có chế độ chơi đặt cả thanh lệch sang trái. Các tọa độ shop trong
# file này là của trận thường.
REROLL_ICON = _norm(480, 1016, 44, 40)

# -------------------------------------------------------------- Nhận diện
MATCH_THRESHOLD = 0.75
ICON_THRESHOLD = 0.75

# Màu xanh của thanh máu quân mình, theo HSV của OpenCV (H: 0-179).
HEALTH_HSV_LOW = (48, 150, 150)
HEALTH_HSV_HIGH = (75, 255, 255)
# Kích thước hợp lệ của thanh máu theo chuẩn 1080p. Giới hạn này loại bỏ các
# mảng xanh lớn (cỏ, hiệu ứng) và các đốm nhỏ.
HEALTH_MIN_W, HEALTH_MAX_W = 30, 100
HEALTH_MIN_H, HEALTH_MAX_H = 2, 14
# Khoảng hở ngang được nối lại, vì thanh máu có các vạch chia màu đen.
HEALTH_GAP = 5

# Nhận ra thân tướng khi game ẩn thanh máu (lúc giao tranh): tỷ lệ điểm ảnh là
# cạnh nét. Đo trên 32 ô ở game thật: ô có tướng từ 0.26 trở lên, ô trống tối đa
# 0.17 (sân có đệm ngồi). Tool dừng nhầm thì tăng số này, bỏ sót thì giảm.
BODY_EDGE_STRENGTH = 40
BODY_MIN_EDGES = 0.21

# ------------------------------------------------------- Độ trễ (giây)
ROLL_DELAY = 0.30          # chờ hiệu ứng lật thẻ
ROLL_TIMEOUT = 1.2         # chờ tối đa để shop đổi (phòng khi mạng chậm)
POLL_INTERVAL = 0.05
BENCH_CONFIRM_DELAY = 0.12 # khoảng cách giữa 2 lần xác nhận hàng chờ đầy
PRESS_HOLD = 0.04          # thời gian giữ phím
SETTLE_DELAY = 0.08        # khoảng cách 2 khung hình để biết thẻ đã lật xong
SHOP_TIMEOUT = 1.0         # shop ẩn lâu hơn mức này thì dừng
FOCUS_TIMEOUT = 3.0        # chờ cửa sổ game lên trước

# ------------------------------------------------------ Giới hạn an toàn
MAX_DEAD_ROLLS = 3         # roll liên tiếp mà shop không đổi

# ------------------------------------------------------------- Điều khiển
REROLL_KEY = "d"
HOTKEY_NAME = "F1"
HOTKEY_VK = 0x70           # mã phím ảo Windows: F1=0x70, F2=0x71, ...

# Tên file chạy của game: client TFT riêng và client LMHT.
GAME_EXES = ("tftclient-win64-shipping.exe", "league of legends.exe")
