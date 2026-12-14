"""Pull the Yield, Lens, and Mimir brains from the developer's Mimir catalog.

The brains are documentation. They land under `$PROOF_HOME/brains` with
`publish = false`, and they are not pushed to the appliance's local registry.
A brain whose `auth status` has no trust root is refused.
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol

import httpx

from proof_headless.onboard.process import Command, redact, run
from proof_headless.onboard.profile import OnboardFailed, Profile, brains_dir, brains_lock

# Repository on Mimir, brain name inside the local Vitruvio project.
BRAINS: tuple[tuple[str, str], ...] = (
    ("yield-brain", "yield"),
    ("ethicompass-lens", "lens"),
    ("mimir-brain", "mimir"),
)
PROJECT = "proof-brains"


class CatalogResponse(Protocol):
    """The slice of an HTTP response the catalog call uses."""

    status_code: int

    def json(self) -> Any: ...


CatalogGet = Callable[..., CatalogResponse]


def fetch_catalog(origin: str, key: str, *, get: CatalogGet | None = None) -> list[dict[str, Any]]:
    """`GET /api/v1/catalog`. The key is a header. Errors name the status, not the key."""
    request = get or _httpx_get
    url = origin.rstrip("/") + "/api/v1/catalog"
    try:
        response = request(
            url,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
            timeout=30.0,
        )
    except httpx.HTTPError:
        raise OnboardFailed(f"Could not reach Mimir at {origin}.") from None
    if response.status_code == 401:
        raise OnboardFailed(
            "Mimir rejected the API key (invalid_api_key). "
            "The key was not printed. Ask an Ethicompass administrator to rotate it, "
            "then run proof login again."
        )
    if response.status_code == 403:
        raise OnboardFailed("The API key is valid and this client has no catalog (403).")
    if response.status_code != 200:
        raise OnboardFailed(f"Mimir catalog returned HTTP {response.status_code}.")
    try:
        payload = response.json()
    except ValueError:
        raise OnboardFailed("Mimir catalog did not return JSON.") from None
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, list):
        raise OnboardFailed("Mimir catalog returned no items list.")
    parsed: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("repository"), str):
            parsed.append(item)
    return parsed


def _httpx_get(url: str, **kwargs: Any) -> CatalogResponse:
    return httpx.get(url, **kwargs)


def pull_brains(
    profile: Profile,
    key: str,
    *,
    allow_ungoverned: bool = False,
    get: CatalogGet | None = None,
    execute: Callable[..., Command] = run,
) -> list[dict[str, Any]]:
    """Pull each required brain that the catalog lists. Return one row per brain."""
    items = {item["repository"]: item for item in fetch_catalog(profile.origin, key, get=get)}
    root = brains_dir()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    config = root / "vitruvio.toml"
    _ensure_project(execute, root, config, profile)
    previous = _load_lock(brains_lock())
    rows: list[dict[str, Any]] = []
    for repository, name in BRAINS:
        item = items.get(repository)
        if item is None:
            raise OnboardFailed(
                f"{repository}: the key is valid and this repository is not in its catalogs."
            )
        digest = item.get("digest")
        version = item.get("version")
        if not isinstance(digest, str) or not isinstance(version, str):
            raise OnboardFailed(f"{repository}: the catalog item has no version or digest.")
        _ensure_brain(execute, root, config, profile, name, repository)
        stored = previous.get(repository, {})
        if stored.get("digest") == digest:
            _vitruvio(
                execute,
                profile,
                key,
                ["brain", "verify", "--config", str(config), "--brain", name, "--json"],
                cwd=root,
            )
            rows.append(
                _row(
                    repository,
                    name,
                    version,
                    digest,
                    governed=stored.get("governed") == "true",
                    transferred=False,
                )
            )
            continue
        reference = f"{profile.host}/{repository}"
        _vitruvio(
            execute,
            profile,
            key,
            [
                "dist",
                "plan-pull",
                "--config",
                str(config),
                "--brain",
                name,
                reference,
                "--tag",
                "latest",
                "--json",
            ],
            cwd=root,
        )
        _vitruvio(
            execute,
            profile,
            key,
            [
                "dist",
                "pull",
                "--config",
                str(config),
                "--brain",
                name,
                reference,
                "--tag",
                "latest",
                "--json",
            ],
            cwd=root,
        )
        _vitruvio(
            execute,
            profile,
            key,
            ["brain", "verify", "--config", str(config), "--brain", name, "--json"],
            cwd=root,
        )
        status = _vitruvio(
            execute,
            profile,
            key,
            ["auth", "status", "--config", str(config), "--brain", name, "--json"],
            cwd=root,
        )
        if not _governed(status) and not allow_ungoverned:
            raise OnboardFailed(
                f"{repository}: the pulled brain has no trust root, so it is not governed. "
                "Nothing was recorded for it. An Ethicompass signer publishes a governed copy. "
                "Pass --allow-ungoverned to keep an ungoverned brain anyway."
            )
        governed = _governed(status)
        previous[repository] = {
            "version": version,
            "digest": digest,
            "brain": name,
            "governed": "true" if governed else "false",
        }
        _write_lock(brains_lock(), previous)
        rows.append(_row(repository, name, version, digest, governed=governed, transferred=True))
    return rows


def _row(
    repository: str,
    name: str,
    version: str,
    digest: str,
    *,
    governed: bool,
    transferred: bool,
) -> dict[str, Any]:
    return {
        "repository": repository,
        "brain": name,
        "version": version,
        "digest": digest,
        "governed": governed,
        "transferred": transferred,
    }


def _ensure_project(
    execute: Callable[..., Command], root: Path, config: Path, profile: Profile
) -> None:
    if config.is_file():
        return
    result = execute(
        ["vitruvio", "--actor", profile.actor, "project", "init", PROJECT],
        cwd=root,
    )
    if result.returncode != 0 or not config.is_file():
        raise OnboardFailed("vitruvio project init did not create the local brain project.")


def _ensure_brain(
    execute: Callable[..., Command],
    root: Path,
    config: Path,
    profile: Profile,
    name: str,
    repository: str,
) -> None:
    text = config.read_text() if config.is_file() else ""
    if f"[brains.{name}]" in text:
        return
    reference = f"{profile.host}/{repository}"
    result = execute(
        [
            "vitruvio",
            "--actor",
            profile.actor,
            "project",
            "add",
            name,
            "--reference",
            reference,
            "--no-publish",
        ],
        cwd=root,
    )
    if result.returncode != 0 or f"[brains.{name}]" not in config.read_text():
        raise OnboardFailed(f"vitruvio project add {name} failed.")


def _vitruvio(
    execute: Callable[..., Command],
    profile: Profile,
    key: str,
    args: list[str],
    *,
    cwd: Path,
) -> dict[str, Any]:
    env = dict(os.environ)
    env["VITRUVIO_REGISTRY_USERNAME"] = profile.client_id
    env["VITRUVIO_REGISTRY_TOKEN"] = key
    command = ["vitruvio", "--actor", profile.actor, *args]
    result = execute(command, env=env, cwd=cwd)
    if key in command:
        raise OnboardFailed("Refusing to run Vitruvio with the API key in its arguments.")
    stdout = redact(result.stdout or "", key)
    if result.returncode != 0:
        raise OnboardFailed(f"vitruvio {' '.join(args[:2])} failed.")
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError:
        raise OnboardFailed(f"vitruvio {' '.join(args[:2])} did not return JSON.") from None
    if not isinstance(payload, dict) or payload.get("ok") is not True:
        raise OnboardFailed(f"vitruvio {' '.join(args[:2])} reported a failure.")
    return payload


def _governed(status: Mapping[str, Any]) -> bool:
    data = status.get("data")
    if not isinstance(data, dict):
        return False
    return data.get("trust_root") is not None


def _load_lock(path: Path) -> dict[str, dict[str, str]]:
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    if not isinstance(raw, dict):
        return {}
    loaded: dict[str, dict[str, str]] = {}
    for repository, row in raw.items():
        if isinstance(repository, str) and isinstance(row, dict):
            loaded[repository] = {str(k): str(v) for k, v in row.items()}
    return loaded


def _write_lock(path: Path, rows: dict[str, dict[str, str]]) -> None:
    path.write_text(json.dumps(rows, indent=2, sort_keys=True) + "\n")
    path.chmod(0o600)
