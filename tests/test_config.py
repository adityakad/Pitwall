from pathlib import Path

from pitwall.config import Settings


def test_secrets_default_to_none(monkeypatch):
    for var in ("GEMINI_API_KEY", "QDRANT_API_KEY", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"):
        monkeypatch.delenv(var, raising=False)
    settings = Settings(_env_file=None)
    assert settings.gemini_api_key is None
    assert settings.qdrant_api_key is None
    assert settings.langfuse_secret_key is None


def test_reads_env_and_hides_secret_in_repr(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "not-a-real-key")
    monkeypatch.setenv("DATA_DIR", "/tmp/pitwall-data")
    settings = Settings(_env_file=None)
    assert settings.gemini_api_key.get_secret_value() == "not-a-real-key"
    assert "not-a-real-key" not in repr(settings)
    assert settings.raw_dir == Path("/tmp/pitwall-data/raw")
    assert settings.processed_dir == Path("/tmp/pitwall-data/processed")
