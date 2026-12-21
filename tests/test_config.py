import pytest

import config


def test_missing_variables_stop_the_program_and_are_named(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(config, "aws_credentials_found", lambda: True)
    for name in config.REQUIRED:
        monkeypatch.setenv(name, "x")
    monkeypatch.delenv("MCP_SERVER_URL")
    monkeypatch.delenv("BEDROCK_MODEL_ID")
    with pytest.raises(SystemExit, match="BEDROCK_MODEL_ID, MCP_SERVER_URL"):
        config.load_settings()


def test_server_address_comes_from_the_url():
    assert config.server_address("http://127.0.0.1:9876/mcp") == ("127.0.0.1", 9876, "/mcp")


def test_missing_aws_credentials_stop_the_program(monkeypatch):
    monkeypatch.setattr(config, "load_dotenv", lambda *_: None)
    monkeypatch.setattr(config, "aws_credentials_found", lambda: False)
    for name in config.REQUIRED:
        monkeypatch.setenv(name, "x")
    with pytest.raises(SystemExit, match="AWS_PROFILE"):
        config.load_settings()
