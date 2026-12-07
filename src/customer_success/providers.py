"""LLM summariser provider protocol.

The engine never needs a real LLM: the default provider is a deterministic
fake that extracts the key points verbatim. An OpenAI-compatible adapter
exists behind environment variables only and is never called unless the
caller explicitly passes it in.
"""

from __future__ import annotations

import json
import urllib.request
from typing import Protocol

from .config import Config


class Summariser(Protocol):
    """Summarise a list of talking points into polished bullets."""

    def summarise(self, points: list[str]) -> list[str]:
        ...


class FakeSummariser:
    """Deterministic offline summariser: tidy, dedupe, cap length.

    No network, no model — output is fully reproducible, which is what
    tests and the golden eval rely on.
    """

    def summarise(self, points: list[str]) -> list[str]:
        seen: set[str] = set()
        out: list[str] = []
        for point in points:
            cleaned = " ".join(point.split())
            if cleaned and cleaned not in seen:
                seen.add(cleaned)
                out.append(cleaned)
        return out


class OpenAISummariser:
    """OpenAI-compatible chat-completions summariser (opt-in only)."""

    def __init__(self, config: Config):
        if not config.llm_api_key:
            raise ValueError("OpenAISummariser requires CS_AGENT_LLM_API_KEY")
        self.config = config

    def summarise(self, points: list[str]) -> list[str]:
        payload = {
            "model": self.config.llm_model,
            "messages": [
                {"role": "system",
                 "content": "Rewrite each talking point as one crisp bullet. "
                            "Return a JSON array of strings, nothing else."},
                {"role": "user", "content": "\n".join(f"- {p}" for p in points)},
            ],
            "temperature": 0.2,
        }
        request = urllib.request.Request(
            f"{self.config.llm_base_url.rstrip('/')}/chat/completions",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.config.llm_api_key}"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.config.llm_timeout_seconds) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        try:
            parsed = json.loads(content)
            if isinstance(parsed, list) and all(isinstance(x, str) for x in parsed):
                return parsed
        except (ValueError, TypeError):
            pass
        return [line.lstrip("- ").strip() for line in content.splitlines() if line.strip()]


def summarise_talking_points(summariser: Summariser, points: list[str]) -> list[str]:
    """Run a summariser, degrading to the raw points on any failure."""
    try:
        result = summariser.summarise(points)
        if result:
            return result
    except Exception:
        pass
    return points
