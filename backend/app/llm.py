import logging
import re
from dataclasses import dataclass, field
from typing import Literal, Protocol

from anthropic import AsyncAnthropic
from pydantic import BaseModel

logger = logging.getLogger(__name__)

MAX_PROMPT_CHARS = 12_000
MAX_OUTPUT_TOKENS = 1024
FALLBACK_BETA = "server-side-fallback-2026-07-01"

INSUFFICIENT_MESSAGE = (
    "The papers found don't answer this question directly, so no bottom line was written. "
    "The closest studies are listed below."
)
FAILED_MESSAGE = "The bottom line could not be written."

SYSTEM_PROMPT = """You summarise medical evidence for a clinician.
Use ONLY the numbered paper extracts you are given; never add outside knowledge.
Write a bottom line of 2-4 plain sentences: what these studies looked at and what they found.
Cite every claim with the paper number in square brackets, one number per bracket, e.g. [2][5].
Say plainly when the evidence is mixed, weak, old, or from a narrow population.
Set answers_question to false when none of the papers actually address the question asked;
in that case leave bottom_line empty and cited empty.
List in cited every paper number you referenced."""


class Paper(BaseModel):
    ref: int
    title: str
    year: int | None
    study_type: str
    extract: str


class ClaudeOutput(BaseModel):
    answers_question: bool
    bottom_line: str
    cited: list[int]


class Summarizer(Protocol):
    async def complete(self, system: str, prompt: str) -> ClaudeOutput: ...


@dataclass
class BottomLineResult:
    status: Literal["ready", "insufficient", "failed"]
    text: str = ""
    cited: list[int] = field(default_factory=list)
    error: str | None = None


class ClaudeSummarizer:
    def __init__(self, client: AsyncAnthropic, model: str) -> None:
        self._client = client
        self._model = model

    async def complete(self, system: str, prompt: str) -> ClaudeOutput:
        response = await self._client.beta.messages.parse(
            model=self._model,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=system,
            messages=[{"role": "user", "content": prompt}],
            output_config={"effort": "low"},
            output_format=ClaudeOutput,
            fallbacks="default",
            betas=[FALLBACK_BETA],
        )
        if response.parsed_output is None:
            raise RuntimeError(f"Claude returned no structured output (stop_reason={response.stop_reason})")
        return response.parsed_output


def build_prompt(question: str, papers: list[Paper]) -> str:
    blocks = [
        f"[{paper.ref}] {paper.title} ({paper.year or 'year unknown'}; {paper.study_type})\n"
        f"{paper.extract or '(no abstract)'}"
        for paper in papers
    ]
    return f"Question: {question}\n\nPapers:\n\n" + "\n\n".join(blocks)


_CITATION_GROUP = re.compile(r"\[(\d+(?:\s*[,;]\s*\d+)*)\]")


def check_citations(text: str, claimed: list[int], valid_refs: set[int]) -> tuple[str, list[int]]:
    """Drop citation numbers that point at no listed paper, from both the text and the list."""
    cited_in_text: set[int] = set()

    def keep_valid(match: re.Match[str]) -> str:
        numbers = [int(number) for number in re.split(r"\s*[,;]\s*", match.group(1))]
        kept = [number for number in numbers if number in valid_refs]
        cited_in_text.update(kept)
        return "".join(f"[{number}]" for number in kept)

    cleaned = _CITATION_GROUP.sub(keep_valid, text)
    cleaned = re.sub(r"\s+([.,;:])", r"\1", cleaned)
    cleaned = re.sub(r"\s{2,}", " ", cleaned).strip()
    cited = sorted(cited_in_text | {number for number in claimed if number in valid_refs})
    return cleaned, cited


async def write_bottom_line(
    summarizer: Summarizer, question: str, papers: list[Paper]
) -> BottomLineResult:
    try:
        output = await summarizer.complete(SYSTEM_PROMPT, build_prompt(question, papers))
    except Exception:
        logger.exception("bottom line generation failed", extra={"papers": len(papers)})
        return BottomLineResult(status="failed", error=FAILED_MESSAGE)

    if not output.answers_question or not output.bottom_line.strip():
        return BottomLineResult(status="insufficient", text=INSUFFICIENT_MESSAGE)
    text, cited = check_citations(output.bottom_line, output.cited, {paper.ref for paper in papers})
    if not cited:
        return BottomLineResult(status="insufficient", text=INSUFFICIENT_MESSAGE)
    return BottomLineResult(status="ready", text=text, cited=cited)
