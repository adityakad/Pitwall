from pitwall.answer.models import AskResponse
from pitwall.limits import AnswerCache, RateLimiter


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


def test_per_minute_limit_resets_after_a_minute():
    clock = Clock()
    limiter = RateLimiter(per_minute=2, per_day=100, daily_cap=100, clock=clock)
    assert [limiter.check("a") for _ in range(3)] == [None, None, "client_minute"]
    assert limiter.check("b") is None  # other clients unaffected
    clock.now += 61
    assert limiter.check("a") is None


def test_per_day_and_global_caps():
    clock = Clock()
    limiter = RateLimiter(per_minute=100, per_day=3, daily_cap=5, clock=clock)
    assert [limiter.check("a") for _ in range(4)] == [None, None, None, "client_day"]
    assert [limiter.check("b") for _ in range(3)] == [None, None, "daily_cap"]
    clock.now += 86_401
    assert limiter.check("a") is None


def test_refused_requests_are_not_counted():
    clock = Clock()
    limiter = RateLimiter(per_minute=1, per_day=2, daily_cap=100, clock=clock)
    assert limiter.check("a") is None
    for _ in range(5):
        assert limiter.check("a") == "client_minute"
    clock.now += 61
    assert limiter.check("a") is None  # the 5 refusals didn't use up the daily allowance


def response(question):
    return AskResponse(question=question, answer="a", refused=False, retrieval_setup="s")


def test_cache_normalises_questions_and_evicts_oldest():
    cache = AnswerCache(size=2)
    cache.put(response("What is the pit lane speed limit?"))
    assert cache.get("what is the  pit lane speed limit").cached is True
    cache.put(response("Second?"))
    cache.get("What is the pit lane speed limit?")  # touch: now most recent
    cache.put(response("Third?"))
    assert cache.get("Second?") is None
    assert cache.get("What is the pit lane speed limit?") is not None


def test_cache_of_size_zero_stores_nothing():
    cache = AnswerCache(size=0)
    cache.put(response("q?"))
    assert cache.get("q?") is None
