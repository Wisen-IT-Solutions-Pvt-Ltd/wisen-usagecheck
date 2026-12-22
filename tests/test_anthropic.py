import pytest

from wisen_usagecheck import inspect_cache, inspect_reasoning, validate_usage

BREAKDOWN = {"ephemeral_5m_input_tokens": 150, "ephemeral_1h_input_tokens": 50}


def usage(**changes):
    return {
        "input_tokens": 100,
        "cache_creation_input_tokens": 200,
        "cache_read_input_tokens": 800,
        "output_tokens": 150,
        **changes,
    }


def codes(report):
    return [issue.code for issue in report.issues]


def test_mixed_cached_and_regular_input():
    report = validate_usage(usage(), "anthropic")
    assert (report.status, report.issues) == ("VALID", ())
    counts = report.normalized_usage
    assert counts.input_tokens == 1100
    assert counts.regular_input_tokens == 100
    assert counts.total_tokens == 1250
    assert counts.total_tokens_source == "calculated"


def test_no_caching():
    data = usage(cache_creation_input_tokens=0, cache_read_input_tokens=0)
    counts = validate_usage(data, "anthropic").normalized_usage
    assert (counts.input_tokens, counts.total_tokens) == (100, 250)


def test_documented_fields_are_recognized_and_not_added_twice():
    data = usage(
        service_tier="standard",
        inference_geo="global",
        speed="fast",
        server_tool_use={"web_search_requests": 1, "web_fetch_requests": 0},
        cache_creation=BREAKDOWN,
        output_tokens_details={"thinking_tokens": 40},
        iterations=[{"type": "message", "input_tokens": 100}, "unexpected"],
    )
    report = validate_usage(data, "anthropic")
    assert report.issues == ()
    assert report.normalized_usage.input_tokens == 1100
    assert report.normalized_usage.total_tokens == 1250


@pytest.mark.parametrize("kind", ["compaction", "advisor_message"])
def test_iterations_excluded_from_totals_give_a_warning(kind):
    data = usage(iterations=[{"type": kind}, {"type": "message"}])
    report = validate_usage(data, "anthropic")
    assert (report.status, codes(report)) == ("WARNING", ["EXCLUDED_ITERATION_USAGE"])
    assert kind in report.issues[0].message
    assert report.normalized_usage.completeness == "partial"


@pytest.mark.parametrize("state", ["absent", "null"])
@pytest.mark.parametrize("key", ["cache_read_input_tokens", "cache_creation_input_tokens"])
def test_missing_cache_field_leaves_total_unknown(key, state):
    data = usage(**{key: None})
    if state == "absent":
        del data[key]
    report = validate_usage(data, "anthropic")
    (issue,) = report.issues
    assert report.status == "WARNING" and not report.valid
    assert (issue.code, issue.field_path) == ("MISSING_CACHE_BREAKDOWN", key)
    assert state in issue.message
    counts = report.normalized_usage
    assert counts.input_tokens is None and counts.total_tokens is None
    assert counts.total_tokens_source is None
    assert counts.regular_input_tokens == 100


def test_cache_creation_mismatch():
    data = usage(cache_creation={**BREAKDOWN, "ephemeral_5m_input_tokens": 100})
    report = validate_usage(data, "anthropic")
    (issue,) = report.issues
    assert (issue.code, issue.expected, issue.actual) == ("CACHE_BREAKDOWN_MISMATCH", 200, 150)
    assert report.normalized_usage.total_tokens is None


def test_cache_creation_total_can_come_from_its_breakdown():
    data = usage(cache_creation=BREAKDOWN)
    del data["cache_creation_input_tokens"]
    report = inspect_cache(data, "anthropic")
    assert report.valid
    assert report.cache_write_tokens == 200
    assert report.cache_write_breakdown == BREAKDOWN


def test_inspect_cache_ratio_uses_total_input():
    assert inspect_cache(usage(), "anthropic").cache_read_ratio == 800 / 1100


def test_inspect_cache_does_not_repeat_the_missing_warning():
    data = usage()
    del data["cache_read_input_tokens"]
    report = inspect_cache(data, "anthropic")
    assert codes(report) == ["MISSING_CACHE_BREAKDOWN"]
    assert report.cache_read_ratio is None


def test_thinking_tokens():
    report = inspect_reasoning(usage(output_tokens_details={"thinking_tokens": 90}), "anthropic")
    assert (report.reasoning_tokens, report.output_tokens) == (90, 150)
    assert report.other_output_tokens == 60
    report = inspect_reasoning(usage(output_tokens_details={"thinking_tokens": 151}), "anthropic")
    assert codes(report) == ["REASONING_TOKENS_EXCEED_OUTPUT"]


@pytest.mark.parametrize(
    "changes, code, path",
    [
        ({"cache_creation": [1]}, "INVALID_DETAIL_OBJECT", "cache_creation"),
        ({"output_tokens_details": "x"}, "INVALID_DETAIL_OBJECT", "output_tokens_details"),
        (
            {"cache_creation": {"ephemeral_5m_input_tokens": -1}},
            "NEGATIVE_TOKEN_COUNT",
            "cache_creation.ephemeral_5m_input_tokens",
        ),
        ({"cache_read_input_tokens": 1.5}, "INVALID_TOKEN_TYPE", "cache_read_input_tokens"),
    ],
)
def test_invalid_nested_values(changes, code, path):
    (issue,) = validate_usage(usage(**changes), "anthropic").issues
    assert (issue.code, issue.field_path) == (code, path)


def test_openai_usage_is_not_read_with_anthropic_rules():
    data = {"input_tokens": 9, "input_tokens_details": {}, "output_tokens": 1}
    assert validate_usage(data, "anthropic").status == "UNSUPPORTED"


def test_total_tokens_is_not_an_anthropic_field():
    report = validate_usage(usage(total_tokens=7), "anthropic")
    assert report.valid
    assert report.normalized_usage.total_tokens == 1250
    assert report.normalized_usage.unknown_fields == ("total_tokens",)
