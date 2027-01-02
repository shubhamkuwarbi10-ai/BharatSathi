"""Contracts for future promises and their dates in report text."""

from backend.hindi_dates import is_future, is_vague_future, promise_date_kind, promised_date


def test_future_promise_without_a_date_is_vague():
    text = "नाली का निर्माण जल्द कराया जाएगा"

    assert is_future(text)
    assert is_vague_future(text)
    assert promise_date_kind(text) is None


def test_future_promise_with_a_completion_date_is_not_vague():
    text = "नाली का निर्माण 15 मार्च 2027 तक कराया जाएगा"

    assert is_future(text)
    assert not is_vague_future(text)
    assert promised_date(text) == "15 मार्च 2027 तक"
    assert promise_date_kind(text) == "by"


def test_start_date_is_reported_as_from_not_by():
    text = "पाइपलाइन का काम 15 मार्च 2027 से शुरू होगा"

    assert promised_date(text) == "15 मार्च 2027 से"
    assert promise_date_kind(text) == "from"


def test_non_promise_does_not_produce_a_promise_date():
    text = "पाइपलाइन का काम 15 मार्च 2027 को शुरू हुआ"

    assert not is_future(text)
    assert promised_date(text) is None
