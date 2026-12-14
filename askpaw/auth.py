from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.parse

from .network import HTTP, ServiceError

ISSUER = "https://auth.openai.com"
AUTHORIZE = ISSUER + "/api/accounts/authorize"
TOKEN = ISSUER + "/api/accounts/oauth/token"
JWKS = ISSUER + "/.well-known/jwks.json"
RESOURCE = "https://api.openai.com/v1"
SCOPES = "openid profile email offline_access resource.invoke chatgpt.tokens.use.direct"


def transaction(host_id, client_id="", redirect_uri="http://127.0.0.1:1455/auth/callback"):
    verifier = secrets.token_urlsafe(64)
    nonce = secrets.token_urlsafe(32)
    state = secrets.token_urlsafe(32)
    params = {"client_id": client_id or "dynamic_agent_client", "ext_agent_host_id": host_id,
              "response_type": "code", "redirect_uri": redirect_uri, "scope": SCOPES,
              "resource": RESOURCE, "state": state, "nonce": nonce,
              "code_challenge_method": "S256",
              "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")}
    if not client_id:
        params["agent_name_hint"] = "AskPaw 学习小爪"
    return params, verifier


def validate_callback(url, state, client_id=""):
    parsed = urllib.parse.urlparse(url)
    query = urllib.parse.parse_qs(parsed.query)
    if not secrets.compare_digest(query.get("state", [""])[0], state):
        raise ServiceError("授权回调校验失败，请重新连接。")
    if query.get("error"):
        raise ServiceError("本次授权未完成或已被取消。")
    code = query.get("code", [""])[0]
    issued = query.get("client_id", [client_id])[0]
    if not code or not issued or issued == "dynamic_agent_client":
        raise ServiceError("官方未返回完整的应用注册结果，暂不能使用此接入方式。")
    if client_id and issued != client_id:
        raise ServiceError("返回的应用注册信息不匹配，已停止连接。")
    return code, issued


class Auth:
    def __init__(self, store):
        self.store = store
        self.cancel = threading.Event()
        self.refresh_lock = threading.Lock()

    def http(self):
        return HTTP(self.store.data["settings"].get("proxy", ""))

    def status(self):
        record = self.store.load_credentials()
        return {"connected": bool(record), "sharing": bool(record and "chatgpt.tokens.use.direct" in record.get("scopes", [])),
                "email": record.get("email", "") if record else ""}

    def sign_in(self, open_browser):
        self.cancel.clear()
        old = self.store.load_credentials() or {}
        registration = self.store.data.get("registration", {})
        client_id = old.get("client_id") or registration.get("client_id", "")
        outcome = {}
        arrived = threading.Event()
        owner = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_GET(self):
                if urllib.parse.urlparse(self.path).path != "/auth/callback":
                    self.send_error(404)
                    return
                if arrived.is_set():
                    self.send_error(409)
                    return
                try:
                    outcome["result"] = validate_callback(self.path, params["state"], client_id)
                    text = "授权结果已交回学习小爪，请返回应用查看验证结果。你可以关闭这个页面。"
                    status = 200
                except ServiceError as exc:
                    # A foreign request with mismatched state must not cancel the real login.
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    if not secrets.compare_digest(query.get("state", [""])[0], params["state"]):
                        self.send_error(400)
                        return
                    outcome["error"] = exc
                    text = str(exc)
                    status = 400
                page = ('<!doctype html><meta charset="utf-8"><title>AskPaw</title><body style="background:#fff8f4;font:18px Microsoft YaHei;padding:10vh 12vw;color:#60535d"><h1>AskPaw · 学习小爪</h1><p>' + text + '</p></body>').encode()
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
                self.send_header("Content-Length", str(len(page)))
                self.end_headers()
                self.wfile.write(page)
                arrived.set()

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        server.timeout = .25
        redirect = f"http://127.0.0.1:{server.server_port}/auth/callback"
        params, verifier = transaction(self.store.data["host_id"], client_id, redirect)
        if old.get("id_token"):
            params["id_token_hint"] = old["id_token"]
        deadline = time.monotonic() + 180
        try:
            open_browser(AUTHORIZE + "?" + urllib.parse.urlencode(params))
            while not arrived.is_set() and not owner.cancel.is_set() and time.monotonic() < deadline:
                server.handle_request()
            if owner.cancel.is_set():
                raise ServiceError("已取消连接。")
            if not arrived.is_set():
                raise ServiceError("等待授权超时，请重新连接，并在三分钟内完成官方页面操作。")
            if "error" in outcome:
                raise outcome["error"]
            code, issued = outcome["result"]
            # Save the registration separately before exchange, as required by dynamic registration.
            self.store.data["registration"] = {"client_id": issued}
            self.store.flush()
            tokens = self.http().json(TOKEN, {"grant_type": "authorization_code", "client_id": issued,
                                               "code": code, "code_verifier": verifier,
                                               "redirect_uri": redirect, "resource": RESOURCE}, form=True)
            identity = self.verify_identity(tokens.get("id_token", ""), issued, params["nonce"])
            if old.get("subject") and identity["sub"] != old["subject"]:
                raise ServiceError("本次登录账号与原连接不同。请先断开连接，再添加新账号。")
            record = self.record(tokens, issued, identity)
            if not record["access_token"]:
                raise ServiceError("已登录，但官方没有返回模型访问凭据。")
            self.store.save_credentials(record)
            return self.status()
        finally:
            server.server_close()

    def verify_identity(self, id_token, client_id, nonce=None):
        import jwt
        try:
            header = jwt.get_unverified_header(id_token)
            alg = header.get("alg")
            if alg not in {"RS256", "ES256"}:
                raise ValueError("unsupported signature algorithm")
            keys = self.http().json(JWKS)["keys"]
            candidates = [key for key in keys if key.get("kid") == header.get("kid")]
            if len(candidates) != 1:
                raise ValueError("signing key unavailable")
            key = jwt.PyJWK.from_dict(candidates[0]).key
            identity = jwt.decode(id_token, key, algorithms=[alg], issuer=ISSUER, audience=client_id,
                                  leeway=5, options={"require": ["sub", "exp", "iat"]})
            if nonce is not None and identity.get("nonce") != nonce:
                raise ValueError("nonce mismatch")
            if not isinstance(identity.get("sub"), str) or not identity["sub"]:
                raise ValueError("subject missing")
            return identity
        except ServiceError:
            raise
        except Exception:
            raise ServiceError("无法验证官方身份签名或授权信息，已停止保存凭据。请重新连接。") from None

    @staticmethod
    def record(tokens, client_id, identity, previous=None):
        previous = previous or {}
        return {"client_id": client_id, "subject": identity["sub"], "email": identity.get("email", previous.get("email", "")),
                "id_token": tokens.get("id_token", previous.get("id_token", "")),
                "access_token": tokens.get("access_token", ""), "refresh_token": tokens.get("refresh_token", previous.get("refresh_token", "")),
                "scopes": tokens["scope"].split() if "scope" in tokens else previous.get("scopes", []),
                "expires_at": time.time() + float(tokens.get("expires_in", 3600))}

    def access_token(self):
        with self.refresh_lock:
            record = self.store.load_credentials()
            if not record or "chatgpt.tokens.use.direct" not in record.get("scopes", []):
                raise ServiceError("请先在设置中连接 ChatGPT，并在官方页面授权使用套餐。")
            if record["expires_at"] > time.time() + 90:
                return record["access_token"]
            if not record.get("refresh_token"):
                raise ServiceError("连接已过期，请重新登录。")
            tokens = self.http().json(TOKEN, {"grant_type": "refresh_token", "client_id": record["client_id"],
                                               "refresh_token": record["refresh_token"], "resource": RESOURCE}, form=True)
            if not tokens.get("access_token"):
                raise ServiceError("刷新连接未取得有效凭据，请重新登录。")
            identity = {"sub": record["subject"], "email": record.get("email", "")}
            if tokens.get("id_token"):
                identity = self.verify_identity(tokens["id_token"], record["client_id"])
                if identity["sub"] != record["subject"]:
                    raise ServiceError("刷新后的账号身份不匹配，请重新连接。")
            refreshed = self.record(tokens, record["client_id"], identity, record)
            self.store.save_credentials(refreshed)
            if "chatgpt.tokens.use.direct" not in refreshed["scopes"]:
                raise ServiceError("套餐使用权限已失效，请重新授权。")
            return refreshed["access_token"]

    def models(self):
        token = self.access_token()
        value = self.http().json(RESOURCE + "/models", headers={"Authorization": "Bearer " + token})
        from .presentation import normalize_models
        return normalize_models(value)
