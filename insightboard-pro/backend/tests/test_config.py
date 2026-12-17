"""Tests for settings defaults."""

import os
import tempfile

import pytest

from core.config import Settings

DEFAULT_UPLOAD_DIR = os.path.join(tempfile.gettempdir(), "insightboard_uploads")


@pytest.mark.parametrize("value", ["", "   ", '""'])
def test_blank_upload_dir_uses_default(monkeypatch, value):
    monkeypatch.setenv("UPLOAD_TEMP_DIR", value)
    settings = Settings(_env_file=None)
    assert settings.upload_temp_dir == DEFAULT_UPLOAD_DIR
    os.makedirs(settings.upload_temp_dir, exist_ok=True)


def test_unset_upload_dir_uses_default(monkeypatch):
    monkeypatch.delenv("UPLOAD_TEMP_DIR", raising=False)
    assert Settings(_env_file=None).upload_temp_dir == DEFAULT_UPLOAD_DIR


def test_custom_upload_dir_kept(monkeypatch):
    monkeypatch.setenv("UPLOAD_TEMP_DIR", "/app/.uploads")
    assert Settings(_env_file=None).upload_temp_dir == "/app/.uploads"
