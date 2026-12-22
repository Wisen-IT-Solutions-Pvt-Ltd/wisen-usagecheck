# wisen-usagecheck

Validate AI token usage with confidence.

[wisen-usagecheck on PyPI](https://pypi.org/project/wisen-usagecheck/)

`wisen-usagecheck` checks the token-usage metadata returned by the OpenAI Responses API and the
Anthropic Messages API. It finds contradictions, converts both formats to the same fields, and
adds up usage across providers. It works offline, needs no API key and has no runtime
dependencies.

## The problem

The two providers use the same field names with different meanings:

| Concept | OpenAI Responses | Anthropic Messages |
|---|---|---|
| `input_tokens` | All input, including cached | Only input that was not cached |
| Cache reads | Part of `input_tokens` | Separate, added to `input_tokens` |
| Cache writes | Part of `input_tokens` | Separate, added to `input_tokens` |
| Reasoning or thinking | Part of `output_tokens` | Part of `output_tokens` |
| Total | Reported as `total_tokens` | Not reported, must be calculated |

This makes it easy to count cached or reasoning tokens twice, to miss most of a cached Claude
prompt, or to record a missing count as zero. This library applies each provider's documented
rules and says so when a value is unknown.

Which fields are present depends on the API, model and features you use, and may change.

## Installation

```bash
pip install wisen-usagecheck
```

Requires Python 3.10 or later.

## Quick start

```python
from wisen_usagecheck import validate_usage

report = validate_usage(
    usage={"input_tokens": 1000, "output_tokens": 300, "total_tokens": 1000},
    provider="openai",
)

print(report.status)
for issue in report.issues:
    print(issue.code)
    print(issue.message)
```

```text
INVALID
TOKEN_TOTAL_MISMATCH
The reported total 1000 does not equal input_tokens + output_tokens = 1300.
```

Pass usage as a dictionary. With the official SDKs, use `response.usage.model_dump()`. You must
name the provider, because the same dictionary can mean different things.

## OpenAI

```python
from wisen_usagecheck import validate_usage

usage = {
    "input_tokens": 1200,
    "input_tokens_details": {"cached_tokens": 400, "cache_write_tokens": 300},
    "output_tokens": 300,
    "output_tokens_details": {"reasoning_tokens": 100},
    "total_tokens": 1500,
}
report = validate_usage(usage, provider="openai")

print(report.valid)  # True
print(report.normalized_usage.regular_input_tokens)  # 500
```

Checks:

- `total_tokens` equals `input_tokens + output_tokens`
- cache reads plus cache writes do not exceed `input_tokens`
- `ttl_30m_tokens + ttl_12h_tokens` equals `cache_write_tokens`
- `reasoning_tokens` does not exceed `output_tokens`

## Anthropic

```python
from wisen_usagecheck import validate_usage

usage = {
    "input_tokens": 100,
    "cache_creation_input_tokens": 200,
    "cache_read_input_tokens": 800,
    "output_tokens": 150,
}
counts = validate_usage(usage, provider="anthropic").normalized_usage

print(counts.input_tokens)  # 1100
print(counts.total_tokens)  # 1250
print(counts.total_tokens_source)  # calculated
```

Checks:

- the 5-minute and 1-hour counts in `cache_creation` add up to `cache_creation_input_tokens`
- `thinking_tokens` does not exceed `output_tokens`

If either cache count is absent or null, total input is unknown. The status is then `WARNING`, and
`input_tokens` and `total_tokens` are `None`. If you know the request did not use caching, set
both cache counts to `0` yourself before calling the library.

Advisor and compaction calls appear only in the beta `iterations` list and are not part of
Anthropic's top-level counts. The library warns when it sees them, but does not add them up.

## Cached tokens

```python
from wisen_usagecheck import inspect_cache

report = inspect_cache(
    usage={
        "input_tokens": 2000,
        "input_tokens_details": {"cached_tokens": 1500},
        "output_tokens": 300,
        "total_tokens": 2300,
    },
    provider="openai",
)

print(report.cache_read_tokens)  # 1500
print(report.cache_write_tokens)  # None
print(report.cache_read_ratio)  # 0.75
```

`cache_read_ratio` is cache reads divided by all input, for both providers. Cache writes are
`None` here because the response did not include them. `cache_write_breakdown` holds the counts by
cache lifetime when they are available.

## Reasoning tokens

```python
from wisen_usagecheck import inspect_reasoning

report = inspect_reasoning(
    usage={
        "input_tokens": 100,
        "output_tokens": 500,
        "output_tokens_details": {"reasoning_tokens": 300},
        "total_tokens": 600,
    },
    provider="openai",
)

print(report.reasoning_tokens)  # 300
print(report.other_output_tokens)  # 200
print(report.output_tokens)  # 500
```

For Anthropic, `thinking_tokens` is reported as `reasoning_tokens`. Anthropic describes that count
as approximate, so treat `other_output_tokens` as approximate too.

## Normalized usage

```python
from wisen_usagecheck import normalize_usage

result = normalize_usage(
    usage={
        "input_tokens": 100,
        "cache_creation_input_tokens": 200,
        "cache_read_input_tokens": 800,
        "output_tokens": 150,
    },
    provider="anthropic",
)

print(result.input_tokens, result.output_tokens, result.total_tokens)  # 1100 150 1250
print(result.regular_input_tokens, result.cache_read_tokens)  # 100 800
print(result.provider_fields["input_tokens"])  # 100
```

| Field | Meaning |
|---|---|
| `input_tokens` | All processed input: regular, cache reads and cache writes |
| `regular_input_tokens` | Input that was neither read from nor written to the cache |
| `cache_read_tokens`, `cache_write_tokens` | Parts of `input_tokens` |
| `output_tokens` | All output |
| `reasoning_tokens`, `other_output_tokens` | Parts of `output_tokens` |
| `total_tokens` | `input_tokens + output_tokens` |
| `total_tokens_source` | `reported` by the provider, or `calculated` |
| `completeness` | `complete`, `partial`, `invalid` or `unavailable` |
| `provider_fields` | Recognized counts under their original names |
| `unknown_fields` | Names of fields that were not recognized |

`complete` means the input, output and total are known and passed every check. Optional parts can
still be `None`. Do not use the counts when `completeness` is `invalid`.

## Adding up usage

```python
from wisen_usagecheck import aggregate_usage

openai_usage = {"input_tokens": 1200, "output_tokens": 300, "total_tokens": 1500}
claude_usage = {
    "input_tokens": 100,
    "cache_creation_input_tokens": 200,
    "cache_read_input_tokens": 800,
    "output_tokens": 150,
}
summary = aggregate_usage(
    [
        {"provider": "openai", "usage": openai_usage},
        {"provider": "anthropic", "usage": claude_usage},
        {"provider": "openai", "usage": None},
    ]
)

print(summary.total_input_tokens, summary.total_output_tokens)  # 2300 450
print(summary.total_tokens)  # 2750
print(summary.request_count, summary.incomplete_record_count)  # 3 1
print(summary.completeness)  # partial
```

- Pass one record per API call. Do not pass several snapshots of the same stream.
- The totals cover every record only when `completeness` is `complete`.
- `INVALID` and `UNSUPPORTED` records add nothing, and count as invalid.
- `INCOMPLETE` and `WARNING` records add the values that are known, and count as incomplete. In a
  partial result, `total_tokens` may therefore differ from input plus output.
- A total is `None` if no record provided it.
- You can add the response `"id"` to each record. A repeated ID gives a warning, but both records
  are still counted. Equal token counts alone are never treated as duplicates.

## Streaming

Streamed usage counts are cumulative, so do not add them up. Check only the final snapshot:

```python
from wisen_usagecheck import validate_final_usage

report = validate_final_usage(usage=None, provider="anthropic")

print(report.status)  # INCOMPLETE
print(report.normalized_usage.output_tokens)  # None
```

Pass `None` if the stream ended without usage. The library does not parse stream events. Some
Anthropic `message_delta` events contain only part of the usage; the SDK's final message has it
all.

## Missing and zero values

| Value received | How it appears |
|---|---|
| `0` | `0` |
| Absent | `None`, with no key in `provider_fields` |
| `null` | `None`, with a `None` entry in `provider_fields` |
| `"100"`, `1.0`, `True` or `-1` | `None`, with an error in `issues` |

Values are never converted or guessed. A missing value is calculated only where the provider
documents the sum, for example an absent OpenAI total.

## Statuses

If several findings apply, the first matching row decides the status.

| Status | Meaning |
|---|---|
| `UNSUPPORTED` | The provider or the shape of the data cannot be interpreted |
| `INVALID` | A documented rule is broken |
| `INCOMPLETE` | Usage is missing, or a required field is absent or null |
| `WARNING` | No contradiction, but something important is missing or uncertain |
| `VALID` | Every applicable check passed |

`report.valid` is true only for `VALID`. `VALID` means the numbers are consistent with each other.
It does not prove that they match what the provider actually processed or billed.

## Issue codes

| Code | Severity | Meaning |
|---|---|---|
| `TOKEN_TOTAL_MISMATCH` | error | The reported total is not input plus output |
| `CACHED_TOKENS_EXCEED_INPUT` | error | OpenAI cache reads and writes exceed the input |
| `CACHE_BREAKDOWN_MISMATCH` | error | Cache writes by lifetime do not match their total |
| `REASONING_TOKENS_EXCEED_OUTPUT` | error | Reasoning exceeds the output that contains it |
| `INVALID_TOKEN_TYPE` | error | A count is not an integer |
| `NEGATIVE_TOKEN_COUNT` | error | A count is below zero |
| `INVALID_DETAIL_OBJECT` | error | A nested breakdown is not an object |
| `UNSUPPORTED_PROVIDER` | error | The provider is not `openai` or `anthropic` |
| `UNSUPPORTED_USAGE_SHAPE` | error | Not a supported usage object, or the wrong provider |
| `INVALID_RECORD` | error | A record passed to `aggregate_usage()` is malformed |
| `MISSING_USAGE` | warning | The usage object is null or empty |
| `MISSING_REQUIRED_FIELD` | warning | A required count is absent or null |
| `INCOMPLETE_USAGE_RECORD` | warning | A final stream snapshot is not complete |
| `MISSING_CACHE_BREAKDOWN` | warning or info | Cache counts are missing. A warning if they are needed for the total |
| `EXCLUDED_ITERATION_USAGE` | warning | Advisor or compaction tokens are outside the totals |
| `PARTIAL_AGGREGATE` | warning | Not every record was fully verified |
| `POSSIBLE_DUPLICATE_RECORD` | warning | Two records have the same provider and ID |
| `MISSING_REASONING_BREAKDOWN` | info | `inspect_reasoning()` found no reasoning count |
| `UNKNOWN_USAGE_FIELD` | info | A field was not recognized or checked |

Each issue also has `field_path`, `expected`, `actual` and `recommendation`, which may be `None`.

## Command line

```bash
wisen-usagecheck validate --provider openai --file usage.json
```

The file must contain the usage object, not the whole response. Add `--json` for the full report.
Exit codes are 0 for `VALID` and `WARNING`, 1 for `INVALID` and `UNSUPPORTED`, 2 for bad arguments
or an unreadable file, and 3 for `INCOMPLETE`.

## API reference

| Function | Returns |
|---|---|
| `validate_usage(usage, provider)` | `UsageReport` |
| `validate_final_usage(usage, provider)` | `UsageReport` |
| `inspect_cache(usage, provider)` | `CacheReport` |
| `inspect_reasoning(usage, provider)` | `ReasoningReport` |
| `normalize_usage(usage, provider)` | `NormalizedUsage` |
| `aggregate_usage(records)` | `AggregateReport` |

All results are frozen dataclasses with `to_dict()` and `to_json()`. The reports also have
`issues`, `has_errors` and `has_warnings`.

Bad usage data is described in the result, not raised. `TypeError` is raised only when an argument
has the wrong type, such as a list or an SDK object instead of a dictionary.

## Limitations

- Only the OpenAI Responses API and the Anthropic Messages API are supported. OpenAI Chat
  Completions uses different field names and is reported as `UNSUPPORTED`.
- The rules follow the provider documentation as of December 2026. New fields are listed as
  unknown until a release supports them.
- Older OpenAI responses may omit cache-write counts, so regular input is unknown for them.
- Entries in Anthropic's `iterations` list are not validated or added up.
- The library does not count tokens in text, calculate costs or verify a provider's metering.

## Security and privacy

The library makes no network requests, writes no logs or files, and never changes your input.
Reports contain token counts, field names and the provider name you passed. Values of unknown
fields and values of the wrong type are never copied into a report.

## Who uses it

Wisen IT Solutions uses this package to teach token-usage accounting in our
[ChatGPT Code Developer Training](https://pythontrainingcourses.com/ai-tools/chatgpt-developer-training/ "ChatGPT Code Developer Training")
and
[Claude Certified Developer Training](https://pythontrainingcourses.com/ai-tools/claude-certified-developer-training/ "Claude Certified Developer Training").

## Support

For questions, bug reports or feature requests, email
[info@wisenitsolutions.com](mailto:info@wisenitsolutions.com). Please include your
`wisen-usagecheck` version and a usage object that shows the problem.

## Authors and license

Kannan Wisen (Kannan Subash) and Gym Prathap,
[Wisen IT Solutions](https://pythontrainingcourses.com), Chennai, India.

Released under the MIT License. See the `LICENSE` file.
