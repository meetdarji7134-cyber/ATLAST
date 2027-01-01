# Upgrade to V3

Extract V3 beside any existing release and start it with `./ATLAS.command`. The default route serves the new workbench, and `/world` still serves the classic workspace. Manufacturing, legacy case endpoints and the story remain available. To open prior work, make a copy of its SQLite database and launch V3 with `./ATLAS.command --db /path/to/copy.sqlite3`.

A real V2 proposal and reviewer decision were opened in V3 with the same captured inputs and authorization. Provider caches are separate from the SQLite store by default. Set `--source-cache` to an existing cache directory when deliberately using earlier acquisitions. The live package starts with an isolated directory and a dated offline replay.

[Verification](RELEASE_VERIFICATION.md) · [Public export](../reference/PORTFOLIO_CONTRACT.md)
