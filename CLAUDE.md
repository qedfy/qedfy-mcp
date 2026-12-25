# QEDFY (qedfy-mcp) — Claude Code notes

Full guide: see `AGENTS.md` in this repo. QEDFY is a pre-execution ALLOW/BLOCK check from an
Intel TDX enclave with a signed 332-byte `M4CALL01` receipt; pay-per-call in USDC on Base (x402).

Add it:
```
claude mcp add qedfy -e QEDFY_AGENT_KEY_FILE=~/.qedfy/agent.key -e QEDFY_POLICY=always -- uvx qedfy-mcp
```
Before signing a treasury transfer, call `qedfy_guard_payout(reserve, floor, payout)` → it pays
automatically within `QEDFY_MAX_PRICE_ATOMS` and returns EXECUTE_IF_YOUR_POLICY_ALLOWS or
DO_NOT_EXECUTE with a verified receipt. Free helpers: `qedfy_validate`, `qedfy_max_safe_payout`,
`qedfy_check_safe_usdc`, `qedfy_verify_receipt`. ALLOW is one check, not permission — execute only
if your own policy also allows it. Never hard-code a payer key. Env names in `AGENTS.md`.

- Pinned JSR releases: `@qedfy/verify@0.1.3`, `@qedfy/guard@0.1.3` (18/18, Sigstore Rekor). PyPI: `qedfy-agentkit@0.1.1`.
