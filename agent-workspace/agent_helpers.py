# pyright: reportUnusedImport=false
"""Agent-editable helpers - session scratchpad.

Add task-specific primitives here when you're iterating in a session. When a
flow is stable and reusable, graduate it into `domain-skills/<app>/__init__.py`
with a `skill.md` documenting the gotchas you found.

Loader order: domain-skills load first, then this file - so anything you
define here can override a skill function with the same name during a session.

The wide import below is a "menu" - every primitive the agent might need when
adding a new helper is in scope. Functions written here work in both modes:
call them bare for immediate execution, or wrap them in `run(...)` to batch.
"""

from mobile_harness.helpers import (
    run, steps_of, in_batch, in_web, web_context,
    open_app, kill_app,
    tap, double_tap, long_press, two_finger_tap, pinch,
    type_text,
    swipe, scroll, drag,
    press_key, navigate, toggle,
    wait_for, delay, wait,
    observe, ui_tree, screenshot, save_screenshot,
    select_web_context, execute_js,
    assert_exists, assert_not_exists, assert_count, assert_screen_changed,
    if_exists, set_location, reset_location, siri,
    execute, mobai_get, mobai_post, install_app,
    Predicate, Near, StepFailed,
)

__all__ = [
    "run", "steps_of", "in_batch", "in_web", "web_context",
    "open_app", "kill_app",
    "tap", "double_tap", "long_press", "two_finger_tap", "pinch",
    "type_text",
    "swipe", "scroll", "drag",
    "press_key", "navigate", "toggle",
    "wait_for", "delay", "wait",
    "observe", "ui_tree", "screenshot", "save_screenshot",
    "select_web_context", "execute_js",
    "assert_exists", "assert_not_exists", "assert_count", "assert_screen_changed",
    "if_exists", "set_location", "reset_location", "siri",
    "execute", "mobai_get", "mobai_post", "install_app",
    "Predicate", "Near", "StepFailed",
]
