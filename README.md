# qedfy-mcp

[![qedfy-mcp MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/qedfy/qedfy-mcp/badges/score.svg)](https://glama.ai/mcp/servers/qedfy/qedfy-mcp) [![Ask DeepWiki](https://deepwiki.com/badge.svg)](https://deepwiki.com/qedfy/qedfy-mcp) [![OpenSSF Scorecard](https://api.securityscorecards.dev/projects/github.com/qedfy/qedfy-mcp/badge)](https://scorecard.dev/viewer/?uri=github.com/qedfy/qedfy-mcp)

⭐ **If QEDFY is useful to you, please star this repository** — it helps other agent builders find it. Try a receipt check in your browser: https://qedfy.com/verify.html

<!-- mcp-name: io.github.qedfy/qedfy-mcp -->

**Your agent moves money only when the numbers hold.**

An MCP server that gives your agent one call before every treasury transaction: a signed **ALLOW** or **BLOCK** on the numbers it is about to act on, with an Ed25519 receipt signed inside a hardware enclave (Intel TDX on Oasis ROFL). Paid per call in USDC on Base with x402, at the price the node states in its 402 offer (your client never pays more than `QEDFY_MAX_PRICE_ATOMS`). No account, no API key. Refused calls are free.

## Tools

| Tool | Cost | What it does |
|---|---|---|
| `qedfy_status` | free | Signed service status (open/halted, price, lease expiry), checked against the pinned node key |
| `qedfy_wallet` | free, local | Creates or inspects your local Base payer wallet (`~/.qedfy/agent.key`, mode 0600) |
| `qedfy_quote` | free | Sends the request unpaid, returns the x402 terms or why it would be refused, plus a `decision` packet |
| `qedfy_validate` | free, offline | Checks a graph against the node's public input rules; finds backing loops |
| `qedfy_max_safe_payout` | free, local | Largest single payout that keeps the floor (client-computed, not a verdict) |
| `qedfy_check_safe_usdc` | free | USDC balance of a Safe/treasury on Base from two independent RPCs |
| `qedfy_verify_receipt` | free, offline | Verifies a receipt and binds it to the exact request |
| `qedfy_growth_advisor` | free | Reads the node's signed stats and the Safe balance |
| `qedfy_guard_payout` | price from the 402 offer, when your policy requires it | **One call before a payout.** Builds the request, pays within your max, verifies the receipt, returns `EXECUTE_IF_YOUR_POLICY_ALLOWS` or `DO_NOT_EXECUTE` |
| `qedfy_check` | price from the 402 offer | Pays via x402, returns `ALLOW`/`BLOCK`, result and a verified 332-byte receipt |
| `qedfy_check_horizon` | price from the 402 offer | Payout now plus the obligation schedule ahead under inflow haircuts, one paid check |
| `qedfy_guard_backing` | paid, free if a loop is found | Collateral / pool / guarantee chain check (`backing_roots`) |

Domains: `backing_roots`, `time_reserve_netting`, `ledger_conservation`. Integers only. Limits: V ≤ 100, E ≤ 9900, scenarios ≤ 32, path ≤ 100, ops ≤ 512.

## Install

Claude Desktop / Claude Code / Cursor / VS Code (`mcpServers`):

```json
{
  "mcpServers": {
    "qedfy": {
      "command": "uvx",
      "args": ["qedfy-mcp"],
      "env": { "QEDFY_AGENT_KEY_FILE": "~/.qedfy/agent.key" }
    }
  }
}
```

Claude Code: `claude mcp add qedfy -e QEDFY_AGENT_KEY_FILE=~/.qedfy/agent.key -- uvx qedfy-mcp`

`qedfy_status`, `qedfy_quote` and `qedfy_verify_receipt` work without a key. For `qedfy_check`, point `QEDFY_AGENT_KEY_FILE` (or `QEDFY_AGENT_PRIVATE_KEY`) at a **dedicated** wallet holding a little USDC on Base. No ETH is needed; the node pays gas.

| Variable | Default | |
|---|---|---|
| `QEDFY_AGENT_KEY_FILE` / `QEDFY_AGENT_PRIVATE_KEY` | — | payer wallet (USDC on Base) |
| `QEDFY_MAX_PAID_CALLS` | `4` | local cap on paid calls per server process |
| `QEDFY_MAX_PRICE_ATOMS` | `250000` | never pay more than this per call (USDC atoms; 250000 = 0.25 USDC). A higher price in the 402 offer is refused and nothing is charged |
| `QEDFY_POLICY` | `always` | when `qedfy_guard_payout` must check: `always` · `payouts_above:<atoms>` · `reserve_floor` (remaining reserve below 2× floor) |
| `QEDFY_NODE` | live node | service URL |
| `QEDFY_PINNED_NODE_PUBKEY` | `ad284d1b…0a660` | Ed25519 node key; every status and receipt is checked against it |

## Make it a workflow step (policy templates)

Turn the check into a rule, so the agent never has to decide whether to buy it:

| Policy | `QEDFY_POLICY` | Meaning |
|---|---|---|
| Always check before a treasury transfer | `always` | every payout goes through `qedfy_guard_payout` |
| Check payouts above $X | `payouts_above:1000000000` | here: above 1,000 USDC (atoms) |
| Check anything touching the reserve | `reserve_floor` | when the payout would leave less than 2× the floor |

The flow: **intent → required by policy → price ≤ your max → auto-pay → verified receipt → execute only if your own policy and QEDFY both allow.** `qedfy_quote` returns a `decision` packet (exact price, what is checked, what you get, latency, `duplicate_charge:false`, `verdict_before_payment:false`) so a client can decide without a second dialog.

## Example (copy and run)

```
qedfy_guard_payout(reserve=100000000000, floor=20000000000, payout=90000000000)   # 100k USDC reserve, 20k floor, 90k payout
→ {"decision":"DO_NOT_EXECUTE", "verdict":"BLOCK", "price_paid_usdc":0.25, "receipt_sha256":"…"}

qedfy_guard_payout(reserve=100000000000, floor=20000000000, payout=30000000000)
→ {"decision":"EXECUTE_IF_YOUR_POLICY_ALLOWS", "verdict":"ALLOW", ...}
```

Low-level:

```
qedfy_check(kind="time_reserve_netting",
            graph={"unit":"token_budget","reserve":100,"floor":10,"scenarios":[[20,-5,30]]})
→ {"verdict":"ALLOW", "receipt": {"signature":"verified", "request_bound":true, "result_bound":true, ...}}
```

## Rules for agents
- **ALLOW** is one verified pre-execution check, not permission: execute only if your own policy also allows the transaction, with a verified receipt. On **BLOCK**, do not execute: reduce the amount or fix inputs and check again.
- Submit competing outflows from one reserve as one problem.
- A receipt is a signed result for the supplied inputs: not authority to execute, not proof of solvency, not proof that the inputs are true.
- A pending payment (`202`) is retried with the same payment, never paid twice.

## Links
- Site: https://qedfy.com · Spec for agents: https://qedfy.com/llms-full.txt · OpenAPI: https://qedfy.com/openapi.json
- Agent skill: https://github.com/qedfy/skills · Terms & refunds: https://qedfy.com/terms.html

MIT License.

## Changelog
- 0.1.4: free local input check (`qedfy_validate`, same public rules as the node, so malformed graphs are never paid for); `qedfy_guard_backing` (backing_roots: loops caught free, otherwise one paid check); `qedfy_max_safe_payout` (client-computed); `qedfy_check_horizon` (payout + obligations under inflow stress, one paid check); `qedfy_check_safe_usdc` (USDC on Base from two RPCs, free).
- 0.1.3: fix — `qedfy_guard_payout` now sends `graph.unit = "USDC_micro"` (the node accepts only USDC_micro, token_budget, tool_call_quota; 0.1.2 sent `usdc_atoms`, which the node refused before payment, nothing was charged).
- 0.1.2: `qedfy_guard_payout` (intent-level guard: reserve/floor/payout → auto-pay within your max → EXECUTE/DO_NOT_EXECUTE, fail-closed); `QEDFY_POLICY` templates; `decision` packet in `qedfy_quote`.
- 0.1.1: price is read from the node's 402 offer instead of being fixed at 0.25 USDC; new `QEDFY_MAX_PRICE_ATOMS` ceiling (default 0.25 USDC); receipt amount must equal the amount paid; links moved to qedfy.com.
- 0.1.0: first release.

## Canonical Discovery & Provenance
- Paid calls (0.1.10+): directly to the Intel TDX enclave `https://p8090.m357.opf-mainnet-rofl-35.rofl.app/v1/call`; a signed payment is re-sent, never re-signed. Gateway `https://api.qedfy.com/v1/call` only with `QEDFY_PAY_VIA_GATEWAY=1`.
- Manifests: `https://qedfy.com/.well-known/mcp.json` · `https://qedfy.com/.well-known/trust-proofs.json`
- npm (provenance) and JSR: `@qedfy/guard@^0.1.6` · `@qedfy/verify@^0.1.5` · PyPI (PEP 740): `qedfy-mcp`, `qedfy-agentkit`

## Documentation

- [FAQ](docs/FAQ.md) — what QEDFY checks, price, verdicts, receipts, “signed once, never twice”
- [API reference](docs/API.md) — every exported function, type and option
- [Troubleshooting](docs/TROUBLESHOOTING.md) — every error message and what to do
- Spec for agents: https://qedfy.com/llms-full.txt · OpenAPI: https://qedfy.com/openapi.json
