"""Stub the HTTP transport so unit tests don't need a running MobAI."""
import os
import sys

import pytest

# Skip workspace loading during test collection so a broken local skill
# doesn't fail tests unrelated to it.
os.environ.setdefault("MOBAI_SKIP_AGENT_WORKSPACE", "1")


@pytest.fixture
def harness(monkeypatch):
    """Yield a fresh helpers module with execute() / execute_one() patched.

    The fixture exposes `harness.calls` - a list of every dict POSTed via
    execute() - and `harness.next_response` for queuing the response.
    """
    # Force a fresh import so contextvars start clean.
    for name in list(sys.modules):
        if name.startswith("mobile_harness"):
            del sys.modules[name]

    from mobile_harness import client
    from mobile_harness import helpers

    calls: list = []
    queue: list = []

    def fake_execute(steps, on_fail=None, params=None, device_id=None):
        calls.append({"steps": list(steps), "on_fail": on_fail, "params": params})
        if queue:
            return queue.pop(0)
        return {
            "success": True,
            "step_results": [
                {"success": True, "step_index": i, "action": s.get("action"), "result": {}}
                for i, s in enumerate(steps)
            ],
        }

    monkeypatch.setattr(client, "execute", fake_execute)
    monkeypatch.setattr(helpers, "execute", fake_execute)
    monkeypatch.setattr(client, "default_device", lambda: "test-device")
    monkeypatch.setattr(helpers, "default_device", lambda: "test-device")

    class H:
        pass

    h = H()
    h.helpers = helpers
    h.client = client
    h.calls = calls
    h.queue = queue
    return h
