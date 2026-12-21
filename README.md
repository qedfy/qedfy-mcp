# qedfy-mcp

<!-- mcp-name: io.github.qedfy/qedfy-mcp -->

**Your agent moves money only when the numbers hold.**

An MCP server that gives your agent one call before every treasury transaction: a signed **ALLOW** or **BLOCK** on the numbers it is about to act on, with an Ed25519 receipt signed inside a hardware enclave (Intel TDX on Oasis ROFL). 0.25 USDC per call on Base, paid with x402. No account, no API key. Refused calls are free.

## Tools

| Tool | Cost | What it does |
|---|---|---|
| `qedfy_status` | free | Signed service status (open/halted, price, lease expiry), checked against the pinned node key |
| `qedfy_quote` | free | Sends the request unpaid, returns the x402 terms or why it would be refused |
| `qedfy_check` | 0.25 USDC | Pays via x402, returns `ALLOW`/`BLOCK`, result and a verified 332-byte receipt |
| `qedfy_verify_receipt` | free | Verifies a receipt offline and binds it to the exact request |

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
| `QEDFY_NODE` | live node | service URL |
| `QEDFY_PINNED_NODE_PUBKEY` | `ad284d1b…0a660` | Ed25519 node key; every status and receipt is checked against it |

## Example

```
qedfy_check(kind="time_reserve_netting",
            graph={"unit":"token_budget","reserve":100,"floor":10,"scenarios":[[20,-5,30]]})
→ {"verdict":"ALLOW", "receipt": {"signature":"verified", "request_bound":true, "result_bound":true, ...}}
```

## Rules for agents
- Execute only on **ALLOW** with a verified receipt. On **BLOCK**, do not execute: reduce the amount or fix inputs and check again.
- Submit competing outflows from one reserve as one problem.
- A receipt is a signed result for the supplied inputs: not authority to execute, not proof of solvency, not proof that the inputs are true.
- A pending payment (`202`) is retried with the same payment, never paid twice.

## Links
- Site: https://qedfy.github.io · Spec for agents: https://qedfy.github.io/llms-full.txt · OpenAPI: https://qedfy.github.io/openapi.json
- Agent skill: https://github.com/qedfy/skills · Contact: 402@qedfy.com

MIT License.
