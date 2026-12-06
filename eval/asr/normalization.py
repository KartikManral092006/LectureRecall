from ai_service.search_text import comparable_text, plain_text

BEFORE_DESCRIPTION = (
    "Unicode NFC, lowercase, apostrophes removed, other punctuation and symbols replaced by spaces."
)
AFTER_DESCRIPTION = (
    "Devanagari romanized with ai_service/romanize.py, spelling folded (fold_spelling), "
    "then the same steps as before. Applied to both reference and transcription."
)


def normalize_before_script(text: str) -> str:
    return plain_text(text)


def normalize_after_script(text: str) -> str:
    return comparable_text(text)
