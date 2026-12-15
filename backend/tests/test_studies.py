from pymongo.asynchronous.database import AsyncDatabase

from app import answers
from app.models import Filters, Study
from app.studies import (
    EXTRACT_MAX_CHARS,
    ensure_article_indexes,
    make_extract,
    mark_cited,
    rank_studies,
    search_studies,
)
from tests.conftest import FakeSummarizer, FakeTrials, article


def test_extract_keeps_results_then_conclusion_for_structured_abstract() -> None:
    abstract = (
        "BACKGROUND: Background text. METHODS: How it was done. "
        "RESULTS: Survival rose to 14.6 months. CONCLUSIONS: Adding the drug helps."
    )
    extract = make_extract(abstract)
    assert extract == "RESULTS: Survival rose to 14.6 months. CONCLUSIONS: Adding the drug helps."


def test_extract_stays_within_cap_and_keeps_conclusion_when_results_are_long() -> None:
    abstract = f"RESULTS: {'numbers ' * 400}CONCLUSION: The drug helps older patients."
    extract = make_extract(abstract)
    assert len(extract) <= EXTRACT_MAX_CHARS
    assert extract.startswith("RESULTS: numbers")
    assert extract.endswith("CONCLUSIONS: The drug helps older patients.")


def test_extract_of_plain_abstract_is_its_tail() -> None:
    abstract = "Opening words. " + "middle " * 300 + "Final finding sentence."
    extract = make_extract(abstract)
    assert len(extract) <= EXTRACT_MAX_CHARS
    assert extract.startswith("…")
    assert extract.endswith("Final finding sentence.")


def test_short_plain_abstract_is_kept_whole() -> None:
    assert make_extract("A short abstract.") == "A short abstract."
    assert make_extract("") == ""


def _candidate(pmid: str, title: str, score: float, pub_types: str, year: int = 2020) -> dict:
    return {"pmid": pmid, "title": title, "score": score, "pub_types": pub_types, "year": year}


def test_study_type_boost_orders_equal_scores_by_evidence_strength() -> None:
    ranked = rank_studies(
        [
            _candidate("1", "Case", 5.0, "Case Reports"),
            _candidate("2", "Trial", 5.0, "Clinical Trial, Phase II"),
            _candidate("3", "Guide", 5.0, "Practice Guideline"),
            _candidate("4", "RCT", 5.0, "Randomized Controlled Trial"),
            _candidate("5", "Meta", 5.0, "Journal Article|Meta-Analysis"),
        ]
    )
    assert [study.pmid for study in ranked] == ["5", "4", "3", "2", "1"]
    assert [study.ref for study in ranked] == [1, 2, 3, 4, 5]
    assert ranked[0].study_type == "Meta-analysis"


def test_boost_does_not_override_a_much_better_text_match() -> None:
    ranked = rank_studies(
        [_candidate("1", "Weak meta", 1.0, "Meta-Analysis"), _candidate("2", "Strong", 5.0, "Journal Article")]
    )
    assert [study.pmid for study in ranked] == ["2", "1"]


def test_duplicate_titles_keep_the_newest() -> None:
    ranked = rank_studies(
        [
            _candidate("old", "Temozolomide for high grade glioma.", 9.0, "Review", year=2008),
            _candidate("new", "Temozolomide for High-Grade Glioma", 8.0, "Review", year=2013),
            _candidate("other", "Something else", 1.0, "Review"),
        ]
    )
    assert [study.pmid for study in ranked] == ["new", "other"]


def test_keeps_at_most_eight() -> None:
    ranked = rank_studies([_candidate(str(i), f"Title {i}", float(i), "Review") for i in range(30)])
    assert len(ranked) == 8


def test_refs_stay_attached_after_cited_first_resort() -> None:
    studies = [
        Study(ref=ref, pmid=f"p{ref}", title=f"T{ref}", study_type="Review") for ref in (1, 2, 3, 4)
    ]
    resorted = mark_cited(studies, [3, 4])
    assert [(study.ref, study.pmid, study.cited) for study in resorted] == [
        (3, "p3", True),
        (4, "p4", True),
        (1, "p1", False),
        (2, "p2", False),
    ]


async def test_query_excludes_retracted_papers(db: AsyncDatabase) -> None:
    await db["articles"].insert_many(
        [
            article("1", "Temozolomide survival trial retracted", comments_corrections="RetractionIn:999"),
            article("2", "Temozolomide survival trial withdrawn", pub_types="Journal Article|Retracted Publication"),
            article("3", "Temozolomide survival trial kept"),
            article("4", "Temozolomide survival other topic", topic="sepsis"),
        ]
    )
    await ensure_article_indexes(db)
    studies = await search_studies(db, "glioblastoma", "Does temozolomide improve survival?")
    assert [study.pmid for study in studies] == ["3"]


async def test_year_range_and_study_type_filters_are_applied(db: AsyncDatabase) -> None:
    await db["articles"].insert_many(
        [
            article("old-rct", "Temozolomide survival trial early", year=2010, pub_types="Randomized Controlled Trial"),
            article("new-rct", "Temozolomide survival trial recent", year=2018, pub_types="Randomized Controlled Trial"),
            article("both", "Temozolomide survival pooled", year=2020, pub_types="Meta-Analysis|Randomized Controlled Trial"),
            article("phase2", "Temozolomide survival phase", year=2019, pub_types="Clinical Trial, Phase II"),
            article("review", "Temozolomide survival review", year=2021, pub_types="Review"),
            article("late", "Temozolomide survival trial latest", year=2025, pub_types="Randomized Controlled Trial"),
        ]
    )
    await ensure_article_indexes(db)
    filters = Filters(year_from=2015, year_to=2024, study_types=["Randomized controlled trial"])
    studies = await search_studies(db, "glioblastoma", "Does temozolomide improve survival?", filters)
    assert sorted(study.pmid for study in studies) == ["both", "new-rct"]
    assert {study.study_type for study in studies} == {"Randomized controlled trial"}


def test_clinical_trial_filter_does_not_match_phase_labels_by_prefix() -> None:
    studies = rank_studies(
        [_candidate("1", "Phase", 1.0, "Clinical Trial, Phase II")], study_types=["Clinical trial"]
    )
    assert studies[0].study_type == "Clinical trial"


async def test_filter_with_no_matches_gives_empty_and_no_claude_call(db: AsyncDatabase) -> None:
    await db["articles"].insert_one(article("1", "Temozolomide survival trial", year=2001))
    await ensure_article_indexes(db)
    object_id = await answers.create_answer(
        db, "Does temozolomide improve survival?", "glioblastoma", Filters(year_from=2020)
    )
    summarizer = FakeSummarizer()
    await answers.build_answer(db, summarizer, FakeTrials(), object_id)
    answer = await answers.get_answer(db, str(object_id))
    assert answer is not None
    assert (answer.studies.status, answer.bottom_line.status, answer.trials.status) == ("empty", "empty", "ready")
    assert summarizer.calls == []
