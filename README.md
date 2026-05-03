# mobile-harness

[![tests](https://github.com/MobAI-App/mobile-harness/actions/workflows/test.yml/badge.svg)](https://github.com/MobAI-App/mobile-harness/actions/workflows/test.yml)
[![python](https://img.shields.io/badge/python-3.11%2B-blue)](https://www.python.org/)
[![license](https://img.shields.io/badge/license-MIT-green)](LICENSE)

Thin, editable harness that lets an LLM control real iOS/Android devices via [MobAI](https://mobai.run). The agent writes what's missing during execution; the harness improves itself every run.

```text
  ● agent: wants to research App Store niches
  │
  ● agent-workspace/domain-skills/appstore/ → flow missing
  │
  ● agent writes it                            domain-skills/appstore/__init__.py
  │                                                          + skill.md gotchas
  ✓ App Store searched, top apps captured
```

Inspired by [browser-use/browser-harness](https://github.com/browser-use/browser-harness). Same shape - agent-edited workspace + dynamic loader + self-healing loop - but the transport is MobAI's DSL `/dsl/execute` instead of CDP.

## Setup prompt

Paste into Claude Code or Codex:

```text
Set up https://github.com/MobAI-App/mobile-harness for me.

Read `install.md` first to install and connect this repo to my running MobAI
desktop app. Then read `SKILL.md` for normal usage. Use `agent-workspace/
agent_helpers.py` and `agent-workspace/domain-skills/` for task-specific
edits. After install, run `mobile-harness --doctor` to verify, then open iOS
Settings as a quick demo that the connection works.
```

## What you get

- A Python primitive set (`tap`, `type_text`, `swipe`, `scroll`, `observe`, `screenshot`, `wait_for`, `assert_exists`, `siri`, `execute_js`, …) that compiles to MobAI's DSL.
- Two-mode invocation - call primitives bare for immediate execution, or wrap a flow in `run(thunk)` to batch into one HTTP call.
- A typed `Predicate` dataclass mirroring MobAI's matcher fields (`text_contains`, `near`, `parent_of`, `accessibility_id`, `bounds_hint`, `index`, `css_selector`, `xpath`, …).
- An auto-loading `agent-workspace/` where the agent files reusable skills as Python + markdown.
- A `StepFailed` exception that carries `debug.ui_tree` / `debug.screenshot` from MobAI on failure - self-healing without a second observe.

## Concrete use cases

- **Market research** - agent opens the App Store, searches a niche, captures top apps' metadata + screenshots, generates a comparison report.
- **Localization screenshot generation** - agent flips device language, walks key screens, captures per-locale bundles.
- **Pre-launch smoke tests** - agent installs your build, walks the critical paths, flags layout regressions.
- **Competitor paywall / onboarding teardowns** - agent installs N apps, navigates each to its paywall, side-by-side compares.
- **Reproducing user-reported bugs** - agent boots a sim with the user's OS version, attempts the failing flow, captures `debug.ui_tree` if it breaks.

## Quick example

```bash
mobile-harness --doctor   # verify MobAI is up + a device is attached
mobile-harness -c '
result = run(lambda: (
    open_app("com.apple.Preferences", fresh=True),
    wait_for(stable=True, timeout_ms=3000),
    tap(Predicate(text="General", index=1)),
    wait_for(Predicate(text="About"), timeout_ms=3000),
    tap(Predicate(text="About", type="cell")),
    wait_for(stable=True, timeout_ms=3000),
    observe(include=["ui_tree"]),
))
ui = result["step_results"][-1]["result"]["observations"]["native"]["ui_tree"]
print(ui[:500])
'
```

## How simple is it?

```text
mobile-harness/
├── README.md, SKILL.md, install.md, CONTRIBUTING.md
├── pyproject.toml                  # httpx only
├── src/mobile_harness/
│   ├── client.py        ~150       # HTTP client + execute([steps]) escape hatch
│   ├── predicates.py    ~60        # Predicate + Near dataclasses
│   ├── helpers.py       ~360       # DSL primitives + agent-workspace loader
│   └── run.py           ~110       # CLI: --doctor, --update, --version, -c, file mode
├── agent-workspace/
│   ├── agent_helpers.py            # session scratchpad (auto-loaded)
│   └── domain-skills/<app>/        # filed app skills (auto-loaded)
└── tests/                          # pytest, transport stubbed
```

## Bundled example skill

`agent-workspace/domain-skills/ios-settings/` ships as a reference for what a skill looks like: a Python module with composable `*_steps` flows + immediate wrappers, plus a `skill.md` documenting the gotchas (e.g. `text="General"` is ambiguous on Settings root, `text="About"` matches both Cell and inner Button) that the harness discovered live.

## Contributing

PRs welcome. The best way to help: **contribute a domain skill** under `agent-workspace/domain-skills/<app>/` for an app you use often.

- **Skills are written by the harness, not by you.** Run your task with the agent - when it figures something non-obvious out, file it then.
- File the generated `__init__.py` + `skill.md` in a PR.
- Bug fixes, helper improvements, and docs tweaks are equally welcome.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the skill convention and the dev loop.

## Acknowledgements

Inspired by [browser-use/browser-harness](https://github.com/browser-use/browser-harness). The shape - thin core, agent-edited workspace, dynamic loader, contribute-back domain skills - is theirs; this project ports it to mobile with MobAI's DSL as the transport. Read [The Bitter Lesson of Agent Harnesses](https://browser-use.com/posts/bitter-lesson-agent-harnesses) for the philosophy behind the pattern.

## License

MIT - see [LICENSE](LICENSE).
