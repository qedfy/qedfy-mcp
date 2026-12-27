# Troubleshooting — qedfy-mcp

## Common situations

| What you see | What it means | What to do |
|---|---|---|
| `402 Payment Required` on the first call | Normal: the node returns its x402 offer (price, network, asset, payee). | Let the client sign once and send `PAYMENT-SIGNATURE`. Nothing is charged until you sign. |
| `unexpected payment terms (nothing charged)` / offer refused | The offer's network, asset, recipient or price did not match what the client accepts. | Nothing was paid. Check you are talking to the QEDFY node; raise the price cap only if you intend to. |
| `202` / `payment_state: pending` / `pending: true` | The payment is on Base and waiting for confirmations. | Call again with the **same input**: the client re-sends the same payment. Never sign a new one. |
| `502` / `503` / `504` or a dropped connection after signing | Transport problem; the payment may still settle. | The client re-sends the same signature (to `fallbackUrl` if set). If it still fails: wait and re-send the same payment, do not re-sign. |
| `no receipt (… payment signed once, NOT re-signed)` | The client gave up waiting for a receipt. | Do not sign a new payment for this request. Retry later with the same input; contact 402@qedfy.com with the payer address if a charge has no receipt. |
| `receipt check failed: …` | The receipt did not verify (key, request hash, result hash, payer or amount). | Do not execute. Make sure `trustedKeys` contains `ad284d1b…0a660` and you pass the exact request that was paid for. |
| `QEDFY preflight: …` / `qedfy_validate` errors | The request breaks the public input rules (unit, integers, ids, limits). | Fix the input; this check is free and nothing was charged. |
| Verdict `BLOCK` | The invariant fails for your numbers. | Do not execute. Use `max_safe_payout` (client-computed) or reduce the outflow and check again. |
| Verdict `INVALID` | The node could not evaluate the request as submitted. | Treat as BLOCK and fix the input. |
| `HTTP 428` + `X-QEDFY-Challenge` from a counterparty | The receiving service requires a QEDFY receipt covering this order. | Rebuild the request from your own order, compare the hash with `expected_req_sha256`, then pay and replay with `X-QEDFY-Receipt`. |
| `paid-check budget reached` / `QEDFY_MAX_PAID_CALLS` | A local spending cap stopped further paid calls. | Raise the cap deliberately or start a new process/options object. |
| Insufficient USDC on the fee-payer | The authorization cannot settle. | Top up the separate fee-payer wallet with a little USDC on Base (no ETH needed). |

## Exact messages from this package

These are the messages this package can return, taken from the source. Messages that start with or mention *nothing paid / nothing charged* were produced **before** any payment was signed.

- `integers only: no floats (use atomic units)`
- `QEDFY_POLICY must be always | payouts_above:<atoms> | reserve_floor`
- `QEDFY_PINNED_NODE_PUBKEY must be 64 hex`
- `node_pubkey does not match the pinned key`
- `graph must be an object`
- `prev_receipt_sha256 must be 64 hex`
- `402 without PAYMENT-REQUIRED header`
- `no payer key configured`
- `service is paused (halted); nothing was charged`
- `receipt signature is not from the pinned node key`
- `receipt is not bound to this request`
- `receipt amount differs from the amount paid`
- `receipt amount/chain unexpected`
- `other_outflows: integers, at most 99`
- `unit: short label`
- `reserve and floor: integers 0..2^62-1`
- `scenarios: 1..32 paths`
- `each path: at most 100 integers`
- `nodes: 1..100 unique ids [A-Za-z0-9_-]`
- `roots and demands: non-empty, disjoint`
- `roots/demands: node ids with integer amounts`
- `roots/demands: sums too large`
- `edges: at most 9900`
- `edge: [from, to, capacity]`
- `advance.now: integer`
- `op id: [A-Za-z0-9_-], 1..64`
- `reserve: amount >= 1, expiry >= 1`
- `other_outflows: at most 99 integers (inflows negative)`
- `obligations: at most 99 steps`
- `haircuts_bps: 1..32 values 0..10000`
- `outflow and inflow: non-negative integers`
- `address: 0x + 40 hex`
- `set QEDFY_BASE_RPCS to two RPC URLs`
- `M4CALL01 length`
- `M4CALL01 domain/status`
