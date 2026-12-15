import threading
import time

import pytest
from fakes import FakeGame, art

from tft_roller import config, controls
from tft_roller.layout import GameLayout, Rect
from tft_roller.vision import ShopMatcher
from tft_roller.worker import RollBot, StopReason

TARGET = 1


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    for name in ("ROLL_DELAY", "POLL_INTERVAL", "BENCH_CONFIRM_DELAY", "SETTLE_DELAY"):
        monkeypatch.setattr(config, name, 0.001)
    for name in ("ROLL_TIMEOUT", "FOCUS_TIMEOUT"):
        monkeypatch.setattr(config, name, 0.02)
    monkeypatch.setattr(config, "SHOP_TIMEOUT", 0.2)


def make(shops, **kwargs):
    layout = GameLayout(1366, 768)
    game = FakeGame(layout, shops, **kwargs)
    stop = threading.Event()
    bot = RollBot(screen=game, keyboard=game, window=game, layout=layout,
                  matcher=ShopMatcher({"Jinx": [art(TARGET)]}, layout), stop=stop)
    return bot, game, stop


def test_rolls_until_the_target_shows_up():
    bot, game, _ = make([[2, 3, 4, 5, 6], [7, 8, 9, 10, 11], [2, TARGET, 4, TARGET, 5],
                         [12, 13, 14, 15, 16]])
    result = bot.run()
    assert result.reason is StopReason.TARGET_FOUND
    assert "Jinx (ô 2), Jinx (ô 4)" in result.message
    assert bot.rolls == 2 and game.keys == ["d", "d"]


def test_never_rolls_away_a_target_already_in_the_shop():
    bot, game, _ = make([[2, 3, TARGET, 5, 6], [7, 8, 9, 10, 11]])
    assert bot.run().reason is StopReason.TARGET_FOUND
    assert not game.keys


def test_waits_for_the_card_flip_before_deciding():
    # Sau khi bấm D: thẻ lật qua vài khung hình rồi mới hiện tướng cần tìm.
    bot, game, _ = make([[2, 3, 4, 5, 6], [TARGET, 8, 9, 10, 11], [12, 13, 14, 15, 16]])
    game.flip_frames = [[None, 8, 9, 10, 11], [20, 8, 9, 10, 11], [21, 8, 9, 10, 11]]
    assert bot.run().reason is StopReason.TARGET_FOUND
    assert len(game.keys) == 1


def test_stops_when_gold_runs_out():
    bot, game, _ = make([[i, i + 1, i + 2, i + 3, i + 4] for i in range(10, 60, 5)], gold=5)
    assert bot.run().reason is StopReason.ROLL_FAILED
    assert bot.rolls == 2
    assert len(game.keys) == 2 + config.MAX_DEAD_ROLLS


@pytest.mark.parametrize("combat", [False, True])
def test_full_bench_stops_before_rolling(combat):
    bot, game, _ = make([[2, 3, 4, 5, 6]], bench=9, combat=combat)
    assert bot.run().reason is StopReason.BENCH_FULL
    assert not game.keys


def test_target_is_reported_even_with_a_full_bench():
    bot, _, _ = make([[TARGET, 3, 4, 5, 6]], bench=9)
    assert bot.run().reason is StopReason.TARGET_FOUND


def test_no_key_while_the_shop_is_hidden():
    bot, game, _ = make([[2, 3, 4, 5, 6]])
    game.shop_open = False
    assert bot.run().reason is StopReason.SHOP_HIDDEN
    assert not game.keys


def test_no_key_without_focus():
    bot, game, _ = make([[2, 3, 4, 5, 6]])
    game.foreground = False
    assert bot.run().reason is StopReason.FOCUS_LOST
    assert not game.keys


def test_moved_window_stops():
    bot, game, _ = make([[2, 3, 4, 5, 6], [7, 8, 9, 10, 11]])
    game.after_key = lambda: setattr(game, "region", Rect(50, 0, 1366, 768))
    assert bot.run().reason is StopReason.WINDOW_CHANGED
    assert len(game.keys) == 1


def test_stop_interrupts_a_long_wait(monkeypatch):
    monkeypatch.setattr(config, "ROLL_DELAY", 30)
    bot, game, stop = make([[2, 3, 4, 5, 6]])
    results = []
    thread = threading.Thread(target=lambda: results.append(bot.run()))
    thread.start()
    time.sleep(0.4)
    started = time.monotonic()
    stop.set()
    thread.join(5)
    assert time.monotonic() - started < 0.2
    assert results[0].reason is StopReason.USER and len(game.keys) == 1


class FakeInput:
    FAILSAFE = True

    def __init__(self, fail_on_down=False):
        self.events, self.fail_on_down = [], fail_on_down

    def keyDown(self, key, _pause):
        self.events.append(("down", key))
        if self.fail_on_down and key == "d":
            raise controls.FailSafeException()

    def keyUp(self, key, _pause):
        self.events.append(("up", key))


def test_key_is_always_released(monkeypatch):
    fake = FakeInput(fail_on_down=True)
    monkeypatch.setattr(controls, "pydirectinput", fake)
    with pytest.raises(controls.FailSafeException):
        controls.Keyboard(threading.Event()).press("d")
    # F24 đi trước để bộ gõ Telex không ghép hai lần D thành "đ".
    assert fake.events == [("down", "f24"), ("up", "f24"), ("down", "d"), ("up", "d")]
    assert fake.FAILSAFE


def test_no_key_once_stopped(monkeypatch):
    fake = FakeInput()
    monkeypatch.setattr(controls, "pydirectinput", fake)
    stop = threading.Event()
    stop.set()
    controls.Keyboard(stop).press("d")
    assert not fake.events
