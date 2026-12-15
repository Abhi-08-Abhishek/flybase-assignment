import pytest
from google.genai import errors

import app.llm as llm


class FakeTime:
    def __init__(self):
        self.now = 0.0

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


def make(rpm):
    time = FakeTime()
    return time, llm.RateLimiter(rpm, clock=time.clock, sleep=time.sleep)


def test_sixteenth_call_waits_for_the_first_to_leave_the_minute():
    time, limiter = make(15)
    for _ in range(15):
        assert limiter.acquire()
    assert time.now == 0
    assert limiter.acquire()
    assert time.now == pytest.approx(60, abs=0.2)


def test_zero_means_no_limit():
    time, limiter = make(0)
    assert all(limiter.acquire() for _ in range(100)) and time.now == 0


def test_interactive_calls_give_up_instead_of_waiting_long():
    time, limiter = make(3)
    limiter.acquire(3)
    assert limiter.acquire(3, max_wait=10) is False
    assert time.now == 0


def test_asking_for_more_slots_than_the_limit_still_finishes():
    time, limiter = make(2)
    assert limiter.acquire(3)


@pytest.mark.parametrize("error,reason", [
    (errors.ClientError(429, {"error": {}}), "rate limit"),
    (errors.ClientError(403, {"error": {}}), "API key rejected"),
    (errors.ServerError(503, {"error": {}}), "AI service busy"),
    (TimeoutError(), "AI timed out"),
    (ValueError("bad json"), "invalid AI reply"),
])
def test_errors_have_a_short_reason(error, reason):
    assert llm.describe_error(error) == reason


def test_no_key_means_no_client():
    assert llm.get_client() is None
