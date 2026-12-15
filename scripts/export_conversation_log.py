"""Regenerate CONVERSATION_LOG.md from this project's Claude Code session transcripts.

Idempotent: the whole file is rebuilt on every run. Run it by hand or let the
project's Stop hook run it after every turn.
"""

from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = REPO_ROOT / "CONVERSATION_LOG.md"
TRANSCRIPTS_DIR = Path.home() / ".claude" / "projects" / ("-" + str(REPO_ROOT).strip("/").replace("/", "-").replace(".", "-"))

SECRET_PATTERNS = [
    (re.compile(r"sk-ant-[A-Za-z0-9_\-]{8,}"), "[REDACTED_API_KEY]"),
    (re.compile(r"(ANTHROPIC_API_KEY\s*=\s*)\S+"), r"\1[REDACTED]"),
]
NOISE_TAGS = re.compile(
    r"<(system-reminder|local-command-caveat|local-command-stdout|command-message)>.*?</\1>",
    re.DOTALL,
)
COMMAND_RE = re.compile(r"<command-name>(.*?)</command-name>(?:.*?<command-args>(.*?)</command-args>)?", re.DOTALL)
SUMMARY_MAX = 160
SKIPPED_COMMANDS = {"/clear", "/compact", "/exit"}

INTRO = """# Conversation Log

Generated from the Claude Code session transcripts by `scripts/export_conversation_log.py`
(re-run after every turn by a Stop hook in `.claude/settings.json`). Each session is one
heading. Messages from me and Claude's replies are verbatim. Each tool call is cut down to
one line, and tool output is left out. Subagent work is shown as its brief and final report,
both collapsed. API keys are redacted.

**How I worked:** I planned before coding. I wrote and reviewed a plan (`docs/plans/plan.md`),
then ran it in stages with `/master`. In each stage one subagent built the work, I reviewed
its report, and nothing was committed without my approval. Each stage's decisions are recorded
in `docs/status/ledger.md` and `DECISIONS.md`.

---
"""


def scrub(text: str) -> str:
    text = text.replace(str(REPO_ROOT) + "/", "").replace(str(Path.home()), "~")
    for pattern, repl in SECRET_PATTERNS:
        text = pattern.sub(repl, text)
    return text


def read_records(path: Path) -> list[dict[str, Any]]:
    records = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return records


def shorten(text: str, limit: int = SUMMARY_MAX) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


def user_text(record: dict[str, Any]) -> str | None:
    if record.get("isMeta"):
        return None
    content = record.get("message", {}).get("content")
    if isinstance(content, list):
        if any(b.get("type") == "tool_result" for b in content):
            return None
        content = "\n".join(b.get("text", "") for b in content if b.get("type") == "text")
    if not isinstance(content, str):
        return None
    command = COMMAND_RE.search(content)
    if command:
        name, args = command.group(1).strip(), (command.group(2) or "").strip()
        if name in SKIPPED_COMMANDS:
            return None
        return f"`{name}{' ' + args if args else ''}`"
    text = NOISE_TAGS.sub("", content).strip()
    return text or None


def tool_line(block: dict[str, Any]) -> str:
    name = block.get("name", "tool")
    args = block.get("input") or {}
    detail = (
        args.get("description")
        or args.get("file_path")
        or args.get("pattern")
        or args.get("skill")
        or args.get("query")
        or args.get("url")
        or ""
    )
    return f"- → **{name}**{': ' + shorten(str(detail)) if detail else ''}"


def subagent_report(path: Path) -> tuple[str, str, str]:
    meta_path = path.with_suffix(".meta.json")
    description = path.stem
    if meta_path.exists():
        description = json.loads(meta_path.read_text(encoding="utf-8")).get("description", description)
    brief, report = "", ""
    for record in read_records(path):
        message = record.get("message", {})
        if record.get("type") == "user" and not brief and isinstance(message.get("content"), str):
            brief = message["content"]
        if record.get("type") == "assistant":
            for block in message.get("content", []):
                if block.get("type") == "tool_use" and block.get("name") == "SubagentHandback":
                    report = str(block.get("input", {}).get("message", ""))
                elif block.get("type") == "text" and block.get("text", "").strip():
                    report = block["text"]
    return description, brief, report


def render_session(records: list[dict[str, Any]], subagents: dict[str, Path]) -> list[str]:
    out: list[str] = []
    speaker = None
    for record in records:
        kind = record.get("type")
        if kind == "user":
            text = user_text(record)
            if text:
                out += ["", "#### 🧑 Me", "", text]
                speaker = "user"
        elif kind == "assistant" and not record.get("isSidechain"):
            for block in record.get("message", {}).get("content", []):
                btype = block.get("type")
                if btype not in ("text", "tool_use"):
                    continue
                if btype == "text" and not block.get("text", "").strip():
                    continue
                if speaker != "assistant":
                    out += ["", "#### 🤖 Claude", ""]
                    speaker = "assistant"
                if btype == "text":
                    if out and out[-1].startswith("- → "):
                        out.append("")
                    out += [block["text"].strip(), ""]
                    continue
                out.append(tool_line(block))
                agent_path = subagents.get(block.get("id", ""))
                if agent_path:
                    description, brief, report = subagent_report(agent_path)
                    out += [
                        "",
                        f"<details><summary>Subagent: {description} (brief)</summary>",
                        "",
                        "```text",
                        brief.replace("```", "ʼʼʼ"),
                        "```",
                        "</details>",
                        "",
                        f"<details><summary>Subagent: {description} (final report)</summary>",
                        "",
                        report,
                        "",
                        "</details>",
                        "",
                    ]
    return out


def subagent_index(session_dirs: list[Path]) -> dict[str, Path]:
    index: dict[str, Path] = {}
    for session_dir in session_dirs:
        for agent in (session_dir / "subagents").glob("agent-*.jsonl"):
            meta = agent.with_suffix(".meta.json")
            if meta.exists():
                tool_use_id = json.loads(meta.read_text(encoding="utf-8")).get("toolUseId")
                if tool_use_id:
                    index[tool_use_id] = agent
    return index


def first_timestamp(records: list[dict[str, Any]]) -> str:
    return next((r["timestamp"] for r in records if r.get("timestamp")), "")


def main() -> int:
    if not TRANSCRIPTS_DIR.is_dir():
        print(f"No transcripts at {TRANSCRIPTS_DIR}", file=sys.stderr)
        return 1
    subagents = subagent_index([p for p in TRANSCRIPTS_DIR.iterdir() if p.is_dir()])
    sessions = []
    for path in TRANSCRIPTS_DIR.glob("*.jsonl"):
        records = read_records(path)
        if any(r.get("type") == "user" and user_text(r) for r in records):
            sessions.append((first_timestamp(records), records))
    sessions.sort(key=lambda s: s[0])

    lines = [INTRO]
    for number, (stamp, records) in enumerate(sessions, start=1):
        when = datetime.fromisoformat(stamp).strftime("%Y-%m-%d %H:%M UTC") if stamp else "?"
        model = next(
            (r["message"]["model"] for r in records if r.get("type") == "assistant" and r.get("message", {}).get("model")),
            "Claude",
        )
        opener = next((t for r in records if r.get("type") == "user" and (t := user_text(r))), "")
        lines += [
            "",
            f"## Session {number} — {when}",
            "",
            f"- **Tool**: Claude Code ({model})",
            f"- **What it was for**: {shorten(opener, 120)}",
        ]
        lines += render_session(records, subagents)
    LOG_PATH.write_text(scrub("\n".join(lines)).rstrip() + "\n", encoding="utf-8")
    print(f"Wrote {LOG_PATH.relative_to(REPO_ROOT)} ({len(sessions)} sessions)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
