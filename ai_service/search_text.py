import unicodedata

from ai_service.romanize import fold_spelling, romanize

APOSTROPHES = ("'", "’")
REMOVED_CATEGORY_GROUPS = ("P", "S")


def is_punctuation_or_symbol(character: str) -> bool:
    return unicodedata.category(character)[0] in REMOVED_CATEGORY_GROUPS


def plain_text(text: str) -> str:
    lowered = unicodedata.normalize("NFC", text).lower()
    for apostrophe in APOSTROPHES:
        lowered = lowered.replace(apostrophe, "")
    spaced = "".join(
        " " if is_punctuation_or_symbol(character) else character for character in lowered
    )
    return " ".join(spaced.split())


def comparable_text(text: str) -> str:
    return plain_text(fold_spelling(romanize(text)))


def keyword_tokens(text: str) -> list[str]:
    return comparable_text(text).split()
