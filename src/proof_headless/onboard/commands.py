"""`proof init`, `proof login`, `proof logout`, `proof whoami`, `proof pull`.

`proof docker-credential` is the program Docker's helper script execs. It is not
an operator command; Docker passes the server URL on stdin.
"""

from __future__ import annotations

import json
import os
import sys
from typing import Any, NoReturn, cast

import typer

from proof_headless.console import err, out
from proof_headless.onboard import ask as ask_mod
from proof_headless.onboard import brains, docker_helper, images, vitruvio_install
from proof_headless.onboard.profile import (
    OnboardFailed,
    Profile,
    delete_credentials,
    load_profile,
    read_key,
    save_profile,
)
from proof_headless.secrets import SecretsFileExposed
from proof_headless.stack.lock import Channel


def _fail(error: OnboardFailed) -> NoReturn:
    err.print(f"[fail]{error}[/fail]")
    raise typer.Exit(error.code)


def secret_from_environment(*, interactive: bool) -> str | None:
    """`MIMIR_API_KEY` is read only when nobody is at the terminal to type the key."""
    if interactive:
        return None
    value = os.environ.get("MIMIR_API_KEY")
    return value or None


def needs_login(
    profile: Profile | None,
    key: str | None,
    *,
    registry: str | None,
    client_id: str | None,
    actor: str | None,
) -> bool:
    """Whether `init` must ask for a key. The same flags as the stored profile do not."""
    if profile is None or not key:
        return True
    same_registry = not registry or registry.rstrip("/") == profile.registry.rstrip("/")
    same_client = not client_id or client_id == profile.client_id
    same_actor = not actor or actor == profile.actor
    return not (same_registry and same_client and same_actor)


def _prompt(label: str, current: str | None, *, secret: bool = False) -> str:
    if current:
        return current
    if secret:
        found = secret_from_environment(interactive=sys.stdin.isatty())
        if found:
            return found
        if sys.stdin.isatty():
            value = typer.prompt(label, hide_input=True)
            return str(value)
        value = sys.stdin.read().strip()
        if not value:
            raise OnboardFailed(f"{label} was not provided.", code=2)
        return value
    if sys.stdin.isatty():
        return str(typer.prompt(label))
    raise OnboardFailed(
        f"Pass --{label.lower().replace(' ', '-')} when there is no terminal.", code=2
    )


def login(
    registry: str | None = typer.Option(
        None, "--registry", help="Mimir origin, for example https://host. No default."
    ),
    client_id: str | None = typer.Option(
        None, "--client-id", help="The client id from the invite."
    ),
    actor: str | None = typer.Option(
        None, "--actor", help="The identity Vitruvio records, such as you@example.com."
    ),
) -> None:
    """Store a Mimir client key and point Docker at it. The key is prompted, never a flag."""
    try:
        existing = load_profile()
        chosen_registry = _prompt("Registry", registry or (existing.registry if existing else None))
        chosen_id = _prompt("Client id", client_id or (existing.client_id if existing else None))
        chosen_actor = _prompt("Actor", actor or (existing.actor if existing else None))
        key = _prompt("Mimir API key", None, secret=True)
        profile = Profile(registry=chosen_registry, client_id=chosen_id, actor=chosen_actor)
        brains.confirm_credentials(profile, key)
        docker_helper.install_helper()
        docker_helper.configure_helper(profile.host, insecure=profile.insecure)
        save_profile(profile, key)
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    if profile.insecure:
        err.print("[warn]This origin is plain HTTP on loopback. The API key is not on TLS.[/warn]")
    if not docker_helper.helper_on_path():
        err.print(
            f"[warn]{docker_helper.helper_dir()} is not on PATH. "
            "Docker cannot run docker-credential-proof until it is.[/warn]"
        )
    err.print(f"[ok]Logged in.[/ok] {profile.host} as {profile.client_id}")


def logout() -> None:
    """Delete the local Mimir key. This does not revoke it at Mimir."""
    try:
        profile, warning = delete_credentials()
        if profile is not None:
            docker_helper.remove_helper(profile.host)
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    if warning:
        err.print(f"[warn]{warning}[/warn]")
    if profile is None and warning is None:
        err.print("Not logged in. Nothing was removed.")
        return
    err.print("[ok]Logged out.[/ok] The key was removed from this machine. Mimir was not told.")


def ask(
    question: str = typer.Argument(..., help="The question, in your own words."),
    brain: str | None = typer.Option(
        None, "--brain", help="yield or lens. Default: search both. Does not contact Mimir."
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON."),
) -> None:
    """Ask the local Yield and Lens brains. The matches name the brain and the source."""
    try:
        result = ask_mod.ask_local(question, brain)
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    if as_json:
        out.print_json(json.dumps(result))
        return
    ask_mod.render_hits(result["matches"])


def whoami(
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON."),
) -> None:
    """Show the logged-in Mimir client. The API key is present or absent, never printed."""
    try:
        profile = load_profile()
        key = read_key()
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    if profile is None:
        _fail(OnboardFailed("Not logged in. Run proof login.", code=2))
    facts: dict[str, str] = {
        "registry": profile.registry,
        "host": profile.host,
        "client_id": profile.client_id,
        "actor": profile.actor,
        "key": "present" if key else "absent",
    }
    if as_json:
        out.print_json(json.dumps(facts))
        return
    for name, value in facts.items():
        out.print(f"[name]{name}[/name]  {value}")


def _channel(value: str) -> Channel:
    if value not in ("release", "develop"):
        raise OnboardFailed(f"No channel {value!r}. Use release or develop.", code=2)
    return cast(Channel, value)


def pull(
    only_brains: bool = typer.Option(
        False, "--brains", help="Pull brains only. With neither flag, pull brains and images."
    ),
    only_images: bool = typer.Option(
        False, "--images", help="Pull images only. With neither flag, pull brains and images."
    ),
    channel: str = typer.Option(
        "release", "--channel", "-c", help="Image channel. Default: release."
    ),
    allow_ungoverned: bool = typer.Option(
        False,
        "--allow-ungoverned",
        help=(
            "Keep a brain with no trust root. Default: refuse it. "
            "A trust root is a non-empty object. This command does not pin the signer."
        ),
    ),
    as_json: bool = typer.Option(False, "--json", help="Print the result as JSON."),
) -> None:
    """Pull governed brains from Mimir and the release images, Yield and Lens included."""
    do_brains = only_brains or not only_images
    do_images = only_images or not only_brains
    try:
        profile = load_profile()
        key = read_key()
        if profile is None or key is None:
            raise OnboardFailed("Not logged in. Run proof login.", code=2)
        chosen = _channel(channel)
        report: dict[str, Any] = {}
        if do_brains:
            report["brains"] = brains.pull_brains(profile, key, allow_ungoverned=allow_ungoverned)
        if do_images:
            pinned = images.pull_images(
                profile.host, key=key, client_id=profile.client_id, channel=chosen
            )
            report["images"] = {
                "channel": pinned.channel,
                "images": {
                    name: {
                        "reference": pinned.image(name).reference,
                        "digest": pinned.image(name).digest,
                    }
                    for name in pinned.images
                },
            }
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    if as_json:
        out.print_json(json.dumps(report))
        return
    for row in report.get("brains", []):
        state = "pulled" if row["transferred"] else "up to date"
        governed = "governed" if row["governed"] else "ungoverned"
        out.print(f"[name]{row['repository']}[/name]  {row['version']}  {state}  {governed}")
    if "images" in report:
        err.print(f"[ok]Pinned and pulled.[/ok] channel {report['images']['channel']}")


def init(
    registry: str | None = typer.Option(None, "--registry", help="Mimir origin. No default."),
    client_id: str | None = typer.Option(None, "--client-id"),
    actor: str | None = typer.Option(None, "--actor"),
    channel: str = typer.Option("release", "--channel", "-c"),
    allow_ungoverned: bool = typer.Option(False, "--allow-ungoverned"),
) -> None:
    """Install Vitruvio if needed, log in if needed, and pull brains and release images.

    Does not serve models and does not start the stack.
    """
    try:
        state = vitruvio_install.ensure_vitruvio()
        err.print(f"[ok]vitruvio[/ok] {state}")
        if needs_login(
            load_profile(), read_key(), registry=registry, client_id=client_id, actor=actor
        ):
            login(registry=registry, client_id=client_id, actor=actor)
        pull(
            only_brains=False,
            only_images=False,
            channel=channel,
            allow_ungoverned=allow_ungoverned,
            as_json=False,
        )
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    err.print("[ok]Ready.[/ok] proof stack up, then proof doctor --no-models --stack")


def docker_credential(
    action: str = typer.Argument(help="get, store, erase, or list. Docker passes this."),
) -> None:
    """Answer Docker's credential helper. `get` prints the key; that is the protocol."""
    try:
        server = sys.stdin.read().strip().strip('"')
        if action == "get":
            found = docker_helper.lookup_credential(server)
            if found is None:
                err.print("no Mimir credential for this server")
                raise typer.Exit(1)
            sys.stdout.write(json.dumps(found))
            return
        if action == "list":
            profile = load_profile()
            listed = {profile.host: profile.client_id} if profile and read_key() else {}
            sys.stdout.write(json.dumps(listed))
            return
        if action in {"store", "erase"}:
            return
    except (OnboardFailed, SecretsFileExposed) as error:
        _fail(error if isinstance(error, OnboardFailed) else OnboardFailed(str(error), code=2))
    err.print(f"docker-credential action {action!r} is not get, store, erase, or list")
    raise typer.Exit(1)
