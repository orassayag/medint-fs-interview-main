from app.llm import (
    INSUFFICIENT_MESSAGE,
    MAX_PROMPT_CHARS,
    SYSTEM_PROMPT,
    ClaudeOutput,
    Paper,
    build_prompt,
    check_citations,
    write_bottom_line,
)
from app.studies import EXTRACT_MAX_CHARS
from tests.conftest import FakeSummarizer


def _papers(count: int = 3) -> list[Paper]:
    return [
        Paper(ref=ref, title=f"Paper {ref}", year=2020, study_type="Meta-analysis", extract=f"Extract {ref}")
        for ref in range(1, count + 1)
    ]


def test_prompt_with_eight_maximal_papers_stays_under_cap() -> None:
    papers = [
        Paper(ref=ref, title="T" * 250, year=2020, study_type="Randomized controlled trial", extract="x" * EXTRACT_MAX_CHARS)
        for ref in range(1, 9)
    ]
    prompt = build_prompt("q" * 500, papers)
    assert len(prompt) + len(SYSTEM_PROMPT) < MAX_PROMPT_CHARS


def test_out_of_range_citations_are_dropped_from_text_and_list() -> None:
    text, cited = check_citations("Survival improved [1][9]. Toxicity was low [2, 12] [15].", [1, 9, 15], {1, 2, 3})
    assert text == "Survival improved [1]. Toxicity was low [2]."
    assert cited == [1, 2]


async def test_ready_bottom_line_keeps_valid_citations() -> None:
    summarizer = FakeSummarizer(ClaudeOutput(answers_question=True, bottom_line="It helps [1][4].", cited=[1, 4]))
    result = await write_bottom_line(summarizer, "Does it help?", _papers())
    assert result.status == "ready"
    assert result.text == "It helps [1]."
    assert result.cited == [1]
    assert "Does it help?" in summarizer.calls[0][1]


async def test_answers_question_false_is_insufficient() -> None:
    summarizer = FakeSummarizer(ClaudeOutput(answers_question=False, bottom_line="", cited=[]))
    result = await write_bottom_line(summarizer, "Does melatonin help?", _papers())
    assert result.status == "insufficient"
    assert result.text == INSUFFICIENT_MESSAGE


async def test_no_valid_citation_is_insufficient() -> None:
    summarizer = FakeSummarizer(ClaudeOutput(answers_question=True, bottom_line="It helps [7].", cited=[7]))
    result = await write_bottom_line(summarizer, "Does it help?", _papers())
    assert result.status == "insufficient"


async def test_api_error_marks_failed() -> None:
    result = await write_bottom_line(FakeSummarizer(error=RuntimeError("401")), "Q?", _papers())
    assert result.status == "failed"
    assert result.error
