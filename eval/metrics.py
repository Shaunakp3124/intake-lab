"""Shared JSON count and denominator representation."""

from collections import Counter

METRIC_NAMES = (
    "field_correctness",
    "required_field_correctness",
    "observation_status_accuracy",
    "observed_value_exactness",
    "derived_value_correctness",
    "currency_assumption_correctness",
    "wrong_accepted",
    "silent_omissions",
    "omitted_records",
    "extra_records",
    "extra_records_per_source",
    "extra_share_of_review_records",
    "safe_automation_coverage",
    "unnecessary_review",
    "correct_abstentions",
    "false_reads_of_unreadable",
    "unnecessary_abstentions",
    "missing_record_routes",
    "missing_sources",
    "surfaced_source_failures",
    "false_source_failures",
    "sources_without_complete_record_claim",
    "sources_with_extraction_errors",
    "wrong_accepted_sources",
    "expected_source_failures_surfaced",
)


class Counts:
    def __init__(self) -> None:
        self.numerators: Counter[str] = Counter()
        self.denominators: Counter[str] = Counter()

    def add(self, name: str, success: bool) -> None:
        self.numerators[name] += success
        self.denominators[name] += 1

    def add_total(self, name: str, numerator: int, denominator: int) -> None:
        self.numerators[name] += numerator
        self.denominators[name] += denominator

    def report(self) -> dict:
        return {
            name: ratio(self.numerators[name], self.denominators[name]) for name in METRIC_NAMES
        }


def ratio(numerator: int, denominator: int) -> dict[str, int | float | None]:
    return {
        "numerator": numerator,
        "denominator": denominator,
        "rate": numerator / denominator if denominator else None,
    }
