import pytest

from blast_radius.ingest.osv import (
    OsvSkipped,
    OsvValidationError,
    validate_osv,
    validate_osv_bytes,
)
from blast_radius.versions.ranges import Event, OsvRange

VALID = {
    "id": "GHSA-aaaa",
    "modified": "2024-01-01T00:00:00Z",
    "published": "2023-01-01T00:00:00Z",
    "aliases": ["CVE-1"],
    "details": "d" * 300,
    "database_specific": {"severity": "MODERATE"},
    "affected": [
        {
            "package": {"ecosystem": "npm", "name": "lodash"},
            "ranges": [
                {
                    "type": "SEMVER",
                    "events": [{"introduced": "0"}, {"fixed": "4.17.21"}],
                },
                {"type": "GIT", "repo": "x", "events": [{"introduced": "0"}]},
            ],
            "versions": ["4.17.2", "4.17.10"],
        },
        {
            "package": {"ecosystem": "npm", "name": "lodash"},
            "ranges": [{"type": "SEMVER", "events": [{"introduced": "5.0.0"}, {"fixed": "5.1.0"}]}],
        },
    ],
}


def test_valid_record():
    adv = validate_osv(VALID, "a.json")
    assert adv.id == "GHSA-aaaa"
    assert adv.severity == "MEDIUM"
    assert adv.summary == "d" * 200
    assert adv.git_ranges_ignored == 1
    (pkg,) = adv.affected
    assert pkg.ecosystem == "npm" and pkg.name == "lodash"
    events = (Event("introduced", "0"), Event("fixed", "4.17.21"))
    assert pkg.ranges[0] == OsvRange("SEMVER", events)
    assert len(pkg.ranges) == 2
    assert pkg.versions == ("4.17.2", "4.17.10")
    assert pkg.fixed == ("4.17.21", "5.1.0")


def test_missing_id_reports_file_and_field():
    rec = {k: v for k, v in VALID.items() if k != "id"}
    with pytest.raises(OsvValidationError) as ei:
        validate_osv(rec, "bad.json")
    assert ei.value.as_report() == {
        "file": "bad.json",
        "field": "id",
        "reason": "required non-empty string",
    }


def test_git_only_record_has_no_ranges_and_unknown_severity():
    rec = {
        "id": "X-1",
        "modified": "m",
        "summary": "s",
        "affected": [
            {
                "package": {"ecosystem": "PyPI", "name": "p"},
                "ranges": [{"type": "GIT", "events": [{"introduced": "0"}]}],
            }
        ],
    }
    adv = validate_osv(rec)
    assert adv.severity == "UNKNOWN"
    assert adv.git_ranges_ignored == 1
    assert adv.affected[0].ranges == ()
    assert adv.summary == "s"


def test_unsupported_ecosystem_is_skipped_with_reason():
    rec = {
        "id": "X-2",
        "modified": "m",
        "affected": [{"package": {"ecosystem": "Go", "name": "g"}}],
    }
    with pytest.raises(OsvSkipped, match="Go"):
        validate_osv(rec, "go.json")


def test_invalid_json_and_empty_affected():
    with pytest.raises(OsvValidationError) as ei:
        validate_osv_bytes(b"{nope", "j.json")
    assert ei.value.field == "$"
    with pytest.raises(OsvValidationError) as ei2:
        validate_osv({"id": "a", "modified": "m", "affected": []}, "e.json")
    assert ei2.value.field == "affected"
