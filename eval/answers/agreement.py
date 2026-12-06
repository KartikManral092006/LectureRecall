from collections.abc import Sequence
from dataclasses import dataclass

LABELS = (0, 1)
DEFAULT_MINIMUM_KAPPA = 0.6
KAPPA_DIGITS = 4
AGREEMENT_RULE = "agreement: share of answers where the judge and the owner gave the same label."
KAPPA_RULE = (
    "Cohen's kappa: (agreement - chance agreement) / (1 - chance agreement), where chance "
    "agreement is what two raters would reach by labeling at random, each with their own share "
    "of 1s and 0s. "
    "1 is perfect agreement, 0 is no better than chance. It cannot be computed when the judge "
    "and the owner both gave every answer one and the same label (for example both always 1)."
)
KAPPA_PARADOX_NOTE = (
    "When nearly every label is the same (for example nearly every answer is faithful), kappa "
    "can be low even when agreement is high, because chance agreement is then high too. The "
    "confusion counts show whether that is the case."
)


@dataclass(frozen=True)
class ConfusionCounts:
    both_yes: int
    both_no: int
    judge_yes_owner_no: int
    judge_no_owner_yes: int


@dataclass(frozen=True)
class CriterionAgreement:
    criterion: str
    answers: int
    agreement: float
    kappa: float | None
    confusion: ConfusionCounts

    @property
    def reported_kappa(self) -> float | None:
        return None if self.kappa is None else round(self.kappa, KAPPA_DIGITS)

    def is_acceptable(self, minimum_kappa: float) -> bool:
        return self.reported_kappa is not None and self.reported_kappa >= minimum_kappa


def check_label_pairs(first: Sequence[int], second: Sequence[int]) -> None:
    if len(first) != len(second):
        raise ValueError("Both raters must label the same answers.")
    if not first:
        raise ValueError("Agreement needs at least one labeled answer.")
    unknown = [label for label in [*first, *second] if label not in LABELS]
    if unknown:
        raise ValueError(f"Labels must be 0 or 1, got {unknown[0]!r}.")


def agreement_rate(first: Sequence[int], second: Sequence[int]) -> float:
    check_label_pairs(first, second)
    matches = sum(1 for one, other in zip(first, second, strict=True) if one == other)
    return matches / len(first)


def label_share(labels: Sequence[int], label: int) -> float:
    return sum(1 for value in labels if value == label) / len(labels)


def chance_agreement(first: Sequence[int], second: Sequence[int]) -> float:
    check_label_pairs(first, second)
    return sum(label_share(first, label) * label_share(second, label) for label in LABELS)


def cohens_kappa(first: Sequence[int], second: Sequence[int]) -> float | None:
    observed = agreement_rate(first, second)
    expected = chance_agreement(first, second)
    if expected == 1.0:
        return None
    return (observed - expected) / (1.0 - expected)


def confusion_counts(judge: Sequence[int], owner: Sequence[int]) -> ConfusionCounts:
    check_label_pairs(judge, owner)
    pairs = list(zip(judge, owner, strict=True))
    return ConfusionCounts(
        both_yes=pairs.count((1, 1)),
        both_no=pairs.count((0, 0)),
        judge_yes_owner_no=pairs.count((1, 0)),
        judge_no_owner_yes=pairs.count((0, 1)),
    )


def criterion_agreement(
    criterion: str, judge: Sequence[int], owner: Sequence[int]
) -> CriterionAgreement:
    return CriterionAgreement(
        criterion=criterion,
        answers=len(judge),
        agreement=agreement_rate(judge, owner),
        kappa=cohens_kappa(judge, owner),
        confusion=confusion_counts(judge, owner),
    )
