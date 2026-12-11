import relate

import blast_radius
from blast_radius.config import Settings


def test_package_imports():
    assert blast_radius.__version__


def test_relate_opens_in_memory():
    conn = relate.connect(":memory:")
    try:
        assert conn is not None
    finally:
        conn.close()


def test_settings_defaults():
    s = Settings.from_env({})
    assert s.read_only is False
    assert "http://localhost:5173" in s.cors_origins
