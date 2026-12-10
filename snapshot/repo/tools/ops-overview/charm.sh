#!/usr/bin/env bash
# beads-lens: readonly; q quits; NO_COLOR and all CLI arguments are preserved.
# Project config is <repo>/.beads-lens.json (beads-lens default), committed in acme-arch.
exec /home/execuser/beads-lens/beads-lens --repo /home/repo_owner_acct/acme-arch "$@"
