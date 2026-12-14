"""Optional, token-protected localhost bridge for a browser context menu."""
import http.server
import json
import secrets
import threading
from pathlib import Path

PORT = 17641


class Bridge:
    def __init__(self, token, receive):
        self.server = None
        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_POST(self):
                if self.path != "/selection":
                    self.send_error(404)
                    return
                if not secrets.compare_digest(self.headers.get("X-AskPaw-Token", ""), token):
                    self.send_error(403)
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                    if length <= 0 or length > 180000:
                        raise ValueError()
                    value = json.loads(self.rfile.read(length))
                    text = value.get("text", "")
                    source = value.get("source", "")
                    if not isinstance(text, str) or not text.strip() or len(text) > 40000:
                        raise ValueError()
                    if not isinstance(source, str) or len(source) > 8000:
                        raise ValueError()
                    receive({"text": text, "source": source, "title": str(value.get("title", ""))[:300]})
                except Exception:
                    self.send_error(400)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", "11")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        if self.server:
            self.server.shutdown()
            self.server.server_close()


def export_extension(folder: Path, token):
    folder.mkdir(parents=True, exist_ok=True)
    manifest = {"manifest_version": 3, "name": "AskPaw · AskGPT 右键提问", "version": "0.2.0",
                "description": "把选中文字与来源链接交给本机学习小爪，不自动发送给模型。",
                "icons": {"16": "icon.png", "48": "icon.png", "128": "icon.png"},
                "permissions": ["contextMenus", "notifications"],
                "host_permissions": [f"http://127.0.0.1:{PORT}/*"],
                "background": {"service_worker": "background.js"}}
    (folder / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    code = """const TOKEN = __TOKEN__;
chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.removeAll(() => chrome.contextMenus.create({
    id: 'askpaw', title: 'AskGPT · 用学习小爪提问', contexts: ['selection']
  }));
});
chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  if(info.menuItemId !== 'askpaw') return;
  try {
    const res = await fetch('http://127.0.0.1:17641/selection', {
      method:'POST', headers:{'Content-Type':'application/json','X-AskPaw-Token':TOKEN},
      body: JSON.stringify({text:info.selectionText, source:info.pageUrl || '',title:tab?.title || ''}),
      signal:AbortSignal.timeout(5000)
    });
    if(!res.ok) throw new Error('connection');
  } catch(e) {
    chrome.notifications.create({type:'basic',iconUrl:'icon.png',title:'AskPaw 尚未连接',
      message:'请先启动学习小爪。若已经启动，请从设置重新导出并重新加载插件。'});
  }
});
""".replace("__TOKEN__", json.dumps(token))
    (folder / "background.js").write_text(code, encoding="utf-8")
    # Small neutral icon; generated locally, no remote asset requests.
    import base64
    (folder / "icon.png").write_bytes(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aX1sAAAAASUVORK5CYII="))
