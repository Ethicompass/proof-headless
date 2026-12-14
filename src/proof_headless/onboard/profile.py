"""The developer's Mimir profile: origin, client id, and actor. The API key sits beside it.

`registry.toml` holds nothing a container should see, and the key file holds nothing
else. Neither is the engagement secrets file, which Compose interpolates.
"""

from __future__ import annotations

import os
import stat
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from proof_headless import paths
from proof_headless.secrets import check_private

REGISTRY_NAME = "registry.toml"
KEY_NAME = "mimir.key"


class OnboardFailed(Exception):
    """A step the operator can act on. The message never contains a secret."""

    def __init__(self, message: str, *, code: int = 1) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class Profile:
    """What `proof whoami` may print. The API key is not a field."""

    registry: str
    client_id: str
    actor: str

    @property
    def origin(self) -> str:
        """The registry URL with no trailing slash."""
        return self.registry.rstrip("/")

    @property
    def host(self) -> str:
        """The registry host Docker and Vitruvio log in to, including a non-default port."""
        return registry_host(self.registry)

    @property
    def insecure(self) -> bool:
        """Plain HTTP is allowed only for loopback, and Vitruvio must be told so."""
        return urlparse(self.registry).scheme == "http"


def registry_file() -> Path:
    """`$PROOF_HOME/registry.toml`."""
    return paths.home() / REGISTRY_NAME


def key_file() -> Path:
    """`$PROOF_HOME/mimir.key`. Mode 600. One line, the client API key."""
    return paths.home() / KEY_NAME


def brains_dir() -> Path:
    """Where the local Vitruvio project for the product brains lives."""
    return paths.home() / "brains"


def brains_lock() -> Path:
    """Digests of the brains last pulled, so a second pull can skip the transfer."""
    return paths.home() / "brains.lock"


def docker_config_file() -> Path:
    """Docker's config. `DOCKER_CONFIG` moves it, which is how a test avoids `~/.docker`."""
    directory = os.environ.get("DOCKER_CONFIG")
    root = Path(directory) if directory else Path.home() / ".docker"
    return root / "config.json"


def registry_host(registry: str) -> str:
    """The host of a Mimir origin. `https://h/path` and a trailing slash are the same host."""
    parsed = urlparse(registry.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise OnboardFailed(
            f"{registry!r} is not a Mimir origin. Pass https://host (a port is allowed).",
            code=2,
        )
    if parsed.username or parsed.password:
        raise OnboardFailed("The registry URL must not carry a username or a password.", code=2)
    host = parsed.hostname.lower()
    if parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"}:
        raise OnboardFailed("Refusing an http origin that is not loopback. Use https.", code=2)
    port = f":{parsed.port}" if parsed.port else ""
    return f"{parsed.hostname}{port}"


def _line(label: str, value: str) -> str:
    if not value or value.strip() != value or any(char in value for char in "\n\r'\""):
        raise OnboardFailed(f"{label} is empty or has a quote or a line break.", code=2)
    return value


def save_profile(profile: Profile, key: str) -> None:
    """Write the profile and the key. The key replaces any previous one. Both files are mode 600."""
    _line("registry", profile.registry)
    _line("client id", profile.client_id)
    _line("actor", profile.actor)
    registry_host(profile.registry)
    if not key or "\n" in key or "\r" in key:
        raise OnboardFailed("The API key is empty or has a line break.", code=2)
    root = paths.home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = (
        f"registry = '{profile.registry}'\n"
        f"client_id = '{profile.client_id}'\n"
        f"actor = '{profile.actor}'\n"
    )
    _write_private(registry_file(), text)
    _write_private(key_file(), key)


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        os.write(descriptor, text.encode())
    finally:
        os.close(descriptor)
    os.chmod(temporary, 0o600)
    os.replace(temporary, path)


def load_profile() -> Profile | None:
    """The profile on disk, or none when `proof login` has not been run.

    A profile other users can read is refused, the same way the secrets file is.
    """
    path = registry_file()
    if not path.exists():
        return None
    check_private(path)
    try:
        raw = tomllib.loads(path.read_text())
    except tomllib.TOMLDecodeError as error:
        raise OnboardFailed(f"{path} is not readable as a profile ({error}).", code=2) from None
    if not isinstance(raw, dict):
        raise OnboardFailed(f"{path} is not a profile.", code=2)
    registry = raw.get("registry")
    client_id = raw.get("client_id")
    actor = raw.get("actor")
    if not all(isinstance(value, str) and value for value in (registry, client_id, actor)):
        raise OnboardFailed(f"{path} is missing registry, client_id, or actor.", code=2)
    assert isinstance(registry, str) and isinstance(client_id, str) and isinstance(actor, str)
    return Profile(registry=registry, client_id=client_id, actor=actor)


def read_key() -> str | None:
    """The API key, or none when the file is absent. A world-readable file is refused."""
    path = key_file()
    if not path.exists():
        return None
    check_private(path)
    key = path.read_text().strip("\n")
    if not key:
        return None
    return key


def delete_credentials() -> tuple[Profile | None, str | None]:
    """Remove the key and the profile. Brains and the image lock stay.

    A profile other users can read is still deleted, and the mode error is the second
    value, so logout can remove the key before it reports the mode.
    """
    from proof_headless.secrets import SecretsFileExposed

    warning: str | None = None
    profile: Profile | None = None
    registry = registry_file()
    if registry.exists():
        try:
            check_private(registry)
        except SecretsFileExposed as error:
            warning = str(error)
        profile = _read_profile(registry)
    for path in (key_file(), registry):
        if path.exists():
            path.unlink()
    return profile, warning


def _read_profile(path: Path) -> Profile | None:
    """Read a profile without the mode check. `load_profile` is the checked path."""
    try:
        raw = tomllib.loads(path.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return None
    registry = raw.get("registry")
    client_id = raw.get("client_id")
    actor = raw.get("actor")
    if not all(isinstance(value, str) and value for value in (registry, client_id, actor)):
        return None
    assert isinstance(registry, str) and isinstance(client_id, str) and isinstance(actor, str)
    try:
        registry_host(registry)
    except OnboardFailed:
        return None
    return Profile(registry=registry, client_id=client_id, actor=actor)


def key_is_private(path: Path) -> bool:
    """Whether `path` is mode 600. Used by tests; `check_private` is what commands call."""
    mode = path.stat().st_mode
    return stat.S_IMODE(mode) == 0o600
