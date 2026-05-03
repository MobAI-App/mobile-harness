"""Thin HTTP client for MobAI's /dsl/execute.

Single transport: every primitive in helpers.py compiles to a 1-step DSL script
posted to /devices/{id}/dsl/execute. `execute([steps])` is the raw escape hatch
for batched flows; `execute_one(step)` is what primitives use.
"""
import os
from typing import Any, Optional

import httpx

_client: Optional[httpx.Client] = None
_default_device: Optional[str] = None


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


def _get(path: str, **params) -> Any:
    r = _http().get(path, params={k: v for k, v in params.items() if v is not None})
    r.raise_for_status()
    return r.json() if _is_json(r) else r.content


def _post(path: str, body: dict) -> Any:
    r = _http().post(path, json=body)
    r.raise_for_status()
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
