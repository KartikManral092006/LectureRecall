import re

LANGUAGES = ("english", "hindi", "hinglish")
LATIN_WORD_PATTERN = re.compile(r"[a-z]+")
HINDI_ROMAN_WORDS = frozenset(
    {
        "aap",
        "aur",
        "bataiye",
        "batao",
        "bhi",
        "chahiye",
        "hai",
        "hain",
        "hota",
        "hote",
        "hoti",
        "hua",
        "hui",
        "ka",
        "kab",
        "kahan",
        "kaisa",
        "kaise",
        "kaisi",
        "karna",
        "karta",
        "karte",
        "karti",
        "kaun",
        "kaunsa",
        "ke",
        "ki",
        "kis",
        "kisi",
        "kitna",
        "kitne",
        "kitni",
        "ko",
        "kon",
        "konsa",
        "kuch",
        "kya",
        "kyaa",
        "kyon",
        "kyu",
        "kyun",
        "lekin",
        "liye",
        "mein",
        "mujhe",
        "nahi",
        "nahin",
        "raha",
        "rahe",
        "rahi",
        "sakta",
        "sakte",
        "sakti",
        "samjhaiye",
        "samjhao",
        "tha",
        "thi",
        "tum",
        "wala",
        "wale",
        "wali",
        "woh",
        "yeh",
    }
)
LANGUAGE_RULE = (
    "Devanagari letters only: hindi. Devanagari and Latin letters: hinglish. Latin letters "
    "only: hinglish if a word is one of the common Hindi words in eval/retrieval/language.py "
    "(kya, hai, kaise, ...), otherwise english."
)


def is_devanagari_letter(character: str) -> bool:
    return "ऀ" <= character <= "ॿ" and character.isalpha()


def has_devanagari(text: str) -> bool:
    return any(is_devanagari_letter(character) for character in text)


def latin_words(text: str) -> list[str]:
    return LATIN_WORD_PATTERN.findall(text.lower())


def has_letters(text: str) -> bool:
    return has_devanagari(text) or bool(latin_words(text))


def detect_language(text: str) -> str:
    words = latin_words(text)
    if has_devanagari(text):
        return "hinglish" if words else "hindi"
    if HINDI_ROMAN_WORDS.intersection(words):
        return "hinglish"
    return "english"
