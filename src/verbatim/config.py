"""Configuration from environment variables.

VERBATIM_PROVIDERS       comma separated chain, tried in order (default "ollama")
VERBATIM_<NAME>_MODEL    model of a provider, required for the online providers
<NAME>_API_KEY           key of an online provider
VERBATIM_PROVIDERS_JUDGE chain of the judge, no default and never the local generator
VERBATIM_OLLAMA_URL      base URL of a local Ollama server
VERBATIM_MAX_QUESTION_CHARS, VERBATIM_RATE_PER_MINUTE, VERBATIM_DAILY_LIMIT
                         limits of the service (ADR 0013)
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from verbatim.llm.client import Provider

ONLINE_URLS = {
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai",
    "groq": "https://api.groq.com/openai/v1",
    "mistral": "https://api.mistral.ai/v1",
    "openrouter": "https://openrouter.ai/api/v1",
}
# Gemini models think before they answer, and the thinking counts against the token limit. A
# verdict of the judge is short, so a low effort leaves room for it.
GEMINI_EXTRA: Mapping[str, Any] = {"reasoning_effort": "low"}
OLLAMA_URL = "http://localhost:11434/v1"
OLLAMA_MODEL = "qwen3.5:4b"
# The local model thinks at length by default, and its presence penalty of 1.5 discourages
# repeating words, which works against quoting verbatim.
OLLAMA_EXTRA: Mapping[str, Any] = {"reasoning_effort": "none", "presence_penalty": 0}


class ConfigError(ValueError):
    pass


def _provider(name: str, env: Mapping[str, str]) -> Provider:
    model = env.get(f"VERBATIM_{name.upper()}_MODEL")
    if name == "ollama":
        url = env.get("VERBATIM_OLLAMA_URL", OLLAMA_URL)
        return Provider(name, url, model or OLLAMA_MODEL, extra=OLLAMA_EXTRA)
    if name not in ONLINE_URLS:
        known = ", ".join(["ollama", *ONLINE_URLS])
        raise ConfigError(f"unknown provider {name!r}, known are {known}")
    key = env.get(f"{name.upper()}_API_KEY")
    if not model or not key:
        raise ConfigError(f"{name} needs VERBATIM_{name.upper()}_MODEL and {name.upper()}_API_KEY")
    extra: Mapping[str, Any] = GEMINI_EXTRA if name == "gemini" else {}
    return Provider(name, ONLINE_URLS[name], model, api_key=key, extra=extra)


def load_providers(env: Mapping[str, str]) -> list[Provider]:
    names = [n.strip() for n in env.get("VERBATIM_PROVIDERS", "ollama").split(",") if n.strip()]
    if not names:
        raise ConfigError("VERBATIM_PROVIDERS names no provider")
    return [_provider(name, env) for name in names]


def load_judge_providers(env: Mapping[str, str]) -> list[Provider]:
    """The chain of the judge. It has no default, and the local generator is not allowed.

    A judge from the family of the generator would grade its own answers, and a silent fallback
    to the local model would hide that. When the online provider is limited, the run fails and
    is repeated later.
    """
    names = [n.strip() for n in env.get("VERBATIM_PROVIDERS_JUDGE", "").split(",") if n.strip()]
    if not names:
        raise ConfigError("VERBATIM_PROVIDERS_JUDGE names no provider")
    if "ollama" in names:
        raise ConfigError("the judge must not be the local generator, remove ollama")
    return [_provider(name, env) for name in names]


@dataclass(frozen=True, slots=True)
class Limits:
    """What the service allows a visitor, so a stranger cannot use up the quota."""

    max_question_chars: int
    per_minute: int  # per client address
    per_day: int  # for everyone together


def _positive(env: Mapping[str, str], name: str, default: int) -> int:
    if name not in env:
        return default
    try:
        value = int(env[name])
    except ValueError:
        value = 0
    if value < 1:
        raise ConfigError(f"{name} must be a whole number above zero")
    return value


def load_limits(env: Mapping[str, str]) -> Limits:
    return Limits(
        _positive(env, "VERBATIM_MAX_QUESTION_CHARS", 500),
        _positive(env, "VERBATIM_RATE_PER_MINUTE", 5),
        _positive(env, "VERBATIM_DAILY_LIMIT", 200),
    )
