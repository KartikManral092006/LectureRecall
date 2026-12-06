import pytest

from eval.answers.agreement import (
    ConfusionCounts,
    agreement_rate,
    chance_agreement,
    cohens_kappa,
    confusion_counts,
    criterion_agreement,
)


def labels_from_counts(
    both_yes: int, first_yes_second_no: int, first_no_second_yes: int, both_no: int
) -> tuple[list[int], list[int]]:
    first = [1] * both_yes + [1] * first_yes_second_no + [0] * first_no_second_yes + [0] * both_no
    second = [1] * both_yes + [0] * first_yes_second_no + [1] * first_no_second_yes + [0] * both_no
    return first, second


def test_agreement_rate_is_the_share_of_equal_labels() -> None:
    assert agreement_rate([1, 0, 1, 1], [1, 1, 1, 0]) == pytest.approx(0.5)


def test_kappa_matches_the_textbook_example_of_fifty_answers() -> None:
    first, second = labels_from_counts(20, 5, 10, 15)

    assert agreement_rate(first, second) == pytest.approx(0.7)
    assert chance_agreement(first, second) == pytest.approx(0.5)
    assert cohens_kappa(first, second) == pytest.approx(0.4)


def test_kappa_is_one_for_perfect_agreement_with_both_labels() -> None:
    assert cohens_kappa([1, 0, 1, 0], [1, 0, 1, 0]) == pytest.approx(1.0)


def test_kappa_is_minus_one_when_the_raters_always_disagree_evenly() -> None:
    assert cohens_kappa([1, 0], [0, 1]) == pytest.approx(-1.0)


def test_kappa_is_zero_despite_high_agreement_when_one_rater_never_says_no() -> None:
    judge = [1] * 9 + [0]
    owner = [1] * 10

    assert agreement_rate(judge, owner) == pytest.approx(0.9)
    assert cohens_kappa(judge, owner) == pytest.approx(0.0)


def test_kappa_cannot_be_computed_when_both_raters_give_one_label_to_everything() -> None:
    assert cohens_kappa([1, 1, 1], [1, 1, 1]) is None


def test_confusion_counts_split_the_answers_by_both_labels() -> None:
    judge, owner = labels_from_counts(3, 2, 1, 4)

    assert confusion_counts(judge, owner) == ConfusionCounts(
        both_yes=3, both_no=4, judge_yes_owner_no=2, judge_no_owner_yes=1
    )


def test_agreement_refuses_labels_of_different_lengths() -> None:
    with pytest.raises(ValueError, match="same answers"):
        agreement_rate([1, 0], [1])


def test_agreement_refuses_labels_other_than_zero_and_one() -> None:
    with pytest.raises(ValueError, match="0 or 1"):
        cohens_kappa([1, 2], [1, 1])


def test_agreement_refuses_an_empty_list() -> None:
    with pytest.raises(ValueError, match="at least one"):
        agreement_rate([], [])


def test_a_criterion_is_acceptable_only_when_kappa_reaches_the_minimum() -> None:
    first, second = labels_from_counts(20, 5, 10, 15)

    textbook = criterion_agreement("faithful", first, second)
    constant = criterion_agreement("faithful", [1, 1], [1, 1])

    assert textbook.is_acceptable(0.4)
    assert not textbook.is_acceptable(0.6)
    assert constant.agreement == 1.0
    assert not constant.is_acceptable(0.0)
