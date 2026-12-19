"""PCscopio's page. It can only be opened from this same computer."""
import hmac
import html
import http.server
import json
import pathlib
import secrets
import socketserver
import threading
import traceback
import urllib.parse

from . import disk, doctor, explain, memory, networks
from .monitor import Monitor, disks
from .screens import GROUPS, SCREENS, module as screen_module
from .texts import LANGUAGES, texts

PORT = 47826
SHARES_MONITOR = {"battery"}  # screens whose look() takes the server's Monitor, as Memory does
WEB = pathlib.Path(__file__).parent / "web"
FILES = {"/": ("index.html", "text/html"), "/style.css": ("style.css", "text/css"),
         "/icon.svg": ("icon.svg", "image/svg+xml"),
         **{f"/{name}.js": (f"{name}.js", "text/javascript") for name in ("app", *SCREENS) if (WEB / f"{name}.js").exists()}}
# The page learns its menu, and which screens wait for a button instead of refreshing on their own.
SCRIPTS = (f'<meta name="groups" content="{html.escape(json.dumps(GROUPS))}">\n'
           f'<meta name="on-request" content="{" ".join(n for n, k in SCREENS.items() if k != "look")}">\n'
           + "".join(f'<script src="{name}.js"></script>\n' for name in SCREENS if f"/{name}.js" in FILES)).encode()
MAX_QUESTION = 20000  # characters of a command someone pastes


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    # On Windows, reusing the address would let another program take the same port.
    allow_reuse_address = False
    # The page asks for many screen files at once; Windows' default queue of 5 refuses some of them.
    request_queue_size = 64

    def __init__(self, lang=None):
        try:
            # Always the same port, so the browser remembers the theme and the language.
            super().__init__(("127.0.0.1", PORT), Request)
        except OSError:
            super().__init__(("127.0.0.1", 0), Request)  # taken: any other will do
        self.port = self.server_address[1]
        self.key = secrets.token_urlsafe(24)
        self.lang = lang
        self.monitor = Monitor()
        self.scan = None
        self.checking = threading.Lock()
        self.watching = {}

    @property
    def address(self):
        # The key goes after "#": the browser never sends that part nor stores it in logs.
        return f"http://127.0.0.1:{self.port}/#{self.key}" + (f".{self.lang}" if self.lang else "")


class Request(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self._handle({"/api/texts": self._texts, "/api/status": self._status, "/api/programs": self._programs,
                      "/api/network": self._network, "/api/disk": self._disk,
                      "/api/memory": self._memory},
                     {"look"})

    def do_POST(self):
        self._handle({"/api/internet": self._internet, "/api/quit": self._quit, "/api/disk/look": self._disk_look,
                      "/api/disk/stop": self._disk_stop, "/api/disk/open": self._disk_open},
                     {"ask", "watch"})

    def _handle(self, routes, kinds):
        # Without this, any website could read the list of your programs.
        if self.headers.get("Host") != f"127.0.0.1:{self.server.port}":
            return self._reply(403, b"", "text/plain")
        url = urllib.parse.urlsplit(self.path)
        if self.command == "GET" and url.path in FILES:
            name, kind = FILES[url.path]
            body = (WEB / name).read_bytes()
            return self._reply(200, body.replace(b"<!-- screens -->\n", SCRIPTS) if name == "index.html" else body, kind)
        screen = url.path[5:] if url.path.startswith("/api/") else ""
        if SCREENS.get(screen) in kinds and url.path not in routes:
            routes[url.path] = lambda: self._screen(screen)
        if self.command == "POST" and screen.endswith("/open") and screen[:-5] in SCREENS:
            routes[url.path] = lambda: self._open(screen[:-5])
        if url.path not in routes:
            return self._reply(404, b"", "text/plain")
        if not hmac.compare_digest(self.headers.get("X-PCscopio", "").encode(), self.server.key.encode()):
            return self._reply(403, b"", "text/plain")
        self.query = urllib.parse.parse_qs(url.query)
        lang = self.query.get("lang", [""])[0]
        self.lang = lang if lang in LANGUAGES else LANGUAGES[0]
        try:
            routes[url.path]()
        except ConnectionError:
            pass  # the tab was closed halfway through the reply
        except Exception:
            traceback.print_exc()
            self._reply(500, b"{}", "application/json")

    def _headers(self, code, kind):
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

    def _reply(self, code, body, kind):
        self._headers(code, kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data):
        # File names on disk can hold characters that are not valid text; "replace" lets them through.
        self._reply(200, json.dumps(data, ensure_ascii=False).encode("utf-8", "replace"), "application/json")

    # ---------- replies ----------

    def _texts(self):
        self._json(texts(self.lang))

    def _status(self):
        s = self.server.monitor.status()
        self._json(dict(explain.status(s, self.lang), programs=explain.programs(s, self.lang)))

    def _programs(self):
        self._json(explain.programs(self.server.monitor.programs(), self.lang))

    def _network(self):
        self._json(dict(explain.connections(self.server.monitor.connections(), self.lang), date=networks.date()))

    def _memory(self):
        self._json(memory.tell(memory.look(self.server.monitor), self.lang))  # shares the monitor with Status

    def _screen(self, name):
        module, kind = screen_module(name), SCREENS[name]
        if kind == "ask":
            data = module.look(self._question())
        elif kind == "watch":
            with self.server.watching.setdefault(name, threading.Lock()):
                data = module.look()
        elif name in SHARES_MONITOR:
            data = module.look(self.server.monitor)  # measuring twice would cost the computer twice
        else:
            data = module.look()
        self._json(module.tell(data, self.lang))

    def _question(self):
        """What the person wrote, sent as plain text in the body."""
        length = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(min(length, MAX_QUESTION * 4)).decode("utf-8", "replace")[:MAX_QUESTION]

    def _internet(self):
        """Sends each step as soon as it is known, one per line."""
        with self.server.checking:
            self._headers(200, "application/x-ndjson")
            self.end_headers()
            for step in doctor.check():
                line = json.dumps(explain.internet_step(step, self.lang), ensure_ascii=False)
                self.wfile.write(line.encode() + b"\n")
                self.wfile.flush()

    def _disk(self):
        scan = self.server.scan
        self._json({"disks": explain.disk_choices(disks(), self.lang),
                    "scan": explain.disk(scan, self.query.get("p", []), self.lang) if scan else None})

    def _disk_look(self):
        name = self.query.get("disk", [""])[0]
        if name not in [d["name"] for d in disks()]:
            return self._json({"ok": False})
        self._stop_scan()
        self.server.scan = disk.Scan(disk.root_of(name)).start()
        return self._json({"ok": True})

    def _disk_stop(self):
        self._stop_scan()
        self._json({"ok": True})

    def _disk_open(self):
        """Opens the file explorer, only for folders that are in the scan."""
        scan, parts = self.server.scan, self.query.get("p", [])
        known = scan and scan.find(parts) is not None
        self._json({"ok": bool(known) and disk.open_folder(scan.full_path(parts))})

    def _open(self, name):
        """Opens the file explorer, only for folders the screen itself found."""
        opener = getattr(screen_module(name), "open_folder", None)
        self._json({"ok": bool(opener) and opener(self.query.get("folder", [""])[0])})

    def _stop_scan(self):
        if self.server.scan:
            self.server.scan.stop()

    def _quit(self):
        self._stop_scan()
        self._json({})
        threading.Thread(target=self.server.shutdown, daemon=True).start()
