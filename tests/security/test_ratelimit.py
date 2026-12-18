"""Sliding-window limits with a controlled clock."""

import pytest

from services.api.security.ratelimit import Limiter, RateLimits, SlidingWindow


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_window_slides_and_tells_how_long_to_wait():
    clock = Clock()
    window = SlidingWindow(clock)
    assert [window.hit("k", 2) for _ in range(3)] == [0, 0, 61]
    clock.now += 30
    assert window.retry_after("k", 2) == 31
    clock.now += 31
    assert window.hit("k", 2) == 0


def test_memory_is_bounded():
    clock = Clock()
    window = SlidingWindow(clock, max_keys=2)
    assert window.hit("a", 5) == 0 and window.hit("b", 5) == 0
    assert window.hit("c", 5) == 60  # full and nothing stale
    clock.now += 61
    assert window.hit("c", 5) == 0  # stale keys were dropped
    assert set(window.events) == {"c"}


def test_reads_and_writes_have_separate_budgets():
    limiter = Limiter(RateLimits(reads_per_minute=1, writes_per_minute=1), Clock())
    assert limiter.request("t", "u", "GET") == 0
    assert limiter.request("t", "u", "POST") == 0
    assert limiter.request("t", "u", "get") > 0 and limiter.request("t", "u", "PATCH") > 0
    assert limiter.request("t", "other", "GET") == 0


@pytest.mark.parametrize("value", [0, 100_001])
def test_limits_are_bounded(value):
    with pytest.raises(ValueError):
        RateLimits(reads_per_minute=value)
