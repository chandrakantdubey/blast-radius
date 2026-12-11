import pytest

from blast_radius.versions.errors import VersionParseError
from blast_radius.versions.semver import compare, parse

CHAIN = [
    "1.0.0-alpha", "1.0.0-alpha.1", "1.0.0-alpha.beta", "1.0.0-beta",
    "1.0.0-beta.2", "1.0.0-beta.11", "1.0.0-rc.1", "1.0.0",
]  # fmt: skip


def test_precedence_chain():
    for i, a in enumerate(CHAIN):
        for j, b in enumerate(CHAIN):
            assert compare(a, b) == (i > j) - (i < j)


def test_core_numeric_comparison():
    assert compare("1.2.10", "1.2.9") == 1
    assert compare("2.0.0", "10.0.0") == -1


def test_build_metadata_ignored():
    assert compare("1.0.0+a", "1.0.0+b") == 0
    assert parse("1.0.0-rc.1+build.5").build == ("build", "5")


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "1",
        "1.0",
        "01.0.0",
        "1.0.0-",
        "1.0.0-01",
        "v1.0.0",
        "1.0.0\n",
        "1.0.0+",
        "1.0.0-a..b",
        "1.0.0 ",
    ],
)
def test_invalid_raises(bad):
    with pytest.raises(VersionParseError):
        parse(bad)
