"""CLAUDE_JUNIOR_ITEMS_d108d5db JI-02 (NJ-32): Privacy and /data-deletion name the hosting region (legal.HOSTING_REGION, overridable by
OPERATOR_HOSTING_REGION), describe the export exactly as office.export_bytes writes it, and mention backups only when off-site backups
are configured (keep days from OPERATOR_OFFSITE_KEEP)."""
import base64, io, json, os, zipfile
import pytest
from fastapi.testclient import TestClient
from operator_ai import app as A, db, legal, office, tenancy
from tests.exec_fakes import tenant as _tenant, OWNER

OFFSITE = ("OPERATOR_OFFSITE_S3_ENDPOINT", "OPERATOR_OFFSITE_S3_BUCKET", "OPERATOR_OFFSITE_S3_ACCESS_KEY_ID", "OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY",
           "OPERATOR_OFFSITE_BACKUP_KEY", "OPERATOR_OFFSITE_KEEP", "OPERATOR_HOSTING_REGION")


@pytest.fixture
def c(monkeypatch):
    for k in OFFSITE: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    with db.use(db.DB): db.init()
    return TestClient(A.app)


def test_region_is_named_and_the_vague_line_is_gone(c):
    for p in ("/privacy", "/data-deletion"):
        t = c.get(p).text
        assert "may be outside the UK" not in t, p
        assert "United States (Oregon)" in t, p
    assert "Your workspace data is stored on servers run by Render in the United States (Oregon)." in c.get("/privacy").text
    assert "UK International Data Transfer Addendum or the EU Standard Contractual Clauses" in c.get("/privacy").text


def test_region_can_be_overridden(c, monkeypatch):
    monkeypatch.setenv("OPERATOR_HOSTING_REGION", "the European Union (Frankfurt)")
    assert "Render in the European Union (Frankfurt)" in c.get("/privacy").text


def test_export_wording_matches_what_export_bytes_writes(c):
    t = c.get("/privacy").text
    assert legal.EXPORT_TEXT in t and legal.EXPORT_TEXT in c.get("/data-deletion").text
    with tenancy.use(_tenant()):
        db.x("INSERT OR REPLACE INTO settings(k, v) VALUES(?, ?)", ("meta_ads_token", json.dumps("tok-SECRET-123456")))
        name, data = office.export_bytes({**OWNER, "role": "owner"})
    z = zipfile.ZipFile(io.BytesIO(data)); names = z.namelist()
    assert "manifest.json" in names and any(n.startswith("tables/") and n.endswith(".json") for n in names)
    for part in legal.EXPORT_PARTS:   # every part the wording names is a folder or file the export really writes
        assert part in ("tables", "manifest.json", "agent_memory", "notifications", "schedules", "playbooks", "sites"), part
    blob = b"".join(z.read(n) for n in names).decode("utf-8", "replace")
    assert "tok-SECRET-123456" not in blob
    for key in ('"password"', '"pw_hash"', '"token"', '"session"'):
        assert key not in blob.lower(), key


def test_backup_sentence_only_when_offsite_backups_are_configured(c, monkeypatch):
    assert "Encrypted backups are kept" not in c.get("/privacy").text
    for k, v in (("OPERATOR_OFFSITE_S3_ENDPOINT", "https://x.r2.cloudflarestorage.com"), ("OPERATOR_OFFSITE_S3_BUCKET", "b"),
                 ("OPERATOR_OFFSITE_S3_ACCESS_KEY_ID", "k"), ("OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY", "s"), ("OPERATOR_OFFSITE_BACKUP_KEY", base64.b64encode(b"k" * 32).decode()),
                 ("OPERATOR_OFFSITE_KEEP", "21")):
        monkeypatch.setenv(k, v)
    for p in ("/privacy", "/data-deletion"):
        t = c.get(p).text
        assert "Encrypted backups are kept for up to 21 days and then overwritten" in t, p
        assert "within 30 days" in t, p
    t = c.get("/privacy").text
    assert "6 years" in t and "deletes its stored token immediately" in t
