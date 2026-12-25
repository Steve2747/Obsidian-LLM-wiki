# Open Knowledge Format Compatibility

The LLM Wiki remains optimized for Obsidian wikilinks, Raw provenance, and the
Raw → Review → Wiki loop. It does not force OKF fields into existing notes.

The compatibility boundary targets Open Knowledge Format v0.2:

```bash
python3 scripts/wiki_tool.py okf audit
python3 scripts/wiki_tool.py okf audit --format json
python3 scripts/wiki_tool.py okf export --out "/separate/path/okf-bundle"
```

Audit is read-only and reports which notes need export mapping. Export writes a
separate bundle, gives every concept a canonical `type`, maps provenance into
structured `sources[].resource`, maps trust and lifecycle fields, converts
Obsidian wikilinks to standard Markdown links, and preserves LLM Wiki-specific
metadata under extension keys.

Raw source bodies are excluded. Source references and body hashes may be
included for traceability. The exporter refuses to write inside the source
vault, so compatibility cannot become a second mutation path.
