from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy import UniqueConstraint

from backend.app.models.governance import AuditChecklistItem


def test_risk_register_crud_matrix_sort_and_filter(
    client: TestClient, operator_headers: dict, viewer_headers: dict
):
    # Create two risks
    r1 = client.post(
        "/api/v1/governance/risks",
        json={
            "title": "Beta Supplier Single-Source Exposure",
            "description": "Single supplier dependency",
            "likelihood": 4,
            "impact": 5,
            "mitigation_strategy": "Qualify backup vendor",
            "risk_owner": "Alice",
            "status": "identified",
            "associated_workflow_type": "procurement_justification",
        },
        headers=operator_headers,
    )
    assert r1.status_code == 201
    assert r1.json()["score"] == 20
    assert r1.json()["risk_level"] == "critical"

    r2 = client.post(
        "/api/v1/governance/risks",
        json={
            "title": "Alpha Token Expiry Misconfiguration",
            "description": "Short token ttl check",
            "likelihood": 2,
            "impact": 2,
            "mitigation_strategy": "Add automated alert",
            "risk_owner": "Zed",
            "status": "mitigating",
            "associated_workflow_type": "vendor_onboarding",
        },
        headers=operator_headers,
    )
    assert r2.status_code == 201
    assert r2.json()["score"] == 4

    # Invalid likelihood (>5) rejected
    bad = client.post(
        "/api/v1/governance/risks",
        json={
            "title": "Invalid",
            "description": "Invalid",
            "likelihood": 6,
            "impact": 3,
            "mitigation_strategy": "None",
            "risk_owner": "Owner",
        },
        headers=operator_headers,
    )
    assert bad.status_code == 422

    # Sort by title asc and filter by status
    sorted_resp = client.get(
        "/api/v1/governance/risks?sort_by=title&order=asc",
        headers=viewer_headers,
    )
    assert sorted_resp.status_code == 200
    titles = [item["title"] for item in sorted_resp.json()]
    assert titles == [
        "Alpha Token Expiry Misconfiguration",
        "Beta Supplier Single-Source Exposure",
    ]

    filtered_resp = client.get(
        "/api/v1/governance/risks?status=mitigating",
        headers=viewer_headers,
    )
    assert len(filtered_resp.json()) == 1
    assert filtered_resp.json()[0]["title"] == "Alpha Token Expiry Misconfiguration"

    # 5x5 matrix has 25 cells
    matrix = client.get("/api/v1/governance/risks/matrix", headers=viewer_headers)
    assert matrix.status_code == 200
    assert len(matrix.json()["grid"]) == 25

    # Update & delete
    upd = client.put(
        f"/api/v1/governance/risks/{r2.json()['id']}",
        json={"likelihood": 3, "impact": 4, "status": "resolved"},
        headers=operator_headers,
    )
    assert upd.status_code == 200
    assert upd.json()["score"] == 12
    assert upd.json()["status"] == "resolved"

    assert (
        client.delete(
            f"/api/v1/governance/risks/{r2.json()['id']}",
            headers=operator_headers,
        ).status_code
        == 204
    )


def test_vendor_evaluation_weights_sum_100_and_completed_only_summary(
    client: TestClient, operator_headers: dict, viewer_headers: dict
):
    # Invalid weights sum (!= 100) rejected by Pydantic model_validator -> 422
    invalid = client.post(
        "/api/v1/governance/vendor-evaluations",
        json={
            "session_id": "sess-001",
            "vendor_name": "Bad Weights Vendor",
            "scores": {
                "compliance": 80,
                "cost_competitiveness": 80,
                "technical_capability": 80,
                "reliability": 80,
            },
            "weights": {
                "compliance": 40,
                "cost_competitiveness": 40,
                "technical_capability": 40,
                "reliability": 10,
            },
            "completed": True,
        },
        headers=operator_headers,
    )
    assert invalid.status_code == 422

    # Incomplete evaluation in session
    draft = client.post(
        "/api/v1/governance/vendor-evaluations",
        json={
            "session_id": "sess-001",
            "vendor_name": "Draft Incomplete Vendor",
            "scores": {
                "compliance": 99,
                "cost_competitiveness": 99,
                "technical_capability": 99,
                "reliability": 99,
            },
            "recommendation": "Still evaluating",
            "completed": False,
        },
        headers=operator_headers,
    )
    assert draft.status_code == 201

    # Summary with only incomplete evaluations -> 404
    empty_summary = client.get(
        "/api/v1/governance/vendor-evaluations/session/sess-001/summary",
        headers=viewer_headers,
    )
    assert empty_summary.status_code == 404

    # Completed evaluations are included and ranked descending
    v1 = client.post(
        "/api/v1/governance/vendor-evaluations",
        json={
            "session_id": "sess-001",
            "vendor_name": "Vendor Low",
            "scores": {
                "compliance": 60,
                "cost_competitiveness": 60,
                "technical_capability": 60,
                "reliability": 60,
            },
            "recommendation": "Secondary option",
            "completed": True,
        },
        headers=operator_headers,
    )
    assert v1.status_code == 201

    v2 = client.post(
        "/api/v1/governance/vendor-evaluations",
        json={
            "session_id": "sess-001",
            "vendor_name": "Vendor High",
            "scores": {
                "compliance": 92,
                "cost_competitiveness": 88,
                "technical_capability": 90,
                "reliability": 90,
            },
            "recommendation": "Recommended primary vendor",
            "completed": True,
        },
        headers=operator_headers,
    )
    assert v2.status_code == 201

    summary = client.get(
        "/api/v1/governance/vendor-evaluations/session/sess-001/summary",
        headers=viewer_headers,
    )
    assert summary.status_code == 200
    body = summary.json()
    assert body["evaluations_count"] == 2
    assert [r["vendor_name"] for r in body["rankings"]] == ["Vendor High", "Vendor Low"]


def test_audit_checklist_sequential_unique_order_and_status_alias(
    client: TestClient, operator_headers: dict, viewer_headers: dict
):
    # Verify UniqueConstraint exists on AuditChecklistItem
    constraints = [
        c for c in AuditChecklistItem.__table__.constraints if isinstance(c, UniqueConstraint)
    ]
    assert any(c.name == "uq_checklist_item_order" for c in constraints)

    # Duplicate item order rejected
    dup_resp = client.post(
        "/api/v1/governance/audit-checklists",
        json={
            "template_name": "Dup Order Test",
            "items": [
                {
                    "order": 1,
                    "description": "Step 1",
                    "required_evidence_type": "PDF",
                    "assignee": "QA",
                    "is_sequential": True,
                },
                {
                    "order": 1,
                    "description": "Step 1b",
                    "required_evidence_type": "PDF",
                    "assignee": "QA",
                    "is_sequential": True,
                },
            ],
        },
        headers=operator_headers,
    )
    assert dup_resp.status_code == 422

    # Valid checklist
    created = client.post(
        "/api/v1/governance/audit-checklists",
        json={
            "template_name": "SOC2 Vendor Onboarding",
            "workflow_instance_id": "wf-123",
            "items": [
                {
                    "order": 1,
                    "description": "Collect certificate",
                    "required_evidence_type": "PDF",
                    "assignee": "Compliance",
                    "is_sequential": True,
                },
                {
                    "order": 2,
                    "description": "Final sign-off",
                    "required_evidence_type": "Approval ID",
                    "assignee": "Lead",
                    "is_sequential": True,
                },
            ],
        },
        headers=operator_headers,
    )
    assert created.status_code == 201
    chk = created.json()
    chk_id = chk["id"]
    item1_id = chk["items"][0]["id"]
    item2_id = chk["items"][1]["id"]

    # Attempting step 2 before step 1 fails
    out_of_order = client.post(
        f"/api/v1/governance/audit-checklists/{chk_id}/items/{item2_id}/complete",
        json={"evidence_attachment": "approval-99"},
        headers=operator_headers,
    )
    assert out_of_order.status_code == 400

    # Fabricated placeholder evidence rejected
    fake_ev = client.post(
        f"/api/v1/governance/audit-checklists/{chk_id}/items/{item1_id}/complete",
        json={"evidence_attachment": "evidence-hash-auto-generated"},
        headers=operator_headers,
    )
    assert fake_ev.status_code == 422

    # Complete step 1 -> 50%, in_progress
    c1 = client.post(
        f"/api/v1/governance/audit-checklists/{chk_id}/items/{item1_id}/complete",
        json={"evidence_attachment": "https://vault.local/soc2-cert.pdf"},
        headers=operator_headers,
    )
    assert c1.status_code == 200
    assert c1.json()["completion_percentage"] == 50
    assert c1.json()["status"] == "in_progress"

    # Complete step 2 -> 100%, completed
    c2 = client.post(
        f"/api/v1/governance/audit-checklists/{chk_id}/items/{item2_id}/complete",
        json={"evidence_attachment": "signoff-ticket-42"},
        headers=operator_headers,
    )
    assert c2.status_code == 200
    assert c2.json()["completion_percentage"] == 100
    assert c2.json()["status"] == "completed"

    # Filter via ?status=completed alias
    completed_list = client.get(
        "/api/v1/governance/audit-checklists?status=completed",
        headers=viewer_headers,
    )
    assert completed_list.status_code == 200
    assert len(completed_list.json()) == 1
    assert completed_list.json()[0]["id"] == chk_id
