"""Result dataclasses and their JSON export."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Severity = Literal["error", "warning", "info"]
Status = Literal["VALID", "WARNING", "INVALID", "INCOMPLETE", "UNSUPPORTED"]
Completeness = Literal["complete", "partial", "invalid", "unavailable"]

_UNSUPPORTED_CODES = {"UNSUPPORTED_PROVIDER", "UNSUPPORTED_USAGE_SHAPE"}
_INCOMPLETE_CODES = {"MISSING_USAGE", "MISSING_REQUIRED_FIELD", "INCOMPLETE_USAGE_RECORD"}


@dataclass(frozen=True)
class UsageIssue:
    """One finding. ``actual`` is a type name, never a value, when the type was wrong."""

    code: str
    severity: Severity
    message: str
    field_path: str | None = None
    expected: int | str | None = None
    actual: int | str | None = None
    recommendation: str | None = None


def status_from(issues: tuple[UsageIssue, ...]) -> Status:
    """Apply the precedence UNSUPPORTED > INVALID > INCOMPLETE > WARNING > VALID."""
    codes = {issue.code for issue in issues}
    severities = {issue.severity for issue in issues}
    if codes & _UNSUPPORTED_CODES:
        return "UNSUPPORTED"
    if "error" in severities:
        return "INVALID"
    if codes & _INCOMPLETE_CODES:
        return "INCOMPLETE"
    return "WARNING" if "warning" in severities else "VALID"


class _Export:
    """JSON export shared by every result class."""

    def to_dict(self) -> dict[str, Any]:
        """Return plain data in a fixed key order."""
        return asdict(self)  # type: ignore[call-overload, no-any-return]

    def to_json(self, *, indent: int | None = 2) -> str:
        """Return a JSON document. Equal results always give identical text."""
        return json.dumps(self.to_dict(), indent=indent, allow_nan=False)


class _Report(_Export):
    issues: tuple[UsageIssue, ...]

    @property
    def has_errors(self) -> bool:
        return any(issue.severity == "error" for issue in self.issues)

    @property
    def has_warnings(self) -> bool:
        return any(issue.severity == "warning" for issue in self.issues)


@dataclass(frozen=True)
class NormalizedUsage(_Export):
    """Usage with the same field meanings for every provider. ``None`` means unknown.

    ``input_tokens`` is all processed input, including cache reads and writes.
    ``reasoning_tokens`` is part of ``output_tokens``. ``total_tokens_source`` says whether the
    total was ``"reported"`` by the provider or ``"calculated"`` here.

    ``provider_fields`` holds the recognized token counts under their original names. A field
    the provider sent as null is present with the value ``None``; an absent field has no key.
    ``unknown_fields`` lists names only, so unrelated values are never copied.
    """

    provider: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    regular_input_tokens: int | None = None
    cache_read_tokens: int | None = None
    cache_write_tokens: int | None = None
    reasoning_tokens: int | None = None
    completeness: Completeness = "unavailable"
    total_tokens_source: Literal["reported", "calculated"] | None = None
    provider_fields: dict[str, int | None] = field(default_factory=dict)
    unknown_fields: tuple[str, ...] = ()

    @property
    def other_output_tokens(self) -> int | None:
        """Output that is not reasoning, or ``None`` when it cannot be calculated."""
        if self.output_tokens is None or self.reasoning_tokens is None:
            return None
        rest = self.output_tokens - self.reasoning_tokens
        return rest if rest >= 0 else None


@dataclass(frozen=True)
class UsageReport(_Report):
    """Result of validating one usage object. ``valid`` is true only for status VALID."""

    provider: str
    status: Status
    valid: bool
    issues: tuple[UsageIssue, ...]
    summary: str
    normalized_usage: NormalizedUsage


@dataclass(frozen=True)
class CacheReport(_Report):
    """Cache accounting for one usage object.

    ``input_tokens`` is all processed input. ``cache_read_ratio`` is cache reads divided by it.
    ``cache_write_breakdown`` splits ``cache_write_tokens`` by lifetime; do not add it again.
    """

    provider: str
    status: Status
    valid: bool
    issues: tuple[UsageIssue, ...]
    input_tokens: int | None
    regular_input_tokens: int | None
    cache_read_tokens: int | None
    cache_write_tokens: int | None
    cache_write_breakdown: dict[str, int | None]
    cache_read_ratio: float | None


@dataclass(frozen=True)
class ReasoningReport(_Report):
    """Reasoning accounting for one usage object. Reasoning is part of ``output_tokens``."""

    provider: str
    status: Status
    valid: bool
    issues: tuple[UsageIssue, ...]
    output_tokens: int | None
    reasoning_tokens: int | None
    other_output_tokens: int | None


@dataclass(frozen=True)
class AggregateReport(_Report):
    """Totals over many records.

    Each total sums the records where that value is known, and is ``None`` when no record
    provided it. The totals cover every record only when ``completeness`` is ``"complete"``.
    """

    request_count: int
    valid_record_count: int
    invalid_record_count: int
    incomplete_record_count: int
    total_input_tokens: int | None
    total_output_tokens: int | None
    total_tokens: int | None
    issues: tuple[UsageIssue, ...]
    completeness: Literal["complete", "partial", "empty"]
