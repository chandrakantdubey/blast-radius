import pytest

from blast_radius.versions.errors import VersionParseError
from blast_radius.versions.pep440 import compare, parse


def test_ordering_chain_covers_epoch_pre_post_dev_local():
    chain = [
        "1.0.dev1",
        "1.0a1",
        "1.0b2",
        "1.0rc1",
        "1.0",
        "1.0+local",
        "1.0.post1",
        "1.1",
        "1!0.5",
    ]
    for lower, higher in zip(chain, chain[1:], strict=False):
        assert compare(lower, higher) == -1
        assert compare(higher, lower) == 1


def test_equivalent_spellings_compare_equal():
    assert compare("1.0", "1.0.0") == 0
    assert compare("1.0-1", "1.0.post1") == 0


def test_invalid_raises_version_parse_error():
    for bad in ("", "not-a-version", "1.0.x"):
        with pytest.raises(VersionParseError):
            parse(bad)
