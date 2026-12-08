"""Tests for how observer_run finds its API key. No API call is made."""

from pathlib import Path

from cuemvp.env import read_env_file
from cuemvp.observers.run import KEY_NAME, load_key

ROOT = Path(__file__).parents[1]  # the pithos2 folder


def test_the_key_comes_from_the_env_file(tmp_path, monkeypatch):
    monkeypatch.delenv(KEY_NAME, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text('# a comment\nDEEPGRAM_API_KEY=dg\nANTHROPIC_API_KEY="from-file"\n', encoding="utf-8")

    assert load_key(env_file) == "from-file"


def test_the_environment_wins_over_the_env_file(tmp_path, monkeypatch):
    monkeypatch.setenv(KEY_NAME, "from-environment")
    env_file = tmp_path / ".env"
    env_file.write_text("ANTHROPIC_API_KEY=from-file\n", encoding="utf-8")

    assert load_key(env_file) == "from-environment"


def test_no_env_file_and_no_environment_means_no_key(tmp_path, monkeypatch):
    monkeypatch.delenv(KEY_NAME, raising=False)

    assert load_key(tmp_path / "missing.env") == ""


def test_the_demo_template_names_both_keys_and_holds_no_values():
    values = read_env_file(ROOT / ".env.demo")

    assert values == {"ANTHROPIC_API_KEY": "", "DEEPGRAM_API_KEY": ""}
