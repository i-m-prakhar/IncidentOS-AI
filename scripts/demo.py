import json
import os

from urllib.request import Request, urlopen

ROOT = os.environ.get("BASE_URL", "http://127.0.0.1:8000")
HEADERS = {"Content-Type": "application/json", 
           "X-API-Key": os.environ.get("DEMO_API_KEY", "local-dev-key"), "X-Tenant-ID": "prakhar"}



def call(path, payload=None, method="POST"):
    request = Request(ROOT + path, data=json.dumps(payload).encode() if payload is not None else None,
                      method=method, headers=HEADERS)
    with urlopen(request, timeout=30) as response:
        body = json.loads(response.read())
        print(path, json.dumps(body, indent=2)[:1500])
        return body


def main():
    ticket = call("/tickets", {"title": "Database outage affecting checkout", "description": "Checkout API is down with database timeout errors for customers."})
    run = call("/workflows", {"ticket_id": ticket["id"]})
    assert call(f"/tickets/{ticket['id']}", method="GET")["status"] == "open"
    call(f"/workflows/{run['id']}/decision", {"approved": True, "reviewer": "demo-reviewer"})
    call(f"/tickets/{ticket['id']}", method="GET")
    call(f"/workflows/{run['id']}/audit", method="GET")

if __name__ == "__main__":
    main()