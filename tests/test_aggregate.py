import json

import pytest

from wisen_usagecheck import aggregate_usage

OPENAI = {
    "input_tokens": 1200,
    "input_tokens_details": {"cached_tokens": 400},
    "output_tokens": 300,
    "output_tokens_details": {"reasoning_tokens": 100},
    "total_tokens": 1500,
}
CLAUDE = {
    "input_tokens": 100,
    "cache_creation_input_tokens": 200,
    "cache_read_input_tokens": 800,
    "output_tokens": 150,
    "output_tokens_details": {"thinking_tokens": 50},
}


def record(provider, usage, **extra):
    return {"provider": provider, "usage": usage, **extra}


def totals(report):
    return report.total_input_tokens, report.total_output_tokens, report.total_tokens


def counts(report):
    return (
        report.valid_record_count,
        report.invalid_record_count,
        report.incomplete_record_count,
    )


def codes(report):
    return [issue.code for issue in report.issues]


@pytest.mark.parametrize(
    "records, expected",
    [
        ([record("openai", OPENAI)] * 3, (3600, 900, 4500)),
        ([record("anthropic", CLAUDE)] * 2, (2200, 300, 2500)),
        ([record("openai", OPENAI), record("anthropic", CLAUDE)], (2300, 450, 2750)),
    ],
)
def test_complete_aggregates(records, expected):
    report = aggregate_usage(records)
    assert totals(report) == expected
    assert report.request_count == len(records)
    assert counts(report) == (len(records), 0, 0)
    assert (report.completeness, report.issues) == ("complete", ())


def test_incomplete_records_add_only_what_is_known():
    no_cache_fields = {"input_tokens": 100, "output_tokens": 7}
    report = aggregate_usage(
        [record("openai", OPENAI), record("anthropic", no_cache_fields), record("openai", None)]
    )
    assert totals(report) == (1200, 307, 1500)
    assert counts(report) == (1, 0, 2)
    assert report.completeness == "partial"
    assert codes(report)[-1] == "PARTIAL_AGGREGATE"
    paths = [issue.field_path for issue in report.issues]
    assert "records[1].usage.cache_read_input_tokens" in paths
    assert "records[2].usage" in paths


def test_unknown_totals_are_none_not_zero():
    assert totals(aggregate_usage([record("anthropic", None)])) == (None, None, None)


def test_missing_openai_total_is_calculated_but_not_verified():
    report = aggregate_usage([record("openai", {"input_tokens": 10, "output_tokens": 5})])
    assert totals(report) == (10, 5, 15)
    assert (counts(report), report.completeness) == ((0, 0, 1), "partial")


@pytest.mark.parametrize(
    "bad, code, path",
    [
        (
            record("openai", {**OPENAI, "total_tokens": 1}),
            "TOKEN_TOTAL_MISMATCH",
            "records[1].usage.total_tokens",
        ),
        (record("gemini", OPENAI), "UNSUPPORTED_PROVIDER", "records[1].provider"),
        (record("openai", {"prompt_tokens": 1}), "UNSUPPORTED_USAGE_SHAPE", "records[1].usage"),
        (record("openai", [1]), "INVALID_RECORD", "records[1]"),
        ({"usage": OPENAI}, "INVALID_RECORD", "records[1]"),
        ("text", "INVALID_RECORD", "records[1]"),
    ],
)
def test_invalid_records_are_excluded(bad, code, path):
    report = aggregate_usage([record("openai", OPENAI), bad])
    assert totals(report) == (1200, 300, 1500)
    assert counts(report) == (1, 1, 0)
    assert report.has_errors and report.completeness == "partial"
    assert (report.issues[0].code, report.issues[0].field_path) == (code, path)


def test_duplicates_need_a_repeated_id():
    same = record("openai", OPENAI, id="resp_1")
    report = aggregate_usage([same, record("anthropic", CLAUDE, id="resp_1"), same])
    assert codes(report) == ["POSSIBLE_DUPLICATE_RECORD"]
    assert report.issues[0].field_path == "records[2].id"
    assert "resp_1" not in report.to_json()
    assert report.request_count == 3 and report.total_input_tokens == 3500
    for unusable in (None, "", 5):
        assert aggregate_usage([record("openai", OPENAI, id=unusable)] * 2).issues == ()


def test_empty():
    report = aggregate_usage([])
    assert (report.request_count, totals(report)) == (0, (0, 0, 0))
    assert (report.completeness, report.issues) == ("empty", ())


def test_generator_and_large_integers():
    big = 10**30
    usage = {"input_tokens": big, "output_tokens": 1, "total_tokens": big + 1}
    report = aggregate_usage(record("openai", usage) for _ in range(1000))
    assert report.total_tokens == 1000 * (big + 1)
    assert json.loads(report.to_json())["total_tokens"] == 1000 * (big + 1)


@pytest.mark.parametrize("records", [None, 5, "text", record("openai", OPENAI)])
def test_wrong_argument(records):
    with pytest.raises(TypeError, match="records must be an iterable"):
        aggregate_usage(records)
