import re

TOPICS: tuple[str, ...] = ("glioblastoma", "type 2 diabetes", "heart failure", "sepsis")

_TYPE_1_DIABETES = re.compile(r"\b(type\s*(1|i)\s*diabet\w*|t1dm?)\b", re.IGNORECASE)

_EXPLICIT_TYPE_2 = re.compile(r"\b(type\s*(2|ii)|t2dm?)\b", re.IGNORECASE)

_PATTERNS: dict[str, re.Pattern[str]] = {
    "glioblastoma": re.compile(r"\b(glioblastomas?|gbm|gliomas?)\b", re.IGNORECASE),
    "type 2 diabetes": re.compile(
        r"\b(type\s*(2|ii)\s*diabet\w*|t2dm?|diabetes|diabetic)\b", re.IGNORECASE
    ),
    "heart failure": re.compile(
        r"\b(heart failure|cardiac failure|hfref|hfpef|hfmref)\b", re.IGNORECASE
    ),
    "sepsis": re.compile(r"\b(sepsis|septic)\b", re.IGNORECASE),
}


def detect_topics(question: str) -> list[str]:
    found = [topic for topic, pattern in _PATTERNS.items() if pattern.search(question)]
    if (
        "type 2 diabetes" in found
        and _TYPE_1_DIABETES.search(question)
        and not _EXPLICIT_TYPE_2.search(question)
    ):
        found.remove("type 2 diabetes")
    return found
