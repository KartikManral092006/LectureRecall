import unicodedata

from ai_service.romanize import fold_spelling, romanize

APOSTROPHES = ("'", "’")
REMOVED_CATEGORY_GROUPS = ("P", "S")

BEFORE_DESCRIPTION = (
    "Unicode NFC, lowercase, apostrophes removed, other punctuation and symbols replaced by spaces."
)
AFTER_DESCRIPTION = (
    "Devanagari romanized with ai_service/romanize.py, spelling folded (fold_spelling), "
    "then the same steps as before. Applied to both reference and transcription."
)


def is_punctuation_or_symbol(character: str) -> bool:
    return unicodedata.category(character)[0] in REMOVED_CATEGORY_GROUPS


def normalize_before_script(text: str) -> str:
    lowered = unicodedata.normalize("NFC", text).lower()
    for apostrophe in APOSTROPHES:
        lowered = lowered.replace(apostrophe, "")
    spaced = "".join(" " if is_punctuation_or_symbol(char) else char for char in lowered)
    return " ".join(spaced.split())


def normalize_after_script(text: str) -> str:
    return normalize_before_script(fold_spelling(romanize(text)))
