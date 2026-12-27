"""0.1.10: a signed payment is re-sent, never re-signed (gateway false 503 / charged:false must not cause a second charge)."""
import hashlib, json, os, sys, unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(__file__))
import test_qedfy_mcp as B   # reuses stubs, keys, frame(), stats(), H402, G
C = B.C


class NoDoublePay(B.T):
    def _run(self, seq):
        sent = []
        def fake(url, body=None, hdr=None, timeout=90):
            sent.append((url, hdr)); return seq.pop(0)
        return sent, fake

    def test_default_pays_direct_to_enclave_not_gateway(self):
        self.assertTrue(C.CALL.startswith(C.NODE)); self.assertNotIn("api.qedfy.com", C.CALL)

    def test_503_charged_false_keeps_payment_and_retry_reuses_it(self):
        req = C.build_request("time_reserve_netting", B.G); res = {"verdict": "ALLOW"}; f = B.frame(req, res)
        seq = [(200, {}, B.stats()), (402, B.H402, b"{}"), (503, {}, b'{"error":"ENCLAVE_UPSTREAM_UNAVAILABLE","charged":false}')]
        sent, fake = self._run(seq)
        with mock.patch.object(C, "http", side_effect=fake), mock.patch.object(C.time, "sleep"):
            out = C.check(req, wait_s=0)
        self.assertTrue(out.get("payment_kept")); self.assertIn(hashlib.sha256(req).hexdigest(), C._PENDING)
        p1 = [h["PAYMENT-SIGNATURE"] for _, h in sent if h and "PAYMENT-SIGNATURE" in h][0]
        seq2 = [(200, {}, json.dumps({"result": res, "m4call01": f}).encode())]
        sent2, fake2 = self._run(seq2)
        with mock.patch.object(C, "http", side_effect=fake2), mock.patch.object(C, "_sign_payment", side_effect=AssertionError("must not re-sign")):
            out2 = C.check(req)
        self.assertEqual(out2["verdict"], "ALLOW"); self.assertEqual(sent2[0][1]["PAYMENT-SIGNATURE"], p1); self.assertEqual(C.BUDGET.used, 1)

    def test_429_and_504_keep_payment(self):
        for code in (429, 504, 500):
            C._PENDING.clear(); C.BUDGET.used = 0
            req = C.build_request("time_reserve_netting", B.G)
            sent, fake = self._run([(200, {}, B.stats()), (402, B.H402, b"{}"), (code, {}, b"{}")])
            with mock.patch.object(C, "http", side_effect=fake), mock.patch.object(C.time, "sleep"):
                out = C.check(req, wait_s=0)
            self.assertTrue(out.get("payment_kept"), code); self.assertIn(hashlib.sha256(req).hexdigest(), C._PENDING)

    def test_network_error_after_signing_keeps_payment(self):
        req = C.build_request("time_reserve_netting", B.G)
        seq = [(200, {}, B.stats()), (402, B.H402, b"{}")]
        def fake(url, body=None, hdr=None, timeout=90):
            if hdr and "PAYMENT-SIGNATURE" in hdr: raise OSError("connection reset")
            return seq.pop(0)
        with mock.patch.object(C, "http", side_effect=fake), mock.patch.object(C.time, "sleep"):
            with self.assertRaises(OSError):
                C.check(req, wait_s=0)
        self.assertIn(hashlib.sha256(req).hexdigest(), C._PENDING)

    def test_enclave_definite_reject_drops_payment(self):
        req = C.build_request("time_reserve_netting", B.G)
        sent, fake = self._run([(200, {}, B.stats()), (402, B.H402, b"{}"), (400, {}, b'{"error":"bad signature"}')])
        with mock.patch.object(C, "http", side_effect=fake), mock.patch.object(C.time, "sleep"):
            out = C.check(req, wait_s=0)
        self.assertEqual(out["charged"], False); self.assertNotIn(hashlib.sha256(req).hexdigest(), C._PENDING)


if __name__ == "__main__":
    unittest.main()
