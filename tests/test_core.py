import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.request
import urllib.error

tempfile.tempdir = str(Path(__file__).resolve().parents[1] / "qa-temp")
Path(tempfile.tempdir).mkdir(exist_ok=True)

from askpaw.storage import Store, dpapi, note_markdown
from askpaw.auth import Auth, transaction, validate_callback, ISSUER
from askpaw.network import HTTP, ServiceError, sse_events, stream_response
from askpaw.bridge import Bridge, export_extension, PORT


class StorageTests(unittest.TestCase):
    def test_credentials_encrypted_and_disconnect_preserves_notes(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp))
            store.save_credentials({"access_token": "secret-unit-test"})
            self.assertNotIn(b"secret-unit-test", (Path(temp)/"account.bin").read_bytes())
            self.assertEqual(store.load_credentials()["access_token"], "secret-unit-test")
            store.save_note({"title": "中文笔记", "messages": []})
            host = store.data["host_id"]
            store.disconnect()
            loaded = Store(Path(temp))
            self.assertIsNone(loaded.load_credentials())
            self.assertEqual(loaded.data["host_id"], host)
            self.assertEqual(len(loaded.data["notes"]), 1)

    def test_corrupt_data_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"study.json"
            path.write_bytes(b"bad-json")
            with self.assertRaises(RuntimeError):
                Store(Path(temp))
            self.assertEqual(path.read_bytes(), b"bad-json")

    def test_note_exports_quote_source_and_personal_memo(self):
        output = note_markdown({"title": "嵌入", "source": "https://example.com/#/chapter7", "quote": "原文\n下一行", "memo": "我的理解", "messages": [{"role": "assistant", "text": "```python\nx = 1\n```"}]})
        for value in ["> 原文\n> 下一行", "#/chapter7", "我的理解", "```python"]:
            self.assertIn(value, output)


class OAuthTests(unittest.TestCase):
    def test_pkce_and_callback_boundary(self):
        params, verifier = transaction("urn:uuid:test")
        self.assertEqual(params["client_id"], "dynamic_agent_client")
        self.assertNotEqual(params["state"], transaction("urn:uuid:test")[0]["state"])
        self.assertIn("chatgpt.tokens.use.direct", params["scope"])
        good = "/auth/callback?state=" + params["state"] + "&code=abc&client_id=oaiapp_test"
        self.assertEqual(validate_callback(good, params["state"]), ("abc", "oaiapp_test"))
        for url in [good.replace(params["state"], "foreign"), good.replace("&client_id=oaiapp_test", ""), good + "&error=access_denied"]:
            with self.assertRaises(ServiceError):
                validate_callback(url, params["state"])
        with self.assertRaises(ServiceError):
            validate_callback(good, params["state"], "other_client")

    def test_rejects_wrong_signature_nonce_audience_and_expiry(self):
        import jwt
        from cryptography.hazmat.primitives.asymmetric import rsa
        from jwt.algorithms import RSAAlgorithm
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        jwk = json.loads(RSAAlgorithm.to_jwk(key.public_key()))
        jwk["kid"] = "test"
        class FakeHTTP:
            def json(self, *args, **kwargs):
                return {"keys": [jwk]}
        with tempfile.TemporaryDirectory() as temp:
            auth = Auth(Store(Path(temp)))
            auth.http = lambda: FakeHTTP()
            payload = {"sub": "u1", "iss": ISSUER, "aud": "oaiapp_test", "exp": time.time()+60, "iat": time.time(), "nonce": "nonce"}
            token = jwt.encode(payload, key, algorithm="RS256", headers={"kid": "test"})
            self.assertEqual(auth.verify_identity(token, "oaiapp_test", "nonce")["sub"], "u1")
            for aud, nonce in [("wrong", "nonce"), ("oaiapp_test", "wrong")]:
                with self.assertRaises(ServiceError):
                    auth.verify_identity(token, aud, nonce)
            expired = jwt.encode(dict(payload, exp=time.time()-60), key, algorithm="RS256", headers={"kid": "test"})
            with self.assertRaises(ServiceError):
                auth.verify_identity(expired, "oaiapp_test", "nonce")
            other = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            invalid = jwt.encode(payload, other, algorithm="RS256", headers={"kid": "test"})
            with self.assertRaises(ServiceError):
                auth.verify_identity(invalid, "oaiapp_test", "nonce")

    def test_no_inference_permission_from_identity_only(self):
        with tempfile.TemporaryDirectory() as temp:
            store = Store(Path(temp))
            store.save_credentials({"scopes": ["openid"], "access_token": "test", "expires_at": time.time()+1000})
            with self.assertRaises(ServiceError):
                Auth(store).access_token()

    def test_refresh_preserves_or_replaces_scope_and_rotates_tokens(self):
        prior = {"scopes": ["chatgpt.tokens.use.direct"], "refresh_token": "old", "id_token": "identity"}
        record = Auth.record({"access_token": "new", "refresh_token": "rotated"}, "client", {"sub": "u"}, prior)
        self.assertEqual(record["scopes"], prior["scopes"])
        self.assertEqual(record["refresh_token"], "rotated")
        record = Auth.record({"access_token": "new", "scope": "openid"}, "client", {"sub": "u"}, prior)
        self.assertNotIn("chatgpt.tokens.use.direct", record["scopes"])


class StreamTests(unittest.TestCase):
    @staticmethod
    def fake_http(events):
        data = "".join("data: " + json.dumps(e, ensure_ascii=False) + "\n\n" for e in events).encode()
        class Fake:
            def open(self, url, body, headers, **kwargs):
                request = json.loads(body)
                assert request["store"] is False
                assert request["stream"] is True
                assert url == "https://api.openai.com/v1/responses"
                return io.BytesIO(data)
        return Fake()

    def test_multiline_sse_and_unicode(self):
        events = list(sse_events(io.BytesIO(b': comment\r\ndata: {"type":\r\ndata: "test"}\r\n\r\n')))
        self.assertEqual(events, [{"type": "test"}])
        events = [{"type": "response.output_text.delta", "delta": "你好"}, {"type": "response.completed"}]
        parts = []
        text = stream_response(self.fake_http(events), "test", "model", [], parts.append, threading.Event())
        self.assertEqual(text, "你好")

    def test_truncated_limit_and_cancel_not_success(self):
        delta = {"type": "response.output_text.delta", "delta": "partial"}
        variants = [[delta], [delta, {"type": "response.failed", "response": {"error": {"code": "subscription_sharing_usage_limit_exceeded"}}}], [delta, {"type": "response.incomplete"}]]
        for events in variants:
            with self.assertRaises(ServiceError):
                stream_response(self.fake_http(events), "test", "model", [], lambda _: None, threading.Event())
        cancel = threading.Event()
        cancel.set()
        with self.assertRaises(ServiceError):
            stream_response(self.fake_http([delta, {"type": "response.completed"}]), "test", "model", [], lambda _: None, cancel)


class BridgeTests(unittest.TestCase):
    def test_requires_secret_and_preserves_selection(self):
        received = []
        bridge = Bridge("test-secret", received.append)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            data = json.dumps({"text": "原文", "source": "https://example.com/#/a"}).encode()
            for token in ["", "wrong"]:
                req = urllib.request.Request(f"http://127.0.0.1:{PORT}/selection", data=data, headers={"X-AskPaw-Token": token})
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    try:
                        opener.open(req, timeout=3)
                    except urllib.error.URLError as exc:
                        if isinstance(exc.reason, PermissionError):
                            self.skipTest("Host sandbox blocks loopback socket connections; requires desktop verification.")
                        raise
                self.assertEqual(ctx.exception.code, 403)
            self.assertEqual(received, [])
            req = urllib.request.Request(f"http://127.0.0.1:{PORT}/selection", data=data, headers={"X-AskPaw-Token": "test-secret"})
            with opener.open(req, timeout=3) as response:
                self.assertEqual(response.status, 200)
            self.assertEqual(received[0]["text"], "原文")
        finally:
            bridge.close()

    def test_export_uses_only_localhost_host_permission(self):
        with tempfile.TemporaryDirectory() as temp:
            export_extension(Path(temp), "test-secret")
            manifest = json.loads((Path(temp)/"manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["host_permissions"], [f"http://127.0.0.1:{PORT}/*"])
            self.assertNotIn("<all_urls>", json.dumps(manifest))


if __name__ == "__main__":
    unittest.main()
