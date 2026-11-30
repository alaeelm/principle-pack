"""Text helpers: normalisation for verbatim checks, tokens for retrieval, sentences, quantities."""
import hashlib
import re
import unicodedata
from typing import List, Tuple

_CHAR_MAP = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "−": "-",
    " ": " ", " ": " ", " ": " ", "​": "",
}


def normalize(text: str) -> str:
    """Normalise for verbatim comparison: NFKC, plain quotes and dashes, single spaces."""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = "".join(_CHAR_MAP.get(ch, ch) for ch in t)
    return re.sub(r"\s+", " ", t).strip()


def contains_verbatim(haystack: str, needle: str) -> bool:
    """True when `needle` appears in `haystack`, ignoring whitespace, typographic quotes, dashes and case."""
    n = normalize(needle)
    if not n:
        return False
    h = normalize(haystack)
    return n in h or n.lower() in h.lower()


def find_verbatim(haystack: str, needle: str):
    """Return (start, end) of `needle` inside `haystack` (original indices) or None, using the same tolerance."""
    if not needle:
        return None
    pattern = _tolerant_pattern(needle)
    m = re.search(pattern, haystack, flags=re.IGNORECASE)
    return (m.start(), m.end()) if m else None


def _tolerant_pattern(needle: str) -> str:
    parts = []
    for ch in normalize(needle):
        if ch == " ":
            parts.append(r"\s+")
        elif ch == "'":
            parts.append("['‘’‚‛′]")
        elif ch == '"':
            parts.append('["“”„″]')
        elif ch == "-":
            parts.append("[-‐‑‒–—−]")
        else:
            parts.append(re.escape(ch))
    return "".join(parts)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def slugify(text: str) -> str:
    t = normalize(text).lower()
    t = re.sub(r"[()\[\]]", "", t)
    t = re.sub(r"[^a-z0-9.]+", "-", t)
    return t.strip("-.")


# --- sentences -----------------------------------------------------------------

_ABBREV = re.compile(r"\b(art|e\.g|i\.e|no|p|pp|fig|cf|vs|etc)\.$", re.IGNORECASE)


def split_sentences(text: str) -> List[str]:
    """Split prose into sentences; keeps numbers like 4.1 and abbreviations like art. intact."""
    text = re.sub(r"\s+", " ", text or "").strip()
    if not text:
        return []
    out, start = [], 0
    for m in re.finditer(r"[.!?](?=\s+[A-Z0-9\"“(])", text):
        candidate = text[start:m.end()].strip()
        if _ABBREV.search(candidate):
            continue
        out.append(candidate)
        start = m.end()
    tail = text[start:].strip()
    if tail:
        out.append(tail)
    return out


# --- tokens -----------------------------------------------------------------

STOPWORDS = frozenset(
    """a an the and or of to in on at for by with from as is are was were be been being it its this that these those
    which who whom whose what when where why how than then so such into onto over under up down out off again further
    once only own same other each every any all both few more most some can will just should would could may might
    must shall do does did done have has had having we you he she they them our your their there here also per not no
    nor if unless while whether see after before between within without about above below during until upon via
    one's one either neither yet very much many own""".split()
)

NEGATIONS = frozenset({"not", "no", "never", "without", "cannot", "nor", "neither", "none", "nothing"})

NUMBER_WORDS = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30,
    "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
}
MULTIPLIER_WORDS = {"once": 1, "twice": 2, "thrice": 3}


def stem(word: str) -> str:
    """A small, deterministic suffix stripper (grade/graded/grading -> grad)."""
    w = word.lower()
    if len(w) <= 3 or not w.isalpha():
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("ied") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("sses"):
        w = w[:-2]
    elif w.endswith("s") and not w.endswith(("ss", "us", "is")):
        w = w[:-1]
    for suf in ("ingly", "edly", "ing", "ed"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[: -len(suf)]
            if len(w) >= 3 and w[-1] == w[-2] and w[-1] not in "lsz":
                w = w[:-1]
            break
    if w.endswith("e") and len(w) > 3:
        w = w[:-1]
    return w


_WORD = re.compile(r"[A-Za-z][A-Za-z'’-]*|\d+(?:\.\d+)?")


def words(text: str) -> List[str]:
    return [w.lower().replace("’", "'") for w in _WORD.findall(normalize(text))]


def content_tokens(text: str) -> List[str]:
    """Stemmed content tokens: stopwords removed, hyphenated words split, number words turned into digits."""
    out = []
    for w in words(text):
        for part in re.split(r"[-']", w):
            if not part or part in STOPWORDS:
                continue
            if part in NUMBER_WORDS:
                out.append(str(NUMBER_WORDS[part]))
            elif part in ("s",):
                continue
            else:
                out.append(stem(part))
    return out


def is_negated(sentence: str) -> bool:
    """Negation in the main clause; a leading conditional clause ('Where ..., ') is ignored."""
    s = normalize(sentence)
    s = re.sub(r"^(where|if|when|unless|while|once)\b[^,]*,\s*", "", s, flags=re.IGNORECASE)
    # a trailing contrast ("..., not from the last failure alone") does not negate the main clause
    s = re.sub(r",\s*(and\s+)?not\s+[^,.;]*", "", s, flags=re.IGNORECASE)
    ws = set(words(s))
    if ws & NEGATIONS:
        return True
    return bool(re.search(r"n't\b", s))


# --- quantities ---------------------------------------------------------------

UNIT_ALIASES = {
    "year": "year", "years": "year", "month": "month", "months": "month", "week": "week", "weeks": "week",
    "day": "day", "days": "day", "hour": "hour", "hours": "hour", "segment": "segment", "segments": "segment",
    "mm": "mm", "millimetre": "mm", "millimetres": "mm", "metre": "metre", "metres": "metre", "m": "metre",
    "percent": "percent", "%": "percent", "time": "time", "times": "time",
}
_SKIP_BETWEEN = frozenset({"consecutive", "calendar", "full", "complete", "whole", "more", "or", "additional", "further", "usable", "remaining"})


def quantities(text: str) -> List[Tuple[float, str]]:
    """(value, unit) pairs such as 'five consecutive years' -> (5, 'year'); 'twice' -> (2, 'time')."""
    ws = words(text)
    out = []
    for i, w in enumerate(ws):
        if w in MULTIPLIER_WORDS:
            out.append((float(MULTIPLIER_WORDS[w]), "time"))
            continue
        value = None
        if re.fullmatch(r"\d+(?:\.\d+)?", w):
            value = float(w)
        elif w in NUMBER_WORDS:
            value = float(NUMBER_WORDS[w])
            if i + 1 < len(ws) and ws[i + 1] in NUMBER_WORDS and NUMBER_WORDS[ws[i + 1]] < 10 and value >= 20:
                continue  # handled by compound below
        elif "-" in w and all(p in NUMBER_WORDS for p in w.split("-")):
            value = float(sum(NUMBER_WORDS[p] for p in w.split("-")))
        if value is None or value >= 1000:
            continue
        j = i + 1
        while j < len(ws) and ws[j] in _SKIP_BETWEEN and j - i <= 3:
            j += 1
        if j < len(ws) and ws[j] in UNIT_ALIASES:
            out.append((value, UNIT_ALIASES[ws[j]]))
    return out
