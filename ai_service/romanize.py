import re
import unicodedata
from dataclasses import dataclass

INHERENT_VOWEL = "a"
VIRAMA = "्"
NUKTA = "़"
ANUSVARA = "ं"
CHANDRABINDU = "ँ"
VISARGA = "ः"
LABIAL_LETTERS = ("p", "b", "m")

CONSONANTS = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "n",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "n",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "ऩ": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ऱ": "r",
    "ल": "l",
    "ळ": "l",
    "ऴ": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
}

NUKTA_CONSONANTS = {
    "क": "q",
    "ख": "kh",
    "ग": "g",
    "ज": "z",
    "ड": "d",
    "ढ": "dh",
    "फ": "f",
    "य": "y",
}

INDEPENDENT_VOWELS = {
    "अ": "a",
    "आ": "a",
    "इ": "i",
    "ई": "i",
    "उ": "u",
    "ऊ": "u",
    "ऋ": "ri",
    "ॠ": "ri",
    "ऌ": "li",
    "ए": "e",
    "ऐ": "ai",
    "ऍ": "e",
    "ऎ": "e",
    "ओ": "o",
    "ऑ": "o",
    "ऒ": "o",
    "औ": "au",
}

VOWEL_SIGNS = {
    "ा": "a",
    "ि": "i",
    "ी": "i",
    "ु": "u",
    "ू": "u",
    "ृ": "ri",
    "ॄ": "ri",
    "ॅ": "e",
    "ॆ": "e",
    "े": "e",
    "ै": "ai",
    "ॉ": "o",
    "ॊ": "o",
    "ो": "o",
    "ौ": "au",
}

SYMBOLS = str.maketrans(
    {
        "ॐ": "om",
        "।": ".",
        "॥": ".",
        "०": "0",
        "१": "1",
        "२": "2",
        "३": "3",
        "४": "4",
        "५": "5",
        "६": "6",
        "७": "7",
        "८": "8",
        "९": "9",
    }
)

DEVANAGARI_WORD = re.compile("[ऀ-ॣॱ-ॿ‌‍]+")

SPELLING_FOLDS = (
    (re.compile("a+"), "a"),
    (re.compile("ee+"), "i"),
    (re.compile("i+"), "i"),
    (re.compile("oo+"), "u"),
    (re.compile("u+"), "u"),
    (re.compile("ph"), "f"),
    (re.compile("w"), "v"),
)


@dataclass
class Syllable:
    consonant: str
    vowel: str
    is_inherent: bool
    nasal_sign: str = ""
    has_visarga: bool = False


def has_vowel(syllable: Syllable) -> bool:
    return syllable.vowel != ""


def is_deletable_schwa(syllable: Syllable) -> bool:
    return (
        syllable.is_inherent
        and has_vowel(syllable)
        and not syllable.nasal_sign
        and not syllable.has_visarga
    )


def starts_with_consonant_and_vowel(syllable: Syllable) -> bool:
    return syllable.consonant != "" and has_vowel(syllable)


def consonant_at(word: str, position: int) -> str:
    letter = word[position]
    is_followed_by_nukta = word[position + 1 : position + 2] == NUKTA
    if is_followed_by_nukta and letter in NUKTA_CONSONANTS:
        return NUKTA_CONSONANTS[letter]
    return CONSONANTS[letter]


def apply_sign(syllable: Syllable, sign: str) -> None:
    if sign in VOWEL_SIGNS:
        syllable.vowel = VOWEL_SIGNS[sign]
        syllable.is_inherent = False
    elif sign == VIRAMA:
        syllable.vowel = ""
        syllable.is_inherent = False
    elif sign in (ANUSVARA, CHANDRABINDU):
        syllable.nasal_sign = sign
    elif sign == VISARGA:
        syllable.has_visarga = True


def split_syllables(word: str) -> list[Syllable]:
    syllables: list[Syllable] = []
    for position, character in enumerate(word):
        if character in CONSONANTS:
            consonant = consonant_at(word, position)
            syllables.append(Syllable(consonant, INHERENT_VOWEL, is_inherent=True))
        elif character in INDEPENDENT_VOWELS:
            vowel = INDEPENDENT_VOWELS[character]
            syllables.append(Syllable("", vowel, is_inherent=False))
        elif syllables:
            apply_sign(syllables[-1], character)
    return syllables


def delete_schwas(syllables: list[Syllable]) -> None:
    last = len(syllables) - 1
    if last > 0 and is_deletable_schwa(syllables[last]) and has_vowel(syllables[last - 1]):
        syllables[last].vowel = ""
    for index in range(len(syllables) - 2, 0, -1):
        if (
            is_deletable_schwa(syllables[index])
            and has_vowel(syllables[index - 1])
            and starts_with_consonant_and_vowel(syllables[index + 1])
        ):
            syllables[index].vowel = ""


def nasal_letter(syllable: Syllable, following: Syllable | None) -> str:
    if not syllable.nasal_sign:
        return ""
    is_before_labial = following is not None and following.consonant.startswith(LABIAL_LETTERS)
    if syllable.nasal_sign == ANUSVARA and is_before_labial:
        return "m"
    return "n"


def glide_letter(syllable: Syllable, previous: Syllable | None) -> str:
    is_e_after_vowel = previous is not None and has_vowel(previous) and syllable.vowel == "e"
    if syllable.consonant == "" and is_e_after_vowel:
        return "y"
    return ""


def render_syllables(syllables: list[Syllable]) -> str:
    parts = []
    for index, syllable in enumerate(syllables):
        previous = syllables[index - 1] if index > 0 else None
        following = syllables[index + 1] if index + 1 < len(syllables) else None
        glide = glide_letter(syllable, previous)
        nasal = nasal_letter(syllable, following)
        visarga = "h" if syllable.has_visarga else ""
        parts.append(glide + syllable.consonant + syllable.vowel + nasal + visarga)
    return "".join(parts)


def romanize_word(word: str) -> str:
    syllables = split_syllables(word)
    if not syllables:
        return ""
    delete_schwas(syllables)
    return render_syllables(syllables)


def romanize_match(match: re.Match[str]) -> str:
    return romanize_word(match.group())


def romanize(text: str) -> str:
    normalized = unicodedata.normalize("NFC", text).translate(SYMBOLS)
    return DEVANAGARI_WORD.sub(romanize_match, normalized)


def fold_spelling(text: str) -> str:
    folded = text.lower()
    for pattern, replacement in SPELLING_FOLDS:
        folded = pattern.sub(replacement, folded)
    return folded
