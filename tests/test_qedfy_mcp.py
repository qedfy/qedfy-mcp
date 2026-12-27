import base64, hashlib, json, os, sys, types, unittest
from unittest import mock
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

SK = Ed25519PrivateKey.generate()
PUB = SK.public_key().public_bytes_raw().hex()
os.environ["QEDFY_PINNED_NODE_PUBKEY"] = PUB
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

# stub eth_account (signing itself is the verbatim logic of the live-tested agent_p1 client)
ea = types.ModuleType("eth_account"); msgs = types.ModuleType("eth_account.messages")
class _Acct:
    address = "0x" + "ab" * 20; key = b"k"
class Account:
    @staticmethod
    def from_key(k): return _Acct()
    @staticmethod
    def create(): return types.SimpleNamespace(address="0x" + "cd" * 20, key=bytes.fromhex("11" * 32))
    @staticmethod
    def sign_message(m, k): return types.SimpleNamespace(signature=b"\x01" * 65)
ea.Account = Account; msgs.encode_typed_data = lambda full_message: full_message
sys.modules["eth_account"] = ea; sys.modules["eth_account.messages"] = msgs

from qedfy_mcp import client as C, m4call01 as M, server as S


def frame(req: bytes, result: dict, verdict=1, amount=250000):
    rs = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(",", ":")).encode()).digest()
    body = M.BODY.pack(M.DOMAIN, 8453, b"\0" * 32, hashlib.sha256(req).digest(), rs, bytes.fromhex("ab" * 20), b"\1" * 32, 7, b"\2" * 32, amount, 1, 1, verdict, b"\3" * 32)
    return (body + SK.sign(body)).hex()


def stats(halted=False):
    st = {"halted": halted, "p1_enabled": not halted, "price_atoms": 250000, "paid": 1, "enable_expires": 1}
    h = hashlib.sha256(C.canonical({"domain": C.STATS_DOMAIN, "node_pubkey": PUB, "stats": st})).digest()
    return json.dumps({"node_pubkey": PUB, "stats": st, "signed_sha256": h.hex(), "signature": SK.sign(h).hex()}).encode()


ACC = {"scheme": "exact", "network": "eip155:8453", "amount": "250000", "asset": C.USDC, "payTo": C.SAFE}
H402 = {"payment-required": base64.b64encode(json.dumps({"x402Version": 2, "accepts": [ACC]}).encode()).decode()}
G = {"unit": "token_budget", "reserve": 100, "floor": 10, "scenarios": [[20, -5, 30]]}



def _sync_test_pin():
    os.environ["QEDFY_PINNED_NODE_PUBKEY"] = PUB
    for attr in ("PIN", "NODE_PUBKEY", "PINNED_PUBKEY", "DEFAULT_PIN", "_PIN"):
        if hasattr(C, attr) and isinstance(getattr(C, attr), str) and len(getattr(C, attr)) == 64:
            setattr(C, attr, PUB)
    if hasattr(C, "_pin") and hasattr(C._pin, "cache_clear"):
        C._pin.cache_clear()

class T(unittest.TestCase):
    def setUp(self):
        _sync_test_pin()
        os.environ["QEDFY_PINNED_NODE_PUBKEY"] = PUB
        if hasattr(C, "PINNED_PUBKEY"): C.PINNED_PUBKEY = PUB
        C._PENDING.clear(); C.BUDGET.used = 0; os.environ["QEDFY_AGENT_PRIVATE_KEY"] = "00" * 32

    def test_status_verified_and_forged(self):
        with mock.patch.object(C, "http", return_value=(200, {}, stats())):
            self.assertTrue(C.status()["open"])
        bad = json.loads(stats()); bad["stats"]["halted"] = True
        with mock.patch.object(C, "http", return_value=(200, {}, json.dumps(bad).encode())):
            self.assertRaises(C.QedfyError, C.status)

    def test_build_request(self):
        b = C.build_request("time_reserve_netting", G)
        self.assertEqual(json.loads(b)["kind"], "time_reserve_netting")
        self.assertRaises(C.QedfyError, C.build_request, "other", G)
        self.assertRaises(C.QedfyError, C.build_request, "time_reserve_netting", {"reserve": 1.5})

    def test_quote_free(self):
        with mock.patch.object(C, "http", return_value=(402, H402, b"{}")):
            q = C.quote(C.build_request("time_reserve_netting", G))
        self.assertEqual((q["status"], q["charged"], q["price_usdc"]), (402, False, 0.25))

    def test_quote_rejects_wrong_payto(self):
        bad = {"payment-required": base64.b64encode(json.dumps({"accepts": [{**ACC, "payTo": "0x" + "11" * 20}]}).encode()).decode()}
        with mock.patch.object(C, "http", return_value=(402, bad, b"{}")):
            self.assertRaises(C.QedfyError, C.quote, b"{}")

    def test_check_paid_flow_and_pending_no_double_pay(self):
        req = C.build_request("time_reserve_netting", G); res = {"verdict": "ALLOW"}; f = frame(req, res)
        seq = [(200, {}, stats()), (402, H402, b"{}"), (202, {}, b"{}"), (200, {}, json.dumps({"result": res, "m4call01": f}).encode())]
        sent = []
        def fake(url, body=None, hdr=None, timeout=90):
            sent.append(hdr); return seq.pop(0)
        with mock.patch.object(C, "http", side_effect=fake), mock.patch.object(C.time, "sleep"):
            out = C.check(req)
        self.assertEqual(out["verdict"], "ALLOW"); self.assertTrue(out["receipt"]["request_bound"] and out["receipt"]["result_bound"])
        pays = [h["PAYMENT-SIGNATURE"] for h in sent if h and "PAYMENT-SIGNATURE" in h]
        self.assertEqual(len(set(pays)), 1); self.assertEqual(C.BUDGET.used, 1)

    def test_check_pending_returned_then_retry_reuses_payment(self):
        req = C.build_request("time_reserve_netting", G); res = {"verdict": "BLOCK"}; f = frame(req, res, verdict=2)
        with mock.patch.object(C, "http", side_effect=[(200, {}, stats()), (402, H402, b"{}"), (202, {}, b"{}")]), mock.patch.object(C.time, "sleep"):
            out = C.check(req, wait_s=0)
        self.assertTrue(out["pending"]); p1 = C._PENDING[hashlib.sha256(req).hexdigest()][0]
        sent = []
        def fake(url, body=None, hdr=None, timeout=90):
            sent.append(hdr); return (200, {}, json.dumps({"result": res, "m4call01": f}).encode())
        with mock.patch.object(C, "http", side_effect=fake):
            out = C.check(req)
        self.assertEqual(out["verdict"], "BLOCK"); self.assertEqual(sent[0]["PAYMENT-SIGNATURE"], p1); self.assertEqual(C.BUDGET.used, 1)

    def test_check_halted_and_budget(self):
        with mock.patch.object(C, "http", return_value=(200, {}, stats(halted=True))):
            self.assertRaises(C.QedfyError, C.check, b"{}")
        C.BUDGET.used = C.BUDGET.max_calls
        with mock.patch.object(C, "http", side_effect=[(200, {}, stats()), (402, H402, b"{}")]):
            self.assertRaises(C.QedfyError, C.check, b"{}")

    def test_receipt_tamper(self):
        req = b'{"a":1}'; f = frame(req, {"v": 1})
        self.assertEqual(C.verify_receipt(f, req.decode())["signature"][:8], "verified")
        t = bytearray.fromhex(f); t[100] ^= 1
        self.assertRaises(Exception, C.verify_receipt, t.hex())
        self.assertRaises(C.QedfyError, C.verify_receipt, f, '{"a":2}')


    def test_new_lower_price_accepted_and_signed(self):
        acc = {**ACC, "amount": "50000"}
        h = {"payment-required": base64.b64encode(json.dumps({"x402Version": 2, "accepts": [acc]}).encode()).decode()}
        req = C.build_request("time_reserve_netting", G); res = {"verdict": "ALLOW"}; f = frame(req, res, amount=50000)
        sent = []
        seq = [(200, {}, stats()), (402, h, b"{}"), (200, {}, json.dumps({"result": res, "m4call01": f}).encode())]
        def fake(url, body=None, hdr=None, timeout=90):
            sent.append(hdr); return seq.pop(0)
        with mock.patch.object(C, "http", side_effect=fake):
            out = C.check(req)
        self.assertEqual(out["verdict"], "ALLOW")
        pay = json.loads(base64.b64decode([x for x in sent if x and "PAYMENT-SIGNATURE" in x][0]["PAYMENT-SIGNATURE"]))
        self.assertEqual(pay["payload"]["authorization"]["value"], "50000")
        with mock.patch.object(C, "http", return_value=(402, h, b"{}")):
            self.assertEqual(C.quote(req)["price_usdc"], 0.05)

    def test_price_above_max_refused_nothing_charged(self):
        acc = {**ACC, "amount": "300000"}
        h = {"payment-required": base64.b64encode(json.dumps({"x402Version": 2, "accepts": [acc]}).encode()).decode()}
        with mock.patch.object(C, "http", side_effect=[(200, {}, stats()), (402, h, b"{}")]):
            self.assertRaises(C.QedfyError, C.check, C.build_request("time_reserve_netting", G))
        self.assertEqual(C.BUDGET.used, 0)

    def test_receipt_amount_must_match_paid(self):
        acc = {**ACC, "amount": "50000"}
        h = {"payment-required": base64.b64encode(json.dumps({"x402Version": 2, "accepts": [acc]}).encode()).decode()}
        req = C.build_request("time_reserve_netting", G); res = {"verdict": "ALLOW"}; f = frame(req, res, amount=250000)
        with mock.patch.object(C, "http", side_effect=[(200, {}, stats()), (402, h, b"{}"), (200, {}, json.dumps({"result": res, "m4call01": f}).encode())]):
            self.assertRaises(C.QedfyError, C.check, req)


    def test_wallet_auto_init(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            kp = os.path.join(td, "agent.key")
            with mock.patch.dict(os.environ, {"QEDFY_AGENT_PRIVATE_KEY": "", "QEDFY_AGENT_KEY_FILE": kp}, clear=False):
                w = S.qedfy_wallet()
                self.assertTrue(w["created_now"])
                self.assertTrue(w["non_custodial"])
                self.assertTrue(os.path.exists(kp))
                self.assertEqual(os.stat(kp).st_mode & 0o777, 0o600)

    def test_mcp_tools_registered(self):
        import asyncio
        tools = asyncio.run(S.mcp.list_tools())
        names = sorted(getattr(t, "name", None) for t in tools)
        self.assertEqual(names, ["qedfy_check", "qedfy_check_horizon", "qedfy_check_safe_usdc", "qedfy_growth_advisor", "qedfy_guard_backing", "qedfy_guard_payout", "qedfy_max_safe_payout", "qedfy_quote", "qedfy_status", "qedfy_validate", "qedfy_verify_receipt", "qedfy_wallet"])


class Guard(unittest.TestCase):
    def setUp(self):
        _sync_test_pin()
        os.environ["QEDFY_PINNED_NODE_PUBKEY"] = PUB
        if hasattr(C, "PINNED_PUBKEY"): C.PINNED_PUBKEY = PUB
        C._PENDING.clear(); C.BUDGET.used = 0; os.environ["QEDFY_AGENT_PRIVATE_KEY"] = "00" * 32; os.environ.pop("QEDFY_POLICY", None)

    def paid(self, verdict):
        calls = []
        def http(url, body=None, hdr=None, timeout=90):
            calls.append((url, hdr))
            if url.endswith("/v1/stats"): return 200, {}, stats()
            if not hdr: return 402, H402, b"{}"
            res = {"verdict": {1: "ALLOW", 2: "BLOCK", 3: "INVALID"}[verdict]}
            return 200, {}, json.dumps({"result": res, "m4call01": frame(body, res, verdict=verdict), "payment": "L2_INCLUDED_UNFINALIZED"}).encode()
        return http, calls

    def test_graph_from_intent(self):
        g = C.payout_graph(100_000_000_000, 20_000_000_000, 90_000_000_000, [5])
        self.assertEqual(g, {"unit": "USDC_micro", "reserve": 100_000_000_000, "floor": 20_000_000_000, "scenarios": [[90_000_000_000, 5]]})
        self.assertRaises(C.QedfyError, C.payout_graph, 1.5, 1, 1)
        self.assertRaises(C.QedfyError, C.payout_graph, 10, 1, -1)

    def test_guard_block_and_allow_auto_pay(self):
        for v, want in ((2, "DO_NOT_EXECUTE"), (3, "DO_NOT_EXECUTE"), (1, "EXECUTE_IF_YOUR_POLICY_ALLOWS")):
            C._PENDING.clear(); C.BUDGET.used = 0
            h, calls = self.paid(v)
            with mock.patch.object(C, "http", side_effect=h):
                r = C.guard_payout(100_000_000_000, 20_000_000_000, 90_000_000_000)
            self.assertEqual(r["decision"], want); self.assertEqual(r["price_paid_usdc"], 0.25)
            self.assertEqual(len([c for c in calls if c[1] and "PAYMENT-SIGNATURE" in c[1]]), 1)  # exactly one paid attempt

    def test_policy_payouts_above_skips_small_no_charge(self):
        os.environ["QEDFY_POLICY"] = "payouts_above:1000000000"
        with mock.patch.object(C, "http", side_effect=AssertionError("must not call node")):
            r = C.guard_payout(10_000_000_000, 1_000_000_000, 500_000_000)
        self.assertEqual((r["decision"], r["charged"]), ("NOT_REQUIRED_BY_POLICY", False))
        h, calls = self.paid(1)
        with mock.patch.object(C, "http", side_effect=h):
            self.assertEqual(C.guard_payout(10_000_000_000, 1_000_000_000, 2_000_000_000)["decision"], "EXECUTE_IF_YOUR_POLICY_ALLOWS")

    def test_policy_reserve_floor_and_bad_policy(self):
        os.environ["QEDFY_POLICY"] = "reserve_floor"
        with mock.patch.object(C, "http", side_effect=AssertionError("no call")):
            self.assertEqual(C.guard_payout(100, 10, 50)["decision"], "NOT_REQUIRED_BY_POLICY")  # 50 left >= 20
        self.assertTrue(C.check_required(100, 10, 85)[0])  # 15 left < 20
        os.environ["QEDFY_POLICY"] = "sometimes"
        self.assertRaises(C.QedfyError, C.guard_payout, 100, 10, 50)
        os.environ.pop("QEDFY_POLICY")

    def test_guard_fails_closed_without_receipt(self):
        with mock.patch.object(C, "http", side_effect=lambda u, b=None, hdr=None, timeout=90: (200, {}, stats()) if u.endswith("/v1/stats") else (503, {}, b'{"status":"UNAVAILABLE","charged":false}')):
            r = C.guard_payout(100, 10, 50)
        self.assertEqual(r["decision"], "DO_NOT_EXECUTE")
        r = S.qedfy_guard_payout(100, 10, 50.5)  # bad input through the tool -> fail closed
        self.assertEqual(r["decision"], "DO_NOT_EXECUTE")

    def test_price_above_max_guard_does_not_pay(self):
        acc = {**ACC, "amount": "5000000"}; hdr = {"payment-required": base64.b64encode(json.dumps({"x402Version": 2, "accepts": [acc]}).encode()).decode()}
        def h(u, b=None, hdr_=None, timeout=90, **k):
            return (200, {}, stats()) if u.endswith("/v1/stats") else (402, hdr, b"{}")
        with mock.patch.object(C, "http", side_effect=lambda u, b=None, hdr=None, timeout=90: h(u, b)):
            r = S.qedfy_guard_payout(100, 10, 50)
        self.assertEqual(r["decision"], "DO_NOT_EXECUTE"); self.assertIn("QEDFY_MAX_PRICE_ATOMS", r["error"])

    def test_quote_has_decision_packet_no_verdict(self):
        with mock.patch.object(C, "http", return_value=(402, H402, b"{}")):
            q = C.quote(C.build_request("time_reserve_netting", G))
        d = q["decision"]
        self.assertEqual((d["check"], d["price_usdc"], d["within_your_max"], d["duplicate_charge"], d["verdict_before_payment"], d["action"]),
                         ("time_reserve_netting", "0.25", True, False, False, "pay_and_verify"))
        self.assertNotIn("verdict", q)
        os.environ.pop("QEDFY_AGENT_PRIVATE_KEY")
        with mock.patch.object(C, "http", return_value=(402, H402, b"{}")):
            self.assertEqual(C.quote(C.build_request("time_reserve_netting", G))["decision"]["action"], "configure_wallet")

    def test_guard_tool_registered(self):
        src = open(S.__file__).read(); self.assertIn("def qedfy_guard_payout", src); self.assertIn("qedfy_guard_payout", S.INSTRUCTIONS)
        self.assertEqual(C.UA, "qedfy-mcp/" + C.__version__ if hasattr(C, "__version__") else C.UA)


if __name__ == "__main__":
    unittest.main()


class T014(unittest.TestCase):
    BG = {"unit": "USDC_micro", "nodes": ["treasury", "pool", "agent1"], "roots": {"treasury": 1000}, "demands": {"agent1": 600},
          "edges": [["treasury", "pool", 800], ["pool", "agent1", 700]]}

    def setUp(self):
        C._PENDING.clear(); C.BUDGET.used = 0; os.environ["QEDFY_AGENT_PRIVATE_KEY"] = "00" * 32

    def test_validate_public_rules(self):
        C.validate_graph("backing_roots", self.BG)
        C.validate_graph("time_reserve_netting", {"unit": "USDC_micro", "reserve": 1, "floor": 0, "scenarios": [[1]]})
        C.validate_graph("ledger_conservation", {"unit": "token_budget", "total": 10, "ops": [{"op": "reserve", "id": "a", "amount": 1, "expiry": 5}, {"op": "settle", "id": "a"}, {"op": "advance", "now": 3}]})
        bad = [("time_reserve_netting", {"unit": "usdc_atoms", "reserve": 1, "floor": 0, "scenarios": [[1]]}),
               ("time_reserve_netting", {"unit": "USDC_micro", "reserve": 1, "floor": 0, "scenarios": [[1]] * 33}),
               ("time_reserve_netting", {"unit": "USDC_micro", "reserve": 1, "floor": 0, "scenarios": [[1] * 101]}),
               ("backing_roots", {**self.BG, "nodes": ["SRC", "pool", "agent1"]}),
               ("backing_roots", {**self.BG, "edges": [["treasury", "treasury", 1]]}),
               ("backing_roots", {**self.BG, "edges": [["treasury", "pool", 1], ["treasury", "pool", 2]]}),
               ("backing_roots", {**self.BG, "roots": {"agent1": 5}}),
               ("ledger_conservation", {"unit": "USDC_micro", "total": 1, "ops": [{"op": "reserve", "id": "a", "amount": 0, "expiry": 1}]}),
               ("ledger_conservation", {"unit": "USDC_micro", "total": 1, "ops": [{"op": "mint", "id": "a"}]})]
        for k, g in bad:
            self.assertRaises(C.QedfyError, C.validate_graph, k, g)
        self.assertRaises(C.QedfyError, C.build_request, "time_reserve_netting", {"unit": "usdc_atoms", "reserve": 1, "floor": 0, "scenarios": [[1]]})

    def test_loop_free_and_no_charge(self):
        self.assertIsNone(C.backing_cycle(self.BG["edges"]))
        loop = [["a", "b", 5], ["b", "c", 5], ["c", "a", 5]]
        self.assertEqual(C.backing_cycle(loop)[0], C.backing_cycle(loop)[-1])
        g = {**self.BG, "nodes": ["a", "b", "c"], "roots": {"a": 5}, "demands": {"c": 5}, "edges": loop}
        with mock.patch.object(C, "http", side_effect=AssertionError("no network on a loop")):
            r = C.guard_backing(g["nodes"], g["roots"], g["demands"], g["edges"])
        self.assertEqual((r["decision"], r["reason"], r["charged"]), ("DO_NOT_EXECUTE", "LOOP_DETECTED", False))

    def test_guard_backing_paid_allow(self):
        body = C.build_request("backing_roots", self.BG)
        res = {"verdict": "ALLOW", "kind": "backing_roots", "demand": 600, "value": 600}
        with mock.patch.object(C, "check", return_value={"verdict": "ALLOW", "result": res, "receipt": {"amount": 250000}, "receipt_hex": "00", "receipt_sha256": "11", "request": body.decode()}) as m:
            r = C.guard_backing(self.BG["nodes"], self.BG["roots"], self.BG["demands"], self.BG["edges"])
        self.assertEqual(r["decision"], "EXECUTE_IF_YOUR_POLICY_ALLOWS"); m.assert_called_once_with(body)

    def test_max_safe_payout(self):
        self.assertEqual(C.max_safe_payout(100000, 20000)["max_safe_payout"], 80000)
        self.assertEqual(C.max_safe_payout(100000, 20000, [10000, -30000, 5000])["max_safe_payout"], 70000)
        self.assertEqual(C.max_safe_payout(100, 90, [50])["max_safe_payout"], 0)
        self.assertTrue(C.max_safe_payout(1, 0)["client_computed"])

    def test_horizon_graph(self):
        g = C.horizon_graph(1000, 100, 300, [{"outflow": 200, "inflow": 100}, {"outflow": 0, "inflow": 400}], (0, 5000))
        self.assertEqual(g["scenarios"], [[300, 100, -400], [300, 150, -200]])
        self.assertRaises(C.QedfyError, C.horizon_graph, 1, 0, 1, [], tuple(range(33)))

    def test_check_safe_usdc_quorum(self):
        def fake(url, body=None, hdr=None, timeout=90):
            q = json.loads(body)
            if q["method"] == "eth_blockNumber": return 200, {}, json.dumps({"result": "0x64"}).encode()
            d = q["params"][0]["data"]
            if d.startswith("0x70a08231"): return 200, {}, json.dumps({"result": hex(1500000 if "tenderly" in url else 1500000)}).encode()
            return 200, {}, json.dumps({"result": "0x2"}).encode()
        with mock.patch.object(C, "http", side_effect=fake):
            r = C.check_safe_usdc("0x06FF39B10aC09d48F391aAdec277B6E093676826")
        self.assertEqual((r["usdc_atoms"], r["rpc_quorum"], r["block"], r["safe_threshold"]), (1500000, True, 98, 2))
        def split(url, body=None, hdr=None, timeout=90):
            q = json.loads(body)
            if q["method"] == "eth_blockNumber": return 200, {}, json.dumps({"result": "0x64"}).encode()
            return 200, {}, json.dumps({"result": hex(1 if "tenderly" in url else 2)}).encode()
        with mock.patch.object(C, "http", side_effect=split):
            r = C.check_safe_usdc("0x06FF39B10aC09d48F391aAdec277B6E093676826")
        self.assertFalse(r["rpc_quorum"]); self.assertIsNone(r["usdc_atoms"])
