"""Text preprocessing and TF-IDF feature extraction shared by all ML components.

Steps applied to every document before vectorisation (`clean_text`):
    1. lowercase;
    2. remove personal data that carries no signal: emails, URLs, phone numbers;
    3. protect technology names that tokenisers break apart
       ("C++" -> "cplusplus", "C#" -> "csharp", "Node.js" -> "nodejs", "CI/CD" -> "cicd");
    4. map common aliases to one spelling ("k8s" -> "kubernetes", "postgres" -> "postgresql"),
       reusing the alias table of the rule-based scorer so both views agree;
    5. replace everything that is not a letter/digit with a space.

Then `TfidfVectorizer` tokenises (tokens must start with a letter, so years like "2021" are
dropped), removes English + domain stop words, builds unigrams and bigrams and weights them
with sublinear TF * smoothed IDF; each document vector is L2-normalised.
"""

import re

from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS, TfidfVectorizer

from app.services.scoring import ALIASES

_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_URL_RE = re.compile(r"\b(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|org|net|io|dev|am)/\S*")
_PHONE_RE = re.compile(r"\+?\d[\d\s().-]{7,}\d")

_PROTECTED: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"c\+\+"), " cplusplus "),
    (re.compile(r"(?<![a-z0-9])c#"), " csharp "),
    (re.compile(r"(?<![a-z0-9])f#"), " fsharp "),
    (re.compile(r"(?<![a-z0-9])\.net\b"), " dotnet "),
    (re.compile(r"\bci\s*/\s*cd\b"), " cicd "),
    (re.compile(r"\ba\s*/\s*b\s+test"), " abtest"),
    (re.compile(r"\b([a-z]+)\.js\b"), r" \1js "),
)

# Single-word aliases from the rule-based scorer whose target is a plain single word
# (e.g. "k8s" -> "kubernetes"). Targets with punctuation ("c#") or spaces are skipped, because
# the punctuation would be stripped below and the protected forms above already cover them.
_TOKEN_ALIASES: dict[str, str] = {
    alias: canonical
    for alias, canonical in ALIASES.items()
    if re.fullmatch(r"[a-z0-9]+", alias)
    and re.fullmatch(r"[a-z0-9]{2,}", canonical)
    and canonical != "net"
    and alias not in {"rest", "restful", "py"}
}
_ALIAS_RE = re.compile(r"\b(" + "|".join(sorted(map(re.escape, _TOKEN_ALIASES), key=len, reverse=True)) + r")\b")

# Words that are frequent in every CV and job ad and say nothing about the role.
DOMAIN_STOP_WORDS = frozenset(
    {
        "experience", "experienced", "years", "year", "work", "working", "worked", "team", "teams",
        "strong", "ability", "including", "responsible", "responsibilities", "using", "use", "used",
        "skills", "skill", "knowledge", "good", "excellent", "role", "job", "candidate", "company",
        "requirements", "required", "preferred", "plus", "nice", "looking", "join", "new", "help",
        "etc", "present", "current", "month", "months", "fictional", "familiarity", "hands", "solid",
        "proficiency", "proficient", "level", "related", "field", "equivalent", "high", "based",
    }
)  # fmt: skip
STOP_WORDS = sorted(ENGLISH_STOP_WORDS | DOMAIN_STOP_WORDS)
TOKEN_PATTERN = r"(?u)\b[a-z][a-z0-9]+\b"


def clean_text(text: str) -> str:
    lowered = text.lower()
    lowered = _EMAIL_RE.sub(" ", lowered)
    lowered = _URL_RE.sub(" ", lowered)
    lowered = _PHONE_RE.sub(" ", lowered)
    for pattern, replacement in _PROTECTED:
        lowered = pattern.sub(replacement, lowered)
    lowered = _ALIAS_RE.sub(lambda m: _TOKEN_ALIASES[m[1]], lowered)
    lowered = re.sub(r"[^a-z0-9]+", " ", lowered)
    return re.sub(r"\s+", " ", lowered).strip()


def build_vectorizer(ngram_range: tuple[int, int] = (1, 2)) -> TfidfVectorizer:
    """Bigrams help CV/job similarity ("machine learning", "rest api"); the role clustering
    uses unigrams only, which measured better on the catalog (see docs)."""
    return TfidfVectorizer(
        preprocessor=clean_text,
        token_pattern=TOKEN_PATTERN,
        stop_words=STOP_WORDS,
        ngram_range=ngram_range,
        sublinear_tf=True,  # 1 + log(tf): ten mentions are not ten times more important than one
        smooth_idf=True,
        norm="l2",  # unit vectors, so cosine similarity == dot product
    )
