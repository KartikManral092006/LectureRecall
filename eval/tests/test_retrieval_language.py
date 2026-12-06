import pytest

from eval.retrieval.language import detect_language, has_letters


@pytest.mark.parametrize(
    ("question", "language"),
    [
        ("What is a semaphore?", "english"),
        ("सेमाफोर क्या है?", "hindi"),
        ("डेडलॉक से कैसे बचें", "hindi"),
        ("semaphore kya hai", "hinglish"),
        ("Deadlock KAISE hota hai?", "hinglish"),
        ("semaphore क्या है", "hinglish"),
        ("busy waiting matlab", "english"),
    ],
)
def test_detect_language_labels_each_kind_of_question(question: str, language: str) -> None:
    assert detect_language(question) == language


def test_detect_language_keeps_english_words_that_are_also_hindi_words_english() -> None:
    question = "What is the main use of SE to the kernel, and how do I plot in MATLAB?"

    assert detect_language(question) == "english"


def test_detect_language_matches_whole_words_only() -> None:
    assert detect_language("Kafka keeps a log of messages") == "english"


def test_has_letters_is_false_for_digits_punctuation_and_a_lone_danda() -> None:
    assert not has_letters("123 ?!")
    assert not has_letters("।")
    assert has_letters("क")
    assert has_letters("x")
