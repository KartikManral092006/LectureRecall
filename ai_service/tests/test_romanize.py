import pytest

from ai_service.romanize import fold_spelling, romanize


@pytest.mark.parametrize(
    ("devanagari", "roman"),
    [
        ("घर", "ghar"),
        ("प्रोसेस", "proses"),
        ("समय", "samay"),
    ],
)
def test_romanize_drops_the_final_inherent_vowel(devanagari: str, roman: str) -> None:
    assert romanize(devanagari) == roman


@pytest.mark.parametrize(
    ("devanagari", "roman"),
    [
        ("करते", "karte"),
        ("समझते", "samajhte"),
        ("कमरा", "kamra"),
        ("अपना", "apna"),
        ("लड़का", "ladka"),
    ],
)
def test_romanize_drops_a_medial_inherent_vowel_between_vowel_consonant_and_consonant_vowel(
    devanagari: str, roman: str
) -> None:
    assert romanize(devanagari) == roman


@pytest.mark.parametrize(
    ("devanagari", "roman"),
    [
        ("न", "na"),
        ("शून्य", "shunya"),
        ("मित्र", "mitra"),
        ("नमस्ते", "namaste"),
        ("कई", "kai"),
    ],
)
def test_romanize_keeps_the_inherent_vowel_where_hindi_pronounces_it(
    devanagari: str, roman: str
) -> None:
    assert romanize(devanagari) == roman


def test_romanize_writes_long_and_short_vowels_with_the_same_letter() -> None:
    assert romanize("नेपाल") == "nepal"
    assert romanize("ठीक") == "thik"
    assert romanize("काम") == "kam"


def test_romanize_writes_a_nasal_sign_as_m_before_labials_and_n_elsewhere() -> None:
    assert romanize("संबंध") == "sambandh"
    assert romanize("हिंदी") == "hindi"
    assert romanize("हैं") == "hain"
    assert romanize("हाँ") == "han"


def test_romanize_reads_nukta_letters_whether_precomposed_or_combined() -> None:
    assert romanize("ज़रूरी") == "zaruri"
    assert romanize("ज़रूरी") == "zaruri"
    assert romanize("फ़ाइल") == "fail"


def test_romanize_adds_a_y_before_e_that_follows_a_vowel() -> None:
    assert romanize("इसलिए") == "isliye"
    assert romanize("गए") == "gaye"
    assert romanize("ए") == "e"


def test_romanize_writes_visarga_as_h() -> None:
    assert romanize("दुःख") == "duhkh"


def test_romanize_converts_digits_and_dandas_and_leaves_other_scripts_alone() -> None:
    mixed = "Semaphore एक काउंटर है। Lecture १२ में।"

    assert romanize(mixed) == "Semaphore ek kauntar hai. Lecture 12 men."


def test_romanize_leaves_text_without_devanagari_unchanged() -> None:
    assert romanize("Deadlock, mutex and the TLB!") == "Deadlock, mutex and the TLB!"
    assert romanize("") == ""


def test_fold_spelling_merges_common_hinglish_spelling_variants() -> None:
    assert fold_spelling("Haan theek hai") == "han thik hai"
    assert fold_spelling("Kyaa baat hai") == "kya bat hai"
    assert fold_spelling("phir woh doosra") == "fir voh dusra"


def test_fold_spelling_makes_romanized_hindi_match_typed_hinglish() -> None:
    from_devanagari = fold_spelling(romanize("ठीक है, अब समझते हैं"))

    assert from_devanagari == fold_spelling("theek hai, ab samajhte hain")
