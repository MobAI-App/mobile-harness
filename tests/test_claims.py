"""Device claims: MobAI refuses device calls without the device's lease when
"require device claim" is on (the default). Each `mobile-harness -c` is a new
process, so the agent keeps the lease and passes it as $MOBAI_LEASE, like the
mobai CLI's --lease."""
import json
import sys

import httpx
import pytest


def _fresh_client(monkeypatch, handler, lease=None):
    for name in list(sys.modules):
        if name.startswith("mobile_harness"):
            del sys.modules[name]
    if lease is None:
        monkeypatch.delenv("MOBAI_LEASE", raising=False)
    else:
        monkeypatch.setenv("MOBAI_LEASE", lease)
    monkeypatch.delenv("MOBAI_CLAIM_OWNER", raising=False)
    from mobile_harness import client

    client._client = httpx.Client(base_url="http://mobai.test/api/v1", transport=httpx.MockTransport(handler))
    return client


def _claim_required():
    return httpx.Response(409, json={"error": "device must be claimed first", "code": "CLAIM_REQUIRED"})


def test_sends_the_lease_from_the_environment(monkeypatch):
    seen = []

    def handler(req):
        seen.append(req.headers.get("X-Lease-Token"))
        return httpx.Response(200, json={"success": True, "step_results": []})

    client = _fresh_client(monkeypatch, handler, lease="tok-1")
    client.execute([{"action": "observe"}], device_id="dev1")
    assert seen == ["tok-1"]


def test_claims_on_claim_required_and_prints_the_lease(monkeypatch, capsys):
    requests = []

    def handler(req):
        requests.append((req.url.path, req.headers.get("X-Lease-Token"), req.content))
        if req.url.path == "/api/v1/devices/claim":
            return httpx.Response(200, json={"leaseToken": "new-tok", "deviceId": "dev1"})
        if req.headers.get("X-Lease-Token") == "new-tok":
            return httpx.Response(200, json={"success": True, "step_results": []})
        return _claim_required()

    client = _fresh_client(monkeypatch, handler)
    client.execute([{"action": "observe"}], device_id="dev1")

    paths = [p for p, _, _ in requests]
    assert paths == ["/api/v1/devices/dev1/dsl/execute", "/api/v1/devices/claim", "/api/v1/devices/dev1/dsl/execute"]
    claim = json.loads(requests[1][2])
    assert claim["device"] == "dev1" and claim["holder"] == "mobile-harness"
    err = capsys.readouterr().err
    assert "MOBAI_LEASE=new-tok" in err


def test_an_ended_lease_is_claimed_again(monkeypatch, capsys):
    # CLAIM_REQUIRED with a lease: the lease ended (idle timeout, release)
    # and nobody holds the device, else the answer is DEVICE_IN_USE.
    paths = []

    def handler(req):
        paths.append(req.url.path)
        if req.url.path == "/api/v1/devices/claim":
            return httpx.Response(200, json={"leaseToken": "new-tok", "deviceId": "dev1"})
        if req.headers.get("X-Lease-Token") == "new-tok":
            return httpx.Response(200, json={"success": True, "step_results": []})
        return _claim_required()

    client = _fresh_client(monkeypatch, handler, lease="stale")
    client.execute([{"action": "observe"}], device_id="dev1")
    assert paths == ["/api/v1/devices/dev1/dsl/execute", "/api/v1/devices/claim", "/api/v1/devices/dev1/dsl/execute"]
    assert "MOBAI_LEASE=new-tok" in capsys.readouterr().err


def test_a_device_someone_else_holds_names_the_holder(monkeypatch):
    def handler(req):
        if req.url.path == "/api/v1/devices/claim":
            return httpx.Response(409, json={"error": "device is in use by Claude Code (a21a)", "code": "DEVICE_IN_USE"})
        return _claim_required()

    client = _fresh_client(monkeypatch, handler)
    with pytest.raises(httpx.HTTPStatusError, match="in use by Claude Code"):
        client.execute([{"action": "observe"}], device_id="dev1")
