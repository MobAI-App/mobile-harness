# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.1.0] - 2026-05-02

Initial public release.

### Added

- HTTP client over MobAI's DSL `/devices/{id}/dsl/execute` endpoint (`mobile_harness.client`).
- DSL primitive helpers (`tap`, `type_text`, `swipe`, `scroll`, `drag`, `pinch`, `long_press`, `wait_for`, `observe`, `screenshot`, `save_screenshot`, `assert_*`, `if_exists`, `set_location`, `siri`, `select_web_context`, `execute_js`, …).
- Dual-mode dispatch via `contextvars`: primitives execute immediately when called bare; inside `run(thunk)` they collect into a single batched DSL script.
- Typed `Predicate` and `Near` dataclasses mirroring MobAI's matcher fields.
- `web_context()` context manager - primitives inside the block route to the active webview (`context: "web"`).
- Auto-loading agent workspace: `agent-workspace/agent_helpers.py` and every `agent-workspace/domain-skills/<app>/__init__.py` are imported on harness start and merged into helpers globals. Per-file error isolation; `MOBAI_SKIP_AGENT_WORKSPACE=1` bypass.
- `StepFailed` exception carrying the full `StepResult` (including `debug.ui_tree` / `debug.screenshot`) for self-healing without a second observe.
- CLI: `--doctor`, `--update` (git pull + reinstall for editable installs), `--version`, `-c "<python>"`, file mode (`mobile-harness path/to/script.py [args...]`).
- Bundled iOS Settings example skill (`agent-workspace/domain-skills/ios-settings/`) with composable `*_steps` flows + immediate wrappers + knowledge-map `skill.md`.
- Pytest suite covering batched/immediate dispatch, contextvar reset on exception, web context routing, predicate serialization, top-level execution-failure handling.
