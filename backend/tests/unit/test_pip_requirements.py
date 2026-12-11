import pytest

from blast_radius.ingest.models import DirectRef, ParsedPackage, ParseError
from blast_radius.ingest.pip_requirements import parse_requirements

FIXTURE = b"""\
# a comment
Jinja2[i18n]==3.1.2 ; python_version >= "3.8" \\
    --hash=sha256:aaa \\
    --hash=sha256:bbb
urllib3 == 1.26.5   # trailing comment

Flask_SQLAlchemy==3.0.0
zope.interface==6.0 --hash=sha256:ccc
"""


def test_extras_markers_hashes_and_normalization():
    parsed = parse_requirements(FIXTURE)
    assert parsed.ecosystem == "PyPI" and parsed.format == "requirements"
    assert parsed.packages == (
        ParsedPackage("flask-sqlalchemy", "3.0.0"),
        ParsedPackage("jinja2", "3.1.2"),
        ParsedPackage("urllib3", "1.26.5"),
        ParsedPackage("zope-interface", "6.0"),
    )
    assert DirectRef("jinja2", "3.1.2", False) in parsed.direct
    assert len(parsed.direct) == 4
    assert parsed.edges == ()


def test_include_line_is_rejected_with_line_number():
    with pytest.raises(ParseError) as exc:
        parse_requirements(b"a==1\n\n-r other.txt\n", "r.txt")
    assert exc.value.location == "line 3"
    assert exc.value.file_name == "r.txt"


@pytest.mark.parametrize("line", ["requests>=2", "requests", "-e .", "git+https://x/y", "a==1.*"])
def test_non_pins_are_rejected(line):
    with pytest.raises(ParseError):
        parse_requirements(line.encode())


def test_duplicate_pin_with_different_version_is_rejected():
    with pytest.raises(ParseError) as exc:
        parse_requirements(b"a==1\nA==2\n")
    assert exc.value.location == "line 2"


def test_duplicate_identical_pin_is_collapsed():
    assert len(parse_requirements(b"a==1\nA==1\n").packages) == 1


def test_requirements_fixture_file():
    from pathlib import Path

    data = (Path(__file__).parent.parent / "fixtures" / "requirements.txt").read_bytes()
    parsed = parse_requirements(data)
    assert [(p.name, p.version) for p in parsed.packages] == [
        ("certifi", "2023.7.22"),
        ("flask-login", "0.6.2"),
        ("jinja2", "3.1.2"),
        ("urllib3", "1.26.5"),
    ]
