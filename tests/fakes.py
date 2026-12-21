"""Shared test doubles."""
import re

VOCAB = ["password", "mfa", "okta", "webex", "license", "vpn", "slack", "laptop", "github", "reset"]


def fake_embed(text: str) -> list[float]:
    """Counts of a few keywords, plus a constant so no vector is all zeros. Stands in for Titan."""
    words = re.findall(r"[a-z]+", text.lower())
    return [float(words.count(term)) for term in VOCAB] + [0.1]
