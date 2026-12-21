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


class T(unittest.TestCase):
    def setUp(self):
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
        self.assertTrue(out["pending"]); p1 = C._PENDING[hashlib.sha256(req).hexdigest()]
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

    def test_mcp_tools_registered(self):
        import asyncio
        tools = asyncio.run(S.mcp.list_tools())
        names = sorted(getattr(t, "name", None) for t in tools)
        self.assertEqual(names, ["qedfy_check", "qedfy_quote", "qedfy_status", "qedfy_verify_receipt"])


if __name__ == "__main__":
    unittest.main()
