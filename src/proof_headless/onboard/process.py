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


def redact(text: str, secret: str, *, username: str = "") -> str:
    """Drop `secret` from text that might be shown. An empty secret matches nothing.

    Also drops the base64 form of `username:secret`, which is the HTTP Basic value a
    registry error can echo.
    """
    if not secret:
        return text
    cleaned = text.replace(secret, "***")
    if username:
        import base64

        basic = base64.b64encode(f"{username}:{secret}".encode()).decode()
        cleaned = cleaned.replace(basic, "***")
    return cleaned
