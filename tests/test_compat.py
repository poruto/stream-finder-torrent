import pytest

from streamfinder.compat import remove_prefix, remove_suffix, zip_strict


def test_affixes():
    assert remove_prefix("tt123", "tt") == "123"
    assert remove_prefix("123", "tt") == "123"
    assert remove_suffix("http://x/v1", "/v1") == "http://x"
    assert remove_suffix("http://x", "/v1") == "http://x"
    assert remove_suffix("http://x", "") == "http://x"


def test_zip_strict_refuses_different_lengths():
    assert list(zip_strict([1, 2], "ab")) == [(1, "a"), (2, "b")]
    with pytest.raises(ValueError):
        zip_strict([1], [])
