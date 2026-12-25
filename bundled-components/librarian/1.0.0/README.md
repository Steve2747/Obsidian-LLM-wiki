# Bundled Librarian 1.0.0

Library 2.0.5 includes this frozen Hermes profile distribution so a new member
can set up the Librarian without finding or selecting another download.

The archive is an independently versioned component. Library does not unpack
or edit a Hermes profile directly: after an exact preview and explicit consent,
the Agent Expansion coordinator delegates installation, health checks, and
rollback to Hermes's native profile lifecycle.

`release.json` declares identity, compatibility, and the artifact hash.
`SOURCE.json` records the exact upstream repository commit. `qualification.json`
is upstream evidence, not runtime authority; every local install rechecks the
declared artifact and compatibility before invoking Hermes.
