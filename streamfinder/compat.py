"""Stand-ins for newer builtins: the Android app embeds Python 3.8.

A leaf module (imports nothing of ours), so any module can use it.
"""

from __future__ import annotations


def remove_prefix(text: str, prefix: str) -> str:
    """str.removeprefix (3.9)."""
    return text[len(prefix) :] if text.startswith(prefix) else text


def remove_suffix(text: str, suffix: str) -> str:
    """str.removesuffix (3.9)."""
    return text[: -len(suffix)] if suffix and text.endswith(suffix) else text


def zip_strict(*lists):
    """zip(..., strict=True) (3.10) for sized arguments."""
    if len({len(items) for items in lists}) > 1:
        raise ValueError("zip_strict() arguments have different lengths")
    return zip(*lists)  # noqa: B905 - strict= is what this replaces
