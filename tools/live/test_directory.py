"""Private synthetic Bodycount directory, adapted from Crackdown's loopback fixture.

Without --server-only this exercises the HTTP contract and shuts down. With
--server-only use two isolated test profiles and the real SDK ServerBackend
pointed at the printed numeric loopback URL. The game clients must independently
restrict their own sockets to loopback. No relay, forwarding or account files.
"""
import argparse
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import secrets
import socket
from socketserver import TCPServer
import struct
import threading
import time
from urllib.parse import parse_qs, urlsplit


LOOPBACK = "127.0.0.1"
TITLE = "434D0839"
IP = {"FixtureHost": "127.0.0.3", "FixtureJoiner": "127.0.0.2"}
PORT = {"FixtureHost": 1011, "FixtureJoiner": 1001}
ACCOUNTS = {name: {"gamertag": name, "xuid": f"000900000000{0x1001 + i:04X}",
                   "gamerpic": i, "gamerscore": 0}
            for i, name in enumerate(IP)}
SESSION = re.compile(r"/api/sessions/([0-9A-F]{16})(/qos)?")


class Directory(ThreadingHTTPServer):
    allow_reuse_address = False

    def __init__(self, port):
        self.lock = threading.Lock()
        self.tokens = {}
        self.sessions = {}
        self.connections = {}
        self.awards = {user: {} for user in ACCOUNTS}
        super().__init__((LOOPBACK, port), Handler)

    def server_bind(self):
        # Avoid HTTPServer's reverse hostname lookup.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address

    def verify_request(self, request, client_address):
        return client_address[0] in (LOOPBACK, *IP.values())

    def logout(self, name):
        self.tokens.pop(name, None)
        self.connections.clear()
        self.sessions = {k: v for k, v in self.sessions.items() if v["host"] != ACCOUNTS[name]}

    def publish(self, name, data):
        # live_sessions.cpp PublishLocked. Reject external peer addresses, even
        # if presented by an authenticated test client. Never rewrite XNADDR.
        key = data["id"]
        if data["title_id"] != TITLE or not re.fullmatch("[0-9A-F]{16}", key):
            return 400, {}
        old = self.sessions.get(key)
        if old and old["host"] != ACCOUNTS[name]:
            return 403, {}
        info = bytes.fromhex(data["info"])
        if (len(info) != 60 or info[:8].hex().upper() != key or
                info[8:16] != socket.inet_aton(IP[name]) * 2 or
                info[16:18] != struct.pack(">H", PORT[name]) or
                info[24:36] != b"RXLV" + bytes.fromhex(ACCOUNTS[name]["xuid"])):
            return 400, {}
        session = {k: data[k] for k in ("id", "title_id", "info", "flags", "slots_public", "slots_private",
                                        "filled_public", "filled_private", "properties", "contexts")}
        session["host"] = ACCOUNTS[name]
        if old and "qos" in old:
            session["qos"] = old["qos"]
        self.sessions[key] = session
        return 200, {"session": session}


class Handler(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *_):
        pass  # Never record request text, headers, credentials or session data.

    def route(self, name, body):
        url = urlsplit(self.path)
        method, path = self.command, url.path
        if url.scheme or url.netloc or url.fragment:
            return 400, {}, "invalid"
        if method == "POST" and path == "/api/account/login":
            user = body.get("gamertag")
            if user not in ACCOUNTS or body.get("password") != "fixture-only":
                return 401, {}, "login"
            self.server.logout(user)
            token = self.server.tokens[user] = secrets.token_hex(24)
            return 200, {"token": token, "profile": ACCOUNTS[user]}, "login"
        if method == "GET" and path in ("/api/themes", "/api/titles", "/api/gamerpics"):
            return 200, {path.split("/")[-1]: [], "version": "fixture"}, "catalog"
        if not name:
            return 401, {}, "unauthenticated"
        awards = self.server.awards[name]
        if method == "POST" and path == "/api/achievements":
            rows = body.get("achievements")
            if (body.get("title_id") != TITLE or not isinstance(rows, list) or not 1 <= len(rows) <= 41
                    or any(not isinstance(a, dict) or type(a["id"]) is not int or not 0 < a["id"] <= 41
                           or type(a["unlocked"]) is not int or a["unlocked"] <= 0
                           or type(a["gamerscore"]) is not int or not 0 <= a["gamerscore"] <= 1000
                           or not isinstance(a["label"], str) for a in rows)):
                return 400, {}, "awards"
            for a in rows:
                awards.setdefault(a["id"], a)
            return 200, {"gamerscore": sum(a["gamerscore"] for a in awards.values())}, "awards"
        if method == "GET" and path == f"/api/users/{name}/games/{TITLE}":
            return 200, {"achievements": list(awards.values())}, "readback"
        if method == "POST" and path == "/api/sync":
            peers = [dict(ACCOUNTS[n], online=True, title_id=TITLE, presence="Bodycount")
                     for n in self.server.tokens if n != name]
            me = dict(ACCOUNTS[name], gamerscore=sum(a["gamerscore"] for a in awards.values()))
            return 200, {"me": me, "friends": peers, "public_ip": IP[name],
                         "requests": [], "messages": [], "notifications": [],
                         "xts_port": 0, "relay_port": 0}, "sync"
        if method == "POST" and path == "/api/account/logout":
            self.server.logout(name)
            return 200, {}, "logout"
        if method == "POST" and path == f"/api/titles/{TITLE}/report":
            return 200, {"title": {"title_id": TITLE, "name": "Bodycount"}}, "title"
        sessions = self.server.sessions
        # The title asks for the TCP peer's XNADDR before its first datagram.
        # Use the sender's validated party address and the actual XNet id from
        # connect, which can differ from the directory's matchmaking session.
        tcp = re.fullmatch(r"/fixture/tcp/([1-9][0-9]{0,4})", path)
        if tcp and int(tcp[1]) <= 65535:
            now = time.monotonic()
            pending = self.server.connections
            for entry, (expiry, _) in list(pending.items()):
                if expiry <= now:
                    del pending[entry]
            other = next(n for n in ACCOUNTS if n != name)
            if method == "POST":
                party = next((s for s in sessions.values() if s["host"] == ACCOUNTS[name]), None)
                if not party or not re.fullmatch("[0-9A-F]{16}", body["id"]):
                    return 400, {}, "tcp"
                pending[other, tcp[1]] = now + 10, {"id": body["id"], "address": party["info"][16:88]}
                return 200, {}, "tcp"
            if method == "GET":
                record = pending.pop((name, tcp[1]), None)
                return (200, record[1], "tcp") if record else (404, {}, "tcp")
        if path == "/api/sessions":
            if method == "POST":
                status, value = self.server.publish(name, body)
                return status, value, "publish"
            if method == "GET" and parse_qs(url.query, keep_blank_values=True) == {"title_id": [TITLE]}:
                return 200, {"sessions": list(sessions.values())}, "search"
        match = SESSION.fullmatch(path)
        if match:
            session = sessions.get(match[1])
            if session is None:
                return 404, {}, "lookup"
            if method == "GET" and not match[2]:
                return 200, {"session": session}, "lookup"
            if session["host"] != ACCOUNTS[name]:
                return 403, {}, "owner"
            if method == "POST" and match[2]:
                if set(body) != {"data"} or len(bytes.fromhex(body["data"])) > 1036:
                    return 400, {}, "qos"
                session["qos"] = body["data"]
                return 200, {}, "qos"
            if method == "DELETE" and not match[2]:
                del sessions[match[1]]
                return 200, {}, "delete"
        return 404, {}, "unknown"

    def dispatch(self):
        try:
            if self.headers.get("Host") not in (LOOPBACK, f"{LOOPBACK}:{self.server.server_port}"):
                return self.reply(403, {})
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 <= size <= 1024 * 1024 or self.headers.get("Transfer-Encoding"):
                return self.reply(413, {})
            body = json.loads(self.rfile.read(size)) if size else {}
            if not isinstance(body, dict):
                return self.reply(400, {})
            with self.server.lock:
                auth = self.headers.get("Authorization")
                name = next((n for n, t in self.server.tokens.items() if auth == "Bearer " + t), None)
                status, value, op = self.route(name, body)
                if op not in ("sync", "catalog") or status != 200:
                    print(f"{name or '-'} {op} {status} sessions={len(self.server.sessions)}", flush=True)
                self.reply(status, value)
        except (KeyError, TypeError, ValueError, RecursionError):
            self.reply(400, {})

    do_GET = do_POST = do_DELETE = dispatch

    def reply(self, status, value):
        data = json.dumps(value).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(data)


def self_test(port):
    def request(method, path, token="", body=None, expected=200):
        conn = http.client.HTTPConnection(LOOPBACK, port, timeout=3)
        try:
            headers = {"Authorization": "Bearer " + token} if token else {}
            conn.request(method, path, None if body is None else json.dumps(body), headers)
            response = conn.getresponse()
            if response.status != expected:
                raise RuntimeError(f"Unexpected fixture response {response.status}, expected {expected}")
            data = response.read()
            return json.loads(data)
        finally:
            conn.close()

    request("GET", "/api/sessions?title_id=" + TITLE, expected=401)
    login = "/api/account/login"
    request("POST", login, body={"gamertag": "Unknown", "password": "fixture-only"}, expected=401)
    tokens = {}
    for role, ip in IP.items():
        token = request("POST", login, body={"gamertag": role, "password": "fixture-only"})["token"]
        tokens[role] = token
        sync = request("POST", "/api/sync", token, {})
        assert sync["public_ip"] == ip and not sync["relay_port"] and not sync["xts_port"]
        request("POST", f"/api/titles/{TITLE}/report", token, {})
    host, joiner = tokens.values()
    assert host != joiner
    award = dict(id=14, label="Fixture", gamerscore=15, unlocked=100)
    packet = dict(title_id=TITLE, achievements=[award])
    request("POST", "/api/achievements", host, dict(packet, title_id="00000000"), 400)
    for _ in range(2):
        assert request("POST", "/api/achievements", host, packet)["gamerscore"] == 15
    assert request("GET", f"/api/users/FixtureHost/games/{TITLE}", host)["achievements"] == [award]
    assert not request("GET", f"/api/users/FixtureJoiner/games/{TITLE}", joiner)["achievements"]
    assert request("POST", "/api/sync", host, {})["me"]["gamerscore"] == 15
    print("PASS isolated achievement write, retry, readback and account separation")
    key = "8000000000000012"
    info = (bytes.fromhex(key) + socket.inet_aton(IP["FixtureHost"]) * 2 + struct.pack(">H6x", 1011)
            + b"RXLV" + bytes.fromhex(ACCOUNTS["FixtureHost"]["xuid"]) + bytes(24))
    body = dict(id=key, info=info.hex().upper(), title_id=TITLE, flags=1, slots_public=2, filled_public=1,
                slots_private=0, filled_private=0, properties=[], contexts=[])
    sessions = "/api/sessions"
    item = sessions + "/" + key
    request("POST", sessions, host, dict(body, title_id="00000000"), 400)
    request("POST", sessions, host, dict(body, info=(info[:8] + bytes(8) + info[16:]).hex()), 400)
    request("POST", sessions, host, dict(body, info=(info[:16] + bytes(2) + info[18:]).hex()), 400)
    request("POST", sessions, joiner, body, 400)
    request("POST", sessions, host, body)
    request("POST", sessions, joiner, body, 403)
    tcp = "/fixture/tcp/45100"
    connection = {"id": "8000000000000065"}
    request("POST", tcp, joiner, connection, 400)
    request("POST", tcp, host, connection)
    request("GET", tcp, host, expected=404)
    assert request("GET", tcp, joiner) == dict(connection, address=info[8:44].hex().upper())
    request("GET", tcp, joiner, expected=404)
    qos = {"data": b"RXLQ\x01\x01\x00\x00\x00\x00\x00\x00".hex()}
    request("POST", item + "/qos", host, qos)
    request("POST", sessions, host, dict(body, filled_public=2))
    found = request("GET", sessions + "?title_id=" + TITLE, joiner)["sessions"]
    assert len(found) == 1 and found[0]["qos"] == qos["data"] and found[0]["filled_public"] == 2
    assert request("GET", item, joiner)["session"] == found[0]
    request("DELETE", item, joiner, expected=403)
    request("DELETE", item, host)
    request("GET", item, joiner, expected=404)
    request("POST", sessions, host, body)
    request("POST", "/api/account/logout", host, {})
    assert request("GET", sessions + "?title_id=" + TITLE, joiner)["sessions"] == []
    request("POST", "/api/account/logout", joiner, {})
    request("GET", item, joiner, expected=401)
    print("PASS synthetic directory HTTP contract, two identities, title scope, session ownership and QoS")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-only", action="store_true")
    parser.add_argument("--port", type=int)
    parser.add_argument("--stop-file", type=Path)
    args = parser.parse_args()
    if args.port is None:
        args.port = 1396 if args.server_only else 0
    if not 0 <= args.port <= 65535 or (args.server_only and args.port != 1396):
        parser.error("Invalid local port")
    if args.stop_file and (not args.server_only or args.stop_file.drive.startswith("\\\\") or args.stop_file.exists()):
        parser.error("Choose a new local stop file with --server-only")
    with Directory(args.port) as server:
        print(f"synthetic directory ready http://{LOOPBACK}:{server.server_port}", flush=True)
        if args.server_only:
            server.timeout = 0.2
            try:
                while not args.stop_file or not args.stop_file.exists():
                    server.handle_request()
            except KeyboardInterrupt:
                pass
        else:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                self_test(server.server_port)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    main()
