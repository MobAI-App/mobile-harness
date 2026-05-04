"""Mobile control via MobAI DSL.

Two modes:
- **Immediate** (outside `run(...)`): each primitive posts a 1-step DSL script
  and returns the unwrapped action result. Use for exploration / REPL-style.
- **Batched** (inside `run(thunk)`): each primitive returns a step dict and
  collects into one DSL script that posts as a single HTTP call when run()
  exits. Use for known deterministic flows - leverages MobAI's explore mode
  (intermediate observes are skipped).

Composing in Python is the loop. Files in agent-workspace/agent_helpers.py and
agent-workspace/domain-skills/<app>/ hold reusable patterns the agent has
filed. See SKILL.md.

Drop to client.execute([steps]) for the raw-dicts escape hatch.
"""
import contextlib
import contextvars
import importlib.util
import os
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional, Union

from .client import (
    execute, StepFailed,
    list_devices, get_device, health,
    set_default_device, default_device,
    install_app, mobai_get, mobai_post,
)
from .client import execute_one as _execute_one
from .predicates import Predicate, Near

CORE_DIR = Path(__file__).resolve().parent
REPO_ROOT = CORE_DIR.parent.parent
AGENT_WORKSPACE = Path(os.environ.get("MOBAI_AGENT_WORKSPACE", REPO_ROOT / "agent-workspace")).expanduser()


def _load_env():
    for p in [REPO_ROOT / ".env", AGENT_WORKSPACE / ".env"]:
        if not p.exists(): continue
        for line in p.read_text().splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line: continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


_load_env()


PredLike = Union[Predicate, dict]


def _pred(p: Optional[PredLike]) -> Optional[dict]:
    if p is None: return None
    if isinstance(p, Predicate): return p.to_dict()
    return p


# ---- batched-mode + web-context plumbing ----
_batch: contextvars.ContextVar[Optional[list]] = contextvars.ContextVar("_mobai_batch", default=None)
_web: contextvars.ContextVar[bool] = contextvars.ContextVar("_mobai_web", default=False)


def _current_context() -> str:
    return "web" if _web.get() else "native"


def _emit(step: dict, *, device_id: Optional[str] = None) -> Any:
    """Inside run() → append to the batch and return the step dict.
    Outside run() → post the 1-step script immediately, return the unwrapped result.

    Sets `context` on the step from the active web_context() block when not
    already set - so `with web_context(): tap(...)` routes to the webview.
    """
    if _web.get():
        step.setdefault("context", "web")
    buf = _batch.get()
    if buf is not None:
        buf.append(step)
        return step
    return _execute_one(step, device_id=device_id)


def in_batch() -> bool:
    """True when called inside a run(thunk) context."""
    return _batch.get() is not None


def in_web() -> bool:
    """True when called inside a web_context() block."""
    return _web.get()


@contextlib.contextmanager
def web_context():
    """Route primitive calls inside the block to the active webview.

    Requires a prior select_web_context() in the same flow. Predicates inside
    the block use css_selector / xpath; native primitives (open_app, navigate
    target=, screenshot) still work - only the `context` field on emitted DSL
    steps changes.

        select_web_context(url_contains="example.com")
        with web_context():
            tap(Predicate(css_selector="button.submit"))
            type_text("hello", predicate=Predicate(css_selector="input#email"))
    """
    token = _web.set(True)
    try:
        yield
    finally:
        _web.reset(token)


def run(thunk: Optional[Callable[[], Any]] = None, *, steps: Optional[list] = None, on_fail: Optional[dict] = None, device_id: Optional[str] = None) -> dict:
    """Execute a batch of primitives as one DSL script (one HTTP call).

    Two forms:
        run(lambda: (tap(...), type_text(...), observe(...)))
        run(thunk_function)
        run(steps=[step_dict, ...])   # raw dicts escape hatch

    Returns the full ExecutionResult dict (success, step_results, total_time_ms,
    metadata, ...). Raises StepFailed on the first failed step; the exception
    carries the StepResult including debug.ui_tree and debug.screenshot.
    Raises RuntimeError on top-level failures with no failed step (e.g. device
    disconnected mid-flight).

    Inside the thunk, primitives return step dicts instead of results - do not
    branch on their return values. Use observe() at the end of the batch and
    read step_results[-1].result.observations.<context> after run() returns,
    or use if_exists() for screen-state branches inside the script.
    """
    if (thunk is None) == (steps is None):
        raise ValueError("run() needs exactly one of thunk or steps=")
    if steps is None:
        steps = []
        token = _batch.set(steps)
        try:
            thunk()
        finally:
            _batch.reset(token)
    result = execute(steps, on_fail=on_fail, device_id=device_id)
    if isinstance(result, dict) and result.get("success") is False:
        for s in result.get("step_results") or []:
            if s.get("success") is False or s.get("error"):
                raise StepFailed(s)
        raise RuntimeError(f"DSL execute failed at top level: {result}")
    return result


def steps_of(thunk: Callable[[], Any]) -> list[dict]:
    """Collect step dicts from a thunk without executing. Use for if_exists then/else.

        run(lambda: (
            tap(...),
            if_exists(Predicate(text="Allow"),
                      then=steps_of(lambda: tap(Predicate(text="Allow")))),
            observe(...),
        ))
    """
    collected: list[dict] = []
    token = _batch.set(collected)
    try:
        thunk()
    finally:
        _batch.reset(token)
    return collected


# ---- app lifecycle ----
def open_app(bundle_id: str, *, fresh: bool = False, debug: bool = False, device_id: Optional[str] = None):
    """Launch app by bundle id.

    fresh=True kills any existing instance first so the app starts at its root
    state - use this for deterministic flows. iOS preserves the last-visited
    pane across plain open_app activations (Settings remembers where you left
    it, App Store remembers your last tab); fresh=True is the antidote.

    debug=True ONLY for debug-built apps that need lldb attached (Flutter dev,
    Xcode debug). Release/App Store apps launch with debug=False.
    """
    step: dict = {"action": "open_app", "bundle_id": bundle_id}
    if fresh: step["fresh"] = True
    if debug: step["debug"] = True
    return _emit(step, device_id=device_id)


def kill_app(bundle_id: str, *, device_id: Optional[str] = None):
    return _emit({"action": "kill_app", "bundle_id": bundle_id}, device_id=device_id)


# ---- pointer ----
def tap(predicate: Optional[PredLike] = None, *, x: Optional[int] = None, y: Optional[int] = None, device_id: Optional[str] = None):
    """Tap by predicate or coords."""
    step: dict = {"action": "tap"}
    if predicate is not None:
        step["predicate"] = _pred(predicate)
    elif x is not None and y is not None:
        step["coords"] = {"x": x, "y": y}
    else:
        raise ValueError("tap needs predicate or x,y")
    return _emit(step, device_id=device_id)


def double_tap(predicate: Optional[PredLike] = None, *, x: Optional[int] = None, y: Optional[int] = None, device_id: Optional[str] = None):
    step: dict = {"action": "double_tap"}
    if predicate is not None: step["predicate"] = _pred(predicate)
    elif x is not None and y is not None: step["coords"] = {"x": x, "y": y}
    else: raise ValueError("double_tap needs predicate or x,y")
    return _emit(step, device_id=device_id)


def two_finger_tap(predicate: Optional[PredLike] = None, *, x: Optional[int] = None, y: Optional[int] = None, device_id: Optional[str] = None):
    step: dict = {"action": "two_finger_tap"}
    if predicate is not None: step["predicate"] = _pred(predicate)
    elif x is not None and y is not None: step["coords"] = {"x": x, "y": y}
    else: raise ValueError("two_finger_tap needs predicate or x,y")
    return _emit(step, device_id=device_id)


def long_press(predicate: PredLike, *, duration_ms: int = 500, device_id: Optional[str] = None):
    return _emit(
        {"action": "long_press", "predicate": _pred(predicate), "duration_ms": duration_ms},
        device_id=device_id,
    )


def pinch(predicate: Optional[PredLike] = None, *, scale: float = 2.0, velocity: float = 1.0, x: Optional[int] = None, y: Optional[int] = None, device_id: Optional[str] = None):
    """scale > 1 zooms in, < 1 zooms out."""
    step: dict = {"action": "pinch", "scale": scale, "velocity": velocity}
    if predicate is not None: step["predicate"] = _pred(predicate)
    elif x is not None and y is not None: step["coords"] = {"x": x, "y": y}
    return _emit(step, device_id=device_id)


# ---- text input ----
def type_text(text: str, *, predicate: Optional[PredLike] = None, clear_first: bool = False, dismiss_keyboard: bool = False, device_id: Optional[str] = None):
    step: dict = {"action": "type", "text": text}
    if predicate is not None: step["predicate"] = _pred(predicate)
    if clear_first: step["clear_first"] = True
    if dismiss_keyboard: step["dismiss_keyboard"] = True
    return _emit(step, device_id=device_id)


# ---- gestures ----
def swipe(direction: Optional[str] = None, *, distance: Optional[str] = None, from_x: Optional[int] = None, from_y: Optional[int] = None, to_x: Optional[int] = None, to_y: Optional[int] = None, duration_ms: Optional[int] = None, device_id: Optional[str] = None):
    """Direction = finger movement (up|down|left|right). distance = short|medium|full.

    For coordinate swipe, pass from_x/from_y/to_x/to_y instead of direction.
    """
    step: dict = {"action": "swipe"}
    if direction:
        step["direction"] = direction
        if distance: step["distance"] = distance
    elif None not in (from_x, from_y, to_x, to_y):
        step["from_coords"] = {"x": from_x, "y": from_y}
        step["to_coords"] = {"x": to_x, "y": to_y}
    else:
        raise ValueError("swipe needs direction or from_/to_ coords")
    if duration_ms is not None: step["duration_ms"] = duration_ms
    return _emit(step, device_id=device_id)


def scroll(direction: str = "down", *, to: Optional[PredLike] = None, max_scrolls: int = 10, amount: Optional[str] = None, device_id: Optional[str] = None):
    """Semantic scroll: direction = where to look (down = look below, up = look above).

    `to` is the predicate to scroll toward - scrolling stops when it appears or
    after max_scrolls. amount = small | page | full.
    """
    step: dict = {"action": "scroll", "direction": direction, "max_scrolls": max_scrolls}
    if to is not None: step["to_element"] = {"predicate": _pred(to)}
    if amount: step["amount"] = amount
    return _emit(step, device_id=device_id)


def drag(from_: Optional[PredLike] = None, *, to: Optional[PredLike] = None, from_x: Optional[int] = None, from_y: Optional[int] = None, to_x: Optional[int] = None, to_y: Optional[int] = None, duration_ms: int = 500, press_duration_ms: Optional[int] = None, hold_duration_ms: Optional[int] = None, device_id: Optional[str] = None):
    """Drag from element/coords to element/coords.

    press_duration_ms: hold before moving (icon-rearrange, list-pick).
    hold_duration_ms: hold at destination before release (iOS drop zones).
    """
    step: dict = {"action": "drag", "duration_ms": duration_ms}
    if from_ is not None: step["from"] = {"predicate": _pred(from_)}
    elif from_x is not None and from_y is not None: step["from_coords"] = {"x": from_x, "y": from_y}
    else: raise ValueError("drag needs from_ predicate or from_x/from_y")
    if to is not None: step["to_element"] = {"predicate": _pred(to)}
    elif to_x is not None and to_y is not None: step["to_coords"] = {"x": to_x, "y": to_y}
    else: raise ValueError("drag needs to predicate or to_x/to_y")
    if press_duration_ms is not None: step["press_duration_ms"] = press_duration_ms
    if hold_duration_ms is not None: step["hold_duration_ms"] = hold_duration_ms
    return _emit(step, device_id=device_id)


# ---- keyboard / nav ----
def press_key(key: str, *, device_id: Optional[str] = None):
    """Hardware key.

    Android: enter, tab, delete, escape, volume_up, volume_down, home, back,
    recent_apps, mute, power, play_pause, next, previous.
    iOS: enter, tab, delete, home, volume_up, volume_down. No back/recent_apps.
    """
    return _emit({"action": "press_key", "key": key}, device_id=device_id)


def navigate(target: Optional[str] = None, *, url: Optional[str] = None, device_id: Optional[str] = None):
    """Navigation. Native: navigate('home'|'back'|'recent_apps').
    Web: navigate(url='https://...') - requires an active web_context().

    iOS native lacks back/recent_apps - use swipe gestures.
    """
    if url is not None:
        return _emit({"action": "navigate", "url": url}, device_id=device_id)
    if target is not None:
        return _emit({"action": "navigate", "target": target}, device_id=device_id)
    raise ValueError("navigate needs target= (native) or url= (web)")


def toggle(predicate: PredLike, *, state: Optional[str] = None, device_id: Optional[str] = None):
    """Toggle a switch. state='on'|'off' is idempotent; omit to flip."""
    step: dict = {"action": "toggle", "predicate": _pred(predicate)}
    if state: step["state"] = state
    return _emit(step, device_id=device_id)


# ---- waits ----
def wait_for(predicate: Optional[PredLike] = None, *, stable: bool = False, timeout_ms: int = 10000, poll_interval_ms: Optional[int] = None, device_id: Optional[str] = None):
    """Wait for an element (predicate) or for the UI to stop changing (stable=True).

    Use stable=True before screenshots/assertions following animations.
    """
    if predicate is None and not stable:
        raise ValueError("wait_for needs predicate or stable=True")
    step: dict = {"action": "wait_for", "timeout_ms": timeout_ms}
    if predicate is not None: step["predicate"] = _pred(predicate)
    if stable: step["stable"] = True
    if poll_interval_ms is not None: step["poll_interval_ms"] = poll_interval_ms
    return _emit(step, device_id=device_id)


def delay(duration_ms: int, *, device_id: Optional[str] = None):
    """Device-side delay (runs on the MobAI side)."""
    return _emit({"action": "delay", "duration_ms": duration_ms}, device_id=device_id)


def wait(seconds: float = 1.0):
    """Local sleep. Does not hit MobAI."""
    time.sleep(seconds)


class ImmediateObservation(dict):
    """The dict returned by observe() in immediate mode.

    Behaves like a plain dict. The only difference: keying into a batched-shape
    key ("observations" or "step_results") raises a KeyError that explains the
    likely mistake instead of a bare KeyError. The immediate-mode return is
    already the per-context observation - keys like "ui_tree" live at the top
    level. The batched-mode shape (result["step_results"][-1]["result"]
    ["observations"][<ctx>][<key>]) only applies to run(...) returns.
    """
    _BATCHED_SHAPE_KEYS = ("observations", "step_results")

    def __missing__(self, key):
        if key in self._BATCHED_SHAPE_KEYS:
            raise KeyError(
                f"{key!r}: this is an immediate-mode observation; "
                f"top-level keys here are like 'ui_tree' / 'screenshot'. "
                f"You may be applying the batched-mode access path "
                f"(r['step_results'][-1]['result']['observations'][<ctx>][<key>]) "
                f"to an immediate observe() return. Use obs['ui_tree'] directly, "
                f"or call ui_tree() / observe() inside run(...) for the batched shape. "
                f"Available keys: {sorted(self.keys())}"
            )
        raise KeyError(key)


# ---- observation ----
def observe(*, include=("ui_tree",), only_visible: bool = True, include_keyboard: bool = False, filter_: Optional[dict] = None, context: Optional[str] = None, device_id: Optional[str] = None):
    """Snapshot device state. include: ui_tree, screenshot, ocr, activity, installed_apps, dom.

    only_visible=False ONLY for collecting from scrollable lists. Always True
    when interacting - off-screen elements cannot be tapped.

    Immediate mode: returns the Observation dict for the active context, with
    keys at the TOP LEVEL:
        {ui_tree?, screenshot?, screenshot_scale?, screenshot_tip?, activity?,
         page_info?, installed_apps?, ocr_elements?, dom?}
    `screenshot` is a server-side file path (MobAI auto-saves and returns the
    path), not base64.

    Batched mode (inside run()): returns the step dict; the observation lives
    in step_results[i].result.observations[<context>].

    Common mistake - applying the batched shape to an immediate return:
        # BROKEN
        obs = observe(include=["ui_tree"])
        ui = obs["observations"]["native"]["ui_tree"]   # KeyError (with hint)
        ui = obs.get("observations", {}).get("native", {}).get("ui_tree", "")  # silently ""
        # RIGHT
        ui = observe(include=["ui_tree"])["ui_tree"]
        ui = ui_tree()                                  # convenience wrapper
    """
    eff = context or _current_context()
    step: dict = {"action": "observe", "include": list(include), "only_visible": only_visible, "context": eff}
    if include_keyboard: step["include_keyboard"] = True
    if filter_ is not None: step["filter"] = filter_
    r = _emit(step, device_id=device_id)
    if in_batch():
        return r
    obs = ((r or {}).get("observations") or {})
    return ImmediateObservation(obs.get(eff) or {})


def ui_tree(*, only_visible: bool = True, device_id: Optional[str] = None):
    """observe with just ui_tree. Returns the tree string (DSL-formatted) in
    immediate mode; the step dict in batched mode.

    Empty string if MobAI returned no tree (e.g. sparse-tree apps - fall back
    to observe(include=['ocr'])).
    """
    r = observe(include=["ui_tree"], only_visible=only_visible, device_id=device_id)
    if in_batch(): return r
    return (r or {}).get("ui_tree", "")


def screenshot(dir_path: Optional[str] = None, *, name: Optional[str] = None, device_id: Optional[str] = None) -> dict:
    """Cheap LLM-friendly screenshot via GET /devices/{id}/screenshot?low_quality=true.

    Saves a downscaled JPEG into `dir_path` (a directory; MobAI generates the
    filename) and returns {path, format, scale, tip}. `scale` (when >1) is the
    integer factor to multiply image-read coords by before tapping. Native
    resolution UI tree coords are NOT scaled.

    Always immediate (HTTP); raises if called inside run() - use save_screenshot
    inside batches when full quality is needed.
    """
    if in_batch():
        raise RuntimeError("screenshot() is HTTP-only; use save_screenshot() inside run()")
    did = device_id or default_device()
    params: dict = {"low_quality": "true"}
    if dir_path: params["path"] = dir_path
    if name: params["name"] = name
    return mobai_get(f"/devices/{did}/screenshot", **params)


def save_screenshot(dir_path: Optional[str] = None, *, name: Optional[str] = None, device_id: Optional[str] = None):
    """Full-quality PNG via the DSL screenshot action.

    `dir_path` is the directory to save into (MobAI builds the filename from
    `name` or a timestamp). Use for reports, debugging, sharing - not LLM
    visual analysis. Dual-mode: immediate returns the saved file path; batched
    returns the step dict.
    """
    import tempfile
    out_dir = dir_path or os.path.join(tempfile.gettempdir(), "mobile-shots")
    os.makedirs(out_dir, exist_ok=True)
    step: dict = {"action": "screenshot", "file_path": out_dir}
    if name: step["name"] = name
    r = _emit(step, device_id=device_id)
    if in_batch(): return r
    return (r or {}).get("screenshot_path", "")


# ---- assertions ----
def assert_exists(predicate: PredLike, *, timeout_ms: Optional[int] = None, device_id: Optional[str] = None):
    step: dict = {"action": "assert_exists", "predicate": _pred(predicate)}
    if timeout_ms: step["timeout_ms"] = timeout_ms
    return _emit(step, device_id=device_id)


def assert_not_exists(predicate: PredLike, *, device_id: Optional[str] = None):
    return _emit({"action": "assert_not_exists", "predicate": _pred(predicate)}, device_id=device_id)


def assert_count(predicate: PredLike, count: int, *, device_id: Optional[str] = None):
    return _emit({"action": "assert_count", "predicate": _pred(predicate), "count": count}, device_id=device_id)


def assert_screen_changed(*, threshold_percent: Optional[int] = None, device_id: Optional[str] = None):
    """Pattern: observe(screenshot) → action → delay → assert_screen_changed.

    Do NOT observe after the action - it resets the baseline.
    """
    step: dict = {"action": "assert_screen_changed"}
    if threshold_percent is not None: step["threshold_percent"] = threshold_percent
    return _emit(step, device_id=device_id)


# ---- conditional ----
def if_exists(predicate: PredLike, then: list[dict], else_: Optional[list[dict]] = None, *, device_id: Optional[str] = None):
    """Conditional branch within a single DSL call.

    `then` and `else_` are lists of step dicts. Use steps_of(thunk) to build
    them with primitives:
        if_exists(Predicate(text="Allow"),
                  then=steps_of(lambda: tap(Predicate(text="Allow"))))
    For complex branching across HTTP calls, prefer composing in Python.
    """
    step: dict = {"action": "if_exists", "predicate": _pred(predicate), "then": then}
    if else_ is not None: step["else"] = else_
    return _emit(step, device_id=device_id)


# ---- web context ----
def select_web_context(*, page_id: Optional[int] = None, url_contains: Optional[str] = None, title_contains: Optional[str] = None, device_id: Optional[str] = None):
    """Pick a webview to drive. Pass one of page_id / url_contains / title_contains.

    Required before any web action. iOS physical devices only (no simulators);
    Android physical or emulator. Always try native automation first - drop to
    web only when DOM access is genuinely needed.
    """
    step: dict = {"action": "select_web_context", "context": "web"}
    if page_id is not None: step["page_id"] = page_id
    if url_contains: step["url_contains"] = url_contains
    if title_contains: step["title_contains"] = title_contains
    return _emit(step, device_id=device_id)


def execute_js(script: str, *, async_: bool = False, device_id: Optional[str] = None):
    """Run JavaScript in the selected web context. Requires a prior select_web_context.

        execute_js("return document.title")
        execute_js("await fetch('/api/items').then(r => r.json())", async_=True)

    Returns the result via the step's result.js_value (immediate mode unwrap).
    """
    step: dict = {"action": "execute_js", "script": script, "context": "web"}
    if async_: step["async"] = True
    return _emit(step, device_id=device_id)


# ---- location / siri ----
def set_location(lat: float, lon: float, *, device_id: Optional[str] = None):
    return _emit({"action": "set_location", "lat": lat, "lon": lon}, device_id=device_id)


def reset_location(*, device_id: Optional[str] = None):
    return _emit({"action": "reset_location"}, device_id=device_id)


def siri(prompt: str, *, device_id: Optional[str] = None):
    """iOS only. Sends a Siri voice command, captures Siri's response text.

    Always prefer over manual UI navigation when the app supports it - faster,
    survives redesigns. Check installed_apps via observe to see registered intents.
    """
    return _emit({"action": "siri", "prompt": prompt}, device_id=device_id)


# ---- agent workspace loader ----
def _import_and_merge(path: Path, modname: str) -> None:
    """Load a Python file and merge its public names into helpers' globals.

    Registers the module in sys.modules before executing so relative imports
    inside the file (`from .sub import x`) work. Treats `__init__.py` files
    as packages so they can have sibling modules.
    """
    is_package = path.name == "__init__.py"
    spec = importlib.util.spec_from_file_location(
        modname, path,
        submodule_search_locations=[str(path.parent)] if is_package else None,
    )
    if not spec or not spec.loader: return
    module = importlib.util.module_from_spec(spec)
    sys.modules[modname] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(modname, None)
        raise
    for name, value in vars(module).items():
        if name.startswith("_"): continue
        globals()[name] = value


def _load_agent_helpers() -> None:
    """Load filed skills into helpers globals.

    Order matters - domain-skills first (canonical per-app code), then
    agent_helpers.py (session scratchpad / overrides).

    Each file is loaded in isolation: a syntax error or import error in one
    skill file does not prevent the rest from loading or block the CLI.
    Set MOBAI_SKIP_AGENT_WORKSPACE=1 to bypass the workspace entirely (useful
    for recovery when a workspace file is broken).
    """
    if os.environ.get("MOBAI_SKIP_AGENT_WORKSPACE"):
        return
    skills_dir = AGENT_WORKSPACE / "domain-skills"
    if skills_dir.is_dir():
        for app_dir in sorted(skills_dir.iterdir()):
            if not app_dir.is_dir(): continue
            init = app_dir / "__init__.py"
            if not init.exists(): continue
            slug = app_dir.name.replace("-", "_")
            try:
                _import_and_merge(init, f"mobile_harness_skill_{slug}")
            except Exception as e:
                print(f"[mobile-harness] skipped skill {init}: {e!r}", file=sys.stderr)
    p = AGENT_WORKSPACE / "agent_helpers.py"
    if p.exists():
        try:
            _import_and_merge(p, "mobile_harness_agent_helpers")
        except Exception as e:
            print(f"[mobile-harness] skipped {p}: {e!r}", file=sys.stderr)


_load_agent_helpers()
