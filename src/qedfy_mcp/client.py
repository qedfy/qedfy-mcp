"""QEDFY P1 client: signed status, free 402 quote, paid check (x402 v2 exact, EIP-3009 USDC on Base), receipt verification."""
import base64
import hashlib
import json
import os
import secrets
import time
import urllib.error
import urllib.request

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from . import __version__
from . import m4call01

NODE = os.environ.get("QEDFY_NODE", "https://p8090.m357.opf-mainnet-rofl-35.rofl.app").rstrip("/")
PIN = os.environ.get("QEDFY_PINNED_NODE_PUBKEY", "ad284d1b606fcef165989ade94f4ad4c62bcb0f303b9d1dec7b42fe2ec10a660").strip().lower()
USDC = "0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913"
SAFE = "0x06ff39b10ac09d48f391aadec277b6e093676826"
PRICE = 250000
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


def http(url, body=None, hdr=None, timeout=90):
    h = {"Content-Type": "application/json", "User-Agent": UA, **(hdr or {})}
    r = urllib.request.Request(url, body, h, method="POST" if body is not None else "GET")
    try:
        with urllib.request.urlopen(r, timeout=timeout) as x:
            return x.status, {k.lower(): v for k, v in x.headers.items()}, x.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()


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
    need(acc["payTo"].lower() == SAFE and acc["amount"] == str(PRICE) and acc["network"] == "eip155:8453"
         and acc["asset"].lower() == USDC.lower(), "unexpected payment terms in 402")
    return acc


def quote(body: bytes) -> dict:
    st, h, b = http(NODE + "/v1/call", body)
    if st == 402:
        acc = _requirements(h)
        return {"charged": False, "status": 402, "price_usdc": PRICE / 1e6, "pay_to": acc["payTo"], "asset": "USDC",
                "network": acc["network"], "scheme": acc.get("scheme", "exact")}
    try:
        detail = json.loads(b)
    except ValueError:
        detail = b[:300].decode("utf-8", "replace")
    return {"charged": False, "status": st, "detail": detail}


def _account():
    from eth_account import Account
    k = os.environ.get("QEDFY_AGENT_PRIVATE_KEY", "").strip()
    f = os.environ.get("QEDFY_AGENT_KEY_FILE", "").strip()
    if not k and f:
        with open(os.path.expanduser(f)) as fh:
            k = fh.read().strip()
    need(k, "no payer key: set QEDFY_AGENT_PRIVATE_KEY or QEDFY_AGENT_KEY_FILE (a wallet holding USDC on Base; no ETH needed)")
    return Account.from_key(k)


def _sign_payment(acct, acc: dict) -> str:
    from eth_account import Account
    from eth_account.messages import encode_typed_data
    nonce = secrets.token_bytes(32)
    msg = {"from": acct.address, "to": acc["payTo"], "value": PRICE, "validAfter": 0, "validBefore": int(time.time()) + 240, "nonce": nonce}
    td = {"types": {"EIP712Domain": [{"name": "name", "type": "string"}, {"name": "version", "type": "string"},
                                     {"name": "chainId", "type": "uint256"}, {"name": "verifyingContract", "type": "address"}],
                    "TransferWithAuthorization": [{"name": a, "type": t} for a, t in (("from", "address"), ("to", "address"), ("value", "uint256"),
                                                                                     ("validAfter", "uint256"), ("validBefore", "uint256"), ("nonce", "bytes32"))]},
          "primaryType": "TransferWithAuthorization",
          "domain": {"name": "USD Coin", "version": "2", "chainId": 8453, "verifyingContract": USDC}, "message": msg}
    sig = Account.sign_message(encode_typed_data(full_message=td), acct.key).signature
    payload = {"x402Version": 2, "accepted": acc,
               "payload": {"signature": "0x" + bytes(sig).hex(),
                           "authorization": {**msg, "value": str(PRICE), "validAfter": "0", "validBefore": str(msg["validBefore"]), "nonce": "0x" + nonce.hex()}},
               "extensions": {"payment-identifier": {"info": {"id": "mcp-" + secrets.token_hex(12)}}}}
    return base64.b64encode(json.dumps(payload).encode()).decode()


class Budget:
    def __init__(self):
        self.max_calls = int(os.environ.get("QEDFY_MAX_PAID_CALLS", "4"))
        self.used = 0


BUDGET = Budget()
_PENDING: dict[str, str] = {}   # sha256(request) -> PAYMENT-SIGNATURE, so a pending call is retried, never paid twice


def check(body: bytes, wait_s: int = 60) -> dict:
    key = hashlib.sha256(body).hexdigest()
    pay = _PENDING.get(key)
    if pay is None:
        s = status()
        need(s["open"], "service is paused (halted); nothing was charged")
        st, h, b = http(NODE + "/v1/call", body)
        if st != 402:
            return {"charged": False, "status": st, "detail": _safe_json(b)}
        acc = _requirements(h)
        need(BUDGET.used < BUDGET.max_calls, "local budget reached (QEDFY_MAX_PAID_CALLS=%d); nothing was charged" % BUDGET.max_calls)
        pay = _sign_payment(_account(), acc)
        _PENDING[key] = pay
        BUDGET.used += 1
    deadline = time.time() + wait_s
    while True:
        st, h, b = http(NODE + "/v1/call", body, {"PAYMENT-SIGNATURE": pay})
        if st != 202 or time.time() > deadline:
            break
        time.sleep(5)
    if st == 202:
        return {"status": 202, "pending": True, "note": "payment included on L2, awaiting confirmation; call qedfy_check again with the same input (it reuses the same payment)"}
    if st != 200:
        if st in (429, 503) or b'"charged":false' in b.replace(b" ", b""):
            _PENDING.pop(key, None)
        return {"status": st, "detail": _safe_json(b)}
    _PENDING.pop(key, None)
    r = json.loads(b)
    rec = verify_receipt(r["m4call01"], body.decode(), r["result"])
    return {"verdict": rec["verdict"], "result": r["result"], "receipt_hex": r["m4call01"],
            "receipt_sha256": hashlib.sha256(bytes.fromhex(r["m4call01"])).hexdigest(), "receipt": rec, "request": body.decode()}


def _safe_json(b):
    try:
        return json.loads(b)
    except ValueError:
        return b[:300].decode("utf-8", "replace")


def verify_receipt(receipt_hex: str, request_json: str | None = None, result: dict | None = None) -> dict:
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
    need(d["amount"] == PRICE and d["chain"] == 8453, "receipt amount/chain unexpected")
    return out
