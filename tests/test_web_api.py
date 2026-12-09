"""Web 适配层接口测试（TestClient，全部离线）。"""

from __future__ import annotations

import hashlib
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from freight_bill.config import PROJECT_ROOT
from freight_bill.web import service
from freight_bill.web.app import app

LEDGER = PROJECT_ROOT / "data" / "ledger" / "existing_bills.json"


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(service, "WEB_OUTPUT_DIR", tmp_path / "web")
    return TestClient(app)


def _wait(client: TestClient, job_id: str, timeout: float = 90.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        payload = client.get(f"/api/runs/{job_id}").json()
        if payload["status"] in {"succeeded", "failed"}:
            return payload
        time.sleep(0.2)
    raise AssertionError(f"任务超时：{job_id}")


def _run_sample(client: TestClient, key: str) -> dict:
    resp = client.post("/api/runs", data={"engine": "offline", "sample": key})
    assert resp.status_code == 200, resp.text
    job_id = resp.json()["job_id"]
    status = _wait(client, job_id)
    assert status["status"] == "succeeded", status
    return status


def _records(client: TestClient, job_id: str) -> dict:
    resp = client.get(f"/api/runs/{job_id}/records")
    assert resp.status_code == 200
    return resp.json()


def test_samples_exposes_four(client: TestClient) -> None:
    data = client.get("/api/samples").json()
    keys = {s["key"] for s in data["samples"]}
    assert keys == {"pdf2", "pdf1", "image", "eml"}
    assert all(s["exists"] for s in data["samples"])


def test_offline_pdf2_records_and_checks(client: TestClient) -> None:
    status = _run_sample(client, "pdf2")
    assert status["summary"]["records"] == 3
    data = _records(client, status["job_id"])
    assert len(data["records"]) == 3
    for record in data["records"]:
        for key in (
            "operation",
            "document_info",
            "transaction_party",
            "charge_details",
            "financial_attributes",
            "audit_trail",
        ):
            assert key in record
        assert len(record["checks"]) == 4
        assert {c["key"] for c in record["checks"]} == {
            "amount",
            "match",
            "posting",
            "agent_confidence",
        }


def test_review_on_non_pending_is_conflict(client: TestClient) -> None:
    status = _run_sample(client, "pdf2")
    resp = client.post(
        f"/api/runs/{status['job_id']}/records/0/review",
        json={"decision": "approve", "reason": "x"},
    )
    assert resp.status_code == 409


def test_pending_approve_export_contains_human_review(client: TestClient) -> None:
    # eml 样例离线会产出一条 PENDING_REVIEW
    status = _run_sample(client, "eml")
    data = _records(client, status["job_id"])
    pending = [r for r in data["records"] if r["base_operation"] == "PENDING_REVIEW"]
    assert pending, "eml 应产出待复核记录"

    before = hashlib.sha256(LEDGER.read_bytes()).hexdigest()
    index = pending[0]["index"]
    resp = client.post(
        f"/api/runs/{status['job_id']}/records/{index}/review",
        json={"decision": "approve", "reason": "核对无误"},
    )
    assert resp.status_code == 200
    record = resp.json()["record"]
    assert record["operation"] in {"UPDATE", "CREATE"}
    assert record["audit_trail"]["human_review"]["decision"] == "approve"

    export = client.get(f"/api/runs/{status['job_id']}/export.json").json()
    assert isinstance(export, list)
    assert set(export[0].keys()) == set(service.EXPORT_KEYS)
    reviewed = next(r for r in export if r["audit_trail"].get("human_review"))
    assert reviewed["operation"] in {"UPDATE", "CREATE"}
    after = hashlib.sha256(LEDGER.read_bytes()).hexdigest()
    assert before == after, "原始台账必须只读"


def test_reject_requires_reason_and_keeps_pending(client: TestClient) -> None:
    status = _run_sample(client, "image")
    data = _records(client, status["job_id"])
    pending = [r for r in data["records"] if r["base_operation"] == "PENDING_REVIEW"]
    assert pending, "image 应产出待复核记录"
    index = pending[0]["index"]

    missing = client.post(
        f"/api/runs/{status['job_id']}/records/{index}/review",
        json={"decision": "reject", "reason": ""},
    )
    assert missing.status_code == 422

    ok = client.post(
        f"/api/runs/{status['job_id']}/records/{index}/review",
        json={"decision": "reject", "reason": "金额无法确认"},
    )
    assert ok.status_code == 200
    record = ok.json()["record"]
    assert record["operation"] == "PENDING_REVIEW"
    assert any("人工驳回" in w for w in record["audit_trail"]["warnings"])


def test_bad_requests(client: TestClient) -> None:
    assert client.post("/api/runs", data={"engine": "offline"}).status_code == 400
    assert (
        client.post("/api/runs", data={"engine": "nope", "sample": "pdf2"}).status_code == 400
    )
    resp = client.post(
        "/api/runs",
        data={"engine": "offline", "sample": "pdf2"},
        files={"files": ("x.pdf", b"%PDF-1.4", "application/pdf")},
    )
    assert resp.status_code == 400


def test_upload_pdf(client: TestClient) -> None:
    sample = Path(PROJECT_ROOT / "data" / "samples" / "PDF示例账单1.pdf").read_bytes()
    resp = client.post(
        "/api/runs",
        data={"engine": "offline"},
        files={"files": ("upload.pdf", sample, "application/pdf")},
    )
    assert resp.status_code == 200, resp.text
    status = _wait(client, resp.json()["job_id"])
    assert status["status"] == "succeeded"
    assert status["summary"]["records"] >= 1
