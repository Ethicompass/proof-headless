"""Install Vitruvio from its published installer when the command is missing.

The installer is a shell script fetched from `https://vitruvio.sh/install.sh`. It is
handed to `sh` on stdin, which is the pipe the project documents, without a shell
interpreting the URL. Wheels are release assets, not a PyPI package, so
`uv tool install vitruvio` does not resolve.
"""

from __future__ import annotations

import os
from collections.abc import Callable

from proof_headless.onboard.process import Command, run
from proof_headless.onboard.profile import OnboardFailed

INSTALL_URL = "https://vitruvio.sh/install.sh"
# A reviewed pin. The installer otherwise takes whatever GitHub calls the latest release.
VITRUVIO_VERSION = "v0.32.1"
_HIDDEN = ("MIMIR_API_KEY", "VITRUVIO_REGISTRY_TOKEN", "VITRUVIO_REGISTRY_USERNAME")
Runner = Callable[..., Command]


def installer_env() -> dict[str, str]:
    """The installer environment: a pinned release, and no Mimir credential."""
    env = {name: value for name, value in os.environ.items() if name not in _HIDDEN}
    env["VITRUVIO_EXTRAS"] = "keyring"
    env["VITRUVIO_VERSION"] = VITRUVIO_VERSION
    return env


def install_vitruvio(execute: Runner = run) -> None:
    """Download the official installer and run it with the keyring extra."""
    env = installer_env()
    downloaded = execute(["curl", "-fsSL", INSTALL_URL], env=env)
    if downloaded.returncode != 0 or not downloaded.stdout:
        raise OnboardFailed(f"Could not download the Vitruvio installer from {INSTALL_URL}.")
    ran = execute(["sh"], env=env, input_text=downloaded.stdout)
    if ran.returncode != 0:
        raise OnboardFailed("The Vitruvio installer failed. Its output was not a secret.")


def ensure_vitruvio(
    execute: Runner = run, *, install: Callable[[], None] = install_vitruvio
) -> str:
    """Return `present` or `installed`. Install only when `vitruvio --version` fails."""
    version = execute(["vitruvio", "--version"])
    if version.returncode == 0:
        return "present"
    install()
    again = execute(["vitruvio", "--version"])
    if again.returncode != 0:
        raise OnboardFailed(
            "Vitruvio was installed but `vitruvio --version` still fails. "
            "~/.local/bin may not be on PATH."
        )
    return "installed"
