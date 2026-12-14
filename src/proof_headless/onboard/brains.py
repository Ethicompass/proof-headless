"""Pull the Yield, Lens, and Mimir brains from the developer's Mimir catalog.

The brains are documentation. They land under `$PROOF_HOME/brains` with
`publish = false`, and they are not pushed to the appliance's local registry.
A brain whose `auth status` has no trust root is refused.
"""

from __future__ import annotations

import hashlib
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


def _project_name(root: Path) -> str:
    """One name per brain directory, so two `PROOF_HOME`s do not share a Vitruvio project."""
    suffix = hashlib.sha256(str(root.resolve()).encode()).hexdigest()[:8]
    return f"proof-{suffix}"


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
        reference = f"{profile.host}/{repository}"
        plan_args = _dist("plan-pull", config, name, reference, profile)
        plan = _vitruvio(execute, profile, key, plan_args, cwd=root)
        noop = _data(plan).get("is_noop") is True
        if not noop:
            pull_args = _dist("pull", config, name, reference, profile)
            _vitruvio(execute, profile, key, pull_args, cwd=root)
        _vitruvio(
            execute,
            profile,
            key,
            ["brain", "verify", "--config", str(config), "--brain", name, "--json"],
            cwd=root,
            credentials=False,
        )
        status = _vitruvio(
            execute,
            profile,
            key,
            ["auth", "status", "--config", str(config), "--brain", name, "--json"],
            cwd=root,
        )
        governed = _governed(status)
        if not governed and not allow_ungoverned:
            raise OnboardFailed(
                f"{repository}: the brain has no trust root, so it is not governed. "
                "The lock was not updated. An Ethicompass signer publishes a governed copy. "
                "Pass --allow-ungoverned to keep an ungoverned brain anyway."
            )
        recorded = _manifest_digest(plan) or digest
        previous[repository] = {
            "version": version,
            "digest": recorded,
            "catalog_digest": digest,
            "brain": name,
            "governed": "true" if governed else "false",
        }
        _write_lock(brains_lock(), previous)
        rows.append(
            _row(repository, name, version, recorded, governed=governed, transferred=not noop)
        )
    return rows


def _dist(command: str, config: Path, name: str, reference: str, profile: Profile) -> list[str]:
    args = [
        "dist",
        command,
        "--config",
        str(config),
        "--brain",
        name,
        reference,
        "--tag",
        "latest",
    ]
    if profile.insecure:
        args.append("--insecure")
    args.append("--json")
    return args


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
        ["vitruvio", "--actor", profile.actor, "project", "init", _project_name(root)],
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
    credentials: bool = True,
) -> dict[str, Any]:
    command = ["vitruvio", "--actor", profile.actor, *args]
    if key in command:
        raise OnboardFailed("Refusing to run Vitruvio with the API key in its arguments.")
    env = dict(os.environ)
    if credentials:
        env["VITRUVIO_REGISTRY_USERNAME"] = profile.client_id
        env["VITRUVIO_REGISTRY_TOKEN"] = key
    else:
        env.pop("VITRUVIO_REGISTRY_TOKEN", None)
        env.pop("VITRUVIO_REGISTRY_USERNAME", None)
        env.pop("MIMIR_API_KEY", None)
    result = execute(command, env=env, cwd=cwd)
    stdout = redact(result.stdout or "", key, username=profile.client_id)
    payload: dict[str, Any] | None
    try:
        loaded = json.loads(stdout)
        payload = loaded if isinstance(loaded, dict) else None
    except json.JSONDecodeError:
        payload = None
    failed = result.returncode != 0 or payload is None or payload.get("ok") is not True
    if failed:
        detail = _failure_text(payload, key, profile.client_id)
        label = " ".join(args[:2])
        message = f"vitruvio {label} failed."
        if detail:
            message = f"{message} {detail}"
        raise OnboardFailed(message)
    assert payload is not None
    return payload


def _failure_text(payload: dict[str, Any] | None, key: str, username: str) -> str:
    if not isinstance(payload, dict):
        return ""
    error = payload.get("error")
    if not isinstance(error, dict):
        return ""
    parts = [error.get("code"), error.get("message"), error.get("hint")]
    text = " ".join(str(part) for part in parts if isinstance(part, str) and part)
    return redact(text, key, username=username)


def _data(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    data = payload.get("data")
    return data if isinstance(data, dict) else {}


def _manifest_digest(payload: Mapping[str, Any]) -> str | None:
    """The OCI digest a dist command reported, when it reported one."""
    digest = _data(payload).get("digest")
    if isinstance(digest, str) and len(digest) == 71 and digest.startswith("sha256:"):
        return digest
    return None


def _governed(status: Mapping[str, Any]) -> bool:
    """A trust root is a non-empty object or a non-empty string. Null, "", {}, and 0 are not."""
    root = _data(status).get("trust_root")
    if isinstance(root, dict):
        return len(root) > 0
    if isinstance(root, str):
        return bool(root.strip())
    return False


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
