"""The .env loader used by the command line (the key is never printed or returned)."""
import os

from principle_pack import config


def test_env_file_is_loaded_without_overriding(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# comment\nexport PP_TEST_A="quoted value"\nPP_TEST_B=plain\nPP_TEST_C=from-file\nnot a line\n', encoding="utf-8")
    monkeypatch.delenv("PP_TEST_A", raising=False)
    monkeypatch.delenv("PP_TEST_B", raising=False)
    monkeypatch.setenv("PP_TEST_C", "from-shell")
    names = config.load_env_file(env)
    assert sorted(names) == ["PP_TEST_A", "PP_TEST_B"]
    assert os.environ["PP_TEST_A"] == "quoted value"
    assert os.environ["PP_TEST_B"] == "plain"
    assert os.environ["PP_TEST_C"] == "from-shell"
    for name in ("PP_TEST_A", "PP_TEST_B"):
        monkeypatch.delenv(name)


def test_empty_variable_is_filled_from_the_file(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("PP_TEST_D=value\n", encoding="utf-8")
    monkeypatch.setenv("PP_TEST_D", "")
    assert config.load_env_file(env) == ["PP_TEST_D"]
    assert os.environ["PP_TEST_D"] == "value"


def test_missing_file_loads_nothing(tmp_path):
    assert config.load_env_file(tmp_path / "absent.env") == []
