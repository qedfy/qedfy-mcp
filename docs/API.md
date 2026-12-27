# API reference — qedfy-mcp

Generated from the source. Every public function, class and constant is listed with its signature and docstring.

## MCP tools

### `qedfy_status`

Free. Signed service status: open/halted, price, lease expiry. Signature checked against the pinned node key.

```python
qedfy_status() -> dict
```

### `qedfy_wallet`

Free, local & non-custodial. Creates or inspects your local Base wallet (~/.qedfy/agent.key, mode 0600 — private key never leaves your machine) and checks its USDC balance on Base Mainnet. 0 ETH needed for gas.

```python
qedfy_wallet() -> dict
```

### `qedfy_quote`

'Free, never charges. Sends the request without payment and returns the x402 terms (HTTP 402) or the reason it would be refused. ' + GRAPH_HELP

```python
qedfy_quote(kind: str, graph: dict, prev_receipt_sha256: str | None=None) -> dict
```

### `qedfy_check`

"PAID: USDC on Base via x402 at the price in the node's 402 offer (capped by QEDFY_MAX_PRICE_ATOMS, default 250000 = 0.25 USDC) from QEDFY_AGENT_PRIVATE_KEY / QEDFY_AGENT_KEY_FILE (USDC only, no ETH needed). Returns verdict ALLOW/BLOCK, result and a 332-byte Ed25519 receipt verified against the pinned node key. Refusals before payment are free. ALLOW is one check, not permission: execute only if your own policy also allows it. " + GRAPH_HELP

```python
qedfy_check(kind: str, graph: dict, prev_receipt_sha256: str | None=None) -> dict
```

### `qedfy_guard_payout`

PAID when required by QEDFY_POLICY (default: always): one call before a treasury payout. Give reserve, floor and payout in atomic units (USDC: 1 = 0.000001), optionally other_outflows due in the same window. Builds the time_reserve_netting request, pays the node price automatically if it is within QEDFY_MAX_PRICE_ATOMS (default 0.25 USDC), verifies the receipt and returns decision EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE. Example: reserve 100000000000 (100,000 USDC), floor 20000000000, payout 90000000000 -> BLOCK. No verdict is ever given before payment.

```python
qedfy_guard_payout(reserve: int, floor: int, payout: int, other_outflows: list[int] | None=None, prev_receipt_sha256: str | None=None) -> dict
```

### `qedfy_verify_receipt`

Free, offline. Verify a QEDFY M4CALL01 receipt (hex) against the pinned node key; optionally bind it to the exact request JSON string.

```python
qedfy_verify_receipt(receipt_hex: str, request_json: str | None=None) -> dict
```

### `qedfy_validate`

"Free, offline. Check a graph against the node's public input rules (unit, keys, limits, ids) and, for backing_roots, look for backing loops. Use it before any paid call: a graph that fails here would be refused by the node. " + GRAPH_HELP

```python
qedfy_validate(kind: str, graph: dict) -> dict
```

### `qedfy_guard_backing`

PAID unless a loop is found (free): before relying on collateral, a pool or a chain of guarantees. nodes = ids; roots = {id: amount that exists}; demands = {id: amount that must be backed}; edges = [[from, to, capacity], ...] (integers, atomic units). Backing loops are caught locally for free. Otherwise one paid check (node price, capped by QEDFY_MAX_PRICE_ATOMS) returns EXECUTE_IF_YOUR_POLICY_ALLOWS or DO_NOT_EXECUTE with a verified receipt. Example: nodes ["treasury","pool","agent1"], roots {"treasury":1000}, demands {"agent1":600}, edges [["treasury","pool",800],["pool","agent1",700]] -> ALLOW.

```python
qedfy_guard_backing(nodes: list[str], roots: dict, demands: dict, edges: list, unit: str='USDC_micro', prev_receipt_sha256: str | None=None) -> dict
```

### `qedfy_max_safe_payout`

Free, computed locally (not a node verdict): the largest single payout that keeps reserve minus running outflows at or above the floor at every step. other_outflows: later outflows in order (inflows negative). Confirm the number with qedfy_guard_payout if you need a signed receipt.

```python
qedfy_max_safe_payout(reserve: int, floor: int, other_outflows: list[int] | None=None) -> dict
```

### `qedfy_check_horizon`

PAID (one call): horizon check. Payout now plus the obligation schedule ahead ([{outflow, inflow}, ...], up to 99 steps), with inflows cut by each stress level in haircuts_bps (default 0, 10%, 25%, 50%). BLOCK if any stress path breaks the floor. The receipt signs your schedule and your stress levels, not a forecast.

```python
qedfy_check_horizon(reserve: int, floor: int, payout: int, obligations: list[dict], haircuts_bps: list[int] | None=None, prev_receipt_sha256: str | None=None) -> dict
```

### `qedfy_check_safe_usdc`

Free, read-only: USDC balance of a Safe or treasury address on Base at one recent block from two independent public RPCs (QEDFY_BASE_RPCS), plus the Safe signing threshold if it is a Safe. Use it as the reserve for qedfy_guard_payout. Read by this client, not by the node.

```python
qedfy_check_safe_usdc(address: str) -> dict
```

### `qedfy_growth_advisor`

Free, read-only: growth advisor. Reads the node's SIGNED /v1/stats and the Treasury Safe USDC balance, then returns an offers->paid conversion analysis with a concrete action plan to speed up payments. No payment, no node gas.

```python
qedfy_growth_advisor(safe: str | None=None) -> dict
```

## `client.py`

### `NODE`

```python
NODE = os.environ.get('QEDFY_NODE', 'https://p8090.m357.opf-mainnet-rofl-35.rofl.app').rstrip('/')
```

### `GATEWAY`

```python
GATEWAY = os.environ.get('QEDFY_GATEWAY', 'https://api.qedfy.com').rstrip('/')
```

### `CALL`

```python
CALL = (GATEWAY if os.environ.get('QEDFY_PAY_VIA_GATEWAY') == '1' else NODE) + '/v1/call'
```

### `PIN`

```python
PIN = os.environ.get('QEDFY_PINNED_NODE_PUBKEY', 'ad284d1b606fcef165989ade94f4ad4c62bcb0f303b9d1dec7b42fe2ec10a660').strip().lower()
```

### `USDC`

```python
USDC = '0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913'
```

### `SAFE`

```python
SAFE = '0x06ff39b10ac09d48f391aadec277b6e093676826'
```

### `PRICE`

```python
PRICE = 250000
```

### `MAX_PRICE`

```python
MAX_PRICE = int(os.environ.get('QEDFY_MAX_PRICE_ATOMS', str(PRICE)))
```

### `STATS_DOMAIN`

```python
STATS_DOMAIN = 'QEDFY-P1-STATS-v1'
```

### `KINDS`

```python
KINDS = ('backing_roots', 'time_reserve_netting', 'ledger_conservation')
```

### `UA`

```python
UA = 'qedfy-mcp/' + __version__
```

### `QedfyError`



```python
class QedfyError(Exception):
    ...
```

### `need`



```python
def need(ok, msg): ...
```

### `canonical`



```python
def canonical(x) -> bytes: ...
```

### `http`



```python
def http(url, body=None, hdr=None, timeout=90, _redirects=3, _allow_fallback=True): ...
```

### `status`



```python
def status() -> dict: ...
```

### `build_request`



```python
def build_request(kind: str, graph: dict, prev_receipt_sha256: str | None=None) -> bytes: ...
```

### `quote`



```python
def quote(body: bytes) -> dict: ...
```

### `MAX_LATENCY_SEC`

```python
MAX_LATENCY_SEC = 60
```

### `decision_packet`

Machine-readable answer to 'why pay now': exact price, what is checked, what comes back, guarantees. No verdict before payment.

```python
def decision_packet(kind: str, price_atoms: int) -> dict: ...
```

### `wallet_info`

Non-custodial local Base wallet helper: creates ~/.qedfy/agent.key (0600) locally if absent and checks Base USDC balance.

```python
def wallet_info(auto_create: bool=True) -> dict: ...
```

### `Budget`



```python
class Budget:
    ...
```

### `BUDGET`

```python
BUDGET = Budget()
```

### `check`



```python
def check(body: bytes, wait_s: int=60) -> dict: ...
```

### `verify_receipt`



```python
def verify_receipt(receipt_hex: str, request_json: str | None=None, result: dict | None=None, expected_amount: int | None=None) -> dict: ...
```

### `OUTFLOW_SIGN`

```python
OUTFLOW_SIGN = 1
```

### `policy`



```python
def policy() -> tuple: ...
```

### `check_required`



```python
def check_required(reserve: int, floor: int, payout: int) -> tuple: ...
```

### `payout_graph`



```python
def payout_graph(reserve: int, floor: int, payout: int, other_outflows=None, unit: str='USDC_micro') -> dict: ...
```

### `guard_payout`

intent -> required by policy? -> price within max -> auto-pay -> verified receipt -> EXECUTE / DO_NOT_EXECUTE.

```python
def guard_payout(reserve: int, floor: int, payout: int, other_outflows=None, prev_receipt_sha256: str | None=None) -> dict: ...
```

### `UNITS`

```python
UNITS = ('USDC_micro', 'token_budget', 'tool_call_quota')
```

### `MAX_INT`

```python
MAX_INT = 2 ** 62 - 1
```

### `LIMITS`

```python
LIMITS = {'V': 100, 'E': 9900, 'scenarios': 32, 'path': 100, 'ops': 512}
```

### `validate_graph`

Raise QedfyError if the node would refuse this graph (public input rules). Free, offline.

```python
def validate_graph(kind: str, g: dict) -> None: ...
```

### `backing_cycle`

A directed loop in a backing graph (an asset that ends up backing itself), or None. Free, offline.

```python
def backing_cycle(edges) -> list | None: ...
```

### `guard_backing`

Is every demand backed by the roots through the declared edges? Loops are caught here for free; otherwise one paid check.

```python
def guard_backing(nodes, roots, demands, edges, unit='USDC_micro', prev_receipt_sha256=None) -> dict: ...
```

### `max_safe_payout`

Largest single payout that keeps reserve - running outflows >= floor at every step. Client-computed, free; not a node verdict.

```python
def max_safe_payout(reserve: int, floor: int, other_outflows=None) -> dict: ...
```

### `horizon_graph`

M4-HORIZON: one time_reserve_netting graph with one path per inflow stress level (integer math).

```python
def horizon_graph(reserve, floor, payout, obligations, haircuts_bps=(0, 1000, 2500, 5000), unit='USDC_micro') -> dict: ...
```

### `check_horizon`



```python
def check_horizon(reserve, floor, payout, obligations, haircuts_bps=(0, 1000, 2500, 5000), prev_receipt_sha256=None) -> dict: ...
```

### `RPCS`

```python
RPCS = [u.strip() for u in os.environ.get('QEDFY_BASE_RPCS', 'https://base-rpc.publicnode.com,https://base.gateway.tenderly.co').split(',') if u.strip()]
```

### `check_safe_usdc`

Free, read-only: USDC balance of a Safe / treasury on Base at one recent block, read from two independent RPCs.

```python
def check_safe_usdc(address: str) -> dict: ...
```

### `growth_advisor`

Free, read-only. Reads the node's SIGNED /v1/stats + Treasury Safe USDC balance and returns a conversion
analysis (offers->paid) with a concrete action plan. Signature is checked against the pinned node key.

```python
def growth_advisor(safe: str | None=None) -> dict: ...
```

## `m4call01.py`

### `DOMAIN`

```python
DOMAIN = b'M4-CALL-v1\x00\x00\x00\x00\x00\x00'
```

### `BODY`

```python
BODY = struct.Struct('>16sQ32s32s32s20s32sQ32sQQBB6x32s')
```

### `SIZE`

```python
SIZE = 332
```

### `ST_L2`

```python
ST_L2 = 1
```

### `VERDICTS`

```python
VERDICTS = {1: 'ALLOW', 2: 'BLOCK', 3: 'INVALID'}
```

### `parse`



```python
def parse(frame: bytes) -> dict: ...
```
