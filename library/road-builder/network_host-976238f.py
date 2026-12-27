"""Road Builder desktop edition for Windows. Run with Python 3 and Tkinter."""

import base64
from collections import deque
import ctypes as ct
from ctypes import wintypes as wt
import hashlib
import os
from pathlib import Path
import sys
import tempfile
import tkinter as tk
from tkinter import messagebox
from uuid import UUID
import zlib


if sys.platform != "win32":
    raise SystemExit("Road Builder requires Windows and the Microsoft Edge WebView2 Runtime.")


HRESULT = ct.c_long
POINTER = ct.c_void_p
ULONG = ct.c_ulong
OLE = ct.WinDLL("ole32")
USER = ct.WinDLL("user32", use_last_error=True)

OLE.OleInitialize.argtypes = [POINTER]
OLE.OleInitialize.restype = HRESULT
OLE.OleUninitialize.argtypes = []
OLE.OleUninitialize.restype = None
USER.GetClientRect.argtypes = [wt.HWND, ct.POINTER(wt.RECT)]
USER.GetClientRect.restype = wt.BOOL
USER.GetDpiForWindow.argtypes = [wt.HWND]
USER.GetDpiForWindow.restype = wt.UINT


def check(result, operation):
    if result < 0:
        raise OSError(f"{operation} failed (0x{result & 0xFFFFFFFF:08X}).")


def com_call(interface, slot, result_type, argument_types=(), *arguments):
    table = ct.cast(interface, ct.POINTER(ct.POINTER(POINTER))).contents
    method = ct.WINFUNCTYPE(result_type, POINTER, *argument_types)(table[slot])
    return method(interface, *arguments)


class CompletionHandler:
    """An IUnknown-compatible callback kept alive by the Tk window."""

    def __init__(self, interface_id, complete, completions, returns_text, event):
        self.interface_ids = {
            UUID(interface_id).bytes_le,
            UUID("00000000-0000-0000-C000-000000000046").bytes_le,
        }
        self.references = 1
        self.complete = complete
        self.completions = completions
        self.returns_text = returns_text
        self.methods = (
            ct.WINFUNCTYPE(HRESULT, POINTER, POINTER, ct.POINTER(POINTER))(self.query),
            ct.WINFUNCTYPE(ULONG, POINTER)(self.add_ref),
            ct.WINFUNCTYPE(ULONG, POINTER)(self.release),
            ct.WINFUNCTYPE(HRESULT, POINTER, POINTER if event else HRESULT, POINTER)(self.invoke),
        )
        self.table = (POINTER * 4)(*(ct.cast(method, POINTER) for method in self.methods))
        self.instance = ct.pointer(self.table)
        self.pointer = ct.cast(ct.pointer(self.instance), POINTER)

    def query(self, this, interface_id, output):
        output[0] = None
        if ct.string_at(interface_id, 16) not in self.interface_ids:
            return -2147467262  # E_NOINTERFACE
        output[0] = this
        self.add_ref(this)
        return 0

    def add_ref(self, _this):
        self.references += 1
        return self.references

    def release(self, _this):
        self.references -= 1
        return self.references

    def invoke(self, _this, result, value):
        release = None
        if value:
            if self.returns_text:
                value = ct.wstring_at(value)
            else:
                com_call(value, 1, ULONG)  # Keep the interface until Tk can consume it.
                release = value
        self.completions.append((self.complete, result, value, release))
        return 0


def materialize(path, data):
    if path.is_file() and path.read_bytes() == data:
        return
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as staging:
        staged_path = Path(staging.name)
        staging.write(data)
    try:
        staged_path.replace(path)
    finally:
        staged_path.unlink(missing_ok=True)


def load_webview2(directory):
    # Read the PE machine field to match the current Python process, including emulation.
    with open(sys.executable, "rb") as executable:
        executable.seek(60)
        header = int.from_bytes(executable.read(4), "little")
        executable.seek(header + 4)
        machine = int.from_bytes(executable.read(2), "little")
    if machine not in WEBVIEW2_LOADERS:
        raise OSError("This Windows Python architecture is unsupported.")
    data = zlib.decompress(base64.b64decode(WEBVIEW2_LOADERS[machine]))
    digest = hashlib.sha256(data).hexdigest()[:16]
    path = directory / f"WebView2Loader-{digest}.dll"
    materialize(path, data)
    return ct.WinDLL(str(path))


import ipaddress
import json
import secrets
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Room:
    def __init__(self, directory=None):
        self.ban_file = directory / "blocked-addresses.json" if directory else None
        self.bans = set()
        if self.ban_file and self.ban_file.exists():
            self.bans = set(json.loads(self.ban_file.read_text(encoding="utf8")))
        self.locked = False
        self.secret = secrets.token_urlsafe(24)
        self.lock = threading.Lock()
        self.listener = None
        self.players = {}
        self.frame = b""
        self.attempts = {}
        self.local = self.listen("127.0.0.1", 0)
        self.url = f"http://127.0.0.1:{self.local.server_port}/{self.secret}"

    def listen(self, address, port):
        server = ThreadingHTTPServer((address, port), RoomRequest)
        server.room = self
        threading.Thread(target=server.serve_forever, args=(.1,), daemon=True).start()
        return server

    def start(self, duo):
        if not self.listener:
            try:
                addresses = socket.gethostbyname_ex(socket.gethostname())[2]
            except OSError:
                addresses = []
            # Ask Windows which local interface routes off-subnet traffic.
            # UDP connect selects a route without sending any game data.
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
                    route.connect(("192.0.2.1", 9))
                    addresses.insert(0, route.getsockname()[0])
            except OSError:
                pass
            address = next((a for a in addresses if a.startswith(("192.168.", "10.", "169.254.")) or
                            ipaddress.ip_address(a) in ipaddress.ip_network("172.16.0.0/12")), None)
            if not address:
                raise ValueError("Connect to a local Wi-Fi or Ethernet network first.")
            self.code = f"{secrets.randbelow(1000000):06d}"
            self.first = 3 if duo else 2
            try:
                self.listener = self.listen(address, 8765)
            except OSError:
                self.listener = self.listen(address, 0)
            self.join_url = f"http://{address}:{self.listener.server_port}"
        return dict(code=self.code, url=self.join_url)

    def stop(self):
        self.locked = False
        if self.listener:
            server, self.listener = self.listener, None
            server.shutdown()
            server.server_close()
        self.players.clear()
        self.attempts.clear()
        self.frame = b""

    def close(self):
        with self.lock:
            self.stop()
        self.local.shutdown()
        self.local.server_close()

    def moderate(self, data):
        action = data.get("action")
        if action == "lock":
            self.locked = bool(data.get("locked"))
        elif action in ("ban","unban"):
            ip = str(ipaddress.IPv4Address(data["ip"]))
            updated = self.bans.copy()
            if action == "ban":
                updated.add(ip)
            else:
                updated.discard(ip)
            if self.ban_file:
                materialize(self.ban_file,json.dumps(sorted(updated)).encode())
            self.bans = updated
            self.players = {key:p for key,p in self.players.items() if p["ip"] not in self.bans}
        elif action in ("kick","pause","resume"):
            for key,p in list(self.players.items()):
                if p["session"] == data.get("session"):
                    if action == "kick":
                        del self.players[key]
                    else:
                        p["paused"] = action == "pause"
        roster = [dict(id=p["id"],ip=p["ip"],paused=p["paused"],session=p["session"])
                  for p in self.players.values()]
        return dict(players=roster,locked=self.locked,bans=sorted(self.bans))

    def request(self, handler, body):
        now = time.monotonic()
        self.players = {key:p for key,p in self.players.items() if now-p["seen"] < 15}
        if handler.server is self.local:
            if handler.headers.get("X-Room") != self.secret:
                return 403, {}
            if handler.path == "/start":
                return 200, self.start(body == b"2")
            if handler.path == "/manage":
                return 200, self.moderate(json.loads(body))
            if handler.path == "/stop":
                self.stop()
                return 200, {}
            if handler.path == "/sync" and self.listener:
                if body:
                    self.frame = body
                return 200, [dict(id=p["id"],session=p["session"],paused=p["paused"],keys=p["keys"] if now-p["seen"]<.55 else [],
                                  turn=p["turn"], reset=p["reset"], model=p["model"],tow=p["tow"]) for p in self.players.values()]
            return 404, {}
        if handler.server is not self.listener:
            return 410, {}
        if handler.client_address[0] in self.bans:
            return 403, dict(error="This address is banned.")
        if handler.path == "/join":
            if self.locked:
                return 403, dict(error="The host has locked this room.")
            ip = handler.client_address[0]
            tries = [t for t in self.attempts.get(ip,[]) if now-t<30]
            self.attempts[ip] = tries
            if len(tries)>=10:
                return 429, dict(error="Wait 30 seconds and try again.")
            if body != self.code.encode():
                tries.append(now)
                return 403, dict(error="Check the six-digit code.")
            used = {p["id"] for p in self.players.values()}
            slot = next((i for i in range(self.first,9) if i not in used),None)
            if slot is None:
                return 409, dict(error="All eight seats are taken.")
            token = secrets.token_urlsafe(24)
            self.players[token] = dict(id=slot, ip=ip, session=secrets.token_hex(8), paused=False,
                                       seen=now, keys=[], turn=0, reset=0, model=0,tow=0)
            return 200, dict(token=token,id=slot)
        token = handler.headers.get("X-Room")
        player = self.players.get(token)
        if not player:
            return 403, {}
        if handler.path == "/leave":
            del self.players[token]
            return 200, {}
        if handler.path == "/drive":
            if player["paused"]:
                player.update(seen=now,keys=[])
                return 200,self.frame
            data = json.loads(body)
            if len(data)==4:
                data.append(0)
            keys,turn,reset,model,tow = data
            if not isinstance(keys,list) or not all(type(v) is int for v in (turn,reset,model,tow)):
                return 400, {}
            player.update(seen=now, keys=[k for k in ["ArrowUp","ArrowDown","ArrowLeft","ArrowRight","k"] if k in keys],
                          turn=turn,reset=reset,model=model%7,tow=tow)
            return 200, self.frame
        return 404, {}


class RoomRequest(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,status,data):
        kind = "application/json"
        if isinstance(data,str):
            kind = "text/html; charset=utf-8"
            data = data.encode()
        elif isinstance(data,bytes):
            kind = "image/jpeg"
        else:
            data = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type",kind)
        self.send_header("Cache-Control","no-store")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("X-Frame-Options","DENY")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def valid_host(self):
        host,port = self.server.server_address
        return self.headers.get("Host")==f"{host}:{port}"

    def do_GET(self):
        room = self.server.room
        if self.valid_host():
            if self.server is room.local and self.path == "/"+room.secret:
                return self.reply(200,GAME_HTML)
            if self.server is room.listener and self.path == "/":
                return self.reply(200,GUEST_HTML)
        self.reply(404,{})

    def do_POST(self):
        if not self.valid_host() or self.headers.get("Origin")!="http://"+self.headers["Host"]:
            return self.reply(403,{})
        try:
            size = int(self.headers.get("Content-Length","0"))
            if not 0<=size<=(2000000 if self.server is self.server.room.local else 1024):
                return self.reply(413,{})
            self.connection.settimeout(3)
            body = self.rfile.read(size)
            with self.server.room.lock:
                status,data = self.server.room.request(self,body)
        except (ValueError,TypeError,OSError) as error:
            status,data = 400,dict(error=str(error))
        self.reply(status,data)


GUEST_HTML = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>Cedarmille · Local play</title>\n<style>\n*{box-sizing:border-box}body{margin:0;background:#132e2a;color:#fff;font:16px system-ui;text-align:center}form{margin:15vh auto;width:min(92%,360px);padding:24px;background:#21463d;border-radius:18px}input,button,select{border:none;border-radius:8px;background:#f5f4ea;color:#17352f;font:600 16px system-ui;padding:11px}input{width:100%;font-size:28px;letter-spacing:6px;text-align:center;margin:12px 0}button{touch-action:none;user-select:none;cursor:pointer}button:active,form button{background:#ffce71}form button{width:100%}header,footer{display:flex;justify-content:center;align-items:center;gap:6px;flex-wrap:wrap;padding:8px}img{width:100%;height:calc(100dvh - 184px);object-fit:contain;background:#10231f}footer button{min-width:13%;font-size:20px}small{color:#b7d9ca}#notice{margin:6px}\n</style>\n<form id="login"><h1>Cedarmille</h1><label>Room code<input id="code" inputmode="numeric" maxlength="6" pattern="[0-9]{6}" required autofocus></label><button>Join drive</button></form>\n<div id="notice" role="status"></div>\n<main hidden id="game"><header><b id="seat"></b><select id="model"><option>Sports car</option><option>Pickup</option><option>Rally car</option><option>Off-road 4×4</option><option>Motorcycle</option><option>Supercar</option></select><button id="leave">Leave</button></header>\n<img id="screenView" alt="Waiting for the host to start driving">\n<footer><button data-key="ArrowLeft">←</button><button data-key="ArrowRight">→</button><button data-key="ArrowDown">↓</button><button data-key="ArrowUp">↑</button><button data-key="k">Brake</button><button id="turnBtn">U-turn</button><button id="resetBtn">Regroup</button></footer>\n<small>WASD or arrows · Space brake · U turn · J regroup</small></main>\n<script>\nconst $=id=>document.getElementById(id), keys=new Set();\nlet token=\'\',turn=0,reset=0,frame=\'\',tow=0;\n$(\'model\').add(new Option(\'Tow truck\'));\nconst hook=document.createElement(\'button\');\nhook.textContent=\'Tow / drop\';\nhook.hidden=true;\nhook.onclick=()=>tow++;\ndocument.querySelector(\'footer\').append(hook);\n$(\'model\').onchange=()=>{hook.hidden=$(\'model\').value!==\'Tow truck\';};\nfunction post(path,body=\'\'){\n  return fetch(\'/\'+path,{method:\'POST\',headers:{\'X-Room\':token},body,signal:AbortSignal.timeout(3500)});\n}\nfunction exitRoom(message){\n  token=\'\';keys.clear();$(\'game\').hidden=true;$(\'login\').hidden=false;$(\'notice\').textContent=message;\n}\n$(\'login\').onsubmit=async event=>{\n  event.preventDefault();\n  const button=event.target.querySelector(\'button\');\n  button.disabled=true;\n  try{\n    const data=await (await post(\'join\',$(\'code\').value)).json();\n    if(!data.token)return exitRoom(data.error||\'Room closed\');\n    token=data.token;turn=reset=0;\n    $(\'seat\').textContent=\'Player \'+data.id;\n    $(\'notice\').textContent=\'\';$(\'game\').hidden=false;$(\'login\').hidden=true;\n    poll(token);\n  }catch{exitRoom(\'Check your Wi-Fi and the host address.\');}\n  finally{button.disabled=false;}\n};\nasync function poll(session){\n  if(session!==token)return;\n  try{\n    const response=await post(\'drive\',JSON.stringify([[...keys],turn,reset,$(\'model\').selectedIndex,tow]));\n    if(session!==token)return;\n    if(!response.ok)return exitRoom(\'Session ended. Join again.\');\n    const blob=await response.blob();\n    if(blob.size){\n      const previous=frame;\n      frame=URL.createObjectURL(blob);$(\'screenView\').src=frame;\n      if(previous)URL.revokeObjectURL(previous);\n    }\n    $(\'notice\').textContent=\'\';\n  }catch{$(\'notice\').textContent=\'Reconnecting…\';}\n  if(token===session)setTimeout(()=>poll(session),55);\n}\n$(\'leave\').onclick=()=>{post(\'leave\').catch(()=>{});exitRoom(\'Left room\');};\n$(\'turnBtn\').onclick=()=>turn++;\n$(\'resetBtn\').onclick=()=>reset++;\nfor(const button of document.querySelectorAll(\'[data-key]\')){\n  button.onpointerdown=e=>{e.preventDefault();button.setPointerCapture(e.pointerId);keys.add(button.dataset.key);};\n  button.onlostpointercapture=()=>keys.delete(button.dataset.key);\n}\nfor(const type of [\'keydown\',\'keyup\'])window.addEventListener(type,e=>{\n  if(!token)return;\n  const key=({w:\'ArrowUp\',s:\'ArrowDown\',a:\'ArrowLeft\',d:\'ArrowRight\',\' \':\'k\'})[e.key.toLowerCase()]||e.key;\n  if(key.startsWith(\'Arrow\')||key===\'k\'){\n    e.preventDefault();\n    if(type===\'keydown\')keys.add(key);else keys.delete(key);\n  }else if(type===\'keydown\'&&!e.repeat){\n    if(key===\'r\')tow++;\n    if(key===\'u\')turn++;\n    if(key===\'j\')reset++;\n  }\n});\nwindow.onblur=()=>keys.clear();\n</script>\n'

class RoadBuilder:
    def __init__(self, root, directory):
        self.root = root
        self.directory = directory
        self.controller = None
        self.webview = POINTER()
        self.closed = False
        self.error = None
        self.handlers = []
        self.completions = deque()

        root.title("Road Builder")
        root.geometry(f"{min(1200, root.winfo_screenwidth())}x{min(800, root.winfo_screenheight())}")
        root.state("zoomed")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.frame = tk.Frame(root, background="#e8e8e8", borderwidth=0, highlightthickness=0)
        self.frame.pack(fill="both", expand=True)
        self.loading = tk.Label(self.frame, text="Loading Road Builder…", background="#e8e8e8")
        self.loading.place(relx=0.5, rely=0.5, anchor="center")
        self.frame.bind("<Configure>", self.resize)
        root.bind("<Configure>", self.move)
        root.bind("<Map>", self.change_visibility)
        root.bind("<Unmap>", self.change_visibility)
        root.after_idle(self.start)
        root.after(15, self.process_completions)

    def handler(self, interface_id, complete, *, returns_text=False, event=False):
        handler = CompletionHandler(interface_id, complete, self.completions, returns_text, event)
        self.handlers.append(handler)
        return handler.pointer

    def process_completions(self):
        # COM can call back while Tcl is dispatching a native message. Run Tk work
        # from its own timer instead of re-entering Tcl from a foreign callback.
        while self.completions:
            complete, result, value, release = self.completions.popleft()
            try:
                if not self.closed:
                    complete(result, value)
            except Exception as error:
                self.fail(error)
            finally:
                if release:
                    com_call(release, 2, ULONG)
        if not self.closed:
            self.root.after(15, self.process_completions)

    def start(self):
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.room = Room(self.directory)
            self.loader = load_webview2(self.directory)
            create = self.loader.CreateCoreWebView2EnvironmentWithOptions
            create.argtypes = [wt.LPCWSTR, wt.LPCWSTR, POINTER, POINTER]
            create.restype = HRESULT
            handler = self.handler("4E8A3389-C9D8-4BD2-B6B5-124FEE6CC14D", self.environment_ready)
            profile = str(self.directory / "WebView2")
            check(create(None, profile, None, handler), "Starting Microsoft Edge WebView2")
        except Exception as error:
            self.fail(error)

    def environment_ready(self, result, environment):
        if self.closed:
            return
        check(result, "Starting Microsoft Edge WebView2")
        handler = self.handler("6C4819F3-C9B7-4260-8127-C9F5BDE7F68C", self.controller_ready)
        # ICoreWebView2Environment::CreateCoreWebView2Controller
        result = com_call(environment, 3, HRESULT, (wt.HWND, POINTER), self.frame.winfo_id(), handler)
        check(result, "Creating the game view")

    def controller_ready(self, result, controller):
        if self.closed:
            return
        check(result, "Creating the game view")
        com_call(controller, 1, ULONG)  # Retain the controller after the callback returns.
        self.controller = controller
        # ICoreWebView2Controller::get_CoreWebView2 and ICoreWebView2::Navigate
        check(com_call(controller, 25, HRESULT, (ct.POINTER(POINTER),), ct.byref(self.webview)), "Opening the game view")
        self.resize()
        self.change_visibility()
        handler = self.handler("D33A35BF-1C49-4F98-93AB-006E0533FE1C", self.page_ready, event=True)
        token = ct.c_int64()
        result = com_call(self.webview, 15, HRESULT, (POINTER, ct.POINTER(ct.c_int64)), handler, ct.byref(token))
        check(result, "Watching for the game page")
        check(com_call(self.webview, 5, HRESULT, (wt.LPCWSTR,), self.room.url), "Loading Road Builder")

    def page_ready(self, _sender, args):
        loaded = wt.BOOL()
        check(com_call(args, 3, HRESULT, (ct.POINTER(wt.BOOL),), ct.byref(loaded)), "Checking the game page")
        if not loaded.value:
            raise OSError("Road Builder could not load its game page.")
        if self.loading.winfo_exists():
            self.loading.destroy()
        # The browser applies its navigation zoom first. Override it once the page loads.
        self.resize()
        check(com_call(self.webview, 29, HRESULT, (wt.LPCWSTR, POINTER), FIT_MAP_TO_WINDOW, None),
              "Fitting the game to the window")  # ExecuteScript

    def resize(self, _event=None):
        if self.controller:
            window = self.frame.winfo_id()
            bounds = wt.RECT()
            if USER.GetClientRect(window, ct.byref(bounds)):
                # Keep the original desktop toolbar and canvas together on short
                # or high-DPI screens by scaling the whole page uniformly.
                dpi_scale = self.rasterization_scale(window)
                width = bounds.right / dpi_scale
                height = bounds.bottom / dpi_scale
                zoom = max(0.50, min(1.0, width / 1180, height / 740))
                # ICoreWebView2Controller::SetBoundsAndZoomFactor
                com_call(self.controller, 11, HRESULT, (wt.RECT, ct.c_double), bounds, zoom)

    def rasterization_scale(self, window):
        interface_id = UUID("F9614724-5D2B-41DC-AEF7-73D62B51543B").bytes_le
        controller3 = POINTER()
        result = com_call(self.controller, 0, HRESULT, (POINTER, ct.POINTER(POINTER)),
                          ct.cast(ct.c_char_p(interface_id), POINTER), ct.byref(controller3))
        if result >= 0:
            try:
                scale = ct.c_double()
                # ICoreWebView2Controller3::get_RasterizationScale includes text scaling.
                result = com_call(controller3, 28, HRESULT, (ct.POINTER(ct.c_double),), ct.byref(scale))
                if result >= 0 and scale.value > 0:
                    return scale.value
            finally:
                com_call(controller3, 2, ULONG)
        return (USER.GetDpiForWindow(window) or 96) / 96

    def move(self, event):
        if self.controller and event.widget == self.root:
            com_call(self.controller, 23, HRESULT)  # NotifyParentWindowPositionChanged

    def change_visibility(self, event=None):
        if self.controller and (event is None or event.widget == self.root):
            visible = self.root.state() in ("normal", "zoomed")
            com_call(self.controller, 4, HRESULT, (wt.BOOL,), visible)  # put_IsVisible

    def fail(self, error):
        if self.error is None and not self.closed:
            self.error = error
            self.root.after_idle(self.show_error)

    def show_error(self):
        messagebox.showerror("Road Builder", str(self.error), parent=self.root)
        self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        self.process_completions()
        if self.controller:
            com_call(self.controller, 24, HRESULT)  # Close
            if self.webview:
                com_call(self.webview, 2, ULONG)  # Release
            com_call(self.controller, 2, ULONG)
            self.controller = None
        if hasattr(self,"room"):
            self.room.close()
        self.root.destroy()


def main():
    directory = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Road Builder"
    root = tk.Tk()
    check(OLE.OleInitialize(None), "Initializing Windows controls")
    try:
        app = RoadBuilder(root, directory)
        try:
            root.mainloop()
        finally:
            app.close()
    finally:
        OLE.OleUninitialize()


FIT_MAP_TO_WINDOW = """
(() => {
    const stage = document.getElementById('stage');
    if (!stage || stage.dataset.windowFit) return;
    stage.dataset.windowFit = 'true';
    const workspace = stage.closest('.workspace');
    const fit = () => {
        const map = stage.getBoundingClientRect();
        const belowMap = workspace.getBoundingClientRect().bottom - map.bottom;
        const available = window.innerHeight - (map.top + window.scrollY) - belowMap;
        stage.style.height = `${Math.max(260, Math.floor(available))}px`;
    };
    const observer = new ResizeObserver(fit);
    for (const item of document.querySelectorAll('header, #build-toolbar, #room-info, #duo-info, .map-header, .workspace .status')) {
        observer.observe(item);
    }
    window.addEventListener('resize', fit);
    fit();
})();
"""
