# Changelog

## 0.1.1 (2026-12-22)

- Added the training course pages to the project links.

## 0.1.0 (2026-12-22)

First version.

- `validate_usage()` for OpenAI Responses API and Anthropic Messages API usage.
- `validate_final_usage()` for the final usage snapshot of a stream.
- `inspect_cache()` and `inspect_reasoning()` for cache and reasoning token counts.
- `normalize_usage()` for fields with the same meaning across providers.
- `aggregate_usage()` for totals over many API calls.
- JSON export for every result.
- `wisen-usagecheck validate` command.
