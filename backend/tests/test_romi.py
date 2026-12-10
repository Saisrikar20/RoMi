from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from app.agent.a2ui_protocol import build_answer_surface
from app.db.database import init_db
from app.main import app
from app.rag.ocr import validate_file_for_ingestion


@pytest.fixture(scope="module")
def client():
    init_db()
    with TestClient(app) as c:
        yield c


def test_health(client):
    res = client.get("/api/health")
    assert res.status_code == 200
    assert res.json()["agent"] == "RoMi"


def test_auth_required(client):
    res = client.get("/api/documents")
    assert res.status_code == 401


def test_a2ui_surface_structure():
    msgs = build_answer_surface(
        surface_id="s1",
        answer_text="Torque is 45 Nm.",
        citations=[{"chunk_id": "c1", "title": "SOP-1", "version_label": "1.0", "page_number": 2}],
    )
    assert len(msgs) == 3
    assert "surfaceUpdate" in msgs[0]
    assert "dataModelUpdate" in msgs[1]
    assert "beginRendering" in msgs[2]


def test_ingestion_rejections(tmp_path: Path):
    empty = tmp_path / "empty.pdf"
    empty.write_bytes(b"")
    with pytest.raises(ValueError, match="empty"):
        validate_file_for_ingestion(empty, max_bytes=1024 * 1024)

    macro = tmp_path / "bad.xlsm"
    macro.write_bytes(b"dummy")
    with pytest.raises(ValueError, match="macro-enabled"):
        validate_file_for_ingestion(macro, max_bytes=1024 * 1024)

    unsupported = tmp_path / "bad.exe"
    unsupported.write_bytes(b"dummy")
    with pytest.raises(ValueError, match="unsupported"):
        validate_file_for_ingestion(unsupported, max_bytes=1024 * 1024)
