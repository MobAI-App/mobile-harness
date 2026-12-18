"""Thin HTTP client for MobAI's /dsl/execute.

Single transport: every primitive in helpers.py compiles to a 1-step DSL script
posted to /devices/{id}/dsl/execute. `execute([steps])` is the raw escape hatch
for batched flows; `execute_one(step)` is what primitives use.
"""
import os
import re
import sys
from typing import Any, Optional

import httpx

_client: Optional[httpx.Client] = None
_default_device: Optional[str] = None
# The lease this process sends as X-Lease-Token: $MOBAI_LEASE, or the one
# claimed on a CLAIM_REQUIRED answer. One token holds every device the agent
# claims. Each `mobile-harness -c` is a new process, so the agent keeps the
# printed lease and passes it next time.
_lease: Optional[str] = None
_device_path = re.compile(r"^/devices/([^/?]+)/")


def _http() -> httpx.Client:
    """Return the shared httpx client. Reads MOBAI_URL / MOBAI_TIMEOUT lazily
    so that .env files loaded by helpers._load_env() (which runs after this
    module imports) take effect on first use."""
    global _client
    if _client is None:
        base = os.environ.get("MOBAI_URL", "http://127.0.0.1:8686/api/v1")
        timeout = float(os.environ.get("MOBAI_TIMEOUT", "60.0"))
        _client = httpx.Client(base_url=base, timeout=timeout)
    return _client


def _is_json(resp: httpx.Response) -> bool:
    return resp.headers.get("content-type", "").startswith("application/json")


def _lease_token() -> Optional[str]:
    global _lease
    if _lease is None:
        _lease = os.environ.get("MOBAI_LEASE", "").strip() or None
    return _lease


def _claim_required(r: httpx.Response) -> bool:
    if r.status_code != 409 or not _is_json(r):
        return False
    body = r.json()
    return isinstance(body, dict) and body.get("code") == "CLAIM_REQUIRED"


def _send(method: str, path: str, **kw) -> httpx.Response:
    """One request with the lease. MobAI with "require device claim" on (the
    default) refuses a device call without the device's lease: with no lease
    yet, the device is claimed, the lease printed for the agent to keep, and
    the call made again."""
    global _lease
    lease = _lease_token()
    headers = {"X-Lease-Token": lease} if lease else {}
    r = _http().request(method, path, headers=headers, **kw)
    m = _device_path.match(path)
    # With "require device claim" off nothing answers CLAIM_REQUIRED, and
    # nothing is claimed. With a lease it means the lease does not hold this
    # device: another device's, or it ended (idle timeout, release) and
    # nobody holds the device. The claim goes under the same token (MobAI
    # uses clientId as the token), so one lease holds every device the agent
    # drives and the agent keeps passing the one it has.
    if not m or not _claim_required(r):
        return r
    body = {"device": m.group(1), "holder": "mobile-harness"}
    if lease:
        body["clientId"] = lease
    owner = os.environ.get("MOBAI_CLAIM_OWNER", "").strip()
    if owner:
        body["owner"] = owner
    c = _http().post("/devices/claim", json=body)
    _check(c)
    _lease = c.json()["leaseToken"]
    if _lease == lease:
        what = (f"Claimed {m.group(1)} under your lease: this host requires device claims. "
                f"Keep passing it on later mobile-harness calls:")
    else:
        what = (f"Claimed {m.group(1)}: this host requires device claims. Pass the lease to your "
                f"next mobile-harness calls, or they are refused:")
    print(
        f"{what}\n  MOBAI_LEASE={_lease}\n"
        f"Release it when you are done: mobai_post('/devices/release', leaseToken='{_lease}')",
        file=sys.stderr,
    )
    return _http().request(method, path, headers={"X-Lease-Token": _lease}, **kw)


def _check(r: httpx.Response) -> None:
    """raise_for_status, with MobAI's own message: a refused device call says
    who holds the device or how to claim it."""
    if r.is_success:
        return
    detail = ""
    if _is_json(r):
        body = r.json()
        if isinstance(body, dict) and body.get("error"):
            detail = f": {body.get('code') + ': ' if body.get('code') else ''}{body['error']}"
    raise httpx.HTTPStatusError(f"{r.status_code} {r.reason_phrase} for {r.request.url}{detail}", request=r.request, response=r)


def _get(path: str, **params) -> Any:
    r = _send("GET", path, params={k: v for k, v in params.items() if v is not None})
    _check(r)
    return r.json() if _is_json(r) else r.content


def _post(path: str, body: dict) -> Any:
    r = _send("POST", path, json=body)
    _check(r)
    if not r.text:
        return None
    return r.json() if _is_json(r) else r.content


# ---- raw HTTP escape hatches ----
def mobai_get(path: str, **params) -> Any:
    """Raw MobAI GET. mobai_get('/devices')."""
    return _get(path, **params)


def mobai_post(path: str, **body) -> Any:
    """Raw MobAI POST. mobai_post('/devices/X/dsl/execute', steps=[...])."""
    return _post(path, body)


# ---- device discovery ----
def list_devices() -> list[dict]:
    return _get("/devices")


def get_device(device_id: str) -> dict:
    return _get(f"/devices/{device_id}")


def health() -> dict:
    return _get("/health")


# ---- default device ----
def set_default_device(device_id: str) -> None:
    """Pin the device id every primitive defaults to."""
    global _default_device
    _default_device = device_id
    os.environ["MOBAI_DEVICE"] = device_id


def default_device() -> str:
    """Resolve the device id for primitives.

    Order: MOBAI_DEVICE env var → set_default_device() value → the only
    connected device. Errors if zero or multiple devices are connected and
    nothing has been pinned.
    """
    global _default_device
    env = os.environ.get("MOBAI_DEVICE")
    if env: return env
    if _default_device: return _default_device
    devs = list_devices()
    if not devs:
        raise RuntimeError("no devices connected - see install.md")
    if len(devs) > 1:
        ids = ", ".join(d.get("id", "?") for d in devs)
        raise RuntimeError(f"multiple devices ({ids}); set MOBAI_DEVICE or call set_default_device(id)")
    _default_device = devs[0]["id"]
    return _default_device


def _d(device_id: Optional[str]) -> str:
    return device_id or default_device()


# ---- DSL execute ----
def execute(steps: list[dict], *, on_fail: Optional[dict] = None, params: Optional[dict] = None, device_id: Optional[str] = None) -> dict:
    """Run a multi-step DSL script. Returns MobAI's full response.

    Use directly when batching multiple steps in one HTTP call.
    primitives in helpers.py wrap this with a single step via execute_one().
    """
    body: dict = {"version": "0.2", "steps": steps}
    if on_fail: body["on_fail"] = on_fail
    if params: body["params"] = params
    return _post(f"/devices/{_d(device_id)}/dsl/execute", body)


class StepFailed(RuntimeError):
    """Raised when a single DSL step reports failure.

    Carries the full StepResult dict on `.step_result` so callers can introspect
    error.code, error.candidates, debug.ui_tree, and debug.screenshot for
    self-healing without a second observe.
    """
    def __init__(self, step_result: dict):
        self.step_result = step_result
        err = step_result.get("error") or {}
        code = err.get("code") or ""
        msg = err.get("message") or "step failed"
        super().__init__(f"[{code}] {msg}" if code else msg)


def execute_one(step: dict, *, device_id: Optional[str] = None) -> Any:
    """Run a single step and unwrap to that step's `result` field.

    Raises StepFailed if MobAI reports the step failed; the exception carries
    the full StepResult (including debug.ui_tree / debug.screenshot).
    Raises RuntimeError on top-level execution failures (success=False with no
    failed step in step_results - e.g. device disconnected mid-flight).
    Returns None for actions whose result is empty (e.g. press_key, navigate).
    """
    r = execute([step], device_id=device_id)
    if isinstance(r, dict) and r.get("success") is False:
        for s in (r.get("step_results") or []):
            if s.get("success") is False or s.get("error"):
                raise StepFailed(s)
        raise RuntimeError(f"DSL execute failed at top level: {r}")
    step_results = r.get("step_results") if isinstance(r, dict) else None
    if not step_results:
        return r
    s = step_results[-1]
    if s.get("success") is False or s.get("error"):
        raise StepFailed(s)
    return s.get("result")


# ---- app management ----
def install_app(path: str, *, resign: bool = False, apple_id: Optional[str] = None, password: Optional[str] = None, device_id: Optional[str] = None) -> dict:
    body: dict = {"path": path}
    if resign: body["resign"] = True
    if apple_id: body["appleId"] = apple_id
    if password: body["password"] = password
    return _post(f"/devices/{_d(device_id)}/install-app", body)
