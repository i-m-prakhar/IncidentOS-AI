def make_ticket(c, h, title="Database outage", description="Customers experience database timeouts and the API is down"):
    r = c.post("/tickets", json={"title": title, "description": description}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_full_approve_flow(client, headers):
    ticket_id = make_ticket(client, headers)
    r = client.post("/workflows", json={"ticket_id": ticket_id}, headers=headers)
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["stage"] == "awaiting_approval" and run["severity"] == "high"
    assert client.get(f"/tickets/{ticket_id}", headers=headers).json()["status"] == "open"
    decided = client.post(f"/workflows/{run['id']}/decision", headers=headers,
                          json={"approved": True, "reviewer": "team-lead"})
    assert decided.status_code == 200 and decided.json()["stage"] == "applied"
    ticket = client.get(f"/tickets/{ticket_id}", headers=headers).json()
    assert ticket["status"] == "investigating" and ticket["priority"] == "P1"
    assert client.post(f"/workflows/{run['id']}/decision", headers=headers,
                       json={"approved": True, "reviewer": "team-lead"}).status_code == 409
    assert len(client.get(f"/workflows/{run['id']}/audit", headers=headers).json()) == 3


def test_reject_and_tenant_isolation(client, headers):
    ticket_id = make_ticket(client, headers)
    tenant_b = {**headers, "X-Tenant-ID": "other"}
    assert client.get(f"/tickets/{ticket_id}", headers=tenant_b).status_code == 404
    run = client.post("/workflows", json={"ticket_id": ticket_id}, headers=headers).json()
    assert client.get(f"/workflows/{run['id']}", headers=tenant_b).status_code == 404
    assert client.post(f"/workflows/{run['id']}/decision", headers=headers,
                       json={"approved": False, "reviewer": "team-lead"}).json()["stage"] == "rejected"
    assert client.get(f"/tickets/{ticket_id}", headers=headers).json()["status"] == "open"


def test_requires_api_key(client, headers):
    assert client.post("/tickets", json={"title":"Testing title","description":"A sufficiently lengthy description"}).status_code == 401
    assert client.get("/health").status_code == 200


def test_not_found(client, headers):
    assert client.post("/workflows", json={"ticket_id": 999}, headers=headers).status_code == 404