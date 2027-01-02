"""Base provider behavior that every backend implementation inherits."""

import pytest

from backend.providers.base import OCR_NEEDS_KEY_HI, Provider, ProviderError


def test_provider_methods_that_need_an_implementation_fail_explicitly():
    provider = Provider()

    with pytest.raises(NotImplementedError):
        provider.split_demands("complaint")
    with pytest.raises(NotImplementedError):
        provider.label_demands("complaint", "report", ["demand"])
    with pytest.raises(NotImplementedError):
        provider.draft_feedback(None)


def test_provider_without_ocr_raises_the_user_facing_capability_error():
    with pytest.raises(ProviderError) as caught:
        Provider().extract_text(b"image bytes", "image/png")

    assert str(caught.value) == OCR_NEEDS_KEY_HI


def test_provider_base_declares_ocr_as_unsupported():
    assert Provider.supports_ocr is False
