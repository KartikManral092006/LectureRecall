from eval.asr.normalization import normalize_after_script, normalize_before_script


def test_normalize_before_script_lowercases_and_removes_punctuation() -> None:
    text = "Banker’s algorithm, look-aside BUFFER!"

    assert normalize_before_script(text) == "bankers algorithm look aside buffer"


def test_normalize_before_script_keeps_devanagari_words_whole() -> None:
    assert normalize_before_script("सेमाफोर एक काउंटर है।") == "सेमाफोर एक काउंटर है"


def test_normalize_after_script_romanizes_and_folds_both_scripts_to_the_same_words() -> None:
    assert normalize_after_script("Haan, theek hai.") == "han thik hai"
    assert normalize_after_script("हाँ, ठीक है।") == "han thik hai"


def test_normalize_after_script_folds_english_words_the_same_way_on_both_sides() -> None:
    assert normalize_after_script("Look at the phone") == "luk at the fone"
