# Agent instructions

- Before writing text for a person, load the `clear-writing` skill and follow it.
- Before changing the repository, load the `way-of-working` skill and follow it.
- Run `scripts/check.sh` before every push.
- Entire's session transcripts go to the private repository
  `aadehamid/entire-transcripts`, which the tracked `.entire/settings.json`
  names. If another account owns `origin` or the remote you push to, first run
  `entire configure --local --checkpoint-remote
  github:aadehamid/entire-transcripts`.
- Where a bug is costly and ordinary tests rarely reach the failing case, agents
  may also use `pstack`'s optional formal-verification workflow skills
  (`create-formal-verification-skill`, `maintain-formal-verification-skill`,
  and `statechart` when TLA+/TLC or Lean 4 is used) alongside this repository's
  existing verification stack. Follow `way-of-working`
  (`references/guardrails.md`, "Formal verification skills (pstack, optional)").
  `pstack` is optional and workstation-installed; hosts without it keep running
  `scripts/check.sh`.
