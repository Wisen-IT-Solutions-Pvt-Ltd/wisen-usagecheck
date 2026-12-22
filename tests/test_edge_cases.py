import json
import re
import runpy
import subprocess
import sys
from collections import OrderedDict
from importlib.metadata import requires, version
from pathlib import Path
from types import MappingProxyType

import pytest

import wisen_usagecheck
from wisen_usagecheck import aggregate_usage, inspect_cache, validate_usage

ROOT = Path(__file__).parents[1]
VALID = {
    "openai": {
        "input_tokens": 10,
        "input_tokens_details": {
            "cached_tokens": 4,
            "cache_write_tokens": 3,
            "cache_write_tokens_details": {"ttl_30m_tokens": 1, "ttl_12h_tokens": 2},
        },
        "output_tokens": 5,
        "output_tokens_details": {"reasoning_tokens": 2},
        "total_tokens": 15,
    },
    "anthropic": {
        "input_tokens": 10,
        "cache_read_input_tokens": 4,
        "cache_creation_input_tokens": 3,
        "cache_creation": {"ephemeral_5m_input_tokens": 1, "ephemeral_1h_input_tokens": 2},
        "output_tokens": 5,
        "output_tokens_details": {"thinking_tokens": 2},
    },
}
PATHS = [
    (provider, path)
    for provider, usage in VALID.items()
    for path in validate_usage(usage, provider).normalized_usage.provider_fields
]


def with_value(provider, path, value):
    usage = json.loads(json.dumps(VALID[provider]))
    *parents, key = path.split(".")
    target = usage
    for parent in parents:
        target = target[parent]
    target[key] = value
    return usage


def test_every_documented_count_is_covered():
    assert len(PATHS) == 8 + 7


@pytest.mark.parametrize("provider, path", PATHS)
@pytest.mark.parametrize(
    "value, code",
    [
        (True, "INVALID_TOKEN_TYPE"),
        (False, "INVALID_TOKEN_TYPE"),
        ("100", "INVALID_TOKEN_TYPE"),
        (1.0, "INVALID_TOKEN_TYPE"),
        (float("nan"), "INVALID_TOKEN_TYPE"),
        ([], "INVALID_TOKEN_TYPE"),
        (-1, "NEGATIVE_TOKEN_COUNT"),
    ],
)
def test_bad_count_in_any_field(provider, path, value, code):
    report = validate_usage(with_value(provider, path, value), provider)
    (issue,) = report.issues  # one mistake gives one finding, with no follow-on errors
    assert (report.status, issue.code, issue.field_path) == ("INVALID", code, path)
    assert path in issue.message and issue.recommendation
    assert path not in report.normalized_usage.provider_fields
    json.loads(report.to_json())


@pytest.mark.parametrize("provider, path", PATHS)
def test_null_in_any_field_is_never_zero_or_a_contradiction(provider, path):
    report = validate_usage(with_value(provider, path, None), provider)
    assert not report.has_errors
    assert report.normalized_usage.provider_fields[path] is None


def test_every_issue_code_is_documented():
    files = ROOT.glob("src/wisen_usagecheck/*.py")
    source = "".join(path.read_text("utf-8") for path in files)
    readme = (ROOT / "README.md").read_text("utf-8")
    codes = set(re.findall(r'^\s*"([A-Z]+_[A-Z_]+)",$', source, re.MULTILINE))
    codes |= set(re.findall(r'UsageIssue\(\s*"([A-Z_]+)"', source))
    documented = set(re.findall(r"^\| `([A-Z]+_[A-Z_]+)` \|", readme, re.MULTILINE))
    assert len(codes) == 19
    assert codes == documented


def test_report_never_contains_values_of_other_fields():
    secret = "sk-private prompt text"
    usage = {**VALID["openai"], "metadata": secret, "output_tokens": secret, "nested": [secret]}
    report = validate_usage(usage, "openai")
    assert secret not in report.to_json() + repr(report)
    records = [{"provider": "openai", "usage": usage, "prompt": secret, "id": secret}] * 2
    assert secret not in aggregate_usage(records).to_json()


def test_odd_keys_are_named_safely():
    usage = {**VALID["openai"], 7: 1, None: 2, "x" * 500: 3}
    fields = validate_usage(usage, "openai").normalized_usage.unknown_fields
    assert fields == ("<NoneType key>", "<int key>", "x" * 57 + "...")


@pytest.mark.parametrize("wrap", [MappingProxyType, OrderedDict])
def test_any_mapping_is_accepted(wrap):
    assert inspect_cache(wrap(VALID["anthropic"]), "anthropic").valid


def test_import_loads_no_sdk_and_no_network_module():
    code = (
        "import sys; before = set(sys.modules); import wisen_usagecheck; "
        "print(sorted({m.split('.')[0] for m in set(sys.modules) - before}))"
    )
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert "wisen_usagecheck" in result.stdout, result.stderr
    for name in ("'openai'", "'anthropic'", "'socket'", "'ssl'", "'http'", "'urllib'"):
        assert name not in result.stdout


def test_package_metadata():
    assert version("wisen-usagecheck") == wisen_usagecheck.__version__
    assert all("extra ==" in item for item in requires("wisen-usagecheck"))


@pytest.mark.parametrize("name", ["openai_usage", "claude_usage", "aggregate_usage"])
def test_examples_run(name, capsys):
    runpy.run_path(str(ROOT / "examples" / f"{name}.py"), run_name="__main__")
    assert capsys.readouterr().out
