"""Deterministic Agentic Librarian support for the LLM Wiki Starter."""

KIT_VERSION = "2.1.1"
SCHEMA_VERSION = "1.0.0"
PROTOCOL_VERSION = "1.0.0"
POLICY_VERSION = "1.0.0"
SEMANTIC_CONTRACT_VERSION = "2.0.0"
SEMANTIC_VALIDATOR_VERSION = 3

# One branded root keeps generated operational state recognizable without
# leaking implementation-specific path strings across the librarian modules.
OPERATIONAL_DIR = ".wanderloots-llm-wiki"
