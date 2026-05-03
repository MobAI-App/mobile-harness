import pytest


def test_immediate_primitives_post_one_step_each(harness):
    h = harness.helpers
    h.tap(h.Predicate(text="Hi"))
    h.type_text("hello")
    assert len(harness.calls) == 2
    assert harness.calls[0]["steps"][0]["action"] == "tap"
    assert harness.calls[1]["steps"][0]["action"] == "type"


def test_run_collects_steps_into_one_call(harness):
    h = harness.helpers
    h.run(lambda: (
        h.tap(h.Predicate(text="X")),
        h.type_text("y"),
        h.observe(include=["ui_tree"]),
    ))
    assert len(harness.calls) == 1
    actions = [s["action"] for s in harness.calls[0]["steps"]]
    assert actions == ["tap", "type", "observe"]


def test_run_resets_contextvar_after_exception(harness):
    h = harness.helpers
    with pytest.raises(RuntimeError):
        h.run(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    # After the failure, primitives should still execute immediately.
    assert not h.in_batch()
    h.tap(h.Predicate(text="X"))
    assert len(harness.calls) == 1


def test_web_context_sets_context_field(harness):
    h = harness.helpers
    with h.web_context():
        h.tap(h.Predicate(css_selector="button"))
    step = harness.calls[0]["steps"][0]
    assert step["context"] == "web"


def test_step_failed_carries_step_result(harness):
    h = harness.helpers
    harness.queue.append({
        "success": False,
        "step_results": [{
            "success": False,
            "step_index": 0,
            "action": "tap",
            "error": {"code": "NO_MATCH", "message": "element not found"},
            "debug": {"ui_tree": "<tree>"},
        }],
    })
    with pytest.raises(h.StepFailed) as exc:
        h.tap(h.Predicate(text="Missing"))
    assert exc.value.step_result["error"]["code"] == "NO_MATCH"
    assert exc.value.step_result["debug"]["ui_tree"] == "<tree>"


def test_run_raises_on_top_level_failure_with_no_step(harness):
    h = harness.helpers
    harness.queue.append({"success": False, "step_results": []})
    with pytest.raises(RuntimeError, match="top level"):
        h.run(lambda: h.tap(h.Predicate(text="X")))


def test_predicate_serialization_drops_none_and_recurses(harness):
    h = harness.helpers
    p = h.Predicate(
        text_contains="Email",
        type="input",
        near=h.Near(text_contains="Login", direction="below"),
    )
    d = p.to_dict()
    assert d == {
        "text_contains": "Email",
        "type": "input",
        "near": {"text_contains": "Login", "direction": "below"},
    }


def test_steps_of_collects_without_running(harness):
    h = harness.helpers
    steps = h.steps_of(lambda: (
        h.tap(h.Predicate(text="X")),
        h.type_text("y"),
    ))
    assert [s["action"] for s in steps] == ["tap", "type"]
    assert harness.calls == []  # no HTTP


def test_truthiness_keeps_explicit_zero(harness):
    """Regression: duration_ms=0 should be passed through, not silently dropped."""
    h = harness.helpers
    h.swipe(direction="up", duration_ms=0)
    step = harness.calls[0]["steps"][0]
    assert step.get("duration_ms") == 0
