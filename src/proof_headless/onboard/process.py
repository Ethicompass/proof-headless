"""Run a command the onboarding steps can replace in a test.

The API key is passed only through `env`, and only to Vitruvio. Arguments stay free of it.
"""

from __future__ import annotations

import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

Command = subprocess.CompletedProcess[str]


def run(
    args: Sequence[str],
    *,
    env: Mapping[str, str] | None = None,
    cwd: Path | None = None,
    input_text: str | None = None,
) -> Command:
    """Run `args` without a shell, capturing both streams. `input_text` is stdin."""
    return subprocess.run(
        list(args),
        cwd=cwd,
        input=input_text,
        env=None if env is None else dict(env),
        capture_output=True,
        text=True,
        check=False,
    )


def redact(text: str, secret: str) -> str:
    """Drop `secret` from text that might be shown. An empty secret matches nothing."""
    if not secret:
        return text
    return text.replace(secret, "***")
