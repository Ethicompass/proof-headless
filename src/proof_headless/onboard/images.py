"""Pin and pull the release images, with Yield and Lens read from Mimir.

`channels.yaml` still names ghcr.io. A developer has no ghcr credential, so those
five references are rewritten onto the Mimir host, keeping the channel's tag.
MinIO, Valkey, the brain registry, and the seed Python image stay where the
channel put them: they are public.
"""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path

from proof_headless import paths
from proof_headless.docker import Runner, run
from proof_headless.onboard.process import redact
from proof_headless.onboard.profile import OnboardFailed
from proof_headless.stack import lock as locks
from proof_headless.stack.commands import foreign_images, host_platform_name
from proof_headless.stack.lock import Channel, Lock
from proof_headless.stack.pin import ResolveFailed, Resolver, imagetools, pin

GHCR_PREFIX = "ghcr.io/ethicompass/"


def rewrite_release(references: Mapping[str, str], host: str) -> dict[str, str]:
    """Mimir references for the Ethicompass images. Other images are omitted (unchanged)."""
    rewritten: dict[str, str] = {}
    for name, reference in references.items():
        if reference.startswith(GHCR_PREFIX):
            rewritten[name] = f"{host}/{reference.removeprefix(GHCR_PREFIX)}"
    return rewritten


def pull_images(
    host: str,
    *,
    key: str,
    client_id: str = "",
    channel: Channel = "release",
    resolve: Resolver | None = None,
    docker: Runner = run,
    lock_path: Path | None = None,
    platform: str | None = None,
) -> Lock:
    """Resolve `channel` with Ethicompass images on `host`, write the lock, and pull.

    `key` is used only to redact output. Docker itself reads it from the credential helper.
    """
    overrides = rewrite_release(locks.channels()[channel], host)
    try:
        pinned = pin(channel, resolve or imagetools(docker), overrides)
    except ResolveFailed as error:
        raise OnboardFailed(redact(str(error), key, username=client_id)) from None
    target_platform = platform or host_platform_name()
    foreign = foreign_images(pinned, target_platform)
    if foreign:
        raise OnboardFailed(
            f"{foreign} have no {target_platform} build on the {channel} channel. "
            "Nothing was written.",
            code=2,
        )
    for name in locks.IMAGES:
        reference = pinned.image(name).pinned
        result = docker(["docker", "pull", reference])
        if result.returncode != 0:
            detail = redact((result.stderr or result.stdout or "").strip(), key, username=client_id)
            message = (
                f"{name}: docker pull failed. The lock was not written. "
                "Run proof login if this host is Mimir."
            )
            if detail:
                message = f"{message} {detail}"
            raise OnboardFailed(message)
    target = lock_path or paths.default_lock()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(locks.dump(pinned))
    return pinned
