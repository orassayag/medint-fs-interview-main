import re
from collections.abc import Iterable, Mapping
from typing import Any

from pymongo import ASCENDING, DESCENDING, TEXT
from pymongo.asynchronous.database import AsyncDatabase

from app.models import Filters, Study

CANDIDATE_LIMIT = 30
STUDY_LIMIT = 8
EXTRACT_MAX_CHARS = 900

ArticleDoc = Mapping[str, Any]

# Ordered strongest evidence first; the first matching pub_type wins.
_STUDY_TYPES: tuple[tuple[str, tuple[str, ...], float], ...] = (
    ("Meta-analysis", ("Meta-Analysis", "Network Meta-Analysis"), 1.6),
    ("Systematic review", ("Systematic Review",), 1.6),
    ("Randomized controlled trial", ("Randomized Controlled Trial",), 1.4),
    ("Guideline", ("Practice Guideline", "Guideline", "Consensus Statement"), 1.25),
    (
        "Clinical trial",
        (
            "Clinical Trial",
            "Clinical Trial, Phase I",
            "Clinical Trial, Phase II",
            "Clinical Trial, Phase III",
            "Clinical Trial, Phase IV",
            "Controlled Clinical Trial",
            "Pragmatic Clinical Trial",
            "Equivalence Trial",
        ),
        1.1,
    ),
    ("Review", ("Review", "Scoping Review"), 1.0),
    ("Observational study", ("Observational Study",), 1.0),
    ("Case report", ("Case Reports",), 1.0),
)

_QUESTION_FILLER = {
    "help", "helps", "helpful", "useful", "patient", "patients", "work", "works",
    "good", "better", "best", "adding", "add", "live", "longer", "newly", "diagnosed",
}

_SECTION_LABEL = re.compile(r"(?:^|(?<=\s))([A-Z][A-Z ,&/'()-]{2,}[A-Z)]):\s")


async def ensure_article_indexes(db: AsyncDatabase) -> None:
    articles = db["articles"]
    await articles.create_index(
        [("topic", ASCENDING), ("title", TEXT), ("mesh_terms", TEXT), ("abstract", TEXT)],
        weights={"title": 10, "mesh_terms": 5, "abstract": 1},
        default_language="english",
        name="topic_text",
    )
    await articles.create_index([("topic", ASCENDING), ("year", DESCENDING)], name="topic_year")


def classify_study(pub_types: str, only: Iterable[str] = ()) -> tuple[str, float]:
    """Name the strongest study type in pub_types, restricted to `only` when given.

    Restricting matters for filtered searches: a paper labelled both meta-analysis and RCT
    must show as an RCT when the clinician asked for RCTs only.
    """
    allowed = set(only)
    labels = {label.strip() for label in (pub_types or "").split("|")}
    for name, matching_labels, boost in _STUDY_TYPES:
        if allowed and name not in allowed:
            continue
        if labels.intersection(matching_labels):
            return name, boost
    return "Other", 1.0


def search_terms(question: str) -> str:
    words = re.findall(r"[A-Za-z0-9-]+", question)
    kept = [word for word in words if word.lower() not in _QUESTION_FILLER]
    return " ".join(kept) or question


def _pub_type_pattern(study_types: Iterable[str]) -> re.Pattern[str]:
    wanted = set(study_types)
    pub_type_labels = [label for name, labels, _ in _STUDY_TYPES if name in wanted for label in labels]
    alternatives = "|".join(re.escape(label) for label in pub_type_labels)
    return re.compile(rf"(?:^|\|)\s*(?:{alternatives})\s*(?:\||$)")


def retrieval_query(topic: str, question: str, filters: Filters | None = None) -> dict[str, Any]:
    filters = filters or Filters()
    query: dict[str, Any] = {
        "topic": topic,
        "$text": {"$search": search_terms(question)},
        "comments_corrections": {"$not": re.compile("RetractionIn")},
        "pub_types": {"$not": re.compile("Retracted Publication")},
    }
    years: dict[str, int] = {}
    if filters.year_from is not None:
        years["$gte"] = filters.year_from
    if filters.year_to is not None:
        years["$lte"] = filters.year_to
    if years:
        query["year"] = years
    if filters.study_types:
        query["$and"] = [{"pub_types": _pub_type_pattern(filters.study_types)}]
    return query


def normalize_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def drop_duplicate_titles(docs: Iterable[ArticleDoc]) -> list[ArticleDoc]:
    newest: dict[str, ArticleDoc] = {}
    for doc in docs:
        key = normalize_title(doc.get("title", ""))
        kept = newest.get(key)
        if kept is None or (doc.get("year") or 0) > (kept.get("year") or 0):
            newest[key] = doc
    return list(newest.values())


def rank_studies(
    docs: Iterable[ArticleDoc], limit: int = STUDY_LIMIT, study_types: Iterable[str] = ()
) -> list[Study]:
    only = list(study_types)
    scored = []
    for doc in drop_duplicate_titles(docs):
        study_type, boost = classify_study(doc.get("pub_types", ""), only)
        scored.append((float(doc.get("score", 0.0)) * boost, doc.get("year") or 0, doc, study_type))
    scored.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    return [
        Study(
            ref=position,
            pmid=str(doc.get("pmid", "")),
            title=doc.get("title", "") or "(untitled)",
            year=doc.get("year"),
            journal=doc.get("journal", "") or "",
            study_type=study_type,
        )
        for position, (_, _, doc, study_type) in enumerate(scored[:limit], start=1)
    ]


def mark_cited(studies: list[Study], cited: Iterable[int]) -> list[Study]:
    cited_refs = set(cited)
    marked = [study.model_copy(update={"cited": study.ref in cited_refs}) for study in studies]
    return sorted(marked, key=lambda study: (not study.cited, study.ref))


def _sections(abstract: str) -> list[tuple[str, str]]:
    matches = list(_SECTION_LABEL.finditer(abstract))
    sections = []
    for index, match in enumerate(matches):
        end = matches[index + 1].start() if index + 1 < len(matches) else len(abstract)
        sections.append((match.group(1).strip(), abstract[match.end() : end].strip()))
    return sections


def _is_results(label: str) -> bool:
    return "RESULTS" in label or label == "FINDINGS"


def _is_conclusion(label: str) -> bool:
    return "CONCLUSION" in label or label == "INTERPRETATION"


def _trim_end(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: max(limit - 1, 0)].rsplit(" ", 1)[0]
    return f"{cut}…"


def _tail(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[-(limit - 1) :]
    return f"…{cut.split(' ', 1)[-1] if ' ' in cut else cut}"


def make_extract(abstract: str, limit: int = EXTRACT_MAX_CHARS) -> str:
    abstract = (abstract or "").strip()
    sections = _sections(abstract)
    results = " ".join(text for label, text in sections if _is_results(label))
    conclusion = " ".join(text for label, text in sections if _is_conclusion(label))
    if not results and not conclusion:
        return _tail(abstract, limit)

    conclusion_part = _trim_end(f"CONCLUSIONS: {conclusion}", limit) if conclusion else ""
    budget = limit - len(conclusion_part) - (1 if conclusion_part else 0)
    results_part = ""
    if results and budget > len("RESULTS: ") + 40:
        results_part = _trim_end(f"RESULTS: {results}", budget)
    return " ".join(part for part in (results_part, conclusion_part) if part)


async def search_studies(
    db: AsyncDatabase, topic: str, question: str, filters: Filters | None = None
) -> list[Study]:
    filters = filters or Filters()
    cursor = (
        db["articles"]
        .find(
            retrieval_query(topic, question, filters),
            {"score": {"$meta": "textScore"}, "pmid": 1, "title": 1, "year": 1,
             "journal": 1, "pub_types": 1},
        )
        .sort([("score", {"$meta": "textScore"})])
        .limit(CANDIDATE_LIMIT)
    )
    return rank_studies(await cursor.to_list(), study_types=filters.study_types)


async def load_extracts(db: AsyncDatabase, pmids: list[str]) -> dict[str, str]:
    cursor = db["articles"].find({"pmid": {"$in": pmids}}, {"pmid": 1, "abstract": 1})
    return {doc["pmid"]: make_extract(doc.get("abstract", "")) async for doc in cursor}
