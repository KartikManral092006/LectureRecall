from ai_service.citations import check_citations, split_sentences


def test_check_citations_accepts_an_answer_with_a_citation_in_every_sentence() -> None:
    check = check_citations("A semaphore is a counter [1]. Processes wait on it [1][3].", 4)

    assert check.valid
    assert not check.not_covered
    assert check.cleaned_text == "A semaphore is a counter [1]. Processes wait on it [1][3]."
    assert check.cited_numbers == (1, 3)
    assert check.removed_citations == ()
    assert check.uncited_sentences == ()


def test_check_citations_removes_citations_to_chunks_that_were_not_given() -> None:
    check = check_citations("A semaphore is a counter [2][7]. It has two operations [0].", 3)

    assert check.cleaned_text == "A semaphore is a counter [2]. It has two operations."
    assert check.removed_citations == (7, 0)
    assert check.cited_numbers == (2,)
    assert check.uncited_sentences == ("It has two operations",)
    assert not check.valid


def test_check_citations_is_invalid_when_no_citation_is_left() -> None:
    check = check_citations("A semaphore is a counter [9].", 3)

    assert check.cleaned_text == "A semaphore is a counter."
    assert check.cited_numbers == ()
    assert not check.valid


def test_check_citations_lists_every_sentence_without_a_citation() -> None:
    check = check_citations("Semaphore ek counter hai [1]. Yeh important hai! Kyun? Exam [2].", 2)

    assert check.uncited_sentences == ("Yeh important hai", "Kyun")
    assert not check.valid


def test_check_citations_splits_hindi_sentences_on_the_danda() -> None:
    check = check_citations("सेमाफोर एक counter है [1]। यह wait करता है।", 1)

    assert check.uncited_sentences == ("यह wait करता है",)


def test_check_citations_treats_each_line_as_a_sentence() -> None:
    check = check_citations("A semaphore counts [1]\nIt is used for locking", 1)

    assert check.uncited_sentences == ("It is used for locking",)


def test_check_citations_gives_citations_after_a_full_stop_to_the_sentence_before() -> None:
    check = check_citations("A semaphore is a counter. [1] It blocks a process. [2]", 2)

    assert check.valid
    assert split_sentences(check.cleaned_text) == [
        "A semaphore is a counter [1]",
        "It blocks a process [2]",
    ]


def test_check_citations_does_not_split_a_decimal_number() -> None:
    check = check_citations("The time quantum was 2.5 milliseconds [1].", 1)

    assert check.valid
    assert split_sentences(check.cleaned_text) == ["The time quantum was 2.5 milliseconds [1]"]


def test_check_citations_recognises_exactly_not_covered() -> None:
    check = check_citations("  NOT_COVERED\n", 5)

    assert check.not_covered
    assert not check.valid


def test_check_citations_does_not_treat_not_covered_with_more_text_as_a_refusal() -> None:
    check = check_citations("NOT_COVERED. The lectures do not discuss it.", 5)

    assert not check.not_covered
    assert not check.valid
