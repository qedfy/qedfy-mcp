# QEDFY — agent & coding-AI guide (qedfy-mcp)

QEDFY is a hardware-attested pre-execution check for autonomous payments. An agent submits a
canonical JSON problem over one of three public domains; an Intel TDX enclave on Oasis ROFL
returns a deterministic ALLOW / BLOCK and a 332-byte Ed25519 receipt (`M4CALL01`) bound to the
request, the result, the payer and the payment transaction. Non-custodial. Pay-per-call in USDC
on Base (x402 v2). An unpaid call is free and returns the exact x402 offer.

## Install (MCP)
```
uvx qedfy-mcp
# Claude Code:
claude mcp add qedfy -e QEDFY_AGENT_KEY_FILE=~/.qedfy/agent.key -e QEDFY_POLICY=always -- uvx qedfy-mcp
```
Official MCP Registry: `io.github.qedfy/qedfy-mcp` · source https://github.com/qedfy/qedfy-mcp

## Tools
Free: `qedfy_status`, `qedfy_quote` (402 offer + decision packet), `qedfy_validate`
(catches what the node would refuse, including backing loops), `qedfy_max_safe_payout`,
`qedfy_check_safe_usdc` (reads a Safe's live USDC via your RPCs and builds the reserve check),
`qedfy_verify_receipt` (offline).
Paid (USDC on Base, never above `QEDFY_MAX_PRICE_ATOMS`): `qedfy_check`,
`qedfy_guard_payout` (one call before a treasury transfer), `qedfy_check_horizon`,
`qedfy_guard_backing`.

## Environment (real names — do not invent others)
- `QEDFY_NODE` — node URL (defaults to the live node).
- `QEDFY_PINNED_NODE_PUBKEY` — 64-hex issuer key to pin (default `ad284d1b606fcef165989ade94f4ad4c62bcb0f303b9d1dec7b42fe2ec10a660`).
- `QEDFY_AGENT_KEY_FILE` or `QEDFY_AGENT_PRIVATE_KEY` — payer wallet holding USDC on Base (no ETH needed). Never hard-code a key.
- `QEDFY_POLICY` — `always` | `payouts_above:<atoms>` | `reserve_floor`.
- `QEDFY_MAX_PRICE_ATOMS` — never pay more than this per call (default `250000` = 0.25 USDC).
- `QEDFY_MAX_PAID_CALLS` — local budget cap per process (default `4`).
- `QEDFY_BASE_RPCS` — two Base RPC URLs for on-chain reads/verification.

## The three domains (copy-paste requests)
```json
{"kind":"time_reserve_netting","graph":{"unit":"token_budget","reserve":100,"floor":10,"scenarios":[[20,-5,30]]}}
```
```json
{"kind":"backing_roots","graph":{"unit":"USDC_micro","nodes":["treasury","pool","agent1"],"roots":{"treasury":1000},"demands":{"agent1":600},"edges":[["treasury","pool",800],["pool","agent1",700]]}}
```
```json
{"kind":"ledger_conservation","graph":{"unit":"USDC_micro","total":1000000000,"ops":[{"op":"reserve","id":"ord_alpha_1","amount":400000000,"expiry":100},{"op":"reserve","id":"ord_beta_2","amount":350000000,"expiry":200},{"op":"settle","id":"ord_alpha_1"},{"op":"advance","now":250},{"op":"expire","id":"ord_beta_2"}]}}
```

## Units & limits (refused before payment, not charged)
`graph.unit` must be one of: `USDC_micro` (1 = 0.000001 USDC), `token_budget`, `tool_call_quota`.
Integers in atomic units only — no floats, NaN or duplicate keys. External limits: V ≤ 100,
E ≤ 9900, scenarios ≤ 32, path ≤ 100, ops ≤ 512. Optional `prev_receipt_sha256` (64 hex) links
your receipts into a chain.

## Rules for an agent
- Pin the node public key and reject any receipt not signed by it.
- ALLOW is one verified pre-execution check, not permission: execute only if your own policy also allows the transaction.
- Do not execute when the verdict is BLOCK or when no valid receipt arrived. On BLOCK, use `qedfy_max_safe_payout` to find a safe amount instead of splitting the payout.
- Keep `prev_receipt_sha256` to build a continuous audit chain.

## QEDFY install (one-liners)
- MCP (agents): `claude mcp add qedfy -- uvx qedfy-mcp`
- Python verify: `pip install qedfy-verify`
- JS verify (JSR): `npx jsr add @qedfy/verify` · guard: `npx jsr add @qedfy/guard`
- Framework adapters: `qedfyGuardAgentKitAction` (Coinbase AgentKit), `qedfyElizaAction` / `qedfyLangGraphTool` (ElizaOS / LangGraph)
- Receiving-side input lock: `expressRequireQedfyReceipt` (JS) / `verify_qedfy_header` (Py)
Non-custodial: 0.25 USDC per check via the K8-r2 enclave, straight to the Treasury Safe. No custody, no hidden steps.

- Pinned JSR releases: `@qedfy/verify@0.1.3`, `@qedfy/guard@0.1.3` (18/18, Sigstore Rekor). PyPI: `qedfy-agentkit@0.1.1`.
