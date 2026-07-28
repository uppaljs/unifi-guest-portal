from app.ratelimit import RateLimiter


def test_allows_up_to_max():
    clock = [1000.0]
    rl = RateLimiter(max_attempts=3, window_s=60, now=lambda: clock[0])
    assert rl.check("k") and rl.check("k") and rl.check("k")


def test_blocks_beyond_max_in_window():
    clock = [1000.0]
    rl = RateLimiter(max_attempts=3, window_s=60, now=lambda: clock[0])
    rl.check("k"); rl.check("k"); rl.check("k")
    assert rl.check("k") is False


def test_allows_again_after_window():
    clock = [1000.0]
    rl = RateLimiter(max_attempts=2, window_s=60, now=lambda: clock[0])
    rl.check("k"); rl.check("k")
    assert rl.check("k") is False
    clock[0] += 61
    assert rl.check("k") is True


def test_keys_isolated():
    clock = [1000.0]
    rl = RateLimiter(max_attempts=1, window_s=60, now=lambda: clock[0])
    assert rl.check("a") is True
    assert rl.check("b") is True
    assert rl.check("a") is False


def test_reset():
    clock = [1000.0]
    rl = RateLimiter(max_attempts=1, window_s=60, now=lambda: clock[0])
    rl.check("a")
    rl.reset("a")
    assert rl.check("a") is True
