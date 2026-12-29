"""Check in code that an evidence quote really appears in the report.

We never trust the model's quote: we look for it in the report ourselves.
A quote counts only if it lies inside ONE report sentence, so it cannot be
stitched together from two places, and it must say something (not just "की गई").
"""
from typing import Optional

from .hindi_text import content_words, normalise, report_sentences

__all__ = ["MIN_QUOTE_WORDS", "normalise", "find_sentence", "quote_in_report"]

MIN_QUOTE_WORDS = 2  # a one-word quote ("है", "कार्य") proves nothing
MIN_CONTENT_WORDS = 1  # "की गई है" has 3 words but no content: it occurs in every report


def find_sentence(quote: Optional[str], report: str) -> Optional[str]:
    """Return the report sentence that contains the quote (as whole words), or None."""
    q = normalise(quote or "")
    if len(q.split()) < MIN_QUOTE_WORDS or len(content_words(q)) < MIN_CONTENT_WORDS:
        return None
    # Padding with spaces makes the match stop at word boundaries,
    # so a quote cannot start or end in the middle of a word.
    for sentence in report_sentences(report):
        if f" {q} " in f" {normalise(sentence)} ":
            return sentence
    return None


def quote_in_report(quote: Optional[str], report: str) -> bool:
    """True if the quote appears inside one sentence of the report (after normalising)."""
    return find_sentence(quote, report) is not None
