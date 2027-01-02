"""Contracts for verifying provider quotes against report text."""

from backend.evidence import find_sentence, quote_in_report


def test_quote_match_ignores_spacing_and_punctuation():
    report = "The pump, near the school, was repaired."

    assert quote_in_report("pump near the school", report)
    assert find_sentence("pump near the school", report) == "The pump, near the school, was repaired"


def test_quote_cannot_match_inside_a_longer_word():
    assert not quote_in_report("pump was", "The waterpump was repaired.")


def test_quote_cannot_be_stitched_across_report_sentences():
    assert not quote_in_report("pump repaired", "The pump was inspected. It was repaired later.")


def test_quote_needs_content_beyond_common_function_words():
    assert not quote_in_report("की गई है", "हैंडपंप की गई है")
    assert not quote_in_report("repaired", "The pump was repaired.")
