"""Invited-developer onboarding: Mimir login, governed brains, release images on Mimir."""

from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from proof_headless.cli import app
from proof_headless.onboard import brains, docker_helper, images
from proof_headless.onboard.commands import needs_login, secret_from_environment
from proof_headless.onboard.profile import (
    OnboardFailed,
    Profile,
    key_is_private,
    load_profile,
    read_key,
    save_profile,
)
from proof_headless.onboard.vitruvio_install import (
    VITRUVIO_VERSION,
    ensure_vitruvio,
    install_vitruvio,
)
from proof_headless.stack.pin import Resolved

runner = CliRunner()
KEY = "mimir_11111111-1111-1111-1111-111111111111_secretvalue"
DIGEST = "sha256:" + "ab" * 32
HOST = "mimir.example"


class Response:
    def __init__(
        self,
        status: int,
        payload: object,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload)
        self.headers = dict(headers or {})

    def json(self) -> object:
        return self._payload


def catalog(status: int = 200) -> Response:
    return Response(
        status,
        {
            "items": [
                {"repository": "yield-brain", "version": "1.4.0", "digest": DIGEST},
                {"repository": "ethicompass-lens", "version": "1.2.0", "digest": DIGEST},
                {"repository": "mimir-brain", "version": "1.0.0", "digest": DIGEST},
            ]
        },
    )


def profile() -> Profile:
    return Profile(
        registry=f"https://{HOST}",
        client_id="3f2a9c1e-1111-4111-8111-111111111111",
        actor="dev@example.com",
    )


class Vitruvio:
    """A stand-in that writes the project files a real Vitruvio would, and records argv."""

    def __init__(
        self, *, trust_root: object = {"quorum": 1}, noop: bool = False, fail: str | None = None
    ) -> None:
        self.calls: list[list[str]] = []
        self.envs: list[Mapping[str, str] | None] = []
        self.trust_root = trust_root
        self.noop = noop
        self.fail = fail

    def __call__(
        self,
        args: Sequence[str],
        *,
        env: Mapping[str, str] | None = None,
        cwd: Path | None = None,
        input_text: str | None = None,
    ) -> subprocess.CompletedProcess[str]:
        self.calls.append(list(args))
        self.envs.append(env)
        if (
            cwd is not None
            and args[:3] == ["vitruvio", "--actor", "dev@example.com"]
            and "project" in args
        ):
            config = Path(cwd) / "vitruvio.toml"
            if "init" in args:
                config.write_text("[project]\nname = 'proof-brains'\n")
            if "add" in args:
                name = args[args.index("add") + 1]
                config.write_text(config.read_text() + f"\n[brains.{name}]\n")
        if self.fail and "plan-pull" in args:
            body = json.dumps(
                {"ok": False, "error": {"code": "REGISTRY_FAILED", "message": self.fail}}
            )
            return subprocess.CompletedProcess(list(args), 9, body, "")
        payload: dict[str, object] = {"ok": True, "data": {}}
        if "plan-pull" in args:
            payload = {"ok": True, "data": {"is_noop": self.noop, "digest": DIGEST}}
        if "auth" in args and "status" in args:
            payload = {"ok": True, "data": {"trust_root": self.trust_root}}
        return subprocess.CompletedProcess(list(args), 0, json.dumps(payload), "")


def test_rewrite_keeps_the_release_tag_and_leaves_public_images() -> None:
    rewritten = images.rewrite_release(
        {
            "yield-api": "ghcr.io/ethicompass/yield-api:0.1.14",
            "minio": "pgsty/minio:RELEASE.2026-08-04T00-00-00Z",
        },
        HOST,
    )
    assert rewritten == {"yield-api": f"{HOST}/yield-api:0.1.14"}


def test_release_channel_ethicompass_images_move_to_the_given_host() -> None:
    from proof_headless.stack.lock import channels

    rewritten = images.rewrite_release(channels()["release"], HOST)
    assert rewritten["yield-api"] == f"{HOST}/yield-api:0.1.14"
    assert rewritten["yield-driver"] == f"{HOST}/yield-driver:0.1.12"
    assert rewritten["yield-compute"] == f"{HOST}/yield-compute:0.1.16"
    assert rewritten["lens-api"] == f"{HOST}/lens-api:0.1.11"
    assert rewritten["lens-run"] == f"{HOST}/lens-run:0.1.13"
    assert "minio" not in rewritten


def test_login_stores_the_key_outside_the_profile(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path / "docker"))
    monkeypatch.setenv("PROOF_HELPER_DIR", str(tmp_path / "bin"))
    monkeypatch.setenv("MIMIR_API_KEY", KEY)
    checked: list[str] = []

    def confirm(stored: Profile, key: str, **kwargs: object) -> None:
        checked.append(stored.client_id)
        assert key == KEY

    monkeypatch.setattr(brains, "confirm_credentials", confirm)
    result = runner.invoke(
        app,
        [
            "login",
            "--registry",
            f"https://{HOST}",
            "--client-id",
            profile().client_id,
            "--actor",
            "dev@example.com",
        ],
    )
    assert result.exit_code == 0, result.output
    assert KEY not in result.output
    saved = load_profile()
    assert saved is not None
    assert saved.host == HOST
    text = (tmp_path / "home" / "registry.toml").read_text()
    assert KEY not in text
    assert read_key() == KEY
    assert key_is_private(tmp_path / "home" / "mimir.key")
    config = json.loads((tmp_path / "docker" / "config.json").read_text())
    assert config["credHelpers"][HOST] == "proof"
    assert (tmp_path / "bin" / "docker-credential-proof").stat().st_mode & 0o111
    assert checked == [profile().client_id]


def test_whoami_says_present_and_does_not_print_the_key() -> None:
    save_profile(profile(), KEY)
    result = runner.invoke(app, ["whoami", "--json"])
    assert result.exit_code == 0, result.output
    facts = json.loads(result.output)
    assert facts["key"] == "present"
    assert facts["client_id"] == profile().client_id
    assert KEY not in result.output


def test_logout_removes_the_key_and_not_the_brains_lock(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path / "docker"))
    save_profile(profile(), KEY)
    brains_lock = tmp_path / "home" / "brains.lock"
    brains_lock.write_text("{}\n")
    result = runner.invoke(app, ["logout"])
    assert result.exit_code == 0, result.output
    assert read_key() is None
    assert load_profile() is None
    assert brains_lock.is_file()


def test_credential_helper_returns_the_key_only_for_the_logged_in_host() -> None:
    save_profile(profile(), KEY)
    found = docker_helper.lookup_credential(HOST)
    assert found is not None
    assert found["Username"] == profile().client_id
    assert found["Secret"] == KEY
    assert docker_helper.lookup_credential("ghcr.io") is None


def test_pull_brains_refuses_an_ungoverned_brain(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    vitruvio = Vitruvio(trust_root=None)
    with pytest.raises(OnboardFailed, match="trust root"):
        brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)
    assert not (tmp_path / "home" / "brains.lock").exists()
    assert all(KEY not in arg for call in vitruvio.calls for arg in call)


def test_a_noop_plan_still_checks_the_trust_root(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    lock = {
        repo: {"version": "0", "digest": DIGEST, "brain": name, "governed": "true"}
        for repo, name in brains.BRAINS
    }
    (tmp_path / "home" / "brains.lock").write_text(json.dumps(lock))
    vitruvio = Vitruvio(noop=True)
    rows = brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)
    assert [row["transferred"] for row in rows] == [False, False, False]
    assert any("status" in call for call in vitruvio.calls)
    assert not any("pull" in call and "plan-pull" not in call for call in vitruvio.calls)


def test_a_cached_lock_cannot_hide_a_missing_trust_root() -> None:
    save_profile(profile(), KEY)
    vitruvio = Vitruvio(trust_root=None, noop=True)
    with pytest.raises(OnboardFailed, match="trust root"):
        brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)
    assert any("status" in call for call in vitruvio.calls)


def test_an_empty_trust_root_is_not_governed() -> None:
    save_profile(profile(), KEY)
    roots: tuple[object, ...] = ("", {}, 0)
    for root in roots:
        vitruvio = Vitruvio(trust_root=root)
        with pytest.raises(OnboardFailed, match="trust root"):
            brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)


def test_a_vitruvio_failure_shows_the_envelope_without_the_key() -> None:
    save_profile(profile(), KEY)
    vitruvio = Vitruvio(fail=f"registry said {KEY}")
    with pytest.raises(OnboardFailed, match="REGISTRY_FAILED") as raised:
        brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)
    assert KEY not in str(raised.value)
    assert "registry said" in str(raised.value)


def test_pull_brains_passes_the_key_in_the_environment_not_argv() -> None:
    save_profile(profile(), KEY)
    vitruvio = Vitruvio()
    rows = brains.pull_brains(profile(), KEY, get=lambda *a, **k: catalog(), execute=vitruvio)
    assert len(rows) == 3
    assert all(row["governed"] and row["transferred"] for row in rows)
    credentialed = [env for env in vitruvio.envs if env and "VITRUVIO_REGISTRY_TOKEN" in env]
    assert credentialed
    assert all(env and env["VITRUVIO_REGISTRY_TOKEN"] == KEY for env in credentialed)
    assert all(KEY not in arg for call in vitruvio.calls for arg in call)


def test_login_check_rejects_a_client_id_the_key_does_not_match() -> None:
    def get(url: str, **kwargs: object) -> Response:
        if url.endswith("/api/v1/catalog"):
            return catalog()
        assert "/api/v1/oci/token" in url
        assert KEY not in url
        headers = kwargs["headers"]
        assert isinstance(headers, dict)
        assert str(headers["Authorization"]).startswith("Basic ")
        return Response(401, {"error": {"code": "invalid_api_key"}})

    with pytest.raises(OnboardFailed, match="client id") as raised:
        brains.confirm_credentials(profile(), KEY, get=get)
    assert KEY not in str(raised.value)


def test_login_check_accepts_a_matching_client_id() -> None:
    def get(url: str, **kwargs: object) -> Response:
        if url.endswith("/api/v1/catalog"):
            return catalog()
        return Response(200, {"token": "registry-token", "expires_in": 900})

    brains.confirm_credentials(profile(), KEY, get=get)


def test_login_does_not_store_a_rejected_key(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path / "docker"))
    monkeypatch.setenv("PROOF_HELPER_DIR", str(tmp_path / "bin"))
    monkeypatch.setenv("MIMIR_API_KEY", KEY)

    def reject(stored: Profile, key: str, **kwargs: object) -> None:
        raise OnboardFailed("Mimir rejected the API key (invalid_api_key).")

    monkeypatch.setattr(brains, "confirm_credentials", reject)
    result = runner.invoke(
        app,
        [
            "login",
            "--registry",
            f"https://{HOST}",
            "--client-id",
            profile().client_id,
            "--actor",
            "dev@example.com",
        ],
    )
    assert result.exit_code == 1
    assert read_key() is None
    assert not (tmp_path / "home" / "registry.toml").exists()
    assert KEY not in result.output


def test_a_moved_latest_digest_is_pulled_again(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    moved = "sha256:" + "cd" * 32
    lock = {
        repo: {"version": "0", "digest": DIGEST, "brain": name, "governed": "true"}
        for repo, name in brains.BRAINS
    }
    (tmp_path / "home" / "brains.lock").write_text(json.dumps(lock))

    def get(url: str, **kwargs: object) -> Response:
        if url.endswith("/api/v1/catalog"):
            return catalog()
        if "/api/v1/oci/token" in url:
            assert KEY not in url
            return Response(200, {"token": "registry-token"})
        assert url.endswith("/manifests/latest")
        headers = kwargs["headers"]
        assert isinstance(headers, dict)
        assert headers["Authorization"] == "Bearer registry-token"
        return Response(200, {}, headers={"Docker-Content-Digest": moved})

    vitruvio = Vitruvio(noop=True)
    rows = brains.pull_brains(profile(), KEY, get=get, execute=vitruvio)
    assert any("pull" in call and "plan-pull" not in call for call in vitruvio.calls)
    assert [row["digest"] for row in rows] == [moved, moved, moved]
    for call, env in zip(vitruvio.calls, vitruvio.envs, strict=True):
        if "verify" in call:
            assert env is not None
            assert "VITRUVIO_REGISTRY_TOKEN" not in env
            assert "VITRUVIO_REGISTRY_USERNAME" not in env


def test_image_errors_redact_the_basic_credential() -> None:
    import base64

    from proof_headless.stack.pin import ResolveFailed

    raw = base64.b64encode(f"{profile().client_id}:{KEY}".encode()).decode()

    def resolve(reference: str) -> Resolved:
        raise ResolveFailed(raw)

    with pytest.raises(OnboardFailed) as raised:
        images.pull_images(
            HOST,
            key=KEY,
            client_id=profile().client_id,
            resolve=resolve,
            platform="linux/amd64",
        )
    assert raw not in str(raised.value)
    assert KEY not in str(raised.value)


def test_catalog_401_does_not_echo_the_key() -> None:
    with pytest.raises(OnboardFailed, match="invalid_api_key") as raised:
        brains.fetch_catalog(f"https://{HOST}", KEY, get=lambda *a, **k: Response(401, {}))
    assert KEY not in str(raised.value)


def test_pull_images_writes_mimir_references_and_hides_the_key(tmp_path: Path) -> None:
    seen: list[str] = []

    def resolve(reference: str) -> Resolved:
        seen.append(reference)
        return Resolved(digest=DIGEST, platforms=("linux/amd64",))

    pulls: list[list[str]] = []

    def docker(args: Sequence[str]) -> subprocess.CompletedProcess[str]:
        pulls.append(list(args))
        return subprocess.CompletedProcess(list(args), 0, "", "")

    pinned = images.pull_images(
        HOST,
        key=KEY,
        resolve=resolve,
        docker=docker,
        lock_path=tmp_path / "appliance.lock",
        platform="linux/amd64",
    )
    assert pinned.image("yield-api").reference == f"{HOST}/yield-api:0.1.14"
    assert pinned.image("minio").reference.startswith("pgsty/minio:")
    assert any(call[:2] == ["docker", "pull"] for call in pulls)
    assert KEY not in json.dumps(seen)
    assert KEY not in json.dumps(pulls)
    assert KEY not in (tmp_path / "appliance.lock").read_text()


def test_ensure_vitruvio_does_not_install_when_the_command_works() -> None:
    calls: list[list[str]] = []

    def execute(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        calls.append(list(args))
        return subprocess.CompletedProcess(list(args), 0, "vitruvio 1\n", "")

    def install() -> None:
        raise AssertionError("installed")

    assert ensure_vitruvio(execute, install=install) == "present"
    assert calls == [["vitruvio", "--version"]]


def test_init_help_mentions_no_default_registry() -> None:
    result = runner.invoke(app, ["init", "--help"])
    assert result.exit_code == 0
    # Rich colors each dash of a long option separately when color is forced, as in CI.
    plain = re.sub(r"\x1b\[[0-9;]*m", "", result.output)
    assert "--registry" in plain
    assert "mimir-production" not in plain


def test_the_key_is_not_an_argument_even_before_the_process_starts(tmp_path: Path) -> None:
    def execute(*_args: object, **_kwargs: object) -> subprocess.CompletedProcess[str]:
        raise AssertionError("ran")

    with pytest.raises(OnboardFailed, match="arguments"):
        brains._vitruvio(
            execute,
            profile(),
            KEY,
            ["dist", "pull", KEY],
            cwd=tmp_path,
        )


def test_installer_environment_drops_the_key_and_pins_the_release(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("MIMIR_API_KEY", KEY)
    seen: dict[str, str] = {}

    def execute(args: Sequence[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        env = kwargs.get("env")
        assert isinstance(env, dict)
        if args == ["sh"]:
            seen.update(env)
            return subprocess.CompletedProcess(list(args), 0, "", "")
        return subprocess.CompletedProcess(list(args), 0, "echo ok\n", "")

    install_vitruvio(execute)
    assert KEY not in seen.values()
    assert seen["VITRUVIO_VERSION"] == VITRUVIO_VERSION


def test_http_off_loopback_is_refused() -> None:
    remote = Profile(
        registry="http://registry.example", client_id=profile().client_id, actor="dev@example.com"
    )
    with pytest.raises(OnboardFailed, match="https"):
        save_profile(remote, KEY)


def test_a_world_readable_profile_still_loses_its_key(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    registry = tmp_path / "home" / "registry.toml"
    registry.chmod(0o644)
    result = runner.invoke(app, ["logout"])
    assert result.exit_code == 0, result.output
    assert read_key() is None
    assert not registry.exists()


def test_a_broken_docker_config_is_an_error_not_a_traceback(tmp_path: Path) -> None:
    path = tmp_path / "config.json"
    path.write_text("{")
    with pytest.raises(OnboardFailed, match="JSON"):
        docker_helper.configure_helper(HOST, path)


def test_the_environment_key_is_ignored_at_a_terminal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MIMIR_API_KEY", KEY)
    assert secret_from_environment(interactive=True) is None
    assert secret_from_environment(interactive=False) == KEY


def test_the_same_login_flags_do_not_ask_again() -> None:
    stored = profile()
    assert not needs_login(
        stored, KEY, registry=stored.registry, client_id=stored.client_id, actor=stored.actor
    )
    assert needs_login(stored, KEY, registry="https://other.example", client_id=None, actor=None)


def test_whoami_without_a_login_exits_nonzero() -> None:
    result = runner.invoke(app, ["whoami"])
    assert result.exit_code == 2
    assert "Not logged in" in result.output
