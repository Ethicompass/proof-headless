"""`proof ask` searches the local Yield and Lens brains and does not call Mimir."""

from __future__ import annotations

import json
import subprocess
from collections.abc import Mapping, Sequence
from pathlib import Path

import pytest
from typer.testing import CliRunner

from proof_headless.cli import app
from proof_headless.onboard import ask as ask_mod
from proof_headless.onboard.profile import OnboardFailed, Profile, save_profile

runner = CliRunner()
KEY = "mimir_11111111-1111-1111-1111-111111111111_secretvalue"
BLOCK = "sha256:" + "ab" * 32


def profile() -> Profile:
    return Profile(
        registry="https://mimir.example",
        client_id="3f2a9c1e-1111-4111-8111-111111111111",
        actor="dev@example.com",
    )


def pulled(tmp_path: Path, *names: str) -> None:
    root = tmp_path / "home" / "brains"
    root.mkdir(parents=True)
    text = "\n".join(f"[brains.{name}]" for name in names)
    (root / "vitruvio.toml").write_text(text + "\n")


def match(brain: str, *, title: str = "A run spec") -> dict[str, object]:
    return {
        "block_id": BLOCK,
        "score": "1.00",
        "memory_type": "semantic",
        "content": {"label": title, "statement": f"said {KEY}"},
        "sources": [{"block_id": BLOCK, "locator": f"docs/{brain}.md"}],
        "brains": [{"brain": brain, "rank": 1, "score": "1.00"}],
    }


class Search:
    def __init__(self, *, fail: str | None = None) -> None:
        self.calls: list[list[str]] = []
        self.envs: list[Mapping[str, str] | None] = []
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
        if self.fail:
            body = json.dumps(
                {"ok": False, "error": {"code": "SEARCH_FAILED", "message": self.fail}}
            )
            return subprocess.CompletedProcess(list(args), 9, body, "")
        if "compound" in args:
            data = {"matches": [match("yield"), match("lens", title="Lens note")]}
        else:
            data = {"matches": [match("yield")]}
        body = json.dumps({"ok": True, "data": data})
        return subprocess.CompletedProcess(list(args), 0, body, "")


def test_ask_searches_both_brains_without_the_registry_token(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    pulled(tmp_path, "yield", "lens")
    search = Search()
    result = ask_mod.ask_local("What is a run spec?", execute=search)
    assert result["brains"] == ["yield", "lens"]
    assert [hit["brain"] for hit in result["matches"]] == ["yield", "lens"]
    assert result["matches"][0]["sources"][0]["locator"] == "docs/yield.md"
    assert KEY not in result["matches"][0]["title"]
    command = search.calls[0]
    assert command[:3] == ["vitruvio", "--actor", "dev@example.com"]
    assert "compound" in command and "search" in command
    assert "--brains" in command
    assert command[command.index("--brains") + 1] == "yield,lens"
    assert "--json" in command
    assert KEY not in command
    assert all(env is not None and "VITRUVIO_REGISTRY_TOKEN" not in env for env in search.envs)


def test_ask_one_brain_uses_query_search(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    pulled(tmp_path, "yield", "lens")
    search = Search()
    result = ask_mod.ask_local("What is a run spec?", "yield", execute=search)
    command = search.calls[0]
    assert "query" in command and "compound" not in command
    assert command[command.index("--brain") + 1] == "yield"
    assert result["brains"] == ["yield"]
    assert len(result["matches"]) == 1


def test_ask_refuses_a_brain_other_than_yield_or_lens(tmp_path: Path) -> None:
    save_profile(profile(), KEY)
    pulled(tmp_path, "yield", "lens", "mimir")
    with pytest.raises(OnboardFailed, match="yield or lens"):
        ask_mod.ask_local("What is a run spec?", "mimir", execute=Search())


def test_ask_without_a_login_names_init() -> None:
    result = runner.invoke(app, ["ask", "What is a run spec?"])
    assert result.exit_code == 2
    assert "proof init" in result.output
    assert KEY not in result.output


def test_ask_without_brains_names_pull() -> None:
    save_profile(profile(), KEY)
    result = runner.invoke(app, ["ask", "What is a run spec?"])
    assert result.exit_code == 2
    assert "proof pull" in result.output


def test_ask_hides_the_key_in_a_failure_and_in_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    save_profile(profile(), KEY)
    pulled(tmp_path, "yield", "lens")
    failed = Search(fail=f"registry said {KEY}")
    with pytest.raises(OnboardFailed, match="SEARCH_FAILED") as raised:
        ask_mod.ask_local("What is a run spec?", "yield", execute=failed)
    assert KEY not in str(raised.value)

    search = Search()
    monkeypatch.setattr(ask_mod, "run", search)
    result = runner.invoke(app, ["ask", "What is a run spec?", "--json"])
    assert result.exit_code == 0, result.output
    assert KEY not in result.output
    payload = json.loads(result.output)
    assert payload["brains"] == ["yield", "lens"]
    assert payload["matches"][0]["sources"][0]["locator"] == "docs/yield.md"


def test_skills_have_the_names_the_installer_reads() -> None:
    root = Path(__file__).resolve().parents[1] / "skills"
    expected = {
        "proof-setup": "proof init",
        "proof-ask": "proof ask",
        "proof-run": "proof stack up",
    }
    for name, phrase in expected.items():
        text = (root / name / "SKILL.md").read_text()
        assert text.startswith("---\n")
        assert f"name: {name}\n" in text
        assert "description:" in text
        assert phrase in text
