# Updating or upgrading an installed Wiki

Keep the downloaded update kit separate from the installed vault. Preview:

```bash
python3 scripts/upgrade_existing_llm_wiki.py \
  --target "/path/to/existing-llm-wiki" --preview --format json
```

Report target, versions, action counts, and Review collisions. After explicit
authorization, apply that edge with `--apply --yes --format json`. Return its
upgrade and receipt IDs plus Review cases. Never overlay files manually,
invent migration policy, or overwrite a customization. The launcher delegates
to the canonical manifest, hash, Review, transaction, recovery, and rollback
engine.

