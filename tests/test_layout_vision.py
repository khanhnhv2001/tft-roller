from pathlib import Path

import cv2
import numpy as np
import pytest
from fakes import FakeGame, art

from capture_templates import cut_art, draw_overlay, save_template
from tft_roller.layout import GameLayout
from tft_roller.vision import (
    ShopDetector, ShopMatcher, TemplateError, bench_occupied, load_templates, name_key,
    parse_names, read_image, shop_unchanged,
    template_files,
)

SIZES = [(1920, 1080), (2560, 1440), (1366, 768), (1280, 720),
         (1920, 1200), (3440, 1440)]
every_size = pytest.mark.parametrize("size", SIZES)


@every_size
def test_regions_stay_inside_the_game(size):
    layout = GameLayout(*size)
    for r in (layout.shop_slots + layout.shop_search + layout.bench_bars
              + layout.bench_bodies + [layout.reroll]):
        assert r.x >= 0 and r.y >= 0 and r.w > 0 and r.h > 0
        assert r.x + r.w <= size[0] and r.y + r.h <= size[1]


def test_offsets_for_other_aspect_ratios():
    ultrawide = GameLayout(3440, 1440)
    assert (ultrawide.offset_x, ultrawide.offset_y) == (440, 0)
    tall = GameLayout(1920, 1200)
    assert (tall.offset_x, tall.offset_y) == (0, 120)
    assert tall.shop_slots[0].y == 928 + 120


@every_size
def test_base_templates_match_at_every_size(size):
    layout = GameLayout(*size)
    frame = FakeGame(layout, [[1, 2, 3, None, 1]]).grab()
    matcher = ShopMatcher({"Jinx": [art(1)], "Vi": [art(99)]}, layout)
    assert [(m.slot, m.name) for m in matcher.scan(frame)] == [(0, "Jinx"), (4, "Jinx")]


def test_dimmed_card_still_matches():
    layout = GameLayout(1366, 768)
    frame = (FakeGame(layout, [[1, 2, 3, 4, 5]]).grab() * 0.5).astype(np.uint8)
    assert [m.slot for m in ShopMatcher({"Jinx": [art(1)]}, layout).scan(frame)] == [0]


@every_size
@pytest.mark.parametrize("count", [0, 1, 8, 9])
@pytest.mark.parametrize("combat", [False, True])
def test_bench_count(size, count, combat):
    layout = GameLayout(*size)
    frame = FakeGame(layout, [[None] * 5], bench=count, combat=combat).grab()
    assert sum(bench_occupied(frame, layout)) == count


def test_green_arena_is_not_a_health_bar():
    layout = GameLayout(1920, 1080)
    frame = np.full((1080, 1920, 3), (18, 255, 0), np.uint8)
    assert not any(bench_occupied(frame, layout))


def test_shop_unchanged():
    layout = GameLayout(1366, 768)
    a = FakeGame(layout, [[1, 2, 3, 4, None]]).grab()
    b = FakeGame(layout, [[1, 2, 3, 5, None]]).grab()
    assert shop_unchanged(a, a, layout)
    assert not shop_unchanged(a, b, layout)
    full = FakeGame(layout, [[1, 2, 3, 4, 5]]).grab()
    assert shop_unchanged(full, (full * 0.5).astype(np.uint8), layout)


def test_names():
    assert name_key("Kai'Sa") == name_key("kai sa") == "kaisa"
    assert parse_names(" Jinx, vi,,JINX , Kai'Sa") == ["Jinx", "vi", "Kai'Sa"]


@every_size
def test_captured_templates_round_trip(size, tmp_path):
    folder = tmp_path / "ảnh mẫu"  # đường dẫn có dấu
    layout = GameLayout(*size)
    frame = FakeGame(layout, [[1, 2, 3, 4, 5]]).grab()
    cuts = cut_art(frame, layout)
    save_template("Kai'Sa", cuts[0], folder)
    assert save_template("Kai'Sa", cuts[1], folder).name == "Kai'Sa_2.png"

    templates = load_templates(["kaisa"], folder)
    matcher = ShopMatcher(templates, layout)
    assert [m.slot for m in matcher.scan(frame)] == [0, 1]
    assert draw_overlay(frame, layout, matcher).shape == frame.shape
    with pytest.raises(TemplateError, match="Vi"):
        load_templates(["kaisa", "Vi"], folder)


def test_oversized_template_is_reported():
    with pytest.raises(TemplateError, match="quá lớn"):
        ShopMatcher({"Jinx": [art(1, 400, 300)]}, GameLayout(1920, 1080))


# Dải hàng chờ cắt từ game thật (cửa sổ 1366x768). X: có tướng, .: trống,
# ?: bị bảng mô tả che hoặc tướng đang được kéo đi nên không xét.
REAL_BENCHES = {
    "combat_home": ".XXXX....",
    "combat_away": "..X??????",
    "planning": "XXXXXX...",
    "combat_start": "XXXX?....",
}


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (2560, 1440), (1280, 720)])
@pytest.mark.parametrize("name", REAL_BENCHES)
def test_real_benches(name, size):
    frame = np.zeros((768, 1366, 3), np.uint8)
    strip = read_image(Path(__file__).parent / "data" / f"{name}.png")
    frame[440:440 + strip.shape[0], 250:250 + strip.shape[1]] = strip
    found = bench_occupied(cv2.resize(frame, size), GameLayout(*size))
    for slot, (expected, actual) in enumerate(zip(REAL_BENCHES[name], found), 1):
        if expected != "?":
            assert actual == (expected == "X"), f"ô {slot}"


# Dải cửa hàng cắt từ game thật, đối chiếu với các ảnh trong templates/.
REAL_SHOPS = {
    "shop_1": ["Zoe", "Katarina", "Katarina", "Renekton", "Ziggs"],
    "shop_2": ["Lillia", "Gragas", "Kennen", "Taric", "Karthus"],
    "shop_3": ["Kayn", "Gnar", "Gragas", "Olaf", "Karthus"],
    "shop_4": [None, None, "Gragas", None, "Karthus"],  # 3 ô đã mua
}


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (1280, 720)])
@pytest.mark.parametrize("name", REAL_SHOPS)
def test_real_shops(name, size):
    files = template_files()
    if any(c and name_key(c) not in files for c in REAL_SHOPS[name]):
        pytest.skip("templates/ chưa có đủ ảnh")
    frame = np.zeros((768, 1366, 3), np.uint8)
    strip = read_image(Path(__file__).parent / "data" / f"{name}.png")
    frame[655:655 + strip.shape[0], 385:385 + strip.shape[1]] = strip
    templates = {key: [read_image(p) for p in paths] for key, paths in files.items()}
    matcher = ShopMatcher(templates, GameLayout(*size))
    found = {m.slot: m.name for m in matcher.scan(cv2.resize(frame, size))}
    assert found == {i: name_key(c) for i, c in enumerate(REAL_SHOPS[name]) if c}


# Cả thanh dưới màn hình, cắt từ game thật: (shop hiện?, độ lệch ở 1366, tướng).
REAL_SCREENS = {
    "screen_normal": (True, 0, ["zoe", "katarina", "katarina", "renekton", "ziggs"]),
    "screen_pve": (True, -74, ["kennen", "kennen", "zoe", "varus", None]),
    "screen_augment": (False, 0, []),
    "screen_selling": (False, 0, []),
}


@pytest.mark.parametrize("size", [(1366, 768), (1920, 1080), (2560, 1440), (1280, 720)])
@pytest.mark.parametrize("name", REAL_SCREENS)
def test_shop_is_located_in_every_game_mode(name, size):
    visible, dx, champions = REAL_SCREENS[name]
    frame = np.zeros((768, 1366, 3), np.uint8)
    strip = read_image(Path(__file__).parent / "data" / f"{name}.png")
    frame[655:655 + strip.shape[0], 160:160 + strip.shape[1]] = strip
    frame, layout = cv2.resize(frame, size), GameLayout(*size)
    assert ShopDetector(layout).locate(frame) == visible
    assert abs(layout.shop_dx - dx * size[0] / 1366) <= 3
    files = template_files()
    if not visible or any(c and c not in files for c in champions):
        return
    matcher = ShopMatcher({k: [read_image(p) for p in v] for k, v in files.items()}, layout)
    found = {m.slot: m.name for m in matcher.scan(frame)}
    assert found == {i: c for i, c in enumerate(champions) if c}
