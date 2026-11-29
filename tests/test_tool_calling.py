import json
from types import SimpleNamespace
import app.tool_calling as calling


def test_readonly_allowlist():
    assert "runbook" in calling.dispatch_readonly_tool("lookup_runbook", {"topic":"database"})
    assert "error" in calling.dispatch_readonly_tool("delete_ticket", {"topic":"database"})
    assert "error" in calling.dispatch_readonly_tool("lookup_logs", {"topic":"../etc/passwd"})
    assert "error" in calling.dispatch_readonly_tool("lookup_runbook", {"topic":"database", "tenant_id":"other"})


def test_optional_function_call_roundtrip_without_network(monkeypatch):
    import sys, types
    calls=[]
    class FakeItem:
        type = "function_call"
        call_id = "call-01"
        name = "lookup_runbook"
        arguments = '{"topic": "database"}'
        def model_dump(self, exclude_none=True):
            return {"type":"function_call", "call_id":self.call_id, "name":self.name, "arguments":self.arguments}
    class FakeResponses:
        def create(self, **kwargs):
            calls.append(kwargs)
            if len(calls) == 1:
                return SimpleNamespace(output=[FakeItem()], output_text="")
            assert kwargs["input"][-1]["type"] == "function_call_output"
            content=json.loads(kwargs["input"][-1]["output"])
            assert "runbook" in content
            return SimpleNamespace(output=[], output_text="Recommend investigating DB connections. Confirm with on-call.")
    fake_openai = types.ModuleType("openai")
    fake_openai.OpenAI = lambda **kwargs: SimpleNamespace(responses=FakeResponses())
    monkeypatch.setitem(sys.modules, "openai", fake_openai)
    monkeypatch.setattr(calling, "get_settings", lambda: SimpleNamespace(openai_api_key="fake", openai_model="fake-model"))
    assert "DB connections" in calling.plan_with_tools("Database outage", "Database API timeouts", [])
    assert len(calls) == 2