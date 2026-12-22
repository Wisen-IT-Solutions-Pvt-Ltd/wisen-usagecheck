"""Validation and inspection of one usage object."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .normalize import analyze
from .reports import (
    CacheReport,
    NormalizedUsage,
    ReasoningReport,
    Status,
    UsageIssue,
    UsageReport,
    status_from,
)

_SUMMARIES: dict[Status, str] = {
    "VALID": "All applicable checks passed.",
    "WARNING": "No contradiction was found, but some information is missing or uncertain.",
    "INVALID": "The usage breaks at least one documented rule.",
    "INCOMPLETE": "Required information is missing, so the usage cannot be fully checked.",
    "UNSUPPORTED": "The usage cannot be reliably interpreted.",
}
_BREAKDOWN_PREFIXES = ("cache_creation.", "input_tokens_details.cache_write_tokens_details.")


def _report(issues: tuple[UsageIssue, ...], normalized: NormalizedUsage) -> UsageReport:
    status = status_from(issues)
    return UsageReport(
        normalized.provider, status, status == "VALID", issues, _SUMMARIES[status], normalized
    )


def validate_usage(usage: Mapping[Any, Any] | None, provider: str) -> UsageReport:
    """Check one usage object against the provider's documented rules.

    Bad usage data is described in the report. ``TypeError`` is raised only when ``usage`` is
    neither a mapping nor ``None``, or ``provider`` is not a string.
    """
    return _report(*analyze(usage, provider))


def validate_final_usage(usage: Mapping[Any, Any] | None, provider: str) -> UsageReport:
    """Check the final usage snapshot of a stream.

    Pass only the final, complete snapshot. Snapshots are cumulative, so never add them up.
    Pass ``None`` if the stream ended without one: the report is INCOMPLETE, not zero.
    """
    issues, normalized = analyze(usage, provider)
    if status_from(issues) == "INCOMPLETE":
        issues += (
            UsageIssue(
                "INCOMPLETE_USAGE_RECORD",
                "warning",
                "This is not a complete final usage snapshot.",
                "usage",
                recommendation="The stream may have been interrupted, or this may be a partial "
                "event. Do not record the missing counts as zero.",
            ),
        )
    return _report(issues, normalized)


def inspect_cache(usage: Mapping[Any, Any] | None, provider: str) -> CacheReport:
    """Report cache reads and writes. Status and issues cover the whole usage object."""
    issues, counts = analyze(usage, provider)
    status = status_from(issues)
    read, written, total = counts.cache_read_tokens, counts.cache_write_tokens, counts.input_tokens
    missing = [name for name, value in (("reads", read), ("writes", written)) if value is None]
    if (
        missing
        and status != "UNSUPPORTED"
        and not any(issue.code == "MISSING_CACHE_BREAKDOWN" for issue in issues)
    ):
        issues += (
            UsageIssue(
                "MISSING_CACHE_BREAKDOWN",
                "info",
                f"No usable count of cache {' or '.join(missing)} was provided.",
                recommendation="Treat the value as unknown, not as zero.",
            ),
        )
    ratio = None
    if read is not None and total and status != "INVALID":
        ratio = read / total
    return CacheReport(
        provider=counts.provider,
        status=status,
        valid=status == "VALID",
        issues=issues,
        input_tokens=total,
        regular_input_tokens=counts.regular_input_tokens,
        cache_read_tokens=read,
        cache_write_tokens=written,
        cache_write_breakdown={
            path.rpartition(".")[2]: value
            for path, value in counts.provider_fields.items()
            if path.startswith(_BREAKDOWN_PREFIXES)
        },
        cache_read_ratio=ratio,
    )


def inspect_reasoning(usage: Mapping[Any, Any] | None, provider: str) -> ReasoningReport:
    """Report reasoning (thinking) tokens. Status and issues cover the whole usage object."""
    issues, counts = analyze(usage, provider)
    status = status_from(issues)
    if counts.reasoning_tokens is None and status != "UNSUPPORTED":
        issues += (
            UsageIssue(
                "MISSING_REASONING_BREAKDOWN",
                "info",
                "No usable count of reasoning tokens was provided.",
                "output_tokens_details",
                recommendation="Treat the value as unknown, not as zero.",
            ),
        )
    return ReasoningReport(
        provider=counts.provider,
        status=status,
        valid=status == "VALID",
        issues=issues,
        output_tokens=counts.output_tokens,
        reasoning_tokens=counts.reasoning_tokens,
        other_output_tokens=counts.other_output_tokens,
    )
