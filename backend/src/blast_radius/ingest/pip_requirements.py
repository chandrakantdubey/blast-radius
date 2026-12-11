"""Parser for pinned `requirements.txt` files. Pure: bytes in, model out."""
import re

from blast_radius.ingest.models import DirectRef, ParsedLockfile, ParsedPackage, ParseError

DEFAULT_FILE_NAME = "requirements.txt"

_PIN = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*)(\[[^\]]*\])?\s*==\s*([^\s;]+)$")
_HASH = re.compile(r"(?:^|\s)--hash(?:=|\s+)\S+")
_COMMENT = re.compile(r"(?:^|\s)#.*$")
_SEPARATORS = re.compile(r"[-_.]+")


def normalize_name(name: str) -> str:
    """PEP 503 name normalization."""
    return _SEPARATORS.sub("-", name).lower()


def _logical_lines(text: str) -> list[tuple[int, str]]:
    """Join physical lines ending in a backslash. Returns (first line number, text)."""
    out: list[tuple[int, str]] = []
    buf: list[str] = []
    start = 0
    for number, raw in enumerate(text.splitlines(), start=1):
        if not buf:
            start = number
        if raw.endswith("\\"):
            buf.append(raw[:-1])
            continue
        buf.append(raw)
        out.append((start, " ".join(buf)))
        buf = []
    if buf:
        out.append((start, " ".join(buf)))
    return out


def parse_requirements(data: bytes, file_name: str = DEFAULT_FILE_NAME) -> ParsedLockfile:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise ParseError(file_name, "line 1", f"not valid UTF-8: {exc.reason}") from None

    pins: dict[str, str] = {}
    for number, line in _logical_lines(text):
        line = _COMMENT.sub("", line)
        line = _HASH.sub(" ", line)
        line = line.split(";", 1)[0].strip()
        if not line:
            continue
        match = _PIN.match(line)
        if match is None or match.group(3).startswith("=") or "*" in match.group(3):
            raise ParseError(
                file_name, f"line {number}", f"not an exact pin (name==version): {line[:80]!r}"
            )
        name = normalize_name(match.group(1))
        version = match.group(3)
        if name in pins and pins[name] != version:
            raise ParseError(
                file_name,
                f"line {number}",
                f"duplicate pin for {name}: {pins[name]} and {version}",
            )
        pins[name] = version

    ordered = sorted(pins.items())
    return ParsedLockfile(
        format="requirements",
        ecosystem="PyPI",
        packages=tuple(ParsedPackage(n, v) for n, v in ordered),
        direct=tuple(DirectRef(n, v, False) for n, v in ordered),
        edges=(),
    )
