"""iOS Settings skill (com.apple.Preferences).

See skill.md in this directory for the knowledge map: gotchas, predicates,
and flows that work. Functions defined here are auto-loaded by the harness
and become callable by name in `mobile-harness -c '...'` runs.

Composition pattern (per the project SKILL.md):

- `*_steps()` functions emit primitives bare (no internal `run()`). Use them
  inside an outer `run(thunk)` to compose with other flows.
- `<flow>()` (no _steps) is the immediate convenience wrapper that calls
  `run(*_steps)` and returns the ExecutionResult.

Naming: every public function is prefixed `settings_` so it doesn't collide
with helpers from other domain-skills after the merge into helpers globals.

Determinism: every flow calls `open_app(SETTINGS_BUNDLE_ID, fresh=True)` to
cold-start Settings before navigating - iOS preserves the last-visited pane
across plain `open_app` activations, so a non-fresh open is non-deterministic.
"""
import re
from typing import Optional

from mobile_harness.helpers import (
    Near, Predicate,
    observe, open_app, run, tap, toggle, wait_for,
)


SETTINGS_BUNDLE_ID = "com.apple.Preferences"


# ---- step-emitting building blocks (composable inside outer run) ----

def settings_open_root_steps() -> None:
    """Emit: cold-start Settings, wait stable, observe root ui_tree."""
    open_app(SETTINGS_BUNDLE_ID, fresh=True)
    wait_for(stable=True, timeout_ms=3000)
    observe(include=["ui_tree"])


def settings_open_section_steps(name: str, *, index: int = 1) -> None:
    """Emit: cold-start, tap a top-level row by name, wait stable, observe."""
    open_app(SETTINGS_BUNDLE_ID, fresh=True)
    wait_for(stable=True, timeout_ms=3000)
    tap(Predicate(text=name, index=index))
    wait_for(stable=True, timeout_ms=3000)
    observe(include=["ui_tree"])


def settings_open_about_steps() -> None:
    """Emit: cold-start, navigate General → About, observe."""
    open_app(SETTINGS_BUNDLE_ID, fresh=True)
    wait_for(stable=True, timeout_ms=3000)
    tap(Predicate(text="General", index=1))
    wait_for(Predicate(text="About"), timeout_ms=3000)
    # "About" matches both Cell and a child Button - pin to the cell row.
    tap(Predicate(text="About", type="cell"))
    wait_for(stable=True, timeout_ms=3000)
    observe(include=["ui_tree"])


def settings_set_dark_mode_steps(on: bool) -> None:
    """Emit: cold-start, navigate Display & Brightness, tap Dark/Light."""
    open_app(SETTINGS_BUNDLE_ID, fresh=True)
    wait_for(stable=True, timeout_ms=3000)
    tap(Predicate(text_contains="Display", type="cell"))
    wait_for(Predicate(text_contains="Appearance"), timeout_ms=3000)
    tap(Predicate(text="Dark" if on else "Light", type="button"))
    wait_for(stable=True, timeout_ms=2000)
    observe(include=["ui_tree"])


def settings_toggle_airplane_mode_steps(on: Optional[bool] = None) -> None:
    """Emit: cold-start, toggle the Airplane Mode switch on root."""
    open_app(SETTINGS_BUNDLE_ID, fresh=True)
    wait_for(stable=True, timeout_ms=3000)
    toggle(
        Predicate(type="switch", near=Near(text_contains="Airplane Mode")),
        state=("on" if on else "off") if on is not None else None,
    )
    wait_for(stable=True, timeout_ms=2000)
    observe(include=["ui_tree"])


# ---- immediate-mode convenience wrappers (one HTTP call each) ----

def settings_open_root():
    """Launch Settings at its root list. Returns the ExecutionResult."""
    return run(settings_open_root_steps)


def settings_open_section(name: str, *, index: int = 1):
    """Open a top-level Settings row by name. Returns the ExecutionResult."""
    return run(lambda: settings_open_section_steps(name, index=index))


def settings_open_about():
    """Settings → General → About. Returns the ExecutionResult.

    The About-screen ui_tree is at:
        result["step_results"][-1]["result"]["observations"]["native"]["ui_tree"]
    """
    return run(settings_open_about_steps)


def settings_set_dark_mode(on: bool):
    """Settings → Display & Brightness → Dark/Light. Returns the ExecutionResult."""
    return run(lambda: settings_set_dark_mode_steps(on))


def settings_toggle_airplane_mode(on: Optional[bool] = None):
    """Settings root → Airplane Mode switch. Returns the ExecutionResult."""
    return run(lambda: settings_toggle_airplane_mode_steps(on))


# ---- extraction helpers (read from About-screen ui_tree) ----

def settings_get_ios_version() -> str:
    """Read the iOS version off the About screen.

    Renders as a single Button labelled `iOS Version, X.Y` with two child
    StaticText nodes; the Button text is the most stable extraction surface.
    """
    r = settings_open_about()
    tree = r["step_results"][-1]["result"]["observations"]["native"]["ui_tree"]
    m = re.search(r'Button "iOS Version,\s*([^"]+)"', tree)
    return m.group(1).strip() if m else ""


def settings_get_device_name() -> str:
    """Read the device name (Settings → General → About → Name)."""
    r = settings_open_about()
    tree = r["step_results"][-1]["result"]["observations"]["native"]["ui_tree"]
    m = re.search(r'Cell "Name,\s*([^"]+)"\s*#NAME_CELL_ID', tree)
    return m.group(1).strip() if m else ""
