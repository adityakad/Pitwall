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


def test_a_flood_of_addresses_leaves_nothing_behind():
    clock = Clock()
    limiter = RateLimiter(per_minute=5, per_day=50, daily_cap=300, clock=clock)
    answers = [limiter.check(f"10.0.{i >> 8}.{i & 255}") for i in range(50_000)]
    assert answers.count(None) == 300 and answers[-1] == "daily_cap"
    assert len(limiter._clients) == len(limiter._all) == 300  # only those let in
    clock.now += 86_401
    assert limiter.check("a") is None
    assert (len(limiter._clients), len(limiter._all)) == (1, 1)  # yesterday's are gone


def test_a_day_is_counted_from_each_request():
    clock = Clock()
    limiter = RateLimiter(per_minute=10, per_day=2, daily_cap=100, clock=clock)
    assert limiter.check("a") is None
    clock.now += 50_000
    assert limiter.check("a") is None
    clock.now += 40_000  # the first is over a day old, the second isn't
    assert [limiter.check("a") for _ in range(2)] == [None, "client_day"]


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


def test_prepared_answers_are_never_pushed_out():
    cache = AnswerCache(size=1, prepared=[response("Suggested?")])
    for i in range(5):
        cache.put(response(f"Question {i}?"))
    assert cache.get("suggested").cached is True
    assert cache.get("Question 4?") is not None and cache.get("Question 3?") is None


def test_forgetting_an_answer_leaves_the_prepared_ones():
    cache = AnswerCache(size=5, prepared=[response("How heavy is the car?")])
    cache.put(response("How long is the race?"))
    for question in ("How long is the race?", "How heavy is the car?", "Never asked?"):
        cache.forget(question)
    assert cache.get("How long is the race?") is None
    assert cache.alike("What is the race distance?") == []
    assert cache.get("How heavy is the car?") is not None
    assert [r.same_as for r in cache.alike("What is the mass of the car?")] == [
        "How heavy is the car?"
    ]


def test_an_answer_that_was_pushed_out_is_not_found_by_other_words():
    cache = AnswerCache(size=1)
    cache.put(response("How long is the race?"))
    assert [r.same_as for r in cache.alike("What is the race distance?")]
    cache.put(response("Second?"))
    assert cache.alike("What is the race distance?") == []


def test_cache_of_size_zero_stores_nothing():
    cache = AnswerCache(size=0)
    cache.put(response("q?"))
    assert cache.get("q?") is None
