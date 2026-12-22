import pytest

from wisen_usagecheck import inspect_cache, inspect_reasoning, validate_usage

# The usage example from OpenAI's prompt caching guide, with output added.
DOCUMENTED = {
    "input_tokens": 12000,
    "input_tokens_details": {
        "cached_tokens": 4000,
        "cache_write_tokens": 7000,
        "cache_write_tokens_details": {"ttl_30m_tokens": 3000, "ttl_12h_tokens": 4000},
    },
    "output_tokens": 500,
    "output_tokens_details": {"reasoning_tokens": 200},
    "total_tokens": 12500,
}


def usage(**changes):
    return {"input_tokens": 1000, "output_tokens": 250, "total_tokens": 1250, **changes}


def codes(report):
    return [issue.code for issue in report.issues]


def test_documented_example_is_valid():
    report = validate_usage(DOCUMENTED, "openai")
    assert (report.status, report.valid, report.issues) == ("VALID", True, ())
    counts = report.normalized_usage
    assert counts.input_tokens == 12000
    assert counts.regular_input_tokens == 1000
    assert counts.cache_read_tokens == 4000
    assert counts.cache_write_tokens == 7000
    assert counts.reasoning_tokens == 200
    assert counts.other_output_tokens == 300
    assert (counts.total_tokens, counts.total_tokens_source) == (12500, "reported")


def test_missing_detail_objects_are_not_an_error():
    report = validate_usage(usage(), "openai")
    assert report.valid
    assert report.normalized_usage.cache_read_tokens is None
    assert report.normalized_usage.regular_input_tokens is None


def test_total_mismatch():
    report = validate_usage(usage(output_tokens=300, total_tokens=1000), "openai")
    (issue,) = report.issues
    assert report.status == "INVALID"
    assert (issue.code, issue.field_path) == ("TOKEN_TOTAL_MISMATCH", "total_tokens")
    assert (issue.expected, issue.actual) == (1300, 1000)
    assert report.normalized_usage.total_tokens is None
    assert report.normalized_usage.completeness == "invalid"


@pytest.mark.parametrize("missing", ["input_tokens", "output_tokens"])
def test_total_is_not_checked_when_a_part_is_missing(missing):
    data = usage(total_tokens=5)
    del data[missing]
    assert codes(validate_usage(data, "openai")) == ["MISSING_REQUIRED_FIELD"]


def test_missing_total_is_calculated_and_labeled():
    report = validate_usage({"input_tokens": 10, "output_tokens": 5}, "openai")
    assert report.status == "INCOMPLETE"
    counts = report.normalized_usage
    assert (counts.total_tokens, counts.total_tokens_source) == (15, "calculated")
    assert counts.completeness == "partial"


def test_invalid_total_is_not_replaced():
    report = validate_usage(usage(total_tokens="1250"), "openai")
    assert report.normalized_usage.total_tokens is None


@pytest.mark.parametrize(
    "details, total",
    [
        ({"cached_tokens": 1001}, 1001),
        ({"cache_write_tokens": 1001}, 1001),
        ({"cached_tokens": 600, "cache_write_tokens": 500}, 1100),
    ],
)
def test_cache_cannot_exceed_input(details, total):
    report = validate_usage(usage(input_tokens_details=details), "openai")
    (issue,) = report.issues
    assert (issue.code, issue.actual) == ("CACHED_TOKENS_EXCEED_INPUT", total)


def test_cache_equal_to_input_is_valid():
    details = {"cached_tokens": 600, "cache_write_tokens": 400}
    report = validate_usage(usage(input_tokens_details=details), "openai")
    assert report.valid
    assert report.normalized_usage.regular_input_tokens == 0


@pytest.mark.parametrize(
    "parent, parts, written, found",
    [
        (300, {"ttl_30m_tokens": 100, "ttl_12h_tokens": 100}, None, ["CACHE_BREAKDOWN_MISMATCH"]),
        # Known parts above the parent are wrong even if another part is missing.
        (300, {"ttl_30m_tokens": 301}, None, ["CACHE_BREAKDOWN_MISMATCH"]),
        (300, {"ttl_30m_tokens": 100}, 300, []),
        # A lifetime this version does not know could explain the difference.
        (
            300,
            {"ttl_30m_tokens": 100, "ttl_12h_tokens": 100, "ttl_7d_tokens": 100},
            300,
            ["UNKNOWN_USAGE_FIELD"],
        ),
        ("absent", {"ttl_30m_tokens": 100, "ttl_12h_tokens": 200}, 300, []),
        (None, {"ttl_30m_tokens": 100, "ttl_12h_tokens": 200}, 300, []),
        ("absent", {"ttl_30m_tokens": 100}, None, []),
        ("300", {"ttl_30m_tokens": 100, "ttl_12h_tokens": 200}, None, ["INVALID_TOKEN_TYPE"]),
    ],
)
def test_cache_write_breakdown(parent, parts, written, found):
    details = {"cached_tokens": 0, "cache_write_tokens_details": parts}
    if parent != "absent":
        details["cache_write_tokens"] = parent
    report = validate_usage(usage(input_tokens_details=details), "openai")
    assert codes(report) == found
    assert report.normalized_usage.cache_write_tokens == written


def test_reasoning_cannot_exceed_output():
    data = usage(output_tokens_details={"reasoning_tokens": 251})
    report = inspect_reasoning(data, "openai")
    assert codes(report) == ["REASONING_TOKENS_EXCEED_OUTPUT"]
    assert report.issues[0].field_path == "output_tokens_details.reasoning_tokens"
    assert report.other_output_tokens is None


def test_unknown_fields_keep_the_report_valid():
    report = validate_usage(usage(zeta={"a": 1}, alpha=3), "openai")
    assert report.valid and not report.has_warnings
    assert codes(report) == ["UNKNOWN_USAGE_FIELD"] * 2
    assert report.normalized_usage.unknown_fields == ("alpha", "zeta")


def test_all_zero_is_valid():
    data = {
        "input_tokens": 0,
        "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 0},
        "output_tokens": 0,
        "total_tokens": 0,
    }
    report = inspect_cache(data, "openai")
    assert report.valid
    assert report.cache_read_tokens == 0
    assert report.cache_read_ratio is None


def test_anthropic_usage_is_not_read_with_openai_rules():
    data = {"input_tokens": 100, "cache_read_input_tokens": 800, "output_tokens": 5}
    report = validate_usage(data, "openai")
    assert report.status == "UNSUPPORTED"
    assert codes(report) == ["UNSUPPORTED_USAGE_SHAPE"]
    assert report.normalized_usage.input_tokens is None


def test_inspect_cache():
    report = inspect_cache(usage(input_tokens_details={"cached_tokens": 750}), "openai")
    assert report.valid
    assert report.cache_read_ratio == 0.75
    assert report.cache_write_tokens is None
    assert codes(report) == ["MISSING_CACHE_BREAKDOWN"]
    assert "writes" in report.issues[0].message and "reads" not in report.issues[0].message

    full = inspect_cache(DOCUMENTED, "openai")
    assert full.issues == ()
    assert full.cache_write_breakdown == {"ttl_30m_tokens": 3000, "ttl_12h_tokens": 4000}


def test_no_cache_ratio_from_contradictory_counts():
    report = inspect_cache(usage(input_tokens_details={"cached_tokens": 2000}), "openai")
    assert report.status == "INVALID"
    assert report.cache_read_ratio is None


def test_inspect_reasoning_missing_versus_zero():
    missing = inspect_reasoning(usage(), "openai")
    assert missing.reasoning_tokens is None and missing.valid
    assert codes(missing) == ["MISSING_REASONING_BREAKDOWN"]
    zero = inspect_reasoning(usage(output_tokens_details={"reasoning_tokens": 0}), "openai")
    assert (zero.reasoning_tokens, zero.other_output_tokens, zero.issues) == (0, 250, ())
