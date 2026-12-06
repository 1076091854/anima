"""有灵 · 内核服务：纯标准库 HTTP 服务（零第三方依赖）。"""
from __future__ import annotations

import json
import mimetypes
import os
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import config, consolidate, db, llm, memory, mind, narrative, persona, proactive, report


class Handler(BaseHTTPRequestHandler):
    server_version = "Anima/0.1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # 安静点
        pass

    def _access(self) -> None:
        # 谁在什么时候碰了她一下——排查"手机连不上"时唯一的证据
        try:
            with open(config.ROOT / "data" / "access.log", "a", encoding="utf-8") as f:
                f.write(
                    f"{datetime.now().isoformat(timespec='seconds')} "
                    f"{self.client_address[0]} {self.command} {self.path}\n"
                )
        except Exception:
            pass

    def handle_one_request(self) -> None:
        # 手机息屏、切网、锁屏都会直接掐断连接，这是常态，不该刷一屏堆栈
        try:
            super().handle_one_request()
        except (ConnectionResetError, BrokenPipeError):
            self.close_connection = True

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")

    def _json(self, obj, status: int = 200) -> None:
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self._cors()
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: str) -> None:
        if path in ("", "/"):
            path = "/index.html"
        target = (config.WEB_DIR / path.lstrip("/")).resolve()
        try:
            target.relative_to(config.WEB_DIR.resolve())
        except ValueError:
            self.send_error(404)
            return
        if not target.is_file():
            self.send_error(404)
            return
        data = target.read_bytes()
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or "javascript" in ctype or "json" in ctype:
            ctype += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self._cors()
        self.send_header("Content-Length", "0")
        self.end_headers()

    def do_GET(self) -> None:
        self._access()
        parsed = urlparse(self.path)

        if parsed.path == "/api/health":
            self._json({"ok": True, "online": config.online(), "name": "宫有灵",
                        "provider": config.active_key(),
                        "provider_error": llm.LAST_ERROR or None})
            return

        if parsed.path == "/api/providers":
            self._json({"active": config.active_key(),
                        "providers": config.public_providers()})
            return

        if parsed.path == "/api/state":
            cutoff = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
            with db.connect() as con:
                st = db.state(con)
                acts = {
                    row["type"]: row["n"]
                    for row in con.execute(
                        "SELECT type, COUNT(*) AS n FROM mind_log"
                        " WHERE ts >= ? AND type IN ('speak','short','silence','refuse','ask_back')"
                        " GROUP BY type",
                        (cutoff,),
                    )
                }
                self._json({
                    "state": st,
                    "online": config.online(),
                    "recent": memory.recent(con, 5),
                    "effective": persona.effective(st),
                    "acts": acts,
                })
            return

        if parsed.path == "/api/messages":
            raw = (parse_qs(parsed.query).get("after") or ["0"])[0]
            after = int(raw) if raw.isdigit() else 0
            with db.connect() as con:
                rows = con.execute(
                    "SELECT id, role, content, ts FROM events"
                    " WHERE id > ? AND role IN ('user','her')"
                    " ORDER BY id LIMIT 100",
                    (after,),
                ).fetchall()
            self._json({"messages": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/diary":
            raw = (parse_qs(parsed.query).get("limit") or ["5"])[0]
            limit = int(raw) if raw.isdigit() else 5
            with db.connect() as con:
                rows = con.execute(
                    "SELECT ts, text FROM diary ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            self._json({"diary": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/mind":
            raw = (parse_qs(parsed.query).get("limit") or ["8"])[0]
            limit = int(raw) if raw.isdigit() else 8
            with db.connect() as con:
                rows = con.execute(
                    "SELECT ts, type, text FROM mind_log ORDER BY id DESC LIMIT ?", (limit,)
                ).fetchall()
            self._json({"mind": [dict(r) for r in rows]})
            return

        if parsed.path == "/api/report":
            raw = (parse_qs(parsed.query).get("days") or ["7"])[0]
            days = int(raw) if raw.isdigit() else 7
            self._json(report.weekly(days))
            return

        if parsed.path == "/api/story":
            raw = (parse_qs(parsed.query).get("limit") or ["10"])[0]
            limit = int(raw) if raw.isdigit() else 10
            self._json(narrative.timeline(limit))
            return

        self._file(parsed.path)

    def do_POST(self) -> None:
        self._access()
        parsed = urlparse(self.path)

        if parsed.path == "/api/proactive":
            force = (parse_qs(parsed.query).get("force") or ["0"])[0] == "1"
            text = proactive.tick(force=force)
            self._json({"ok": True, "text": text})
            return

        if parsed.path == "/api/consolidate":
            force = (parse_qs(parsed.query).get("force") or ["0"])[0] == "1"
            self._json({"ok": True, "result": consolidate.run(force=force)})
            return

        if parsed.path == "/api/providers/switch":
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                key = json.loads(raw or b"{}").get("key", "")
            except Exception:
                key = ""
            try:
                config.set_active(key)
            except KeyError:
                self._json({"ok": False, "error": "unknown provider"}, 400)
                return
            self._json({"ok": True, "active": key})
            return

        if parsed.path == "/api/providers/test":
            result = llm.test_provider()
            if result.get("ok"):
                with db.connect() as con:
                    con.execute("UPDATE persona_state SET fainted_until=NULL WHERE id=1")
            self._json({"ok": True, "result": result})
            return

        if parsed.path != "/api/say":
            self.send_error(404)
            return

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        try:
            data = json.loads(raw or b"{}")
        except Exception:
            self._json({"ok": False, "error": "bad json"}, 400)
            return

        text = (data.get("text") or "").strip()
        client_id = (data.get("client_id") or "").strip()
        if not text:
            self._json({"ok": False, "error": "empty"}, 400)
            return

        # 幂等：同一条消息重试时直接返回上次的结果，不再写第二遍
        if client_id:
            with db.connect() as con:
                row = con.execute(
                    "SELECT response FROM turn_requests WHERE client_id = ?", (client_id,)
                ).fetchone()
            if row:
                self._json(json.loads(row["response"]))
                return

        try:
            result = mind.respond(text)
        except Exception as exc:  # 不让一次异常弄死服务
            self._json({"ok": False, "error": str(exc)}, 500)
            return
        with db.connect() as con:
            row = con.execute("SELECT MAX(id) AS m FROM events").fetchone()
            result["last_id"] = row["m"] or 0
            if client_id:
                con.execute(
                    "INSERT OR REPLACE INTO turn_requests(client_id, response, ts) VALUES(?,?,?)",
                    (client_id, json.dumps(result, ensure_ascii=False), db.now()),
                )
        self._json({"ok": True, **result})


def main() -> None:
    db.init()
    proactive.start()
    consolidate.start()
    port = int(os.environ.get("ANIMA_PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"有灵 已启动：http://0.0.0.0:{port}")
    print("按 Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()


if __name__ == "__main__":
    main()
