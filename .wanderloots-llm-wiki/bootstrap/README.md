# Vault layout bootstrap

This small, dependency-free recovery command remains available when a
kit-owned folder such as `scripts/` or `Schema/` has been moved.

Check only:

```bash
python3 .wanderloots-llm-wiki/bootstrap/layout.py check --root .
```

Preview safe repairs:

```bash
python3 .wanderloots-llm-wiki/bootstrap/layout.py repair --root .
```

Nothing moves until the person reruns the displayed command with `--apply`
and the exact `--plan-id`. The bootstrap moves only uniquely identified,
kit-owned infrastructure back to its canonical root path. It never moves or
merges `Raw/`, `Review/`, `Wiki/`, or `_templates/` automatically.
