import copy
import json

import pytest

from wisen_usagecheck import normalize_usage, validate_usage

OPENAI = {
    "input_tokens": 1100,
    "input_tokens_details": {"cached_tokens": 800, "cache_write_tokens": 200},
    "output_tokens": 150,
    "output_tokens_details": {"reasoning_tokens": 90},
    "total_tokens": 1250,
}
ANTHROPIC = {
    "input_tokens": 100,
    "cache_creation_input_tokens": 200,
    "cache_read_input_tokens": 800,
    "output_tokens": 150,
    "output_tokens_details": {"thinking_tokens": 90},
}
CASES = [(OPENAI, "openai"), (ANTHROPIC, "anthropic")]


@pytest.mark.parametrize("usage, provider", CASES)
def test_same_request_normalizes_the_same_way(usage, provider):
    counts = normalize_usage(usage, provider)
    assert counts.provider == provider
    assert counts.input_tokens == 1100
    assert counts.regular_input_tokens == 100
    assert counts.cache_read_tokens == 800
    assert counts.cache_write_tokens == 200
    assert counts.output_tokens == 150
    assert counts.reasoning_tokens == 90
    assert counts.other_output_tokens == 60
    assert counts.total_tokens == 1250
    assert counts.completeness == "complete"


def test_absent_null_zero_and_invalid_are_distinguishable():
    usage = {"input_tokens": 0, "output_tokens": None, "cache_read_input_tokens": "5"}
    report = validate_usage(usage, "anthropic")
    fields = report.normalized_usage.provider_fields
    assert fields == {"input_tokens": 0, "output_tokens": None}
    states = {issue.field_path: (issue.code, issue.actual) for issue in report.issues}
    assert states["output_tokens"] == ("MISSING_REQUIRED_FIELD", "null")
    assert states["cache_read_input_tokens"] == ("INVALID_TOKEN_TYPE", "str")
    assert states["cache_creation_input_tokens"][0] == "MISSING_CACHE_BREAKDOWN"


def test_provider_fields_keep_original_names():
    fields = normalize_usage(OPENAI, "openai").provider_fields
    assert fields["input_tokens_details.cached_tokens"] == 800
    assert fields["output_tokens_details.reasoning_tokens"] == 90


def test_other_output_is_unknown_without_reasoning():
    counts = normalize_usage({"output_tokens": 5}, "openai")
    assert counts.other_output_tokens is None
    assert counts.completeness == "partial"


def test_only_null_counts_are_unavailable():
    usage = {"input_tokens": None, "output_tokens": None}
    assert normalize_usage(usage, "openai").completeness == "unavailable"


@pytest.mark.parametrize("usage, provider", CASES)
def test_input_is_not_changed(usage, provider):
    before = copy.deepcopy(usage)
    report = validate_usage(usage, provider)
    report.to_dict()["normalized_usage"]["provider_fields"].clear()
    assert usage == before
    assert report.normalized_usage.provider_fields


@pytest.mark.parametrize("usage, provider", CASES)
def test_serialization_ignores_input_key_order(usage, provider):
    usage = {**usage, "b_new": 1, "a_new": 2}
    reordered = dict(reversed(usage.items()))
    text = validate_usage(usage, provider).to_json()
    assert text == validate_usage(reordered, provider).to_json()
    data = json.loads(text)
    assert data["normalized_usage"]["total_tokens"] == 1250
    assert data["normalized_usage"]["unknown_fields"] == ["a_new", "b_new"]
