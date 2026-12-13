"""
test_secrets.py  -  API keys stay secret (fix #6).

WHAT IT CHECKS:
    1. API keys are hidden when the settings are printed or logged.
    2. No file tracked by git contains something that looks like a real key
       (Google/Gemini, Hugging Face, GitHub, OpenAI-style, private keys),
       and no real .env file is tracked. Runs with every `pytest`, so a key
       pasted into code by mistake is caught before it is committed.
    Run with:   uv run pytest
"""

import re
import subprocess
from pathlib import Path

import pytest

from app.core.config import Settings

KEY = "AIzaSyFAKE-test-key-0123456789abcdefgh"
REPO = Path(__file__).resolve().parents[2]

KEY_PATTERNS = {
    "Google / Gemini API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "Google / Gemini API key (AQ. format)": re.compile(r"\bAQ\.[0-9A-Za-z_\-]{30,}"),
    "Hugging Face token": re.compile(r"\bhf_[A-Za-z0-9]{30,}"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{36,}"),
    "OpenAI-style key": re.compile(r"\bsk-[A-Za-z0-9_\-]{32,}"),
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
}


def test_keys_are_hidden_when_printed():
    settings = Settings(gemini_api_key=KEY, openai_api_key=KEY, virustotal_api_key=KEY, nvd_api_key=KEY)
    for text in (str(settings), repr(settings), str(settings.model_dump())):
        assert KEY not in text
    assert settings.gemini_api_key.get_secret_value() == KEY             # still usable in code
    assert Settings(_env_file=None).gemini_api_key.get_secret_value() == ""   # default: empty = not configured
    assert Settings(_env_file=None).openai_api_key.get_secret_value() == ""


def tracked_files() -> list[Path]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=REPO, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("git is not available here")
    return [REPO / line for line in out.splitlines() if line]


def test_no_real_env_file_is_tracked():
    names = {path.name for path in tracked_files()}
    real_env = {name for name in names if name.startswith(".env") and name != ".env.example"}
    assert not real_env, f"remove from git (keep only .env.example): {real_env}"


def test_no_key_in_any_tracked_file():
    found = []
    for path in tracked_files():
        if path.name == Path(__file__).name or not path.is_file() or path.stat().st_size > 2_000_000:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue                                                    # pictures, fonts
        for kind, pattern in KEY_PATTERNS.items():
            if pattern.search(text):
                found.append(f"{path.relative_to(REPO)}: {kind}")
    assert not found, "possible secret keys in tracked files:\n" + "\n".join(found)


def test_env_example_keys_are_empty():
    """.env.example is committed, so every *_API_KEY in it must stay empty.
    Real keys go in backend/.env (git ignores it), whatever their format."""
    example = Path(__file__).resolve().parents[1] / ".env.example"
    filled = [
        line.split("=", 1)[0]
        for line in example.read_text(encoding="utf-8").splitlines()
        if re.match(r"^\s*[A-Z_]*API_KEY\s*=\s*\S", line)
    ]
    assert not filled, f"put these keys in backend/.env, not .env.example: {filled}"
