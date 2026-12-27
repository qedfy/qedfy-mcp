"""QEDFY P1 client: signed status, free 402 quote, paid check (x402 v2 exact, EIP-3009 USDC on Base), receipt verification."""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import __version__
from . import m4call01

NODE = os.environ.get("QEDFY_NODE", "https://p8090.m357.opf-mainnet-rofl-35.rofl.app").rstrip("/")
GATEWAY = os.environ.get("QEDFY_GATEWAY", "https://api.qedfy.com").rstrip("/")
# 0.1.10: paid calls go DIRECTLY to the enclave by default. The gateway may answer a pending or rejected
# payment with a generic 503, so it is not on the money path. Opt in to the gateway with QEDFY_PAY_VIA_GATEWAY=1.
CALL = (GATEWAY if os.environ.get("QEDFY_PAY_VIA_GATEWAY") == "1" else NODE) + "/v1/call"
PIN = os.environ.get("QEDFY_PINNED_NODE_PUBKEY", "ad284d1b606fcef165989ade94f4ad4c62bcb0f303b9d1dec7b42fe2ec10a660").strip().lower()
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
SAFE = "0x06ff39b10ac09d48f391aadec277b6e093676826"
PRICE = 250000  # price of v0.1.0; kept as the default ceiling
MAX_PRICE = int(os.environ.get("QEDFY_MAX_PRICE_ATOMS", str(PRICE)))  # never pay more than this per call (USDC atoms)
STATS_DOMAIN = "QEDFY-P1-STATS-v1"
KINDS = ("backing_roots", "time_reserve_netting", "ledger_conservation")
UA = "qedfy-mcp/" + __version__


class QedfyError(Exception):
    pass


def need(ok, msg):
    if not ok:
        raise QedfyError(msg)


def canonical(x) -> bytes:
    return json.dumps(x, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False).encode()


def http(url, body=None, hdr=None, timeout=90, _redirects=3, _allow_fallback=True):
    h = {"Content-Type": "application/json", "User-Agent": UA, **(hdr or {})}
    method = "POST" if body is not None else "GET"
    r = urllib.request.Request(url, body, h, method=method)
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            return x.status, {k.lower(): v for k, v in x.headers.items()}, x.read()
    except urllib.error.HTTPError as e:
        # urllib's HTTPRedirectHandler REFUSES 307/308 on POST (it raises instead of preserving
        # method+body). Follow them by hand, keeping the method, the body and the payment headers
        # (PAYMENT-SIGNATURE / X-PAYMENT / Content-Type) that a standard handler would otherwise drop.
        if e.code in (307, 308) and _redirects > 0:
            loc = e.headers.get("Location")
            if loc:
                return http(urllib.parse.urljoin(url, loc), body=body, hdr=hdr, timeout=timeout,
                            _redirects=_redirects - 1, _allow_fallback=_allow_fallback)
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except urllib.error.URLError:
        # network failure talking to the gateway -> fall back to the direct node once.
        if _allow_fallback and GATEWAY != NODE and url.startswith(GATEWAY):
            return http(NODE + url[len(GATEWAY):], body=body, hdr=hdr, timeout=timeout,
                        _redirects=_redirects, _allow_fallback=False)
        raise


def _pin():
    need(len(PIN) == 64 and all(c in "0123456789abcdef" for c in PIN), "QEDFY_PINNED_NODE_PUBKEY must be 64 hex")
    return PIN


def _verify(sig_hex_or_bytes, msg: bytes) -> bool:
    sig = bytes.fromhex(sig_hex_or_bytes) if isinstance(sig_hex_or_bytes, str) else sig_hex_or_bytes
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(_pin())).verify(sig, msg)
        return True
    except Exception:
        return False


def status() -> dict:
    st, _, b = http(NODE + "/v1/stats", timeout=20)
    need(st == 200, "node unreachable (HTTP %s)" % st)
    s = json.loads(b)
    need(isinstance(s, dict) and s.get("node_pubkey") == _pin(), "node_pubkey does not match the pinned key")
    h = hashlib.sha256(canonical({"domain": STATS_DOMAIN, "node_pubkey": PIN, "stats": s.get("stats")})).digest()
    need(s.get("signed_sha256") == h.hex() and _verify(s.get("signature", ""), h), "stats signature invalid")
    x = s["stats"]
    return {"open": bool(x.get("p1_enabled")) and not x.get("halted"), "halted": bool(x.get("halted")),
            "price_usdc": x.get("price_atoms", PRICE) / 1e6, "network": "eip155:8453 (Base)",
            "enable_expires": x.get("enable_expires"), "paid_calls_total": x.get("paid"),
            "node_pubkey": PIN, "signature": "verified"}


def build_request(kind: str, graph: dict, prev_receipt_sha256: str | None = None) -> bytes:
    need(kind in KINDS, "kind must be one of " + ", ".join(KINDS))
    need(isinstance(graph, dict), "graph must be an object")
    _ints_only(graph)
    validate_graph(kind, graph)  # 0.1.4: refuse locally, for free, what the node would refuse
    req = {"kind": kind, "graph": graph}
    if prev_receipt_sha256:
        need(len(prev_receipt_sha256) == 64, "prev_receipt_sha256 must be 64 hex")
        req["prev_receipt_sha256"] = prev_receipt_sha256.lower()
    _ints_only(graph)
    return canonical(req)


def _ints_only(x):
    if isinstance(x, bool):
        return
    if isinstance(x, float):
        raise QedfyError("integers only: no floats (use atomic units)")
    if isinstance(x, dict):
        for v in x.values():
            _ints_only(v)
    elif isinstance(x, list):
        for v in x:
            _ints_only(v)


def _requirements(hdr) -> dict:
    raw = hdr.get("payment-required")
    need(raw, "402 without PAYMENT-REQUIRED header")
    pr = json.loads(base64.b64decode(raw))
    acc = pr["accepts"][0]
    amt = str(acc.get("amount", ""))
    need(amt.isdigit() and 0 < int(amt) <= MAX_PRICE, "price %s atoms is above QEDFY_MAX_PRICE_ATOMS=%d; nothing was charged" % (amt, MAX_PRICE))
    need(acc["payTo"].lower() == SAFE and acc["network"] == "eip155:8453"
         and acc["asset"].lower() == USDC.lower(), "unexpected payment terms in 402")
    return acc


def quote(body: bytes) -> dict:
    st, h, b = http(CALL, body)
    if st == 402:
        acc = _requirements(h)
        try:
            kind = json.loads(body).get("kind")
        except Exception:
            kind = None
        return {"charged": False, "status": 402, "price_usdc": int(acc["amount"]) / 1e6, "max_price_usdc": MAX_PRICE / 1e6, "pay_to": acc["payTo"], "asset": "USDC",
                "network": acc["network"], "scheme": acc.get("scheme", "exact"), "decision": decision_packet(kind, int(acc["amount"]))}
    try:
        detail = json.loads(b)
    except ValueError:
        detail = b[:300].decode("utf-8", "replace")
    return {"charged": False, "status": st, "detail": detail}


# --- 0.1.2: decision packet (what a paid check gives, before paying) -------------------------------------------
MAX_LATENCY_SEC = 60  # 3 Base confirmations + verification; WAIT (202) returns earlier and is retried on the same payment


def decision_packet(kind: str, price_atoms: int) -> dict:
    """Machine-readable answer to 'why pay now': exact price, what is checked, what comes back, guarantees. No verdict before payment."""
    within = 0 < price_atoms <= MAX_PRICE
    wallet = bool(os.environ.get("QEDFY_AGENT_PRIVATE_KEY", "").strip() or os.environ.get("QEDFY_AGENT_KEY_FILE", "").strip())
    return {"decision_required": True, "check": kind, "price_usdc": "%.2f" % (price_atoms / 1e6), "price_atoms": price_atoms,
            "your_max_usdc": "%.2f" % (MAX_PRICE / 1e6), "within_your_max": within,
            "you_get": "ALLOW or BLOCK + M4CALL01 receipt (332 B, Ed25519, bound to your exact request and to the payment tx; verifiable offline)",
            "max_latency_sec": MAX_LATENCY_SEC, "duplicate_charge": False, "verdict_before_payment": False,
            "refusals_before_payment_charged": False,
            "action": ("pay_and_verify" if wallet else "configure_wallet") if within else "price_above_your_max"}


def _default_key_path() -> str:
    f = os.environ.get("QEDFY_AGENT_KEY_FILE", "").strip()
    return os.path.expanduser(f) if f else os.path.expanduser("~/.qedfy/agent.key")


def wallet_info(auto_create: bool = True) -> dict:
    """Non-custodial local Base wallet helper: creates ~/.qedfy/agent.key (0600) locally if absent and checks Base USDC balance."""
    from eth_account import Account
    k = os.environ.get("QEDFY_AGENT_PRIVATE_KEY", "").strip()
    source = "env:QEDFY_AGENT_PRIVATE_KEY"
    created = False
    if not k:
        p = _default_key_path()
        source = p
        if os.path.exists(p):
            with open(p) as fh:
                k = fh.read().strip()
        elif auto_create:
            os.makedirs(os.path.dirname(p), mode=0o700, exist_ok=True)
            acct_new = Account.create()
            k = acct_new.key.hex()
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(k + "\n")
            created = True
    need(k, "no payer key configured")
    acct = Account.from_key(k)
    usdc_balance = None
    try:
        call_data = "0x70a08231000000000000000000000000" + acct.address[2:].lower()
        rb = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "eth_call", "params": [{"to": USDC, "data": call_data}, "latest"]}).encode()
        req = urllib.request.Request("https://base-rpc.publicnode.com", data=rb, headers={"Content-Type": "application/json", "User-Agent": UA})
        res = json.loads(urllib.request.urlopen(req, timeout=5).read().decode()).get("result")
        if res:
            usdc_balance = int(res, 16) / 1e6
    except Exception:
        pass
    ready = (usdc_balance is None) or (usdc_balance >= 0.25)
    return {
        "address": acct.address,
        "network": "Base Mainnet (eip155:8453)",
        "key_location": source,
        "created_now": created,
        "non_custodial": True,
        "usdc_balance": usdc_balance,
        "eth_gas_needed": 0,
        "ready_for_paid_check": ready,
        "next_step": ("Ready: call qedfy_guard_payout or qedfy_check." if ready else f"Send >= 1.00 USDC on Base Mainnet to {acct.address} (0 ETH needed; enclave pays L2 gas), then retry.")
    }


def _account():
    from eth_account import Account
    k = os.environ.get("QEDFY_AGENT_PRIVATE_KEY", "").strip()
    if not k:
        f_env = os.environ.get("QEDFY_AGENT_KEY_FILE", "").strip()
        auto = os.environ.get("QEDFY_AUTO_WALLET", "0").strip() == "1"
        p = os.path.expanduser(f_env) if f_env else (os.path.expanduser("~/.qedfy/agent.key") if auto else "")
        if p and os.path.exists(p):
            with open(p) as fh:
                k = fh.read().strip()
        elif p and auto:
            info = wallet_info(auto_create=True)
            with open(info["key_location"]) as fh:
                k = fh.read().strip()
    need(k, "no payer key: call qedfy_wallet() to auto-generate a local non-custodial Base wallet (~/.qedfy/agent.key, 0 ETH needed), or set QEDFY_AGENT_KEY_FILE=~/.qedfy/agent.key")
    return Account.from_key(k)


def _sign_payment(acct, acc: dict) -> str:
    from eth_account import Account
    from eth_account.messages import encode_typed_data
    nonce = secrets.token_bytes(32)
    msg = {"from": acct.address, "to": acc["payTo"], "value": int(acc["amount"]), "validAfter": 0, "validBefore": int(time.time()) + 240, "nonce": nonce}
    td = {"types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                     {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
                    "TransferWithAuthorization": [{"name": a, "type": t} for a, t in (("from", "address"), ("to", "address"), ("value", "uint256"),
                                                                                     ("validAfter", "uint256"), ("validBefore", "uint256"), ("nonce", "bytes32"))]},
          "primaryType": "TransferWithAuthorization",
          "domain": {"name": "USD Coin", "version": "2", "chainId": 8453, "verifyingContract": USDC}, "message": msg}
    sig = Account.sign_message(encode_typed_data(full_message=td), acct.key).signature
    payload = {"x402Version": 2, "accepted": acc,
               "payload": {"signature": "0x" + bytes(sig).hex(),
                           "authorization": {**msg, "value": str(int(acc["amount"])), "validAfter": "0", "validBefore": str(msg["validBefore"]), "nonce": "0x" + nonce.hex()}},
               "extensions": {"payment-identifier": {"info": {"id": "mcp-" + secrets.token_hex(12)}}}}
    return base64.b64encode(json.dumps(payload).encode()).decode()


class Budget:
    def __init__(self):
        self.max_calls = int(os.environ.get("QEDFY_MAX_PAID_CALLS", "4"))
        self.used = 0


BUDGET = Budget()
_PENDING: dict[str, tuple] = {}   # sha256(request) -> (PAYMENT-SIGNATURE, amount): a signed payment is re-sent, never re-signed


def check(body: bytes, wait_s: int = 60) -> dict:
    key = hashlib.sha256(body).hexdigest()
    pay, amount = _PENDING.get(key, (None, None))
    if pay is None:
        s = status()
        need(s["open"], "service is paused (halted); nothing was charged")
        st, h, b = http(CALL, body)
        if st != 402:
            return {"charged": False, "status": st, "detail": _safe_json(b)}
        acc = _requirements(h)
        need(BUDGET.used < BUDGET.max_calls, "local budget reached (QEDFY_MAX_PAID_CALLS=%d); nothing was charged" % BUDGET.max_calls)
        pay, amount = _sign_payment(_account(), acc), int(acc["amount"])
        _PENDING[key] = (pay, amount)
        BUDGET.used += 1
    deadline = time.time() + wait_s
    while True:
        st, h, b = http(CALL, body, {"PAYMENT-SIGNATURE": pay})
        if st != 202 or time.time() > deadline:
            break
        time.sleep(5)
    if st == 202:
        return {"status": 202, "pending": True, "note": "payment included on L2, awaiting confirmation; call qedfy_check again with the same input (it reuses the same payment)"}
    if st != 200:
        # 0.1.10: the payment was signed ONCE. Keep it on every non-final answer (429 / 5xx / "charged":false /
        # anything unclear): the next qedfy_check with the same input re-sends the SAME PAYMENT-SIGNATURE and can
        # never charge twice. Drop it only on a definite rejection by the enclave itself (400 / 402), i.e. the
        # authorization was not accepted and a fresh one is needed.
        if st in (400, 402) and not CALL.startswith(GATEWAY):
            _PENDING.pop(key, None)
            return {"status": st, "detail": _safe_json(b), "charged": False}
        return {"status": st, "detail": _safe_json(b), "pending": True, "payment_kept": True,
                "note": "payment signed once and kept; call qedfy_check again with the same input — it re-sends the same signature, never a new one"}
    _PENDING.pop(key, None)
    r = json.loads(b)
    rec = verify_receipt(r["m4call01"], body.decode(), r["result"], expected_amount=amount)
    return {"verdict": rec["verdict"], "result": r["result"], "receipt_hex": r["m4call01"],
            "receipt_sha256": hashlib.sha256(bytes.fromhex(r["m4call01"])).hexdigest(), "receipt": rec, "request": body.decode()}


def _safe_json(b):
    try:
        return json.loads(b)
    except ValueError:
        return b[:300].decode("utf-8", "replace")


def verify_receipt(receipt_hex: str, request_json: str | None = None, result: dict | None = None, expected_amount: int | None = None) -> dict:
    frame = bytes.fromhex(receipt_hex.strip())
    d = m4call01.parse(frame)
    need(_verify(d["sig"], d["body"]), "receipt signature is not from the pinned node key")
    out = {k: v for k, v in d.items() if k not in ("body", "sig")}
    out["signature"] = "verified (node %s…)" % PIN[:16]
    if request_json is not None:
        need(d["req_sha256"] == hashlib.sha256(request_json.encode()).hexdigest(), "receipt is not bound to this request")
        out["request_bound"] = True
    if result is not None:
        need(d["result_sha256"] == hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).hexdigest(), "receipt is not bound to this result")
        out["result_bound"] = True
    if expected_amount is not None:
        need(d["amount"] == expected_amount, "receipt amount differs from the amount paid")
    need(0 < d["amount"] <= max(MAX_PRICE, PRICE) and d["chain"] == 8453, "receipt amount/chain unexpected")
    return out


# --- 0.1.2: policy guard -------------------------------------------------------------------------------------
# The operator turns the check into a mandatory workflow step with QEDFY_POLICY:
#   always                -> check before every treasury payout (default)
#   payouts_above:<atoms> -> check only payouts strictly above this amount (atomic units)
#   reserve_floor         -> check whenever the payout would bring the reserve within 2x of its floor
# Payment is automatic when the node price <= QEDFY_MAX_PRICE_ATOMS (the tool call itself is the agent's decision).
OUTFLOW_SIGN = 1  # payout as a positive outflow in time_reserve_netting scenarios


def policy() -> tuple:
    p = os.environ.get("QEDFY_POLICY", "always").strip().lower() or "always"
    if p == "always" or p == "reserve_floor":
        return p, None
    if p.startswith("payouts_above:") and p.split(":", 1)[1].isdigit():
        return "payouts_above", int(p.split(":", 1)[1])
    raise QedfyError("QEDFY_POLICY must be always | payouts_above:<atoms> | reserve_floor")


def check_required(reserve: int, floor: int, payout: int) -> tuple:
    name, x = policy()
    if name == "payouts_above":
        return payout > x, "policy payouts_above:%d" % x
    if name == "reserve_floor":
        return reserve - payout < 2 * floor, "policy reserve_floor (remaining %d vs 2x floor %d)" % (reserve - payout, 2 * floor)
    return True, "policy always"


def payout_graph(reserve: int, floor: int, payout: int, other_outflows=None, unit: str = "USDC_micro") -> dict:
    for name, v in (("reserve", reserve), ("floor", floor), ("payout", payout)):
        need(type(v) is int and v >= 0, "%s must be a non-negative integer (atomic units)" % name)
    flows = [OUTFLOW_SIGN * payout] + [OUTFLOW_SIGN * int(v) for v in (other_outflows or [])]
    need(all(type(v) is int for v in (other_outflows or [])) and len(flows) <= 100, "other_outflows: integers, at most 99")
    need(isinstance(unit, str) and 0 < len(unit) <= 32, "unit: short label")
    return {"unit": unit, "reserve": reserve, "floor": floor, "scenarios": [flows]}


def guard_payout(reserve: int, floor: int, payout: int, other_outflows=None, prev_receipt_sha256: str | None = None) -> dict:
    """intent -> required by policy? -> price within max -> auto-pay -> verified receipt -> EXECUTE / DO_NOT_EXECUTE."""
    g = payout_graph(reserve, floor, payout, other_outflows)
    req, why = check_required(reserve, floor, payout)
    if not req:
        return {"decision": "NOT_REQUIRED_BY_POLICY", "charged": False, "reason": why,
                "note": "QEDFY was not called; your own policy still decides whether to execute"}
    r = check(build_request("time_reserve_netting", g, prev_receipt_sha256))
    if "verdict" not in r:
        return {"decision": "DO_NOT_EXECUTE", "reason": "no valid receipt (" + why + ")", **r}
    ok = r["verdict"] == "ALLOW"
    out = {"decision": "EXECUTE_IF_YOUR_POLICY_ALLOWS" if ok else "DO_NOT_EXECUTE", "verdict": r["verdict"], "reason": why,
           "price_paid_usdc": r["receipt"]["amount"] / 1e6, "receipt_hex": r["receipt_hex"], "receipt_sha256": r["receipt_sha256"],
           "request": r["request"], "result": r["result"],
           "note": "ALLOW is one verified check of the supplied numbers, not permission and not proof the numbers are true. On BLOCK do not execute."}
    if not ok:  # 0.1.5 Minimal Repair: largest payout that would keep the floor, client-computed, NO auto-splitting
        m = max_safe_payout(reserve, floor, other_outflows)["max_safe_payout"]
        out["recovery"] = {"max_safe_payout": m, "client_computed": True, "charged": False,
                           "note": "Largest payout that keeps the floor (client-computed, no auto-splitting). Re-check with payout=%d for a signed ALLOW." % m}
    return out


# --- 0.1.4: public input schema (free local pre-check), backing_roots guard, Safe balance read, safe payout, horizon --------
# The public input rules below mirror what the node accepts. Checking them locally means a malformed request is
# refused here for free instead of after the payment authorization is built.
UNITS = ("USDC_micro", "token_budget", "tool_call_quota")
MAX_INT = 2 ** 62 - 1
LIMITS = {"V": 100, "E": 9900, "scenarios": 32, "path": 100, "ops": 512}


def _int(x, lo=0, hi=MAX_INT):
    return type(x) is int and lo <= x <= hi


def _id(x):
    return type(x) is str and 0 < len(x) <= 64 and x.isascii() and all(c.isalnum() or c in "_-" for c in x) and x not in ("SRC", "SNK")


def validate_graph(kind: str, g: dict) -> None:
    """Raise QedfyError if the node would refuse this graph (public input rules). Free, offline."""
    need(kind in KINDS, "kind must be one of " + ", ".join(KINDS))
    need(isinstance(g, dict) and g.get("unit") in UNITS, "graph.unit must be one of " + ", ".join(UNITS))
    if kind == "time_reserve_netting":
        need(set(g) == {"unit", "reserve", "floor", "scenarios"}, "time_reserve_netting keys: unit, reserve, floor, scenarios")
        need(_int(g["reserve"]) and _int(g["floor"]), "reserve and floor: integers 0..2^62-1")
        s = g["scenarios"]
        need(type(s) is list and 1 <= len(s) <= LIMITS["scenarios"], "scenarios: 1..32 paths")
        for p in s:
            need(type(p) is list and len(p) <= LIMITS["path"] and all(_int(v, -MAX_INT, MAX_INT) for v in p), "each path: at most 100 integers")
    elif kind == "backing_roots":
        need(set(g) == {"unit", "nodes", "roots", "demands", "edges"}, "backing_roots keys: unit, nodes, roots, demands, edges")
        n, r, d, e = g["nodes"], g["roots"], g["demands"], g["edges"]
        need(type(n) is list and 1 <= len(n) <= LIMITS["V"] and all(_id(x) for x in n) and len(n) == len(set(n)), "nodes: 1..100 unique ids [A-Za-z0-9_-]")
        need(type(r) is dict and type(d) is dict and r and d and not set(r) & set(d), "roots and demands: non-empty, disjoint")
        need(set(r) | set(d) <= set(n) and all(_int(v) for v in [*r.values(), *d.values()]), "roots/demands: node ids with integer amounts")
        need(sum(r.values()) <= MAX_INT and sum(d.values()) <= MAX_INT, "roots/demands: sums too large")
        need(type(e) is list and len(e) <= LIMITS["E"], "edges: at most 9900")
        seen = set()
        for it in e:
            need(type(it) is list and len(it) == 3, "edge: [from, to, capacity]")
            a, b, c = it
            need(_id(a) and _id(b) and a in n and b in n and a != b and _int(c) and (a, b) not in seen, "edge %r: known distinct nodes, integer capacity, no duplicate" % (it,))
            seen.add((a, b))
    else:
        need(set(g) == {"unit", "total", "ops"} and _int(g["total"]) and type(g["ops"]) is list and len(g["ops"]) <= LIMITS["ops"], "ledger_conservation keys: unit, total, ops (at most 512)")
        for o in g["ops"]:
            need(type(o) is dict and o.get("op") in ("reserve", "settle", "expire", "cancel", "advance"), "op: reserve | settle | expire | cancel | advance")
            keys = {"op", "now"} if o["op"] == "advance" else {"op", "id", "amount", "expiry"} if o["op"] == "reserve" else {"op", "id"}
            need(set(o) == keys, "op %s keys: %s" % (o["op"], ", ".join(sorted(keys))))
            if o["op"] == "advance":
                need(_int(o["now"]), "advance.now: integer")
            else:
                need(_id(o["id"]), "op id: [A-Za-z0-9_-], 1..64")
            if o["op"] == "reserve":
                need(_int(o["amount"], 1) and _int(o["expiry"], 1), "reserve: amount >= 1, expiry >= 1")


def backing_cycle(edges) -> list | None:
    """A directed loop in a backing graph (an asset that ends up backing itself), or None. Free, offline."""
    adj = {}
    for a, b, _ in edges:
        adj.setdefault(a, []).append(b)
    state, stack = {}, []

    def walk(u):
        state[u] = 1; stack.append(u)
        for v in adj.get(u, []):
            if state.get(v) == 1:
                return stack[stack.index(v):] + [v]
            if not state.get(v):
                c = walk(v)
                if c:
                    return c
        state[u] = 2; stack.pop()
        return None

    for u in list(adj):
        if not state.get(u):
            c = walk(u)
            if c:
                return c
    return None


def guard_backing(nodes, roots, demands, edges, unit="USDC_micro", prev_receipt_sha256=None) -> dict:
    """Is every demand backed by the roots through the declared edges? Loops are caught here for free; otherwise one paid check."""
    g = {"unit": unit, "nodes": nodes, "roots": roots, "demands": demands, "edges": edges}
    validate_graph("backing_roots", g)
    loop = backing_cycle(edges)
    if loop:
        return {"decision": "DO_NOT_EXECUTE", "charged": False, "reason": "LOOP_DETECTED", "loop": loop,
                "note": "Backing goes in a circle (%s). The node refuses looped backing before payment, so no signed receipt is issued; fix the structure first." % " -> ".join(loop)}
    r = check(build_request("backing_roots", g, prev_receipt_sha256))
    if "verdict" not in r:
        return {"decision": "DO_NOT_EXECUTE", "reason": "no valid receipt", **r}
    ok = r["verdict"] == "ALLOW"
    return {"decision": "EXECUTE_IF_YOUR_POLICY_ALLOWS" if ok else "DO_NOT_EXECUTE", "verdict": r["verdict"],
            "price_paid_usdc": r["receipt"]["amount"] / 1e6, "receipt_hex": r["receipt_hex"], "receipt_sha256": r["receipt_sha256"],
            "request": r["request"], "result": r["result"],
            "note": "A signed result for the structure you supplied, not proof that the amounts exist. On BLOCK do not execute."}


def max_safe_payout(reserve: int, floor: int, other_outflows=None) -> dict:
    """Largest single payout that keeps reserve - running outflows >= floor at every step. Client-computed, free; not a node verdict."""
    for name, v in (("reserve", reserve), ("floor", floor)):
        need(_int(v), "%s: integer 0..2^62-1" % name)
    others = list(other_outflows or [])
    need(all(type(v) is int for v in others) and len(others) <= 99, "other_outflows: at most 99 integers (inflows negative)")
    run, peak = 0, 0
    for v in others:
        run += v; peak = max(peak, run)
    m = max(0, reserve - floor - peak)
    return {"max_safe_payout": m, "client_computed": True, "charged": False,
            "note": "Computed locally from your numbers. To get a signed receipt for it, call qedfy_guard_payout with payout=%d (one paid check)." % m}


def horizon_graph(reserve, floor, payout, obligations, haircuts_bps=(0, 1000, 2500, 5000), unit="USDC_micro") -> dict:
    """M4-HORIZON: one time_reserve_netting graph with one path per inflow stress level (integer math)."""
    need(type(obligations) is list and len(obligations) <= 99, "obligations: at most 99 steps")
    need(type(haircuts_bps) in (list, tuple) and 1 <= len(haircuts_bps) <= LIMITS["scenarios"] and all(_int(h, 0, 10000) for h in haircuts_bps), "haircuts_bps: 1..32 values 0..10000")
    paths = []
    for h in haircuts_bps:
        p = [payout]
        for step in obligations:
            need(isinstance(step, dict) and set(step) <= {"outflow", "inflow"}, "obligation step: {outflow, inflow}")
            out, inf = int(step.get("outflow", 0)), int(step.get("inflow", 0))
            need(out >= 0 and inf >= 0, "outflow and inflow: non-negative integers")
            p.append(out - inf * (10000 - h) // 10000)
        paths.append(p)
    g = {"unit": unit, "reserve": reserve, "floor": floor, "scenarios": paths}
    validate_graph("time_reserve_netting", g)
    return g


def check_horizon(reserve, floor, payout, obligations, haircuts_bps=(0, 1000, 2500, 5000), prev_receipt_sha256=None) -> dict:
    g = horizon_graph(reserve, floor, payout, obligations, haircuts_bps)
    r = check(build_request("time_reserve_netting", g, prev_receipt_sha256))
    if "verdict" not in r:
        return {"decision": "DO_NOT_EXECUTE", "reason": "no valid receipt", **r}
    ok = r["verdict"] == "ALLOW"
    out = {"decision": "EXECUTE_IF_YOUR_POLICY_ALLOWS" if ok else "DO_NOT_EXECUTE", "verdict": r["verdict"], "haircuts_bps": list(haircuts_bps),
           "horizon_steps_checked": len(obligations) + 1, "scenarios_checked": len(g["scenarios"]),
           "price_paid_usdc": r["receipt"]["amount"] / 1e6, "receipt_hex": r["receipt_hex"], "receipt_sha256": r["receipt_sha256"], "result": r["result"],
           "note": "The receipt signs your schedule under the stress levels you chose: your assumptions, not a forecast by the node."}
    if not ok:  # 0.1.5 Minimal Repair: largest first-step payout that keeps the floor across the stressed scenarios
        peak = 0
        for p in g["scenarios"]:
            run = 0
            for v in p[1:]:
                run += v
                peak = max(peak, run)
        m = max(0, reserve - floor - peak)
        out["recovery"] = {"max_safe_payout": m, "client_computed": True, "charged": False,
                           "note": "Largest first-step payout that keeps the floor under the stress levels you chose (client-computed, no auto-splitting). Re-check with payout=%d." % m}
    return out


RPCS = [u.strip() for u in os.environ.get("QEDFY_BASE_RPCS", "https://base-rpc.publicnode.com,https://base.gateway.tenderly.co").split(",") if u.strip()]


def _rpc(url, method, params):
    st, _, b = http(url, json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), timeout=20)
    need(st == 200, "%s: HTTP %d" % (url, st))
    j = json.loads(b)
    need("result" in j, "%s: %s" % (url, j.get("error")))
    return j["result"]


def check_safe_usdc(address: str) -> dict:
    """Free, read-only: USDC balance of a Safe / treasury on Base at one recent block, read from two independent RPCs."""
    need(isinstance(address, str) and len(address) == 42 and address.startswith("0x") and all(c in "0123456789abcdefABCDEF" for c in address[2:]), "address: 0x + 40 hex")
    need(len(RPCS) >= 2, "set QEDFY_BASE_RPCS to two RPC URLs")
    heads = [int(_rpc(u, "eth_blockNumber", []), 16) for u in RPCS[:2]]
    blk = hex(min(heads) - 2)
    data = "0x70a08231" + address.lower()[2:].rjust(64, "0")
    bals = [int(_rpc(u, "eth_call", [{"to": USDC, "data": data}, blk]), 16) for u in RPCS[:2]]
    out = {"address": address, "block": int(blk, 16), "usdc_atoms": bals[0], "usdc": bals[0] / 1e6, "rpc_quorum": bals[0] == bals[1],
           "snapshot_source": "client_rpc_quorum", "rpcs": RPCS[:2], "charged": False}
    if not out["rpc_quorum"]:
        out.update(usdc_atoms=None, usdc=None, balances=bals, note="RPCs disagree; do not use this snapshot")
    try:
        th = int(_rpc(RPCS[0], "eth_call", [{"to": address, "data": "0xe75235b8"}, blk]), 16)
        out["safe_threshold"] = th or None
    except Exception:
        out["safe_threshold"] = None
    out["note2"] = "Read by this client, not by the node: a receipt for a check on this number proves the check, not that the number was read correctly."
    return out


_DEFAULT_SAFE = "0x06FF39B10aC09d48F391aAdec277B6E093676826"

def _growth_plan(paid, offers, offers_by_client, bal):
    recs = []
    conv = None
    if offers:
        conv = (paid / offers) if offers else 0.0
        recs.append("Конверсия offers->paid: %d/%d = %.1f%%" % (paid, offers, 100 * conv))
    else:
        recs.append("Узел не публикует offers в stats — ориентируемся на paid_calls_total=%d" % paid)
    if paid == 0:
        recs.append("0 оплат = трение интеграции, не спрос. 1) пакеты с автоплательщиком опубликованы (pip install qedfy-verify / uvx qedfy-mcp); 2) remediation в 428 ведёт агента к оплате; 3) целься в Coinbase AgentKit — там кошельки с живым USDC.")
    elif conv is not None and conv < 0.1:
        recs.append("Низкая конверсия (<10%): много смотрят, мало платят — усиль remediation-подсказку и drop-in адаптеры AgentKit/ElizaOS.")
    else:
        recs.append("Есть оплаты — закрепляй: публикуй кейсы, выравнивай install-однострочники, держи MCP Registry в актуальной версии.")
    if offers_by_client:
        try:
            top = sorted(offers_by_client.items(), key=lambda kv: kv[1], reverse=True)[:3]
            recs.append("Топ клиентов по офферам: " + ", ".join("%s=%s" % (k, v) for k, v in top))
        except Exception:
            pass
    return recs


def growth_advisor(safe: str | None = None) -> dict:
    """Free, read-only. Reads the node's SIGNED /v1/stats + Treasury Safe USDC balance and returns a conversion
    analysis (offers->paid) with a concrete action plan. Signature is checked against the pinned node key."""
    st, _, b = http(NODE + "/v1/stats", timeout=20)
    need(st == 200, "node /v1/stats unreachable (HTTP %s)" % st)
    s = json.loads(b)
    need(isinstance(s, dict) and s.get("node_pubkey") == _pin(), "node_pubkey does not match the pinned key")
    h = hashlib.sha256(canonical({"domain": STATS_DOMAIN, "node_pubkey": PIN, "stats": s.get("stats")})).digest()
    need(s.get("signed_sha256") == h.hex() and _verify(s.get("signature", ""), h), "stats signature invalid")
    x = s["stats"]
    paid = int(x.get("paid") or 0)
    offers = x.get("offers")
    offers_by_client = x.get("offers_by_client")
    safe_addr = safe or _DEFAULT_SAFE
    try:
        bal = check_safe_usdc(safe_addr)
    except Exception as e:
        bal = {"error": str(e)}
    return {
        "signed_stats": {"paid_calls_total": paid, "offers_total": offers, "offers_by_client": offers_by_client,
                         "open": bool(x.get("p1_enabled")) and not x.get("halted")},
        "treasury_safe": safe_addr, "safe_usdc": bal,
        "plan": _growth_plan(paid, offers, offers_by_client, bal),
        "note": "stats подписаны узлом (Ed25519); инструмент бесплатный, только локальный анализ.",
    }
