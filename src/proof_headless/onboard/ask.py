"""Ask the Yield and Lens brains that `proof pull` stored locally.

Vitruvio retrieves evidence. It does not write an answer. One brain uses
`query search`. Yield and Lens together use `compound search`, which asks each
brain on its own and keeps the rankings separate. Neither call is given the
Mimir key, and neither call leaves the machine.
"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from proof_headless.console import out
from proof_headless.onboard.brains import _vitruvio
from proof_headless.onboard.process import Command, run
from proof_headless.onboard.profile import OnboardFailed, brains_dir, load_profile, read_key

# The product brains an invited developer asks. `mimir` is pulled and is not one of them.
ASK_BRAINS: tuple[str, ...] = ("yield", "lens")
MATCH_LIMIT = 8
_TITLE_KEYS = ("label", "statement", "summary", "goal", "media_type")


def ask_local(
    question: str,
    brain: str | None = None,
    *,
    execute: Callable[..., Command] | None = None,
) -> dict[str, Any]:
    """Search the local brains and return the question with one hit per match."""
    text = question.strip()
    if not text:
        raise OnboardFailed("Pass a question.", code=2)
    if text.startswith("-"):
        raise OnboardFailed("Rephrase the question so it does not start with a dash.", code=2)
    names = _names(brain)
    profile = load_profile()
    key = read_key()
    if profile is None or key is None:
        raise OnboardFailed("Not logged in. Run proof init.", code=2)
    config = _require_pulled(names)
    payload = _vitruvio(
        execute or run,
        profile,
        key,
        _args(text, names, config),
        cwd=brains_dir(),
        credentials=False,
    )
    hits = _hits(payload, names)
    return {"question": text, "brains": list(names), "matches": hits}


def render_hits(matches: list[dict[str, Any]]) -> None:
    """Print one short block per match. The source line is the document reference."""
    if not matches:
        out.print("No matches.")
        return
    for hit in matches:
        out.print(f"[name]{hit['brain']}[/name]  {hit['title']}")
        out.print(f"  [muted]{hit['memory_type']}  {hit['block_id']}[/muted]")
        reference = _reference(hit)
        if reference:
            out.print(f"  source  {reference}")


def _names(brain: str | None) -> tuple[str, ...]:
    if brain is None:
        return ASK_BRAINS
    if brain not in ASK_BRAINS:
        raise OnboardFailed(f"No brain {brain!r}. Use yield or lens.", code=2)
    return (brain,)


def _require_pulled(names: tuple[str, ...]) -> Path:
    config = brains_dir() / "vitruvio.toml"
    if not config.is_file():
        raise OnboardFailed("Brains are not pulled. Run proof pull.", code=2)
    text = config.read_text()
    missing = [name for name in names if f"[brains.{name}]" not in text]
    if missing:
        raise OnboardFailed(f"{', '.join(missing)}: not pulled. Run proof pull.", code=2)
    return config


def _args(question: str, names: tuple[str, ...], config: Path) -> list[str]:
    limit = ["--limit", str(MATCH_LIMIT), "--json"]
    if len(names) == 1:
        return [
            "query",
            "search",
            question,
            "--brain",
            names[0],
            "--config",
            str(config),
            *limit,
        ]
    return [
        "compound",
        "search",
        question,
        "--config",
        str(config),
        "--brains",
        ",".join(names),
        *limit,
    ]


def _hits(payload: dict[str, Any], names: tuple[str, ...]) -> list[dict[str, Any]]:
    data = payload.get("data")
    if not isinstance(data, dict):
        raise OnboardFailed("vitruvio returned no data.")
    matches = data.get("matches")
    if not isinstance(matches, list):
        raise OnboardFailed("vitruvio returned no matches list.")
    hits: list[dict[str, Any]] = []
    for match in matches:
        if not isinstance(match, dict):
            continue
        block_id = match.get("block_id")
        memory_type = match.get("memory_type")
        score = match.get("score")
        hits.append(
            {
                "brain": _brain_of(match, names),
                "memory_type": memory_type if isinstance(memory_type, str) else "",
                "block_id": block_id if isinstance(block_id, str) else "",
                "title": _title(match),
                "score": score if isinstance(score, str) else "",
                "sources": _sources(match),
            }
        )
    return hits


def _brain_of(match: dict[str, Any], names: tuple[str, ...]) -> str:
    origins = match.get("brains")
    if isinstance(origins, list) and origins:
        first = origins[0]
        if isinstance(first, dict) and isinstance(first.get("brain"), str):
            return str(first["brain"])
    if len(names) == 1:
        return names[0]
    return ""


def _title(match: dict[str, Any]) -> str:
    content = match.get("content")
    if isinstance(content, dict):
        for key in _TITLE_KEYS:
            value = content.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip().splitlines()[0]
    block_id = match.get("block_id")
    return block_id if isinstance(block_id, str) else "(unnamed)"


def _sources(match: dict[str, Any]) -> list[dict[str, str]]:
    raw = match.get("sources")
    if not isinstance(raw, list):
        return []
    sources: list[dict[str, str]] = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        block_id = item.get("block_id")
        locator = item.get("locator")
        sources.append(
            {
                "block_id": block_id if isinstance(block_id, str) else "",
                "locator": locator if isinstance(locator, str) else "",
            }
        )
    return sources


def _reference(hit: dict[str, Any]) -> str:
    for source in hit["sources"]:
        if source["locator"]:
            return str(source["locator"])
        if source["block_id"]:
            return str(source["block_id"])
    return ""
