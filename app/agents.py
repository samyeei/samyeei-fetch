"""Only locally configured endpoints may receive a request."""

import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import httpx


@dataclass(frozen=True)
class Agent:
    name: str
    base: str
    model: str
    key: str = field(repr=False)
    protocol: str = "openai"

    def ask(self, prompt, text, limit, timeout):
        headers = {}
        payload = {
            "model": self.model,
            "max_tokens": limit,
            "messages": [{"role": "user", "content": text}],
        }
        if self.protocol == "anthropic":
            path = "/messages"
            headers["anthropic-version"] = "2023-06-01"
            if self.key:
                headers["x-api-key"] = self.key
            payload["system"] = prompt
        else:
            path = "/chat/completions"
            if self.key:
                headers["Authorization"] = "Bearer " + self.key
            payload["messages"].insert(0, {"role": "system", "content": prompt})
        response = httpx.post(
            self.base + path,
            headers=headers,
            json=payload,
            timeout=timeout,
            follow_redirects=False,
        )
        response.raise_for_status()
        data = response.json()
        if self.protocol == "anthropic":
            return "".join(
                b["text"] for b in data["content"] if b.get("type") == "text"
            )
        return data["choices"][0]["message"]["content"].split("</think>")[-1]


def configured(env=None):
    env = os.environ if env is None else env
    result = {}
    for i in range(1, 10):
        prefix = "AI_" if i == 1 else f"AI_{i}_"
        base = env.get(prefix + "BASE_URL", "").strip().rstrip("/")
        model = env.get(prefix + "MODEL", "").strip()
        protocol = env.get(prefix + "PROTOCOL", "openai").strip().lower() or "openai"
        if not base or not model:
            continue
        try:
            url = urlsplit(base)
            if (
                url.scheme not in ("http", "https")
                or not url.hostname
                or url.username is not None
                or url.query
                or url.fragment
            ):
                continue
        except ValueError:
            continue
        if protocol not in ("openai", "anthropic"):
            continue
        name = env.get(prefix + "NAME", "").strip() or model
        result[str(i)] = Agent(
            " ".join(name.split())[:36],
            base,
            model,
            env.get(prefix + "API_KEY", ""),
            protocol,
        )
    return result
