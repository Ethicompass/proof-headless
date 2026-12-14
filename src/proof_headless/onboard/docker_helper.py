"""Teach Docker to ask `proof` for the Mimir client key.

Docker's credential helper protocol is a program named `docker-credential-<name>` on
`PATH`. `proof login` writes `docker-credential-proof` and points this host's
`credHelpers` entry at `proof`. `get` prints the client id and the key, because that
is the Basic pair Mimir's token route expects. Docker then exchanges it for a
short-lived pull token. The key is not stored in Docker's `auths` map.
"""

from __future__ import annotations

import json
import os
import shlex
import shutil
from pathlib import Path
from typing import Any

from proof_headless.onboard.profile import OnboardFailed, docker_config_file, load_profile, read_key


def helper_dir() -> Path:
    """Where `docker-credential-proof` is installed. `PROOF_HELPER_DIR` relocates it in tests."""
    override = os.environ.get("PROOF_HELPER_DIR")
    return Path(override) if override else Path.home() / ".local" / "bin"


def install_helper(directory: Path | None = None) -> Path:
    """Write the helper script. It execs `proof` and holds no secret."""
    target_dir = directory or helper_dir()
    target_dir.mkdir(mode=0o755, parents=True, exist_ok=True)
    proof = shutil.which("proof") or "proof"
    path = target_dir / "docker-credential-proof"
    path.write_text(f'#!/bin/sh\nexec {shlex.quote(proof)} docker-credential "$@"\n')
    path.chmod(0o755)
    return path


def configure_helper(host: str, config_path: Path | None = None, *, insecure: bool = False) -> None:
    """Point Docker at the helper for `host`, leaving every other registry alone."""
    path = config_path or docker_config_file()
    data = _read_config(path)
    helpers = data.get("credHelpers")
    if not isinstance(helpers, dict):
        helpers = {}
    helpers[host] = "proof"
    helpers[f"https://{host}"] = "proof"
    if insecure:
        helpers[f"http://{host}"] = "proof"
    data["credHelpers"] = helpers
    _write_config(path, data)


def _read_config(path: Path) -> dict[str, Any]:
    if not path.exists() or not path.read_text().strip():
        return {}
    try:
        loaded = json.loads(path.read_text())
    except json.JSONDecodeError as error:
        raise OnboardFailed(f"{path} is not valid JSON ({error}).", code=2) from None
    if not isinstance(loaded, dict):
        raise OnboardFailed(f"{path} is not a JSON object.", code=2)
    return loaded


def _write_config(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(json.dumps(data, indent=2) + "\n")
    temporary.chmod(0o600)
    os.replace(temporary, path)


def remove_helper(host: str, config_path: Path | None = None) -> None:
    """Drop this host from `credHelpers`. Other registries stay."""
    path = config_path or docker_config_file()
    if not path.exists() or not path.read_text().strip():
        return
    loaded = _read_config(path)
    helpers = loaded.get("credHelpers")
    if not isinstance(helpers, dict):
        return
    helpers.pop(host, None)
    helpers.pop(f"https://{host}", None)
    helpers.pop(f"http://{host}", None)
    loaded["credHelpers"] = helpers
    _write_config(path, loaded)


def helper_on_path() -> bool:
    """Whether Docker can find `docker-credential-proof`."""
    return str(helper_dir()) in os.environ.get("PATH", "").split(os.pathsep)


def lookup_credential(server: str) -> dict[str, str] | None:
    """The helper's `get` payload, or none when this server is not the logged-in Mimir."""
    host = server.removeprefix("https://").removeprefix("http://").split("/", 1)[0]
    profile = load_profile()
    key = read_key()
    if profile is None or key is None or host != profile.host:
        return None
    return {"ServerURL": server, "Username": profile.client_id, "Secret": key}
