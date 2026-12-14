from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile
import threading
from datetime import datetime, timezone
import uuid


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_write(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".askpaw-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class Blob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_ubyte))]


def dpapi(data: bytes, decrypt=False) -> bytes:
    if os.name != "nt":
        raise RuntimeError("本版凭据加密仅支持 Windows。")
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = Blob()
    crypto = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    if decrypt:
        ok = crypto.CryptUnprotectData(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(output))
    else:
        ok = crypto.CryptProtectData(ctypes.byref(source), "AskPaw", None, None, None, 1, ctypes.byref(output))
    if not ok:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(output.pbData, output.cbData)
    finally:
        kernel.LocalFree(output.pbData)


class Store:
    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.path = root / "study.json"
        self.data = {"settings": {"pinned": True, "model": "", "proxy": ""}, "notes": [], "threads": []}
        if self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(loaded, dict) or not isinstance(loaded.get("notes", []), list) or not isinstance(loaded.get("threads", []), list):
                    raise ValueError("invalid study data")
                self.data.update(loaded)
            except (ValueError, OSError):
                raise RuntimeError("学习数据暂时无法读取。请先备份 data/study.json，再检查文件；程序没有覆盖原文件。")
        if not self.data.get("host_id"):
            self.data["host_id"] = "urn:uuid:" + str(uuid.uuid4())
        if not self.data.get("bridge_token"):
            import secrets
            self.data["bridge_token"] = secrets.token_urlsafe(32)
        self.flush()

    def flush(self):
        with self.lock:
            atomic_write(self.path, json.dumps(self.data, ensure_ascii=False, indent=2).encode("utf-8"))

    def save_thread(self, thread):
        with self.lock:
            threads = self.data["threads"]
            self.data["threads"] = [t for t in threads if t["id"] != thread["id"]] + [thread]
            self.flush()

    def save_note(self, note):
        with self.lock:
            note = dict(note, id=str(uuid.uuid4()), created=now())
            self.data["notes"].insert(0, note)
            self.flush()
            return note

    def load_credentials(self):
        path = self.root / "account.bin"
        if not path.exists():
            return None
        try:
            return json.loads(dpapi(path.read_bytes(), decrypt=True))
        except Exception:
            raise RuntimeError("无法解密已保存的账号连接。请在设置中断开后重新登录；笔记不受影响。")

    def save_credentials(self, record):
        atomic_write(self.root / "account.bin", dpapi(json.dumps(record).encode("utf-8")))

    def disconnect(self):
        (self.root / "account.bin").unlink(missing_ok=True)


def note_markdown(note):
    text = f"# {note.get('title', '学习笔记')}\n\n记录时间：{note.get('created', '')}\n\n"
    if note.get("source"):
        text += f"来源：{note['source']}\n\n"
    if note.get("quote"):
        text += "## 原文\n\n" + "\n".join("> " + line for line in note["quote"].splitlines()) + "\n\n"
    for message in note.get("messages", []):
        label = "我的问题" if message["role"] == "user" else "解释"
        if message["role"] == "user" and message.get("quote") and message["quote"] != note.get("quote"):
            text += "## 本次引用\n\n" + "\n".join("> " + line for line in message["quote"].splitlines()) + "\n\n"
            if message.get("source"):
                text += "本次来源：" + message["source"] + "\n\n"
        text += f"## {label}\n\n{message['text']}\n\n"
    if note.get("memo"):
        text += "## 我的理解\n\n" + note["memo"] + "\n"
    return text
