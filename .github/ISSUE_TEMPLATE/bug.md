---
name: Bug report
about: Something is broken in the harness or a bundled skill
labels: bug
---

## What happened

<!-- One paragraph. The actual behavior, not your interpretation. -->

## What you expected

## Steps to reproduce

```bash
mobile-harness -c '
# minimal repro
'
```

## Environment

- mobile-harness version: `mobile-harness --version`
- MobAI version + platform (iOS/Android, real device / simulator):
- Python version: `python --version`
- OS:

## StepFailed payload (if any)

<!--
If a StepFailed exception fired, paste the relevant fields:
  - error.code
  - error.message
  - error.candidates
  - debug.ui_tree (truncated to the relevant section)
This is more useful than a screenshot - predicates match against the tree.
-->
