"""Errors raised by the version parsers."""


class VersionParseError(ValueError):
    """A version string is not valid for its ecosystem's scheme."""
