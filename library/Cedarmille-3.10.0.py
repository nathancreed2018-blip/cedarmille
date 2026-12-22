"""Cedarmille desktop edition for Windows. Run with Python 3 and Tkinter."""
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
    raise SystemExit("Cedarmille requires Windows and the Microsoft Edge WebView2 Runtime.")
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
class _RoomHTTPServer(ThreadingHTTPServer):
    request_queue_size = 128   # 50 guests can join at once; the default backlog of 5 drops them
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
        server = _RoomHTTPServer((address, port), RoomRequest)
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
            slot = next((i for i in range(self.first,51) if i not in used),None)
            if slot is None:
                return 409, dict(error="All 50 seats are taken.")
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
            player.update(seen=now, keys=[k for k in ["ArrowUp","ArrowDown","ArrowLeft","ArrowRight","k","deck0","deck1","deck2","trigger"]+["boat"+str(i) for i in range(31)] if k in keys],
                          turn=turn,reset=reset,model=model%7,tow=tow)
            return 200, self.frame
        return 404, {}
CEDAR_MANUAL = 'CEDAR\nCommand manual for Cedarmille 3.10.0 and CedarAI\n================================================\n\nQUICK INDEX\n  1–3     Getting started, syntax and building\n  4–6     Driving, firing and weather\n  7–9     Bots, coordinates and English commands\n  10–13   Troubleshooting, loops and decisions\n  14–15   3D driving and turret bearings\n  16–18   Named numbers, event waits and checking code\n\n1. Your first drive\n\nOpen CedarAI in the lower-right corner. Select Code, click Clear box,\ntype one instruction on each line, and press Run or Ctrl+Enter.\n\n.unlock()\n.drive()\n.bots(12)\n.follow()\nbots.bot1-3.patrol()\n\nClick dry land on the map to start driving. Use W, A, S and D to drive.\nThe first three bots circle you. The rest follow your car. B1 means bot 1.\nClose the panel by clicking its heading. Reopen it to change the orders.\nCommands run only when you click Run. Clear box only erases the text.\nStop all cancels delayed orders and parks the bots. Use .resume() to\ncontinue their routes. Use .brake() for your own vehicle.\n\n2. How to write Cedar\n\n.shortcut()                   Do one thing.\n.shortcut(number)             Give the command a number.\nbots.bot3.action()            Tell bot 3 what to do.\nbots.bot1-8.action()          Tell bots 1 through 8, including both ends.\nfunction.subfunction.option() Use the longer form with a fixed option.\n\nThe dot separates words. Use parentheses at the end. The target-first\nform also accepts bots.bot3.stop without parentheses. You can use\nupper or lower case. Use whole numbers without spaces inside a command.\nWrite # before a comment. Use up to 80 instructions and 1,800 characters.\nRun replaces pending waits. Already executed changes remain in the game.\n\n3. Maps and building\n\n.map(5)       Generate a new world at detail 5. Run this alone.\nmap.generatemap.l10()         Same as .map(10). The l is a lowercase L.\n\nDetail ranges from 1 to 10. Higher levels add more towns, roads and\nrailways. Level 10 may run slowly. Save your build before replacing it.\nIf the game asks for confirmation, Cancel keeps your existing map.\n\n.save()       Export the map as a JSON file. Use Load map to restore it.\n              Bot orders are separate. Save your code as text to reuse it.\n.cities()     Add settlements where space and terrain allow.\n.finish()     Finish a road or roundabout after placing waypoints.\n.undo()       Undo the most recent supported build change.\n.pan()        Switch to moving the map.\n.zoomin()     Zoom closer.\n.zoomout()    Zoom farther away.\n.fit()        Fit the map to the screen.\n.drive()      Choose Drive mode. Click the map to place your vehicle.\n.lock()       Turn Road lock on. Choose a road when you start driving.\n.unlock()     Turn Road lock off to start on open land.\n\n4. Your vehicle\n\nThese actions work during a drive. Each pedal lasts one second by\ndefault. Give it a whole number from 1 to 10 for a longer press.\nFor example, .forward(3) holds the accelerator for three seconds.\n\n.forward()    Accelerate. Also .go()\n.reverse()    Back up. Also .back() and .revernd()\n.left()       Steer left while moving.\n.right()      Steer right while moving.\n.brake()      Hold the brake.\n.boost()      Accelerate faster.\n.laneleft()   Move left on a road with lanes.\n.laneright()  Move right on a road with lanes.\n\n.turnaround() Reverse direction. Also .turn() and .uturn()\n.tow()        Ask the current vehicle to attach or release a tow.\n.drop()       Request a trailer drop. You need a trailer attached.\n\nCommands on consecutive lines begin together unless you use a wait.\nFor a short drive, start the vehicle first, then run this example.\n\n.forward(3)\n.wait(1)\n.left()\n.wait(2)\n.brake()\n\n5. Turrets and game controls\n\nSelect a military vehicle such as Recon buggy and start driving.\nThe game blocks firing in peaceful mode and during reload.\n\n.fire()             Fire once, like F. Also .f() and .shoot()\n.turretrotate()     Turn your aim 45 degrees clockwise.\n.turretrotate(90)   Rotate right by 90 degrees.\n.turretrotate(-90)  Rotate left by 90 degrees.\n.aimreset()         Return control of aiming to the mouse.\n\nChoose any angle from -360 to 360. The player turret takes\ntime to turn. Wait before firing. Heavy vehicles rotate more slowly.\n\n.turretrotate(45)\n.wait(2)\n.fire()\n.aimreset()\n\n.pause()      Pause the simulation. Press P or Resume to return.\n.play()       Resume the simulation.\n.help()       Display the quick reference.\n.status()     Report the number of bots and how many are stopped.\n\n6. Weather and traffic\n\nFor weather use .clear(), .cloudy(), .rain(), .snow() or .auto().\nAuto lets the game change weather. Rain and snow reduce road grip.\nFor traffic use .quiet() for none, .light(), .medium() or .heavy().\nTraffic vehicles are separate from CedarAI bots.\n\n7. Your fleet\n\n.bots(50) or bots.create.n50() sets the total to 50. You can also use\n.spawn(50). The number is a total, not an amount to add. Choose 0 to 50.\nReducing the count removes the highest numbers. .bots(0) clears the fleet.\n\nUse these actions for all bots or add a target in front.\n\n.follow()     Form a convoy behind you.\n.patrol()     Circle your vehicle.\n.explore()    Roam independently.\n.stop()       Park and remember the current route.\n.blank()      Clear the route, park, and reset the speed limit to 240.\n.resume()     Resume at the default limit of 240. After blank, follow.\n.slow()       Limit speed to 90 map units per second.\n.fast()       Raise the limit to 450. A stopped bot still needs resume.\n\nTwo ways to target a group and one way to target everyone\n\nbots.bot2-6.follow()\nbots.follow.b2to6()\nbots.follow.all()      This one includes everyone, even outside 2-6.\n\nFor one bot use bots.bot2.follow() or bots.follow.b2().\nReplace follow with patrol, explore, stop, blank, resume, slow or fast.\nThe first and last numbers must both exist. Use ascending order.\n\nAdditional target-first actions\n\nbots.bot1.forward()       Move 250 map units ahead.\nbots.bot2.reverse()       Turn and go 250 units behind the starting point.\nbots.bot3.left()          Head 250 units to the left.\nbots.bot4.right()         Head 250 units to the right.\nbots.bot5.turnaround()    Take the same route as reverse.\nbots.bot1-5.turretrotate() Rotate each bot turret 45 degrees clockwise.\nbots.bot1-5.aimreset()    Point the turrets straight ahead.\nbots.bot1-5.fire()        Fire once from each ready bot.\n\nBot turrets use the Recon buggy. Start driving before firing. Peaceful\nmode and reload times apply. Bots use simple steering and avoid water.\nThey can get stuck near shorelines. Following bots regroup if very far\naway. These are computer drivers, not new people joining a network room.\n\n8. Destinations, speed and time\n\nbots.goto.x10000y15000()   Send all bots toward the middle of the map.\nbots.speed.v160()          Set the fleet speed limit to 160 map units/s.\ntime.wait.s5()             Wait five driving seconds. Same as .wait(5).\n\nX runs from 0 to 20000 to the right. Y runs from 0 to 30000 downward.\nSpeed accepts 10 to 500. Wait accepts 0 to 60 seconds. The wait clock\nadvances only while driving and unpaused. Speed is a limit, not a promise.\nA new Run cancels leftover steps. Use short programs to try things out.\n\n.bots(50)\n.follow()\nbots.bot1-6.patrol()\nbots.bot7-10.explore()\n.wait(5)\nbots.bot1-10.stop()\n.wait(3)\nbots.bot1-10.resume()\n\n9. English mode\n\nSwitch Code to English for short driving requests. Use one action per\nline. Skip dots and parentheses. For example, try these three lines.\n\nbots 12\nall follow me\nbots 1-3 circle me\n\nThe classifier recognizes follow, stop, patrol, explore, fast, slow and\nresume. It can misunderstand unfamiliar wording. Check the response\nafter Run. Use Code for exact commands, map tools, turrets and firing.\nCedarAI runs locally. Its 200M transformer has fixed seeded layers and\na classifier trained on 111 command examples. A smaller model handles\nfallback or batches over eight interpreted requests. It is not a chatbot.\n\n10. Troubleshooting\n\nNo bots visible? Create bots, select Drive and click dry land. Turn off\nRoad lock if there is no road. Zoom out or use .follow() to regroup.\nUnknown command? Check the dots, final parentheses and Code mode.\nNo movement? Check pause, speed, water and whether you are in Drive.\nA program stopped? Read the message under Run. Fix the reported line.\nNeed a clean start? Click Stop all, clear the box, then run .bots(0).\n11. Loops\n\nUse for when you know how many times to repeat something. This example\ntells the first three bots to patrol, then follow you, three times.\n\n.bots(12)\nfor 3\n  bots.bot1-3.patrol()\n  .wait(4)\n  bots.bot1-3.follow()\n  .wait(4)\nend\n\nUse while when you want to keep going as long as something is true.\nStart driving before you run this example.\n\nwhile driving\n  .turretrotate(45)\n  .wait(2)\nend\n\nUse while moving for a moving vehicle or while stopped for a stationary\none. Each condition is checked at the start of a pass. If it is false,\nthe program skips to the line after end. Stop all cancels the program.\n\nChoose a repeat count from 1 to 50. Use up to four nested blocks, with end\non its own line. Multiple loops can follow each other. Indentation is\noptional. There is a short pause between passes. Create your bots\nbefore a loop. Put map generation, saving, pausing and mode changes\noutside loops. Leaving Drive cancels unfinished loops.\n\n12. Bridge Run and quick controls\n\nChoose Start guided drive to take six cars from West Market across\nCedar Bridge. Hold W or the Forward button. Road lock steers for you.\nPass the three yellow markers in order. Timing starts when you move.\nYour best time stays on this device. Exit hides the challenge. Show tools returns to the builder layout.\n\nOpen CedarAI and choose Follow, Patrol, Explore or Resume for the\nwhole fleet. These buttons start six bots if you have none. Save code\nstores one program in this browser. Load code puts it back in the box.\nRun starts it. Bridge run loads the starter map. Save your map first.\n\n13. More ways to repeat and decide\n\nCount up, down or skip numbers. The last number is included if the\nstep reaches it. $i inserts the current number. Use it for a bot number,\na wait time or a turn angle. Choose one letter per range.\n\n.bots(8)\nfor i from 1 to 8 step 2\n  bots.bot$i.patrol()\nend\n\nfor i from 8 to 2 step -2\n  bots.bot$i.follow()\nend\n\nTo visit every bot, use for each bot. This uses $i automatically.\nRepeat is another name for a counted loop. Nest up to four blocks.\nCreate bots before the loop. Use different letters for nested ranges.\n\n.bots(6)\nrepeat 2\n  for each bot\n    bots.bot$i.stop()\n  end\n  .wait(1)\n  .resume()\nend\n\nUse if and else to make a decision once. While repeats while a test\nis true. Until repeats while the test is false and may run zero times.\nBreak exits the nearest loop. Continue skips to its next pass.\n\n.bots(6)\nwhile driving\n  if time >= 30\n    break\n  end\n  if speed > 30\n    .fast()\n  else\n    .slow()\n  end\n  .wait(1)\nend\n\nConditions include driving, moving, stopped, raining and snowing.\nCompare speed (mph), time (driving seconds since Run), bots (fleet size)\nor a loop letter such as i with a whole number. Use <, >, <=, >=, == or !=.\nFor example, if i == 3 followed by continue and end skips bot 3.\nUse $i in commands but just i in tests. Each range allows up to 50\npasses. Programs have an 80-instruction limit before range expansion\nand a 1,500-step limit after it. Stop all ends a running program.\n\n14. Driving in 3D\n\nBuild roads and place objects on the 2D map as usual. Choose Drive\nand click a road. Your vehicle now has a 3D chase camera. In reverse,\nthe camera looks behind you. The inset map on wide screens stays north\nup. Use 2D view to see your route from above and 3D view to return.\nShow tools restores the toolbar. Exit Drive to build again in 2D.\n\nThe road geometry and vehicles come from your current map. Buildings\nand scenery are representative. The overhead map shows additional\ndetails such as service activity and hazards. Use that view for a\nprecise overview or to locate another player. Aircraft use a 3D chase view. Press H for flight controls. The camera does not change vehicle physics.\n\n15. Set a turret angle\n\nThe turret points along the vehicle at 0 degrees. Think of a clock\nface with the front of the vehicle at 12. Angles are in degrees.\n\n             0 or 360  front\n                      |\n     -90 or 270  -----+-----  90  right\n                      |\n               180  behind\n\nPositive angles go clockwise. Negative angles go counterclockwise.\nUse values from -360 through 360. Decimals such as 22.5 are valid.\nLeave off the degree symbol. The angle readout wraps at 360 degrees.\n\n.turretset(90)       Aim right relative to the vehicle.\n.turretset(90)       Still right. Setting the same angle twice is safe.\n.turretrotate(-30)   Subtract 30 from the target. Now aim at 60.\n.turretrotate()      Add the default 45 degrees. Now aim at 105.\n.turretset(0)        Point straight ahead and keep that bearing.\n.aimreset()          Release the locked bearing and return to mouse aim.\n\nSelect a military vehicle and start a drive before aiming your turret.\nA set angle stays relative to your vehicle as it turns. The player\nturret moves toward the target at its mechanical rate. Use wait until\naimed to wait for it to settle. A 360-degree target equals zero. An\nangle command sets a destination and does not force a complete spin.\n\n.turretset(45)\nwait until aimed\n.wait(1)\n.turretset(-45)\nwait until aimed\n.aimreset()\n\nUse the same numbers for individual bots, groups, or everyone.\n\n.bots(8)\nbots.bot1.turretset(0)\nbots.bot2-4.turretset(90)\nbots.bot5-8.turretset(-90)\nbots.all.turretrotate(22.5)\n\nA bot changes to the Recon buggy when given a turret command.\nIts turret turns immediately. You can give these orders before a drive.\nbots.bot1-8.aimreset() returns the selected turrets to the front.\nOnly the player turret uses wait until aimed. Wait for reload before\nusing fire again. Peaceful mode continues to block firing.\n\n16. Reuse numbers with let\n\nChoose a short name starting with a letter. Letters, numbers and\nunderscores are allowed. Define it once at the start, before using it.\nA $ before a name inserts its value in the command. You can use a\ndifferent name in each program. Names are not shared between runs.\n\nlet count = 6\nlet angle = 22.5\n.bots($count)\nfor i from 1 to $count\n  bots.bot$i.turretset($angle)\nend\n\nEdit count to change the fleet. Edit angle to change all bearings.\nThe rules for the command still apply after substitution. For example,\na bot count must be a whole number within your current limit. Let binds\na number, not an arbitrary expression. Use a different loop letter from\nany name you have already declared.\n\n17. Wait for an event\n\n.wait(3) always waits three driving seconds. Wait until checks the game\nrepeatedly and continues only after the test becomes true. It does not\nneed end. Unlike until, it has no body. Do not put an action needed to\nmake the condition true after the wait.\n\n.bots(6)\n.follow()\nwait until speed >= 15\n.fast()\nwait until stopped\n.stop()\n\nStart driving and accelerate to 15 mph. The bots speed up. Brake to\na stop and the bots park. If you never stop, the last step waits.\nUse Stop all to cancel. The same tests work with if and while.\nSupported events include driving, moving, stopped, raining, snowing,\naimed, and comparisons on speed, bots, or time.\n\n18. Check code and learn from mistakes\n\nClick Check code before Run. The checker reads your code without\nstarting a drive, replacing the map, issuing orders or saving anything.\nIt catches misspelled commands, unknown names, bad ranges, and missing\nend lines. It cannot predict traffic, timeouts, a vehicle change or\nwhether a wait will ever finish. Check code applies to Code mode.\n\nTry fixing each example before pressing Run.\n\n.bots(0) followed by .follow()     Create at least one bot first.\nbots.bot7-2.stop()                 Use bots.bot2-7.stop().\n.turretset()                       Supply an angle, even for zero.\n.turretrotate(400)                 Use an angle from -360 to 360.\n.wait($delay)                      Write let delay = 2 above it.\nfor 3 followed by .slow()          Add end on the next line.\n\nFor a fresh start, press Stop all. Clear box only clears your editor.\nChoose an example in the dropdown to load it without running it. Save\ncode stores one program on this device. Save your game map separately.\nThe Download manual link saves this guide as a plain UTF-8 text file.\n\n19. Views and equipment\nChoose First person or Cockpit, then Chase view to return. Low use reduces distance and detail.\nF and .fire() use the current ground mount and round. The numbers show loaded rounds / reserve.\nTriple shots cost three. Select a single shot to use leftovers. Empty magazines reload automatically.\nStop for eight seconds after pressing Resupply. Moving cancels it. Bots carry 60 rounds each.\nAircraft keep their own stores and rearm at airports. Press H for flight controls.\n\n20. Railways and gauge changes\nOpen Railways and turn Trains off while you learn. Build at least two long\nlines. Snap the end of the second line to the first. A crossing in the middle\ndoes not connect the lines. Try Standard to Irish, then Russian to Imperial.\nSelect your junction. A red marker means trains can derail. Install a layout\nyourself and look for green before turning Trains back to Normal.\n\nThree running rails share a rail. The game requires a difference of at least\n125 mm. This is a game rule. A powered third rail does not change gauge.\nFour rails give each gauge a pair. Use them for close sizes such as 1520 and\n1524 mm. Both layouts equip both connected lines with a second running gauge.\nA train keeps its wheels. Check that the next line also accepts them.\nBogie exchange changes the wheel assemblies after an 8.5 second stop.\nA gauge changer adjusts the wheels in 3 seconds. The game assumes compatible\nequipment. Both station options work at either end of a junction in either\ndirection. Use a station where a third gauge enters an existing dual line.\n\nOne daily incident can occur in each local half-day, midnight to noon and\nnoon to midnight, with active trains. Incompatible transitions cause additional\nderailments. A recovery crew closes the affected lines for 45 seconds, rerails\nthe cars and checks the track. Cleanup does not install missing equipment.\nFor a single route with two gauges, set Gauge and End gauge before building.\nChoose where the first ends with the Change at slider (5 to 95 percent).\nThe length follows your curve. The red marker is the junction. Finish the\nroute, open Railways and install equipment. Undo removes both sections.\nFor more changes, snap additional sections to the ends.\n21. Conductor, Harbor and rescue\nIn Railways choose the numbered line. Convert changes its gauge and replaces\nits extra rails. Parallel builds a separate line on the selected side. Set\nTrack for the new track count. Check the preview and both ends. Undo works\non either change. Enable trains and choose an open line at least 1200 px long.\nDrive train takes control. W and S change power. B brakes. Space is emergency.\nJ cycles routes. H sounds the horn if sound is on. R reverses at a stop.\n\nTry in Cedar code mode on Cedar Crossing\ntrain.board(1)\ntrain.power(4)\n.wait(3)\ntrain.brake()\n\ntrain.power(0) coasts. Power goes to 8. train.route(1) takes the first branch,\ntrain.route(2) the second and so on. Other commands are train.horn(),\ntrain.emergency(), train.reverse() and train.exit().\n\nUse Harbor to launch in water near the center of the map. W and S adjust\npower from -3 (reverse) to 8. A and D steer. B stops. Cedar examples follow.\nboat.launch(8)\nboat.paint(100)\nboat.trim(31)\nboat.power(3)\n.wait(2)\nboat.turn(-15)\nboat.brake()\n\nBoat IDs 1 to 31 follow the Harbor menu from top to bottom. Color values\nrange from 0 to 199. Turns use signed degrees between -360 and 360.\nboat.exit() ends the ride. Try conditions such as hull < 50, flood > 10,\npower == 4, pursuit, aboard, sinking and swimming in if or wait until.\nAfter a hull split, swim with W S A D. Reach shore or another boat, or use\nSOS for rescue in 15 seconds. Avoid sharks. After 60 seconds without rescue\nthe game ends. Exit and launch again. To request rescue automatically use\nwait until swimming\nboat.sos()\n\nSigns adds numbered visual labels. Select Road, Rail or Water and a type.\nChoose a number and optional name, press Place on map and click. Water\nmarkers require water. Advance number increments after each placement.\nIn multiplayer, guests see the shared canvas. WASD moves their own vehicle,\nSpace brakes. Hosting, construction and the conductor remain host controls.\n22. Warships\nHarbor numbers 26 through 31 are the patrol cutter, corvette, frigate,\ndestroyer, cruiser and battleship. Turn off peaceful mode for naval combat.\nSelect Bow cannon, Port or Starboard, then press Fire or F. Each mount has\na separate reserve and a cooldown. Shots can hit NPC boats and trigger\nCoast Guard pursuit. Guests choose Harbor in the Player menu while the\nhost sails. Select a mount and use Fire. Host permissions remain separate.\n\n'
class RoomRequest(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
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
        compress = kind.startswith('text/html') and 'gzip' in self.headers.get('Accept-Encoding','')
        if compress:
            import gzip
            data = gzip.compress(data, compresslevel=3)
        self.send_response(status)
        if compress:
            self.send_header("Content-Encoding","gzip")
            self.send_header("Vary","Accept-Encoding")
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
            if self.path == '/cedar-manual' and self.server is self.server.room.local and self.headers.get('X-Room') == self.server.room.secret:
                import subprocess
                with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', suffix='-Cedar.txt', delete=False) as stream:
                    stream.write(CEDAR_MANUAL)
                    manual = Path(stream.name)
                subprocess.Popen([str(Path(os.environ['SystemRoot']) / 'System32' / 'notepad.exe'), str(manual)])
                return self.reply(200,dict(opened=True))
            if self.path == '/online-game' and self.server is self.server.room.local and self.headers.get('X-Room') == self.server.room.secret:
                import webbrowser
                return self.reply(200,dict(opened=webbrowser.open('https://cedarmille-ai.coolsmile256.chatgpt.site/')))
            with self.server.room.lock:
                status,data = self.server.room.request(self,body)
        except (ValueError,TypeError,OSError) as error:
            status,data = 400,dict(error=str(error))
        self.reply(status,data)
GUEST_HTML = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>Cedarmille · Local play</title>\n<style>\n*{box-sizing:border-box}body{margin:0;background:#132e2a;color:#fff;font:16px system-ui;text-align:center}form{margin:15vh auto;width:min(92%,360px);padding:24px;background:#21463d;border-radius:18px}input,button,select{border:none;border-radius:8px;background:#f5f4ea;color:#17352f;font:600 16px system-ui;padding:11px}input{width:100%;font-size:28px;letter-spacing:6px;text-align:center;margin:12px 0}button{touch-action:none;user-select:none;cursor:pointer}button:active,form button{background:#ffce71}form button{width:100%}header,footer{display:flex;justify-content:center;align-items:center;gap:6px;flex-wrap:wrap;padding:8px}img{width:100%;height:calc(100dvh - 184px);object-fit:contain;background:#10231f}footer button{min-width:13%;font-size:20px}small{color:#b7d9ca}#notice{margin:6px}\n#game:not([hidden]){display:grid;grid-template-rows:auto minmax(0,1fr) auto;position:fixed;inset:0;width:100%;height:100dvh;background:#10231f}#game img{height:100%;min-height:0;width:100%;object-fit:contain}#game header,#game footer{padding:4px}#game button,#game select{font-size:clamp(12px,2vw,18px);padding:7px}@media(max-height:500px){#game header,#game footer{position:absolute;left:0;right:0;z-index:2}#game footer{bottom:0}#game img{grid-row:1/4}}#guestMenu{position:relative;text-align:left;z-index:15}#guestMenu summary{cursor:pointer;padding:8px;color:#ffda87}#guestMenu section{position:fixed;top:58px;left:50%;transform:translateX(-50%);background:#123835;padding:14px;border:1px solid #548678;box-shadow:0 10px 38px #0005;width:min(355px,94vw);max-height:72dvh;overflow:auto;border-radius:14px}#guestMenu label{display:flex;align-items:center;justify-content:space-between;margin:7px 0}#guestGuns button{margin:4px 2px}#guestGuns button[aria-pressed=true]{background:#ffcb62}#guestFire:disabled{opacity:.45}#game button{touch-action:none}#game>small{display:none}</style>\n<form id="login"><h1>Cedarmille</h1><label>Room code<input id="code" inputmode="numeric" maxlength="6" pattern="[0-9]{6}" required autofocus></label><button>Join drive</button></form>\n<div id="notice" role="status"></div>\n<main hidden id="game"><header><b id="seat"></b><details id="guestMenu"><summary>Player menu</summary><section><label>Drive <select id="model"><option>Sports car</option><option>Pickup</option><option>Rally car</option><option>Off-road 4×4</option><option>Motorcycle</option><option>Supercar</option></select></label><label>Harbor <select id="guestBoat"><option>Kayak</option><option>Canoe</option><option>Rowboat</option><option>Dinghy</option><option>Jet ski</option><option>Inflatable</option><option>Runabout</option><option>Speedboat</option><option>Fishing skiff</option><option>Bass boat</option><option>Cabin cruiser</option><option>Sailboat</option><option>Catamaran</option><option>Ferry</option><option>Tugboat</option><option>Pilot boat</option><option>Rescue boat</option><option>Patrol boat</option><option>Yacht</option><option>Trawler</option><option>River barge</option><option>Container ship</option><option>Tanker</option><option>Cruise ship</option><option>Ocean liner</option><option>Patrol cutter</option><option>Corvette</option><option>Frigate</option><option>Destroyer</option><option>Cruiser</option><option>Battleship</option></select></label>\n <small>When the host sails, you steer your own boat. Select a warship, then select a gun to fire. The host sets peaceful mode.</small>\n <div id="guestGuns" hidden><button data-mount="0">Bow</button><button data-mount="1">Port</button><button data-mount="2">Starboard</button><button disabled id="guestFire">Fire</button></div>\n <details><summary>Railways</summary>Follow the conductor on the shared screen. You can drive alongside the train.</details>\n <details><summary>Signs</summary>Look for numbered road, rail and water markers on the shared map.</details>\n <details><summary>Controls</summary>WASD or arrows to move. Space brakes. U turns around and J regroups. Your player number appears on the shared view.</details>\n </section></details><button id="leave">Leave</button></header>\n<img id="screenView" alt="Waiting for the host to start driving">\n<footer><button data-key="ArrowLeft">←</button><button data-key="ArrowRight">→</button><button data-key="ArrowDown">↓</button><button data-key="ArrowUp">↑</button><button data-key="k">Brake</button><button id="turnBtn">U-turn</button><button id="resetBtn">Regroup</button></footer>\n<small>WASD or arrows · Space brake · U turn · J regroup</small></main>\n<script>\nconst $=id=>document.getElementById(id), keys=new Set();\nlet token=\'\',turn=0,reset=0,frame=\'\',tow=0;\n$(\'model\').add(new Option(\'Tow truck\'));\nconst hook=document.createElement(\'button\');\nhook.textContent=\'Tow / drop\';\nhook.hidden=true;\nhook.onclick=()=>tow++;\ndocument.querySelector(\'footer\').append(hook);\n$(\'model\').onchange=()=>{hook.hidden=$(\'model\').value!==\'Tow truck\';};\nfunction post(path,body=\'\'){\n  return fetch(\'/\'+path,{method:\'POST\',headers:{\'X-Room\':token},body,signal:AbortSignal.timeout(3500)});\n}\nfunction exitRoom(message){\n  token=\'\';keys.clear();$(\'game\').hidden=true;$(\'login\').hidden=false;$(\'notice\').textContent=message;\n}\n$(\'login\').onsubmit=async event=>{\n  event.preventDefault();\n  const button=event.target.querySelector(\'button\');\n  button.disabled=true;\n  try{\n    const data=await (await post(\'join\',$(\'code\').value)).json();\n    if(!data.token)return exitRoom(data.error||\'Room closed\');\n    token=data.token;turn=reset=0;\n    $(\'seat\').textContent=\'Player \'+data.id;\n    $(\'notice\').textContent=\'\';$(\'game\').hidden=false;$(\'login\').hidden=true;\n    poll(token);\n  }catch{exitRoom(\'Check your Wi-Fi and the host address.\');}\n  finally{button.disabled=false;}\n};\nasync function poll(session){\n  if(session!==token)return;\n  try{\n    const response=await post(\'drive\',JSON.stringify([[...keys,"boat"+$("guestBoat").selectedIndex],turn,reset,$(\'model\').selectedIndex,tow]));\n    if(session!==token)return;\n    if(!response.ok)return exitRoom(\'Session ended. Join again.\');\n    const blob=await response.blob();\n    if(blob.size){\n      const previous=frame;\n      frame=URL.createObjectURL(blob);$(\'screenView\').src=frame;\n      if(previous)URL.revokeObjectURL(previous);\n    }\n    $(\'notice\').textContent=\'\';\n  }catch{$(\'notice\').textContent=\'Reconnecting…\';}\n  if(token===session)setTimeout(()=>poll(session),55);\n}\n$(\'leave\').onclick=()=>{post(\'leave\').catch(()=>{});exitRoom(\'Left room\');};\n$(\'turnBtn\').onclick=()=>turn++;\n$(\'resetBtn\').onclick=()=>reset++;\nfor(const button of document.querySelectorAll(\'[data-key]\')){\n  button.onpointerdown=e=>{e.preventDefault();button.setPointerCapture(e.pointerId);keys.add(button.dataset.key);};\n  let timer;\n const press=button.onpointerdown;\n button.onpointerdown=e=>{clearTimeout(timer);button.pressedAt=performance.now();press(e)};\n button.onlostpointercapture=()=>{timer=setTimeout(()=>keys.delete(button.dataset.key),Math.max(0,230-performance.now()+button.pressedAt))};\n}\nfor(const type of [\'keydown\',\'keyup\'])window.addEventListener(type,e=>{\n  if(!token)return;\n  const key=({w:\'ArrowUp\',s:\'ArrowDown\',a:\'ArrowLeft\',d:\'ArrowRight\',\' \':\'k\'})[e.key.toLowerCase()]||e.key;\n  if(key.startsWith(\'Arrow\')||key===\'k\'){\n    e.preventDefault();\n    if(type===\'keydown\')keys.add(key);else keys.delete(key);\n  }else if(type===\'keydown\'&&!e.repeat){\n    if(key===\'r\')tow++;\n    if(key===\'u\')turn++;\n    if(key===\'j\')reset++;\n  }\n});\nwindow.onblur=()=>keys.clear();\n$(\'guestBoat\').selectedIndex=7;\n function disarm(){for(let i=0;i<3;i++)keys.delete(\'deck\'+i);$(\'guestFire\').disabled=true;for(const b of document.querySelectorAll(\'[data-mount]\'))b.setAttribute(\'aria-pressed\',\'false\')}\n $(\'guestBoat\').onchange=()=>{disarm();$(\'guestGuns\').hidden=$(\'guestBoat\').selectedIndex<25};\n for(const b of document.querySelectorAll(\'[data-mount]\'))b.onclick=()=>{disarm();keys.add(\'deck\'+b.dataset.mount);b.setAttribute(\'aria-pressed\',\'true\');$(\'guestFire\').disabled=false};\n $(\'guestFire\').onclick=()=>{keys.add(\'trigger\');setTimeout(()=>keys.delete(\'trigger\'),220)};\n window.addEventListener(\'blur\',disarm);\n </script>\n'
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
        root.title("Cedarmille 3.10.0 · Master")
        root.geometry(f"{min(1200, root.winfo_screenwidth())}x{min(800, root.winfo_screenheight())}")
        root.state("zoomed")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.frame = tk.Frame(root, background="#e8e8e8", borderwidth=0, highlightthickness=0)
        self.frame.pack(fill="both", expand=True)
        self.loading = tk.Label(self.frame, text="Loading Cedarmille…", background="#e8e8e8")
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
        check(com_call(self.webview, 5, HRESULT, (wt.LPCWSTR,), self.room.url), "Loading Cedarmille")
    def page_ready(self, _sender, args):
        loaded = wt.BOOL()
        check(com_call(args, 3, HRESULT, (ct.POINTER(wt.BOOL),), ct.byref(loaded)), "Checking the game page")
        if not loaded.value:
            raise OSError("Cedarmille could not load its game page.")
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
        messagebox.showerror("Cedarmille", str(self.error), parent=self.root)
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
def offline_page():
    directory = Path(os.environ.get('LOCALAPPDATA', tempfile.gettempdir())) / 'Cedarmille'
    directory.mkdir(parents=True,exist_ok=True)
    page = directory / 'Cedarmille-Offline.html'
    markup = GAME_HTML.replace('id="host-room"', 'hidden id="host-room"')
    markup = markup.replace('Play offline or use Host Wi-Fi for nearby friends. Internet rooms open in your browser.', 'Offline play. Restart without --offline for Wi-Fi hosting.')
    markup = markup.replace('id="quickRoom"', 'hidden id="quickRoom"').replace('id="caOnline"', 'hidden id="caOnline"')
    page.write_text(markup,encoding='utf8')
    return page
def main():
    if '--offline' in sys.argv:
        import webbrowser
        webbrowser.open(offline_page().resolve().as_uri())
        return
    directory = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Cedarmille"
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
# Microsoft WebView2 SDK loader binaries. Copyright (c) Microsoft Corporation.
# https://learn.microsoft.com/microsoft-edge/webview2/concepts/distribution
WEBVIEW2_LOADERS = {
    0x8664: (  # x64
        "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"
        "LjA5lKTUxpqZt2pVW/WSTUsfDhKP1pTPmVeZsUM7KX73h2/0dTEFmxivdhuZUQO698m7b1iWb7nCpt5h4vFvy+5GaxQemLt2TkTB"
        "MqcBdGWjl/OM1eldJv6rZJnPSzYyLr30P+qrMXzBvSL2uqdnP1BOvNqkqFHHW6ugScnOaHRYdWh8/zFLJLo0V/72SqEoTVzd69ip"
        "38yOu1n+1u6eKfsiaLA7Y/fyvia0sL2M3ROux7aYiBtw498pU7hTH95OG5+pK37NhzEhp9Vx9DS8/NnO6i6FlrJtl4wdlobPmU+/"
        "KfdqZOEKt12zrm2WdtiEJ0stAjcwk3ABsoGKGc18fyUmOvInpf1LhlZTHCeG1sHf77tGRUEksO+wWWFBgbEhdPu42NCo6LDYhUIn"
        "AP9b4dbgCWxwG+QELPkiE0fi3+6kkqk/uwMqcgdUcAfQ50q6P0bTdIaVtUYWJ9MmmR96td+rf7ZD3yFzH/uwiqslrbXFnQ8tq5PX"
        "bbeae0qlVa7b+sRWycoGmysUNabD5XSFhcErEzID9MMrdjnveBw6vfn2drc9skZ1FdeLhpYvkqm4ttn7bIC2xONZ8ztNXQepmDwq"
        "kWZd2ut4wL/15DCxuJLQ1+ciXg/3y1F/M+5Qh3VwaWSwRXwBJ0jJ+LLdbz33bkkpXPFbmO88+JFCDUd1QU3mqBef7g31oelN8mRw"
        "F0V3qAw/4Dy9tatrzIbl1xfvWZza97rt7jX+nelTUrRf5Zh4388YYVxu5lV/wPar6eW9YqN276nYaJ3QvDPR6O1kzw39LQzqbCKD"
        "l7kd2qFUpjUw5dybQ2Kpa9/P6G50PbYmc+WR2v6xBjM0GfvPGzKsDbJsJlheWrJ7Y7nOwMKiWc8C9ebcYTjvnJF218D/cv+Jtq4n"
        "q6aN1hfrblrka3Jl4D22v9LUcQv29mB3jpRSk2fcqO2z92jfFo+Jj2xylB4PdD6iWe24ZOz943XRizqiH+nfPjZua/2LEzrTbixf"
        "+2ySM15Ysu72M9/sis/tlbPuHt+StLjratfER86DC1UZBYVLZyc+XDUzfsYek5Rr03b4HVvAYLzsiqhjrDdab2c15fidFY7pJ2Vc"
        "6lvyx5jEbnof2RNP9zJS9Q/YtM12illKW2Waxq1dk99srjwyjhOe1dxxNW2NnMAddoE7fIzTJGVIL9iHIg69EOvl/37pjLSED6hR"
        "xeV1ZTE3LA6biY3B7HE59KSSOEomFVcSjv0SuBjAD24u2ng4lZkx5qCaxOQ7TwpPM5sGppvjPoSbA0+ET+FM4kxMdSa9EHirn70Q"
        "38exo6OC44IITwT9FnotdFahJ5qBm80wNeU7u+m9nJ0rzsIn93J2Dn/k7L57uj9IPxZPykbK08WTtuBJmXjSBmElDRPDk5bjowXZ"
        "USnqZn/mW4OjgmKgZGERgdELg9gxw0JjI3A7YQJU3FzXlN6v1wb8DP4Gejh/83IhSGjbNJC/yR/B3wCPxYbR+/3K+85+lZqf1eG+"
        "UHvY5dbY2QO2y21WvhO0cavD5qXNC+UzjofMGGZk21MX3RSx/GvN6E7ZsyOOjS/KfR12I+jYAIv8Lf4hKRlLV49jebTKb1zSrD1R"
        "5/VIh9WujZVf5t6zlRo2ePvDUX3zW6r6Lci0ufs4+IzjqPhFA1+rLi3IiF2+9s25QdRxQ06soh3OK5KQ394V+jF02CbOkNFD5no5"
        "B+nJhEX6ZG2+v/xN7frX44be+jyi8ajFi0iD8gcVhl2N7a8VK7YytmRNUhwl90o6/apenanm3e5644u+u/Y528iekj1xqqz8wZ7r"
        "N/qkTR3rZW06z1B72e43hj23jIbTw7L2eKeHRkYVHoits5OQLKAMYdgmj1adNEuudu+kt3fWL9OJ6rN0bOH8B3ZDQnLr/F1nptb1"
        "C7Lcknq77XXPK/WcbYZ3LuRvaXzuH2R/z1dqx0pbyQWSTZK74/TUagIDq7pvnuorXnPb/rQi4/mtEJNnW97l+G1uxa7mjDvq/XpL"
        "vsxEJ9rWRL1GbHD97u35o8cu0LU41czlZi9aNOCj0ya9kk/jBya+3dVzbO6BiVvuPo2L1372xGrrQs2J367uHRga97Di4+fVT+US"
        "n4SNqPiMd4m7rLt9Oy4iaMOopp2ek6ccS5w2ICde2bT/ohf2srtHf+Kdz/M/npO2fdo8z8lOY2sdzmyf7yub6DT3y8Ls40cjIuac"
        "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"
        "92HEKUwjfAguSyaA/hohhU5xpipGk4xyEXGX+qkK3bXs9SwVbTUKt/zQrg6VI4tLo8fEpHLoOQKeksoR0VcsKQlbYN2+M4i6NTSx"
        "ZeLbD0+9qZUKecbVc7JcfTcdDJyUpJ69+eQMvdXVtxiPXK85XTto3JluUB7tbfGttHrOhXclYZsbo8utDedKbrsU+qplRQ7Lx+pc"
        "cpHubNaEp9EeQdVibx7NXaOXtd24Y67qtMVVd/c89hhU0TbGXMLw3HFtxvzVGcpOr5nJ4gp4srgM35x/+3ub83e3dHrvxCZTJuDa"
        "vbdiFX7Ya/tpt9Wtxt8y8+aOwNeR6WL9rqkVeUxsauqffmfr1IXiL+uf3tLHkz72SoBqwkx6gic9wpPu40lHxemK9Z6mA776rZ9S"
        "NMshsjR7j+yhfWOfT0s+qDfhiuKXqJFaeFLW/4F+8OuKg8Lf2uIys/ULc7Omz6K1k5wv0pr6zZ02apxu8LF+Q4N5c0pE/zojnkzF"
        "Ln96fpfj81V39eDGp0upo79cbQ48HXPzQYzGEpW1AYOLD5p1LQibeP1kq2f9jNrDZ+5PfLXs8OZVXRJXTd6Pd1qpm6tuMGTYvX0z"
        "Z0nPD5rfOkduXdCSHctjQnOkakZ0PN4yd4h3WlFZfc29e8+v6vRzzQrfv2esPqbzgjM9vCiw9OPIlPtubR/uht5j2Eg+e6BjVzD9"
        "0GvVzhlxdxWeTln4pbrry2WfFQ8/FWR6v15yc5PsXrPFVumP+0fwMGz21Vuj7Cuj73Sp0HdPe39rlNwD0/G2sUvTJrxQXyH/YY5e"
        "iPGAUx7DTyv9ttvEe8pFraQ3LdjovBN4wgdd7yFDzR5afKHVvn6mMo72irHoWen5d/0d7QKNFk+x2pHRtl28X/0g09lane/XYEY1"
        "9YoD3YMG5e+3CsqNHlRzyrXutJ2+R9vK25yr39zmPp/CejPwqeswJbn6Zv+Aq3kKONPQ4sKV/rYDlndkeqfYb6Mld7X6GTN4a09Z"
        "DdfPvusU9VLzgLdpwlrvMutlRkfGqx5OGqHrMmDO6q8Zy5fvH3AyZh7vg32rK2fAu935jQ81G4o37i1VnZ37+dTxa5cK3xmP3Wjl"
        "+WjYgYvMxJqgT/0piq8LkqosI3vmL4hT0jvoNnhk1L5SLQ/FTSeWN89YsPnSAM15D9Nqc79I5iZbvM96dTNVcdHsd2PuJdvsnGce"
        "c/6wh0bfwd2PxVrSvxC/aPf/AJ/AXEc="
    ),
    0x014C: (  # x86
        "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"
        "4AYQl5CBFVw/RGf4sn6IXESOsIw6Q36tru7UXWU9kmr5ro+r1Aa9LX19x4KIyZQN+denOqlSJZE7+/oGbRHV+uYMu6wqGXo7eprb"
        "5fmUozZ94ZmWIiVR2u9d+foSCubWdfp0aQnhCUff/bmUot7kvYgX20L4835tmq+kroSdphz3NoPwX60KVWuocefKjkWcbackPA65"
        "CvjrqbY+l95fyYbrSy5qGzlvooYGb3Se/ArcsS+etC3eTJ0PD21DVUD+StUfWzbdSs0aNIWde0sC4Udyf5i5jXq1PP7UusPdIL8P"
        "o/U2O6hFoxZ3OH2oOaTXY+qw1J1UdnpJ4wfWreD6O0H1Lu6i8gODTt4loDweTu23CXZToohBQu0LMVy/MmzHrF+oX4OGOkU36Kwk"
        "Kh5adXq0hzpxwi2/85nHCqJEc2Cb1z7qYa+prxre7Qj3H7zZZup+auWwnUuWT+uiJLiKIz+llVK+f958NjWPj+S5TlX/ALWhcswJ"
        "30ltlESZoSm16wB1/vPMFy3qscDd2+ZTn4NU6TBnjzrrPimIitetyHcHKc8Ex/q/viGVRPDwhtqiQ1SiznE49RDaZ8m2UEPnw5Sw"
        "554jdX5H8vj0p9Pxw1Sf5Hte3lw3JUHWaZwZf4Rybb5m65MbcD3x1tHx5RGqSZzKteVzCtyFzZZMPUqVzZtd5VL0FJauzppI7q/U"
        "qTCP+FVcJdyv1edZ236ljghmJLuwoHwlvyctoY5RizqMH3fgKFdJVPa1a3DyGHWj5PTibbdBXmX3n9/o9xt1t+JzthXXCfJztnvb"
        "h79RXKeXmgYC0A8P68nL0o9Towd0/XndYwFcH3JkJ3GC0q9JDEx5DffTfhh5b8IJSleS1b7DZ5CXh9vu27VOUiP3hp9qegLJT3N+"
        "wYyTlG7dvSK/HQ2URGGTuL8anaLqzd4w44rQUUlwPq7tt+gUpdf8safDCMhfbE6Istnv1J2Zbi9TFvAg/1ZXXeb/To1/kVf45jGE"
        "FxYNjWx7miIKmz96vLE23P9K29x5p6nk2S/fjdK3h/LU8R1Qt4wa3TG0w4BUkPeDvyS5/mXU0cY//zxzMOjjqnZ9eePLqA2v9o+6"
        "HAf52zW49ZCjZRT/ADm1x0Mo76qzpy59LqNyF7x420AE+p51cF83jzPU5N3tvbgKyE9hSos52WeoeVGu7Ya/BP2PXEdmbz9D5RR8"
        "jledBnnskje9UnmGutHAroNb5A9Kwt+rd4NOZ6kPbZc5c3KaQnqNVsTHn6Uat7Bzc9zUWEmUe5cOmXuWGi5ZuC5F1hX0t97QAxfO"
        "UvttG+67/kgO+vDLyq125yh++Y4W836E9vy1/t5svKDPsbHEygeXLbAi1xJL21piyb5LFpg70BKDrS2Ru7rcAivCLdH58x8WGLvR"
        "EufGWGJZQ0vMPXTRAldlW2IZzxK1Ty5YIGelJTqrLdGjgyWW3TlvgbErLDE51RLfu1hi1ptzFpi72xKJMZb4PsgSs5pbovb2WQus"
        "2GKJ5TmW6B9kibtaW2IJ6Kc5TjhkidrZlhiZYom7KEssaWyJxMMyCyw/aInSeZbI0VuiNsASSztZ4lzCEiu2nbbA3AxL5HaxxNI7"
        "v1tg7CJLJPpbYmFLSyQvnrLA0jmWGNzPEiscLTH29kkLrFxmido0SyS6WWLuuxMWSJTWQJgdIc4UHRyPuDt0HjviGtEB9vhTXWE0"
        "h+0RTXOv/tH0s5ngaJrLRufE4w+1hdNcdmQ0zV3HRtPPWtCp8YjjS46muV1NNM0BaqNpzt0QTXP6I6NprrYgmuYWp0TTHGpRNM1l"
        "F0fTHPyyaJqjXRdNc7PbomludU80/ayhNJrmrg9H05z2sWj6GUMZIEyj8IYhmEZhNMTR7jiwGBHx4mi6haZayDtBjV99JJI0Gfhg"
        "mqS4eDwHS8tIxJt/NIn01DImgQ6ISR6uzYDZWVIa/V5vko4JH06C4YFJJ2Jggoc4qJh0dZYhLslAvxlpms+NtpwzVs//ifYwWwUT"
        "DGYTmNwONWauZuHcIIJTViO8HTiNSwzEm/oSXvidx3iiL2bChn3VLwrWWlJCDOjLvNGXiBm6RIipY94vR3u6La+qPvVsBOFHCGA6"
        "yiMkBB/+xPgJri/Y0HNkIaCMEIFNCun5QAh6j5uEtZYAwmVgJBBXCG4RMQqnxge7D8T2xPEk+AktD9wynBoJ6IOfwqJ4UrChNPwg"
        "xBfnwxvnwhP+6NRIiC2C/144T974OaoP5JHOmx++GqUhxnlwxdcL4X5iiI1yiJ5S8+B6OjUxpIVyLsK+QogvBjcP5whdxcdnF6Cr"
        "hFgOEhxLCm5vnG90Fxn40qmhXR0icPtCDD+cBonL6cmkxoMYKDUBIIlDRfheMiwxJG8plgxKbUcMi8OOZXFCwJSAeRaLngVlEEl4"
        "nRuHd+hHEb2g9hJwreqZMFTriZjDCodVu/GkjyjIrwbXNHqvP9R0OkOUiVum964hPRnKMMbppjdTU/BV9PkCccyaf0Uci7MKzBYw"
        "u8Eci6OfdUSo4/umqIfx5Vy/uBSNOpFryOAmpaQDJqu5cVotV52l5mrjDMludb8f1xjITdCk4NN3NBpunEHOJeoS3dUGdB5AX7VO"
        "n5KRHpCelBGakq2O+Ip/BAGOPplq3XD8pn0EASUONTuRw485ySSAOScjCuqE1kmEqJaiiGAs30QiE79J25d5HyKFebeZa1FmfWqK"
        "VgsFSUmPS0BHB6Sgc4n+9nyEoRZpWp6QUN0uLWNV+3uCBvWF/8FQCsuTMX2HguBC1INS9KjL+qa049Ihv3pDnAZ5msSuy0w3pKSp"
        "uRk6bnpGuquePmOpV0qCLkOfkWTg+iYOUhuvw2cjQIV+RR/davQzfCLE4nQJN0Yb43E9xID2DwNETGo8lCYR3PHwNwzzXf+V1L0Y"
        "3f7Xp+yD28q/Pl1vs7b3r089oEZb/v4dCOJlAosTnMjirAFjpWZxYtX0s1o8R2Ze8PlS/7FKJWSkQUPHTWAo3SShsaD9AdBOvTN1"
        "OlDO4LiE1LhBatRULU4wQfyp3uIszujMtJ9bWP8YtGR2B+8Mv8VV1Wl4arWaFPpY1nC9WtcrI1GtCUhEJ61+68RYy3HQF8ZL+qSY"
        "aj30w2cIJTJvw0fgUbYv3rkVASnF4P2svcEeik9zjYH/kXg0QkyjJ4QGgisG78wMxPtv0a6AcOZ+Prjvjfvbe4SbUvfB++48v0gx"
        "BJdNzcjKm0jGmkOXOBj3LUk4dTU+6Ub91buE4JNofSH1UJxntCvJkwhiTqiNwTuWfPFYizAIwundYMn4LjUla1az9NkpvlmoclJQ"
        "JVVXjg/x5UgWjKWB9DkFPx36/tgW9YWeo7EH7VWpfmeTfhmT8Nap4wxqRkV904em6DLS0XFuESmG5N74hFR9QDr0j+noLMaaqcqh"
        "f/dm+umaYb4g1aH4qRnqj9OYsZWLn6bRo0oiuIZhSaWDzYBbND3ucPGZDFzmFCsN2OgxFvn9V2ZtbnAdei6mhBEjizlVwEej8Y5L"
        "D0/XZMQlBmUM+/+9bIHwH51UFIjfItQxPZq8Rk65+KkTejbB0NulLI4tmNJ5sN7QGc8JtiRHV82Ffmhw9RnCiEPVgjuL8UPh5lw5"
        "Xv+jNY7ZNeg3BeKtMvND3dkucB82SwvFYX0lrVU10joM8V6b+aH5OjuVxbFPtUwPxbP6Snqva6RnB+X3SbUsYxi4oxg/FP61Mppf"
        "g890hvtNSbUsYzG4V6VW5+nJN8povM43LIJElnEN2BO62kz6pVY9pgQQKYb4Zgvz1elgCeYf4hsaHhhGjG/ojSdyoJZ+GZnpiUSB"
        "dYBx1hFCzzXAKzhOZ/CMCdalDA2LG6Qn6rJzrrWe9fklNWCI5NaLkmtz2ULCNAVx6xWKJiHMjd0CQc9hmtOEYDnqg3ufnpjffWvF"
        "1Qe/sYfuNpZN2j0iwSgDtF/tsIZFHI5kWYShtfEmqDxOGovg9GMRIaE+oaPP9q8fuG34rsBAH26wj5cbusJHHhUXFTMsQ5capY7S"
        "6xKiMjINUcxB3VHGAZHOkhtMXd20ifGmRwrvYIHuZoC1pBP6B+5uBFHrotEvDa9tP9qwCLTXk/bLwteNM7pxOiyC3x/cukRYBjvh"
        "/8hbOJiFz0xh/MOYc86JLFZ1XHw2eSoLLzYZv2xUx5jHAf9US3/8uq83yMrX0h8f/jVBw8K6aeaPth4RD4aw8Pktbt4hYU6R3p5Y"
        "zyz9+uPVs4VfAI73egiTN9oPP6di6yzi4WttLfwC8bV2ln44HsfCLxjHswc/22o/tH2MaGUZLxJF5Fr64fScLPzCcHrOln443mgD"
        "i0D7C91SsGywvFaBn4Jl8hPipzyZFn4izGcNYxGrbEx+YlxnI1lYPxk/Ca6vkcx9dYYEpwBPnJerFn79cV4qzP3C6Hh3LPzoeA/A"
        "D30s2C0L3yOLYHRtY21jHSOyjEVMAeG54Si0H/STmPhwY1QM+idaD2k35mC04FcMQ5NbPH1OFErH3xiHPoeezg9JJiQNcsL/mTGB"
        "1jGDRu8EButDKRMX+SFdMI/Tny4LUcbCz33dhmZoDPEaJxqQMFj4HQ03HTRcJxLrdyz4OduY/HBd7YHMPQVTCp1FZS7dJh1rsQgJ"
        "mDAwQ8BMA7MWDCLRtIgQQ2Qc+tg7F/M7BBdMMJhNYHI7QJbAxEJLQ3coQ7UKtYg2t8aCyQVTCkbrDqIBo0VDIoXPyCc8etD54AZB"
        "esEQPxifbU8UBuNz89F5+Ohse3TOPRGshbhD6DyX5oE/mMqxkAZ0ICVgSsGUoc5kPPhPhLxMhXTAkNMhLhjuQrCjDXlLIN9rIR9b"
        "AI+C/z3wf0qgp7EE9wXYX0GaryyfWELZOBCXA9dzIC6n5hNNSIsD6XAgbYswVHdD9VAHoCNSMFN0lt8gQK4xEE5CWCyYbbp/7hsF"
        "hyH+eTCPwFSBaQxpcVF6YDz01WmFgT1Jb5625SqacYeqDWjRoktjPgdB+4an62rEi9ClGNRhurh0fRLNGkJC3poMvbqnejjtMp4M"
        "GMGE9taq0yHQNyuCdlezF7QX4Z0RFqdP7aVOM507aPLBpw56+vT1DA4Q8NGwQ2Ro1IzN/LedKaANc8jWMXBfBfMEzJdjF30No9NG"
        "HX8NUetBX9YZTIgBtT0rmPOwCXT8bZxO7aXLGAbzfYaK0TNzBO8MnXG45ptNFL4fajZRR+sLz6FxKRr8fQ+z6Ja3o497xF2t8Ye6"
        "TtTNfv1cKOhr3cCowASCiQJjAFMAphjMGjA7wBwHcxnMMzC2MKA2A8MF4wJGBSYYTDyYLDBTwCwBswvMWTBPwFgNh34CDBeMGEwg"
        "mFgwGjA5YArBLAGzBcxhMOfBPAPzJ5ha2SzCHgwXjD+YaDBDwUwCswLMLjDHwFSAeQmGPQLig+kCxgNMXzBaMPlgCsEUg1kFZg+Y"
        "k2CugvkTTAMQlCMYJzB8MB5gosCkg8kBMxvMOjB7RrL+T3b/j7KbSOCuwD8uPVGjJg4yzYDuN9BpbrQbUZoRhB3LR50Aq+fgjBS0"
        "WiWagBsdM13j5FOCx/JNN48nAjdgzWhEPMv80ybDWX4p6Yk4N8RobPdL0ekxm4p7nULsFwRTTzo3S1l+mkx9MnJ4ZSZB1wZj8gYW"
        "6n7MGi7dDPURxEYcEpgSr0MHVe5goVbsDWPVEWTzDsbsz2Vsz0hLA2EEpqSrPYkrNXwgG1bYJ10PvRpiEqDzMvPpnWnQZhpQui2t"
        "vuAhiFZf+gXAGtbMNwyfLY6YI3fk+7WCEMoaIcavCUUQAVYM++xpgNjxmQY1ih9i9EUnjxNq5AqM0zMrIyILuaEgmRpcyegwWrhm"
        "RLUvrRm4BkbW9AW/YuTX27cXKvN2K+bAWs/ERB3+Ws0eq+ojbP3VcTAnKEc+oQZYYmVqaXb8Mu2TyKggcYN2o+KiHMM9HmOf4TCm"
        "peF6elHtDoMlm6celw4t3vpYo7vQg1I4tuPhiIjE9hA1HdIfuxBfTxCp1t88wdczPTFUm5LuDStFA5FhFi80EMZXSCKRyLLGvA0k"
        "mqpOxOqIw4jJ1gF6H3V85qBBal0wiAINMD+CHyOKDJ2fGp27qjaGzYUwGF9TEr1Rs4kbpCb2WZudGgwyOG4dqI4b+kVTI05bo0GS"
        "0WvfLJhTl1n6wLVnzH3AXWXdK1NjSPEaDtOCjIiURLV3cpyO6MCmtRfnm74vpOb0pS+kEMnGU4JgtQ7PP9IT1FhK0NbT2SFxKXrQ"
        "F9Onf86yQ6CQBtylQO2yQwya8PRh0JSJ9jahJv9uyI7qkek00EHJKuRnpqv9kNtMU0Yhd3h6MnYmmm4JqaCcFNsYD01Wm76etMEm"
        "zHRW8kZkx+qxCdlMpyNvRi7Tuch7bb55A+KqTV/6YxaQvkGNvmhy3eiDxQMrGZuIuBSDX4YuFOQG3QM+jh+K1qCWUexhGaa6INrV"
        "wlM1pi+JINrTbiQVoqdvSJBv4FfmUYSJBjH9usH818ih1NybyWIMrLE47W1mtsDfLBrJfJtolCVvg6Zmn5jryxlEbp6A4PgI6Llz"
        "rIRGzSiaU8oCLBpFP8+fwnBgxjygZ/e5TPxVXwmDtYhFmqWj6Hd1ygCN6Rr5q5rXljLXGPNbZpZf/C0rxffD+ymr1wKBYDf6nzeL"
        "97OK4JSrLNMxl0tlAFwXYBl+vsZ9CkMILPfvrRNsmLLBegvHRXWzK4fF+VZc8/SPmd2vVzjBSQ7/dn4RbgmndcX8Xk6jv34v1nfK"
        "tXjA98tdNaD6Pub3Qzoz5R+4n3m++yQQnPAES115Mpr5/tboaj158jU9GfJ9PZAw4c+0BOe9tloPltWIp9DT8cbpCE4hGPP2d9Dw"
        "9+0vObe6/WXl0u1vQi6L863ym+dz2jCC8+Owb9erexbBobK+Hd4il+C45H5fL2ynfD88/m/CT/1NePup39eXgr8Jz535/fRXzrEM"
        "31MjfGfx99O/t+D76QeVWIZvqxH+Z8n30/+w5fvhgaXf19OPB79//elfv3/9r8e/Hz7w3PfDl9z+m/Z+n+D8Tzlyd3OL/T5B9zx+"
        "QW2x5vLbqkYb/fJdhn/1j/PNH8MEfPP3n3EC8rcPCKbDv32A7X/WSdD/2/XgP0MdWFZs/BbPMpioxuYPz2/H+K+4QePi5TTmLaqo"
        "wvP0nFyMq9CHz5deXvqtysz7xMzrGdz+D8b3ZHAHxD+95M4SR+LukgdLBnw7/ZzF2NYHJpJ9Lkdf5hIxlwdf5n8Z/1z59YoPBMHL"
        "oa8s7FL9vJZVY87ytZ/DbMu5zf+r2/h7b+bPcWVxCt1YnOQOrG+OPZGzWBxpIX3GzBd1+V9sWVbcb5f7766z+gfjGr818WM3y7Jx"
        "a6wlMufSY7D/HBZn09K/N6OZXyDE37b02wbtmXL7D+hu/u68a6saP2vmR9RYZ5n/wjSsv53rIP2wa0THc6M8+8bHJcbgb3l76A2J"
        "Hh4WYabvJn8lDF+HvgMYk64eFkN/55uJ9kW876WDPkcak5KelOHh8dX8XqjF4twA8xDMKzAfwdSuzeI0AtOydnV5xWD3qM3i/E+t"
        "b607wSH+7/e//Zf7fyL4X/qzuXK9Dqd120ZNJPIGnJAwu4YKqmnLdk5iWf2GzVsQNqREpvg/If1v+dF7uhy+6A/ofTvkV/zR+f7+"
        "Zntzav6cbdD2qb5EKBGDT6kMwWf5ojMfYvD5r37MWZl72c8/Gdm/ZsQkGyMaX8RnE1/OBSewUazvvStCEIk4jvkbI/F4p2ogpM7C"
        "e2vT8O7WdGI45CYO76NFvy93Nht34mrx/+pvf6I9f90gLeO9ffDe6AScJ61ZrK+nadwt/eWeYm6NXcXcGjuAq3fvGr8HJ4VZcHU+"
        "ar4FA2sTmKGit1V4+E0mKdj4+OugfmhD5hdvHVRLo+bOY/P7upl9vbSQEEM6gfg0L5QCkpcWn0GSAj70ySFf+nH/CVmjPdSezG7s"
        "6hT02KVm5DQUSw/NxYNwuXozMVOYchnlk/5Ply8H17Plu0Z/pzP/yvpV4Pr9/rtO36pjBVH3C30PBell4G/6VpfiyzIY9dvyvv/Y"
        "tf/a8qcTnbF+xeGvKRrfpRjEnHcVB/dGbwOi9ymEhIgQQFoS/K4fChHBXxzIg4/tYvzWHYqDruDhPf4CuI6H/wSEkO67oMdB+pOE"
        "z/hJYL4ijPKdiXUoEcubwOeXsyDfaPf8lz0QQTjh3isMa3I6Pg0pzqJfqMPexP730WwEUQmQQa4kj5JPyI9kc143Xi9eLC+Np+fl"
        "8SbzTvNu8ez43fhh/ChBnGCIYKhgnGCKYK/gV8E5wQ1BU2G0cLLwR+EvwkvCWiI7UQdRN5G7KEDUVzRANEr0WOQgbiOWiYPEqeKl"
        "4nfitZLNkpOSC5KrkruSV5IPklrSelJ7aQtpG2lHKV9KSX2lPaV9pNFSnTRL2kHmJesrGyDLlI2Q5cnGyabIimTzZSWyVbItslLZ"
        "Odkl2XXZbVl9eTv3k+5v3ZMV6YpJihWKSoW1klKlqIapxqgmqqapZqnmqxapdqvOqP5Qcaj1FHoZsByXN5McS04ml5PPyDq8Jry2"
        "vM28M7yLvHu8x7xR/In8+fxS/k3+I34XgYcgWjBVsEKgEPYVxgqThGOFK4Q7hb8KTwkfCquELUSkKFU0XDRWNFlUKJojKhYtFm0V"
        "HRCdFf0heiX6ILIS1xF3EHcTC8WB4j7i0eIC8Rmxg6SbxFMyXbJSskGyS3JHsk56VtpHlgIl3CHzk+fJC5QLlCeVL5RhKp1qoWqd"
        "aqdqn+q86oXKleJT3lRvKoFaTK2ktlO7qf3UKeo8dYP6SKFBDe0fr0+SpI6cShaRe8jD5BnyOnmXfEy+Idk8O54DrzNPwlPwvHg9"
        "eSG8gbwE3mCegTeKN5Y3nTeL9xNvMW8jbztvN6+UdwJkcZV3m/eA94L3mcfm2/Nb8Hl8CV/B787P4S/j7+Cf5t/hP+a/4FsL6oNO"
        "rBTsFjwFXXAX9hDGCQcJ04R64XDhaJDVdmED0QrRbtE48QrxJvEVsa2kpaSHJFiilhRKVkH5yySPJLWl7aWkVCxVSL2k/tIgabg0"
        "SpogHSwdAlowWjpeOl06R7pUuk66WbpTekB6QnpF+lj6l5QtayZrK+si48kUMj9Zb9lb2WdZbbmXPFAeLo+W6+Uj5Wvl2+R75Sfk"
        "5+Vv5R/lHPd27ir3Yvcd7rfcn7tzFE0VbgqBwkORD3qzV/Gr4gLojq3yN+VtkLy16qDKiRJTCqonFUINoOKoQZSWGkYtoVZTG6ld"
        "1AHqJvWAeka9p9DGAnS+qC3ZiHQkO5JdSR4pJ4eS08k1ZBNeB1533gBeKm8IbwSviLectwU0jOD783X8UfyZ/OX8/fzz/Ar+Pf5f"
        "fK5ADpoWLlgi2CDYJvhN8EzAErYWCkCSQ4WFwkXCVSDJ48Iy4UXhZ6GNqJ6oichB1FVEiXxEEaL5ouOiieL54ovip2KRpJckRPKb"
        "ZKaspfyC+2OFXrlSuVF5QPm7slJJqpSqsaq50A62UOhDqegc3xCyLxlHpkE7uE/a8DigIx1AS4Q8Oc+f14fXl5fBywX9OAWt4hOv"
        "FV/O9+ZH81P4C/hn+Ff47QWkIEDQR9BfkCAwCMYKzgjKBY8E7wS1hBOFs4XLhbuhlVwT3hFWCm1F9UUtRG1EfJFBFAV9gUGcL74l"
        "vi/uJpFKbkmdZRrZLFkbebH8MdSUyD3Sfat7E0U7hVBBKXooEhTFiqVQP7cULVXeqtkgfyKW7nPr8vrxl/DX8DfzXSAfqYKZwt+g"
        "dV0Se0iGSqokPOlz1Z+qdlRXSkaFUWoqh5pC/Qg9wAXqIZpUaul5qw3ZmHQhB5DQ//HW88p4H3nLhdtEBvEh8VnxFkmMbKn7PAWh"
        "soG+ZLnqiOqc6rKqAvLwE6RzAtrdXQrNiF2g3anJIeQk3gzeAd5x3lNoM/X4ztBaPPl+/Dh+Kn8EP5c/ll/C38jfDXV+mH+D/4z/"
        "gf8JWk87kKE71LyvIAl61o3Qp74T2AtbCNtAW0qCFjRVOA8k+bPwtPCW0FrEEXUUuYmSRDmiabinWSHaIfpFVCoqE10QXRa9ETUQ"
        "+4pDxf3FseIRIOEfxfPES8SrxQdBKlfELEljCVfyg8RPYpCMkcyC1ndQclHyWtIS2p6HtBdubXOkR6TnpfekH6RNZK1lElmQLEM2"
        "W7ZW9ovsmMxNLpIb5JPkbPcj7s0VQxRLFFcVAuUc0K/jSiuVUNUbZFSqOquygl5KQikpL6qMukU9pp5Tb6gP1GcKTxAJdGa3NVmf"
        "5EI7iYP+9xQZzsvnbQK5+/BD+QP5g/kGfgG/HPqW2oIWoFmjhYuh5I1FPFGYaBGUd71om+io6JkoRXJEcgLyX0cqg5zPl+6VHpZe"
        "lB6W/S67IrOT95AnyNPkw0Gj1srfQ9u3cq/tLnF/785SxCkGQ4vfoDivCFKGK6OUCUqtski5RblX+Ulpo6qvclaRKn/VGYooIfD4"
        "PpAcRo4k7XnOPB70mv15ydBj5vKm8RbytuKa5vBb87vyZXwf/ngYM85BjQ4WaAUTxNGSRZKuskZyG3cXdx/3Ye7noc/54F5L2V0Z"
        "qhqn6gKSeUMRmwgCnU3uSvYic8lmPDVvB/S9tyFVe34bvi+/Nz8Z0tzK38U/wBcIZIIcQZngguCy4I3ASlhPyBE2FZJCudBP2FMY"
        "LEwVZgrzhONgLF4t3CrcLzws/E34SPgnSK6TSCLyFoWIBotmgvx+By1JFA8Tz4LxuI90AvStRdK50mJpifSt1F3mIfOR+csCZVvd"
        "D7mfVLxWtFamKZ8p3VVNqGxqKYw1LymilF4E1iE7k2vJB2QV6Q79xBTeTF4YP52/jX8IeoZn/Lf8toJOAi9olVkCT8jJbfEHMSXR"
        "ScZLZkhSQbu0smzZaZmtXCUfIB8h57tHuae7Z7nPdF/iXu5e6R6omK64rpAqe6pmQov7rGoPPfEuaLdvkQ6VEQQ69ziBnEhugvEt"
        "kKfjzePt4hlgVNoH7eoe/yO/iYAr6CgQCI6CrD4KWsH9DaK7ou7io+IqcQ/JLUl76Qn5GTnpLnYvcl/hvsv9uPtV92fuhKKxwkkh"
        "Vvgr+is0iqmKRYrNikMwKrBUCarOVDdqEkVUEAQ641pIepIashX00k8EfwpyYdzfBO3woOim6L6IJa4tthO3E/PFIeLp0P62iWtJ"
        "WklGSbZKDkpdZd1lYbICmMFshRnMWZmjXCDfKT8pvyC/Lm/uLlTKlMOVecqJyhnKecqdyv3KdipXlaeql6qfaji0rEeql6qGVFvo"
        "z+RIDpV0PfQic8hS8h3WUAFoZh1+IIzQ9/hJgreCZsJOwhHCkaIpogWi5aLt0G5cxVKxStxdnCcuFBeL14r3ia/BiNxBopFkSnKg"
        "drZIzkveSwZLO8vcZb1kq6GGEkBSlTDHohRXle+U9VUdVF1V9Ll9LDxLdiP38ieLGondxD3FyeKx0N+chHGoQvxI/Fr8CdJuDKXv"
        "LJHAfCdIgt5R0kJfWUIuI1dBrg+Tx8irZAV5hyR4bJ4tzFCKeSW8VdAbOPCdoP8k+VLoQz2gbflDqYLRDJQfy0+EVqHha6GfyIKe"
        "Ygq/iD+XXwx96zK+BlqeQTBBUCiYKygRrBJsEuwSlAqOQaspF1QIHggqBe9ham8LLcdByBU6Q+uRCj2E/tB6ImFmlyzUCrOEucIJ"
        "MN7OFZbAiLtJuEtYKjwGo265sEL4AMax97CwsIVe2EHEFTnDzE8q8hD5i4JFkaJYUbJIK8oS5YomgD7MFZWIVoFW7IK++Rj0zuWi"
        "CtEDUaXoPSw9bMUcsYOYK3YWk1AbHmJ/cbA4EnrsZLFWnCXOFU+AupkrLhGvgvnSLnGp+Ji4TFwOEn0grhS/FxMSZ6WLklQKlVKl"
        "Qumh9FH6KwOVwcowZST0ZrHKRGWyUgN9mgG9l8RloeZKOAtcYJQRCpIFtISyBCMFuYICkNQUkFURSKsY5LUMJLYOZLYNpLYH5HYY"
        "JHcSZHcepHcV5HcHJPgEZPgapFgFcmSDJO1Alq1Alk4gTReQpxAkqgCZ+oBUA0GuYSDZKJBtIkhXA/I1gIRHgowLQMpTQM5FIOli"
        "kPUykPY6kPc2kPgekPlhkDoinFhEOehLEW8uaIYdzEJbgV648IWgFT6gEUgfEkEXDPyRjCYUgxasg15oD4yxJ2FudRVmqU/4r/lV"
        "fLbATmAvaCVwAlkIBQqBjyBQECaIEiSCTAwgjwKQRRHIYRnIYBuU/zCU/TyU+w6U+TWUlw1ltYeyOkE5hVBGHyhfGJQtEcplgDIV"
        "QHmKoCzLoBzboAyHhSeF54VXYfbzRPga1glsWBvZi1qJnEQuIqFIAfO2QBjRokSJIg3MiUaKCqCVFsGYvky0Dka4PaLDopOi86Kr"
        "ojuiJ6LXoioRG3oVe3ErsZPYBdYSCrEPrCfCxFHiRLEGZlMjYV0xRVwEbXqZeB30OXvEh6EdnhdfFd8RP4GWWCVmS+wk9tAWnSQu"
        "EqFEIfGRBErCJFGSRGj7BslISYFkiqRIUixZJlkn2SbZIzkM67TzsE67I3kCc4QqCVtqByu1VlInqYtUCDN1H2mgNAzm6YlSjdQg"
        "HSktkE6BkaRYugzm6duke2A0PgkziavSO9In0tfSKpit28nsZa1kTujNUw8Weu2PIAVSmPn4C4IFkYJY0E4taGbuf3z7tZVwJA4w"
        "E3OWkDD79ZD4w2ooUhIrSZZoJVmSXMkEWBnNlZTA/GwTrA5LJcdgjVQuqZA8kFRC30xIbaUcqYOUK3WGeZsUZm7+0mBppDRWmizV"
        "wgwuF8b0QhjRS6SrpJuku6Sl0mPSMmm5tEL6QFopfS8lZLYyjsxBxpU5y0iZFEZ8f1mwLFIWK0uWaWVZslzZBFmhbC5eZ2+S7YJx"
        "6pisTFYuq5A9kFXK3ssIua2cI3eQc+XOclIulXvI/eVEMAtNyYkewiBhCKySo6AX0kAPNFJZoJwCs6ti5TLlOuU25R7lYVjXnlde"
        "Vd5RPlG+VlYp2So7lb2qlcpJ5QIzSIWKoNiULWVHcSgu5UQ5Uy4UicaaWBbmoRQ8D54PrEsCYW1awbsDq9MnvMNQPyehhs6LhJAb"
        "BeQnUh4l18i18ix5obxEvgzWgLvke+SH5VflT2AkI9zZ7rbudu72MC9TuHu4B7uHwezD4F7gPsF9LqwOS9xXuZeiD23AQIVerH3N"
        "e8+rgjWbPd8Bep/XCgelE/S/qLeNhZ5Wi0tZqJxrKt8xXMIHSluYSQpVgapglUalVRWq9qiOqaqgfFwolZBKpiZQhdRcahms3sup"
        "ClhLVlKvqSpU1lzEtBEEB9bxUlJBRpKxZCJpIOfCmLmOPE+Wk6/J9zDaO/CkvEheFvSMu3jlkEcHGCsjYUScC7PFcv57vgO0rUho"
        "T+j9XXQgWyTo9VzQ6V0grwroUyqhV+FAj1IGOlkFWskGvbQDzbQH3WwFuukC2ikE/VSAhvpIEqF1r4I2/URqBzqjMM0Tg2E+EytL"
        "RG16Ewvvwfj6Gbn/9/uf+itFHwGxsiLI/B+21qrTZZz/uHf1WbWtSvJ/WAZeJVYsFq8hWb9Wndhx/iy1NduKZUOQUbXqdq3FYrPy"
        "JVYsdkkQGUg2N/NpSNaxZhEl7CVWuQQs8iyvZXPt1NN/LLp4d9uZbcF2g/25mf2GHLCP5/yyL/xhXrugHww9SvLr55H5Np/JfOv7"
        "JdZWLCurJgLI4emSjoW3m7CfN8Ubg06jZJnMsupBlnJ49cg6tazD2bWaWIWH8pqQjZDDtkndiDh9ckr6IENGOo9DNkCetZvUDlEn"
        "pmWkJ/LakK2QT90mTavPzPLO0GkzdPiVYZ4z2QmFWzdpax6eqOaGpgxKh1S5wd6eXD7J45Ftmtfn80kRD/4JxaSwPzgF4OQxTtLw"
        "35I/Jtz6G+FkPqu9uaBA/tb5rIZQ16y6VvksFrH1zLVdyrX7Evb5p7jUzjvz59qzXXM+9rhRf4GfZ9uTnhPrPb0imCrdXruf7U9Z"
        "TXcJt7dtXXUy+bb7U4des5eemiDsUeCsbtl3/CrPs6xlLMef157xOtpBvu/C5Ede90+2yPXNWe+iH2g/9M2a3j4JB73Lgp61nFb/"
        "r1OdbF7fr3WkW7qj/mRmYuAZadDmsa0aJDjXWdJn+C/1gh0D5429M8SveaedjR1qFYmukdNa2S7rwZVSuWnq/U8Fl+QxE3UdOtz2"
        "+6XSs3m7U6vPre7b+t3PYx9wnt2cMIvbsOW6Q79LE8SBhx+P/uQ4aWLos0LXdVe6LXp5ZYd3MMuh08SWGaNk1veDVl57XVd4eaM2"
        "o58VKCpraT4rBySSTbYFWbbuyHYgm5m0ua5101q2YLexqW1tTbZGERqwm7HtR0g/U5pwq8dORXfutXOU2fFb92pPBqPgRuwAsvsy"
        "X9Kb15n8AVVOvSZmB7L11qrpqtFzgzPVOkMGNyQlIYPXjLRHUW2aIK3h8yRdhRJSJODTOeqAcpRr75+eeDfY5lz+muYSSfvtaauO"
        "Z1rNIsNQhLbsXmRPMqCke4nvOO9kg0Er79Zt2LBhbmmmQ1gSMtK6aVNTMrT6bgk6TTfID2gx6DCoL9LeGPTPlZS4klI3CCfjjGVm"
        "sdjhZCjZx+gmrcb5/u0NoFj6v7mFgbRDGW/CYn1mW5FEjcZsnW/FInLj447fvvN+5C+sHuqRwiynvWs+Lp85sV9CwcKfXMfc+vW4"
        "3YUuXY5Pv1tf0LG0y7VFGzgrld5HHxwN2PtZf7qRU93+9mdW7VC57J0TJL53odsJq5bB5/542iZQO/Hh0dC7D16O0D9ceMtz4Oa6"
        "q87xmo5r3pXdxZprsG6Yc2F61MW9M/vsXeWVoiydnN1BHuw18KjBu9Uq6x4Pmt18203re1f6Y8SiN/02jj/ScdFml8RPfbqdKtW0"
        "rJQk95moufws+Uq6YWFaE+vuLQoLt25sdeFB/7T90R0075okFYU9UApaOE1WLhVrG5Z6j9zs18038VFU+pbAvxJTHq5d9JNLWO6Y"
        "bP6LHdxRY/66++jahhYnbq4Y8jytwN5z1Mf4dk3WPPjBz2no7+E7r016M6zb7ryGl4Pjl02adHnXyFmj7nVi6xzsFg/ZVFjsmJe1"
        "+cNn7jT9ilnOLze7CKxiK7fZhc0YvVw8VnbEq+eBz6Nv6Zqv3Jk6dXDaitH+7bmNXF4McW3Gfdpt4KS6vGdrf3Q+/WLg3gHN5cNu"
        "r9ZOe3z8A+vgy1kNmh9aNbW+A2tRYZnXpN3d23mPtHnqMH7my/qrJ7CbRe4/OlNwIFQ881pYUd3nCZ3DnDePadmNk7LVeXOPS4bz"
        "3dgdl2S9bcRa0ufejQndi9qw/+jv3GNxuQ8VQW54smDX0/rn188/7eo1SjN4KPdqvZeKlWNDFyb9MdvWaxaZXzsbhoF4egioG9eg"
        "8Cwer6xr9vx5E/5bulY+SdJda+fq8JCMDIgE+p2ShA6zU3M9Mw3JGboUw3DTIAD/JaQURgKYXKNBQIydPBI5/+2DVL7Vl8OBFRoO"
        "rGA4gDa3tvJPHaeV2/ry9DX5nF7C3S93RLZb5NWyS+rD/sFrdtWSOrIDdo8+ZNfmmiT1aOPyepXSg/NqbTomu8Cy53mdm1h/eOL4"
        "nKJYJ83GhQHFD5Ojz974KXRLXZdDGy+t7rohu87GP2b3Ox7raPMwaegDfkinxt3ur7UNPr3VZ+fA8sNu1plrk1+dSHslj1rc7LXf"
        "7gpp4rr0RFHWipKEhq7nPGa+v329dv0LUcOXB3S+X39fSZNh+4qUz/+63bU/p22vvs5LsnUVjeU7A6LLnz71njHm0ogtI8a1vKTa"
        "PGXgg4m9CxxfLu7W706hu+sGQeSRnapP/HNbrZWbt2z8UZpzdkGuy5ugvjPaiToekqUnjg7dXdxwfYsOBSde77YeN/VdTGVZyP4p"
        "ReP3lLYzdIxxcN5x8gdnace5sh7i0yM3/7ihVYeVq5OexLUdfNM5YEHMhFsdB55r11MVcnh7BOVkXXkme0C3Cx1uawc27OM3bOt7"
        "4uaedVb5MVdKm27d2/J8eM/7ssUNH3YI2OOwy2ek750Dh3TZFbr7Tjf2+8078vxgq4grY6Y+6RVArlw77caTAYs2Vl3blHTrwJy8"
        "EU8vPu15P6DzyibOK1aOGpR7b1J8VsyWbgV/RBRH7R/m7Pziadoh5+ku0z0kvQ/cHOsz8XCdwCPnl3t3M8x6l/4+ixvp0mRg7Kz5"
        "qt6CgsubJjS/vjDo9exNe/xKNHPPVlycMKWecTh8CsPhQ5JTqw4zCjZlsaEVEmbj31cHoxamC+yt2HZt6hKhRCYRj74DTNZDVzZk"
        "o2TGkQ1Nfb8NaQ1gMczpXOVWvELvn+1tgm4+Wvkr70yHiUKyPz3MwUhE9i7pVdJzXAAzCsFo9eUohMc4rS4jMTOBHomg3UKrhcZq"
        "GoliSEEMn48Hu2izwS6EDCaDzAY7r+8NdtUj3XfSN5B5i1Dmuey8OWReEZk3wyQkN2sybwxJGW9nxWom+LuxNTEjQQ8lS0mL0w1P"
        "0Ordkg1ppIcpAStS2IbPbW22AScGb6Chj2xEB5XqTYcKG48LdOO2/troO+jluOVzK8KGO7qdKzcMav9TvdmNbib8OM9r9qizw+0K"
        "D6hj3FxU7w/pzqSN+bSPelD3uPv+7quXvkq5krC/vWj5nIHqgsJRk/2Cw8vtfhx51rFnq1cKr8khZZs+pt5W1Xbr/NM9Zcvl57e3"
        "HlYku/Uw8TcfZVZ2h1dNRq0oNIyZ+vpEJyu/LgcncX5ZttrG7qenyX8mu80q6UJ1SY0MSGhbJyW9/9zZd8a8Lp3+yq/r9Sr3sr2i"
        "5+kdN9zd+MPTsmuvGmyc5zxnbq8GynovbSdebHuI73Cr8ojr7wMWbguQ1T1a9+DR9Rvubrl0pemEPr6RUv6QHxxHb379w/vrLnJu"
        "ytwt/SYmp2es3Gk45GFTawWri7Mqn2rSK6le6dZeb25OH90qo+ko35VD73p0US89NDAkftyh1gniOeNuXH71/mWzxfN/uHlq+Zyy"
        "ZwMTPG8PqF08XlVrWK0ztTZntrXfFxe3vfLq0ZbsfTc8f23g/Oy6utuTOW8XR80uJy4u9tvb79Wc5XV6+nPm5bYtIzof2fzTcsp3"
        "WBvR0bNLlizKzm7/p/+stmv/6t4h983C9/tTd/acc+txZpbjk0eSecMden6+uLVDcua9jX9WTX5cL/dRivvGKvIpO3DajRuZaQkz"
        "lGcW9A3qvT83ov3irEb8dtnPPetupv5adXLZwAOLJ/wUMaRvkL9vqddvPw0dUDfXP/Xj8EUH9qalDf4tRN+kfnbwKV5+i+VkfovF"
        "sPwj82b9uweub64AzRaWJXnnUQfEKHIda56d+SIVclLtqsdrQJqHNiW7VV/I5rVnc5+XOq25UPWyaPiAD/YVe3bu8XUM6+J4Tekv"
        "HdnupEe738rJZLPL7Xj9ycgSaa74b/Y/1dxlxoX+0YfoubhVriNq9/qvNXxujfGanc8imi0sDM7cl/Y04NlH4ohD1w1nTxwi5++u"
        "v+/wwSM3rBr+ldTnZtXxqKA78f5FvzYb9jo8NKZB1qGsqznnrILXfvhjaNOTvX5Knr14vmJ+a5929deG2jiW5Dx4cuTdb2eoxbLP"
        "R53Gl+VP7Hzi3vtdzTmnWRt4Jw5laTuf29j+13WTue4cwZ7lpaxjrOKNS5ybl0wXNBw1L/vW69jO+/WElL3i0oN9HWIzjqauj9jY"
        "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"
        "vMDDrGDJno1KUmAAwIrTXg=="
    ),
    0xAA64: (  # arm64
        "eNrsvXtcVNe5N7727BnYM4ByB9FkBvDCjNFoBJRcygZigmLSI5I2vYraC0iSBjWpxqQM2pNiSFu30tqa0yNqL8y0npoKjdM2EbQX"
        "1LTHS5KmSU8DEttBkkbjbbaK8/s+a+0NwwhJe/r+Pu8/L5/PZu9Ze61nrfWsZz239ay17/vkWiYxxqxs5J/KPvxvLa5xzl+MY+32"
        "32fvlxb9Pruqpna169FVX/riqmUPu1Yse+SRL61xLf+8a9Vjj7hqH3Hd/dElroe/9LnPz5zM2L/NZ+xzfoXNu/fjK0x4Z1mOK84y"
        "jrGb0aJfiLTW+/AvkT96qZ382cKYwyhj3tksC+/ErWssTGbVJWYh83bjb/E4+/sSex/33B9ILI8nWliTDfceiZXH4f5nie2fhrvL"
        "wlpjGIv/nsTmjYKLtu+K8q7ZeC8Np+//kcRq0LS2XRKrHqXczDWfX7uGqpskiQZR36MGw8VY9cxVn1u2ZhljT36T+oo8m3HPkaLH"
        "TJ0psrFfTcS/TryPx/1nN+TrnPmoyMj72GPke2kUeLNmrfjCFxlT+ABJHPfsyCj51jy0mp7tPMUi8r08Sr2rVq+iAec4Bq4ZcMr+"
        "MAq8VZ9/6EvISDgn3PMGvHJDvlL2//7+pT+LVV1bamP5p2XmV61s7s549f1qiVXtukXdsrSz+NzLFlbVukZdJLXVP5LDpt4Mksv/"
        "gcq0H7zz5BanS361dc1bQ+92hcMFeHdcktl/sO9U388mZd/P2h59xIJ3pQqrbGXsqGr1NnfKS1/LRr7e2Majuyaraw8ylp9tZed+"
        "Eg5XvRMOZ1DaKYKlsONUhl0r2UplwAJO0D0WRGPDJJFBZEQRL/8Lf9TvavS72MXO5VpZ1W70vzOi/88ibQXa2ifLRyPxsMFGbd54"
        "9AdMbqayZcBT7rWyrZH4KLWy/BXo1zL0K1sRcLNd6LcsHf2BVToamfeUheWD1FN3MtbO+y8JnLShbCQOeFtiN47AG95XUT0PIe//"
        "AH/ReKMxyZY+fExGw2t4Izsuf997YsVtu9/vk5mvN07yIU2j/HSdX/IL38VPSb7LKyw+vU72XV1t9Q2ut/kGyyRt9b+pvsceLPF9"
        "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"
        "BXIHyWW3U/uQO57cZHJt5KaRO4fcDHId5OaSu5bcWnKbDfm3kdtO7kFye8g9Q24/uayAzrHIvYbcNHId5LrJbSa3qKGaraypZsUN"
        "LrYG9sbF7ga2tN7Dipw+DCt3NjEM5y4/X2xweRGAuNXii/zdDfUShPRqAOTTUE/Qcmc1W+pax1Y662Gc1oPbxJZD+csbKllWwwZW"
        "5Kplt8OG/baaTWyxq4xRGmBSmzBdPf/AoYKcIR/r9R6c5yAPF4/bUMnDIa8GLzGskKfPVbXOVU94Qv41CEEZWm8sT4WzVuL4Ef4r"
        "V95YXn5jk6wmK4efG2wr4ceGH01NFJSbe3NV1c0hSU8Rn08hPZ/X8YJHA0Mk18D/cg67wQdoxdcwjI+rgEyHXJ7IV6QPwSIfr+oj"
        "8qvW+TE1/3qDrywv5CfKxZj6eMsBqubxXbDmIR5OhsTJ4hyVgJt4PFFPdCt5eAOskpivC2ICvfk6DMMb6rEJ6cxXbpl/A8+1SS2n"
        "XuND9Ocw8ku0nvDyPer6Jsp3afBGPELpBT4NfJ1lKl6CT1jHVzTqFxzPGtVP4GuMJfHX+2cx0VkKyBV4r2Q3Ak3L4X+TBp9y+r2B"
        "2Xgc/LWpPk30C/0Jfm+GUqrgP3KuIf4C1+/VUI+QbC+R1kUTneuaSD6TTOe6Y+i81krn4KPpfG80+Y0meVAUnWPKsERKm0hrLuY7"
        "nvwm0JllLPlPIf/5BGcRnENwAaUpJP8ictdQ/ndS2ZXkX0VnuLV0FlpPuDYTrtvI3U7+D1A+D1J6v5Cds38n+EnC42kq57vk/2PC"
        "67cU/jsKvzNCnOklR4XOfv/7B9vE+Jum/to+x28u9KCRfh8M86uPsU3zq3zOX2367Zpf0+f8lWlt/79v/+Zt2x948KGHH2nZ8Wjr"
        "Y199/Gtt/p27dn/9G3ue+Obefd/69r/vb3/ywFNP/8d3vtvR2fW97z/znz84+OwPnzt0+Ec/PtL9/E9e+OnPXuw5euyln//il7/q"
        "ffmV47/+zW9fPXHy1OnXXn/jd2d+/4c//unP//Vm39lzb739l3f+2n/+3YH3/vb39y9c/MelDy5/+NFg4ONPPr1yNcgUkzkiclSU"
        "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"
    ),
}
# Original Cedarmille page, including its stylesheet and game logic.
GAME_HTML = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="Build roads, place cities, and lay out borders in a browser map sandbox.">
<title>Cedarmille · 3.10.0 · CedarAI</title>
<style>
:root{color-scheme:light;--ink:#203431;--soft:#52645b;--line:#d9dfd6;--paper:#f5f6f0;--white:#fff;--green:#214c41;--accent:#a7542d;font:15px "Segoe UI",system-ui,sans-serif;color:var(--ink);background:#e8ece5}
*{box-sizing:border-box}body{margin:0}button,input,select{font:inherit;color:inherit}button,select,input{border:1px solid var(--line);border-radius:8px;background:var(--white);min-height:38px}button{cursor:pointer;font-weight:600;padding:7px 11px}button:hover:not(:disabled){background:#edf2e9}button:disabled{opacity:.5;cursor:default}button[aria-pressed=true],.primary{background:var(--green);color:white;border-color:var(--green)}button[aria-pressed=true]:hover,.primary:hover:not(:disabled){background:#346655}button:focus-visible,select:focus-visible,input:focus-visible,canvas:focus-visible,summary:focus-visible{outline:2px solid #b06439;outline-offset:2px}
header{display:flex;min-height:86px;align-items:center;justify-content:space-between;gap:18px;padding:13px clamp(15px,3vw,40px);background:#162e29;color:#f6f8ef}.brand{display:flex;align-items:center;gap:12px}.logo{display:grid;place-items:center;background:#c9dbb8;color:#18382e;width:39px;height:39px;border-radius:10px;font-size:26px;font-weight:800}.brand h1{font-size:clamp(21px,3vw,30px);letter-spacing:-.045em;margin:0;line-height:1}.metrics{display:flex;gap:clamp(12px,3vw,38px);color:#c5d6c7;font-size:11px;font-weight:600}.metrics strong{display:block;color:white;font-size:clamp(15px,2.2vw,23px);font-variant-numeric:tabular-nums;letter-spacing:-.035em;overflow-wrap:anywhere}.metrics .total strong{color:#d3e8ac}
main{display:grid;grid-template-columns:226px minmax(0,1fr);gap:13px;padding:13px;max-width:1800px;margin:auto}aside,.workspace{border:1px solid #d6ddd3;background:var(--paper);border-radius:12px}aside{padding:17px;align-self:start}h2{margin:0 0 12px;font-size:16px;letter-spacing:-.02em}label{display:block;font-size:12px;font-weight:650;margin:10px 0 5px;color:var(--soft)}label span{font-weight:400}select,input{width:100%;padding:6px 9px}#rate{font-size:12px;color:var(--soft);min-height:29px;margin-top:8px}aside button{width:100%;text-align:left;margin-bottom:5px}.section{border-top:1px solid var(--line);padding-top:13px;margin-top:13px}kbd{float:right;font:10px inherit;opacity:.68}summary{font-weight:650;cursor:pointer}details p{font-size:12px;color:var(--soft);margin-bottom:0}.map-actions{display:flex;gap:5px}.map-actions button{white-space:nowrap;text-align:center;padding-inline:6px;font-size:12px}
.workspace{display:flex;flex-direction:column;min-width:0;overflow:hidden}.map-header{padding:12px 15px;display:flex;justify-content:space-between;align-items:center;gap:8px}.map-header h2{margin:0 0 2px}#counts{color:var(--soft);font-size:12px}.map-header button{min-height:32px;padding:3px 12px}#stage{position:relative;background:#dce4d8;border-block:1px solid var(--line);height:clamp(420px,calc(100dvh - 199px),1000px);overflow:hidden}canvas{display:block;width:100%;height:100%;touch-action:none;cursor:crosshair}.zoom{display:flex;position:absolute;right:12px;bottom:12px;align-items:center;gap:3px;background:#f8faf5;border:1px solid #c1cfc1;border-radius:9px;padding:4px;box-shadow:0 2px 8px #172d2620}.zoom button{min-height:30px;padding:3px 8px;border-color:transparent}.zoom output{min-width:41px;text-align:center;font-size:12px;font-variant-numeric:tabular-nums}.status{min-height:42px;padding:10px 15px;font-size:12px;font-weight:550;display:flex;justify-content:space-between;gap:12px;align-items:center}#legend{color:var(--soft);white-space:nowrap}
@media(max-width:720px){header{flex-wrap:wrap;gap:10px}.metrics{width:100%;justify-content:space-between}main{grid-template-columns:1fr;gap:8px;padding:8px}.workspace{grid-row:1}#stage{height:55dvh;min-height:280px}aside{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 12px}aside>h2,aside>details{grid-column:1/-1}aside label{margin:5px 0}aside>label{align-self:center}aside>h2{margin:0}aside>.section{margin-top:2px}#legend{display:none}}
.map-modes{display:flex;gap:5px}#pedals{position:absolute;left:12px;bottom:12px;display:flex;gap:5px}#pedals[hidden]{display:none}#pedals button{touch-action:none;user-select:none}#forward{background:#214c41;color:#fff;border-color:#214c41}
@media(max-width:420px){#pedals{bottom:54px}}
.budget-actions{margin-top:8px}#budget-status{font-size:12px;color:var(--soft);line-height:1.45}#budget-status.over{color:#8d3e22;font-weight:650}
.toggle{display:flex;align-items:center;gap:7px;min-height:30px;color:var(--ink);cursor:pointer}.toggle input{width:auto;min-height:0;accent-color:var(--green);margin:0}
#logo-dialog{width:min(550px,calc(100% - 20px));border:1px solid var(--line);border-radius:12px;padding:18px;color:var(--ink);background:var(--paper)}#logo-dialog::backdrop{background:#172d2670}#logo-dialog p{font-size:13px;color:var(--soft)}.logo-workspace{display:grid;grid-template-columns:minmax(0,260px) minmax(0,1fr);gap:14px}.logo-workspace canvas{background:#edf0eb;border:1px solid #899b91;border-radius:6px;aspect-ratio:1;height:auto;cursor:crosshair}.logo-actions,.logo-tools{display:flex;gap:7px;flex-wrap:wrap}.logo-actions{justify-content:flex-end}.logo-tools button{font-size:12px}.logo-palette{display:grid;grid-template-columns:repeat(4,1fr);gap:6px}.logo-palette button{background:var(--swatch);min-height:26px;padding:0}.logo-palette button:hover{background:var(--swatch);outline:1px solid #203431}.logo-rgb{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px;margin-bottom:7px}.logo-rgb input{padding:4px;min-height:31px;font-size:12px}@media(max-width:450px){.logo-workspace{grid-template-columns:1fr}.logo-workspace canvas{max-width:215px;justify-self:center}.logo-palette{grid-template-columns:repeat(8,1fr)}}
#logo-dialog{resize:both;overflow:auto;min-width:min(320px,95vw);max-width:95vw;max-height:92dvh}
#logo-dialog .logo-workspace{grid-template-columns:minmax(0,1.2fr) minmax(170px,1fr)}
main{grid-template-columns:minmax(0,1fr)}
aside{display:grid;grid-template-columns:minmax(200px,1.5fr) minmax(120px,.8fr) minmax(160px,1.05fr) minmax(165px,1fr) minmax(160px,1fr);gap:14px;align-items:start;padding:13px 17px}
aside>.section{padding:0 0 0 14px;margin:0;border-top:0;border-left:1px solid var(--line);min-width:0}
aside>.section:first-child{padding-left:0;border-left:0}
aside h2{margin:0 0 5px}aside label{margin-top:4px}
aside details.section{grid-column:1/-1;padding:7px 0 0;border-left:0;border-top:1px solid var(--line)}
.field-row{display:grid;grid-template-columns:1fr 1.4fr;gap:5px}
aside #rate{min-height:18px;margin-bottom:6px}
.workspace{grid-row:2}
#stage{height:clamp(360px,calc(100dvh - 385px),1000px)}
@media(max-width:1050px){aside{grid-template-columns:repeat(3,minmax(0,1fr))}aside>.section:nth-child(4){border-left:0;padding-left:0}}
@media(max-width:650px){aside{grid-template-columns:repeat(2,minmax(0,1fr));padding:10px}.workspace{grid-row:1}#stage{height:53dvh;min-height:275px}aside>.section{border:0;padding:0}aside>.section:nth-child(2n){border-left:1px solid var(--line);padding-left:8px}}
@media(max-width:450px){#logo-dialog .logo-workspace{grid-template-columns:1fr}}
@media(min-width:451px){#logo-dialog{height:440px;min-height:min(390px,92dvh)}#logo-dialog form{display:flex;flex-direction:column;min-height:100%}#logo-dialog .logo-workspace{flex:1}#logo-dialog .logo-workspace canvas{height:100%;min-height:230px;aspect-ratio:auto}}
.box-tools{margin-top:8px}#logo-dialog .box-help{font-size:11px;margin:4px 0}
@media(min-width:451px){#logo-dialog{height:550px}}
#build-toolbar[hidden]{display:none}.map-modes{flex-wrap:wrap;justify-content:flex-end}
@media(min-width:1051px){#build-toolbar{gap:9px;padding:8px 12px}#build-toolbar>.section{padding-left:9px}#build-toolbar button,#build-toolbar select,#build-toolbar input:not([type=checkbox]){min-height:29px;padding-block:3px}#build-toolbar .toggle{min-height:22px}#stage{height:clamp(390px,calc(100dvh - 330px),1000px)}#build-toolbar[hidden]+.workspace #stage{height:calc(100dvh - 180px)}}
@media(min-width:1051px){
 #build-toolbar{grid-template-columns:repeat(5,minmax(0,1fr));gap:0}
 #build-toolbar>.section{padding-inline:12px}
 #build-toolbar>.section:first-child{padding-left:0}
 #build-toolbar>.section:nth-child(5){padding-right:0}
 #build-toolbar>details.section{padding-inline:0}
 .map-modes{flex:1;justify-content:space-evenly;max-width:460px}
}
#summary-dialog{max-width:min(90vw,560px);border:1px solid #465f56;border-radius:14px;padding:20px}#summary-report{white-space:pre-wrap;line-height:1.55}
:root{--paper:#f1f1f1;--line:#bcbfbc;background:#e8e8e8;font:14px "Segoe UI",sans-serif}
header{min-height:58px;padding:8px 14px;background:#203431}
.brand .logo{display:none}
.brand h1{font-size:24px;letter-spacing:0}
.metrics strong{font-size:16px;letter-spacing:0}
main{max-width:none;gap:4px;padding:0}
aside,.workspace{border-radius:0}
#build-toolbar{background:#f0f0f0;padding:7px 10px}
#build-toolbar h2,.map-header h2{font-size:13px}
button,select,input{border-radius:3px;min-height:27px}
button{padding:3px 8px;background:#f5f5f5}
.map-header{background:#ececec;padding:5px 10px}
.map-modes{max-width:none;justify-content:flex-end;align-items:center}
.rail-style{display:flex;gap:4px;align-items:center;flex-wrap:wrap}.rail-style .rail-q{min-width:28px;padding:0 7px;border-radius:999px}.rail-help{max-width:280px;font-size:13px;line-height:1.45;margin:6px 0 0;white-space:normal}
.zoom{position:static;padding:0;box-shadow:none;border:0;background:transparent;flex-wrap:wrap}
.zoom button{border-color:var(--line);min-height:27px}
#stage{height:clamp(380px,calc(100dvh - 305px),1400px)}
@media(max-width:650px){#stage{height:52dvh;min-height:270px}.map-modes{flex-wrap:wrap}.brand h1{font-size:20px}}
#build-toolbar{display:flex;flex-wrap:wrap;align-items:center;gap:4px 8px;position:relative;z-index:2}
#build-toolbar>.section:first-child{display:flex;flex-wrap:wrap;align-items:center;gap:6px;margin:0;padding:0;border:0}
#build-toolbar>.section:first-child h2{display:none}
#build-toolbar .field-row{display:flex;gap:6px}
.field-row>div{display:flex;gap:4px;align-items:center}
.field-row select{width:clamp(120px,15vw,220px)}
#build-toolbar #rate{margin:0}
#build-toolbar button{width:auto;margin:0}
#build-toolbar>.tool-menu,#build-toolbar>details.section{position:relative;border:0;padding:0;margin:0}
#build-toolbar summary{font:inherit;background:#f4f4f4;border:1px solid #aaa;border-radius:2px;padding:5px 8px;white-space:nowrap;cursor:pointer}
#build-toolbar details[open]{z-index:5}
.tool-popup,#build-toolbar>details.section[open]>div,#build-toolbar>details.section[open]>p{background:#efefef;padding:8px;border:1px solid #bbb}
.tool-popup{position:absolute;top:100%;left:0;min-width:200px;display:grid;gap:5px;box-shadow:1px 2px 4px #0002}
#build-toolbar .map-actions{flex-wrap:wrap}
#build-toolbar #sign-limit{width:65px}
#stage{height:clamp(400px,calc(100dvh - 165px),1500px)}
@media(max-width:650px){#stage{height:55dvh;min-height:280px}.tool-popup{position:static;box-shadow:none}}
#vehicle{width:auto;max-width:150px}
#trailer-type,#trailer-length{width:auto}#trailer-type[hidden],#trailer-length[hidden]{display:none}
#trailer-count{width:auto}#trailer-count[hidden]{display:none}
#pedals{flex-wrap:wrap;right:10px}
#brake{background:#9b3528;color:white;border-color:#87291d}
#pedals button{box-shadow:0 2px 4px #10262230;border-radius:6px}
#partner-choice[hidden],#duo-info[hidden]{display:none}
#duo-info{background:#183934;color:white;padding:5px 10px;font-size:12px;display:flex;flex-wrap:wrap;gap:6px 18px}
#duo-info b{color:#ffda83}
#partner-choice select{width:auto}
#admin{border:1px solid #89a49c;border-radius:14px;color:#203431;width:min(510px,94vw);padding:20px;max-height:88vh}
#admin::backdrop{background:#0b2724aa}
#admin label,#admin div>div,#admin footer{display:flex;align-items:center;gap:8px;margin:9px 0}
#admin input{width:auto;min-height:0}
#admin p{font-size:13px;line-height:1.45}
#admin #ban-ip{flex:1;min-width:90px}
#admin button{padding:6px 10px;border-radius:6px}
#admin button:first-of-type{margin-left:auto}
#admin-error{color:#9a3628}
#stage{background:#cadbd5}
#map{box-shadow:inset 0 0 24px #17383820}
</style>
<style>
#stage{position:relative}
#hud{position:absolute;right:10px;top:10px;width:205px;background:rgba(16,35,31,.84);color:#f3f7ee;border-radius:10px;padding:8px 10px;font:12px/1.55 Consolas,ui-monospace,monospace;z-index:3;pointer-events:none}
#hud[hidden],#hud-alert[hidden],#flight-help[hidden]{display:none}
#hud-rows div{display:flex;justify-content:space-between;gap:8px}#hud-rows span{color:#b7d9ca}
#hud-msg{position:absolute;left:10px;right:225px;bottom:10px;background:rgba(16,35,31,.86);color:#f3f7ee;border-radius:8px;padding:7px 10px;font:600 13px system-ui;pointer-events:none;z-index:3}
#hud-msg[data-tone=good]{color:#a8f0bf}#hud-msg[data-tone=warn]{color:#ffd88a}#hud-msg[data-tone=bad]{color:#ff9d8a}
#hud-alert{position:absolute;left:50%;top:14px;transform:translateX(-50%);background:#b3261e;color:#fff;font:800 22px system-ui;padding:6px 16px;border-radius:8px;z-index:4;pointer-events:none;letter-spacing:2px}
#flight-help{position:absolute;left:12px;top:12px;max-width:440px;background:rgba(16,35,31,.95);color:#f3f7ee;border-radius:12px;padding:12px 14px;font:13px/1.5 system-ui;z-index:5}
#flight-help b{color:#ffdc85}
#pave-toggle{margin-left:5px}
</style>
<style>
#stage #viewMode{position:absolute;top:56px;left:10px;z-index:15;background:#fff3d1;color:#173f39;padding:9px 13px;border:1px solid #a6bca1;border-radius:10px;font:650 14px system-ui}
#stage #viewMode[hidden],#stage #focusGame[hidden]{display:none!important}
#cedar #caDownload{display:inline-block;padding:7px 0;font-weight:bold}
</style><style>
#stage #bar39,#stage #kit39{position:absolute;z-index:24;display:flex;gap:4px;align-items:center;flex-wrap:wrap;background:#0d2435ed;border:1px solid #ffffff40;border-radius:13px;padding:4px;box-shadow:0 5px 14px #11283733}
#stage #bar39{top:55px;left:10px;max-width:94%}
#stage #kit39{top:105px;left:10px;max-width:95%;color:#ffe599;font:600 13px system-ui}
#stage #bar39[hidden],#stage #kit39[hidden]{display:none!important}
#stage #bar39 button,#stage #kit39 button,#stage #kit39 select{position:static;font:600 12px system-ui;border:none;border-radius:8px;background:#eef5f5;color:#12313a;padding:7px 9px;max-width:165px}
#stage #bar39 button[aria-pressed=true]{background:#ffdb83}
#stock39{padding:0 7px}
</style><style>
html,body{max-width:100%;overflow-x:clip}
main,.workspace{width:100%;max-width:none;min-width:0}
#stage{width:100%;height:clamp(340px,calc(100dvh - 220px),100dvh);max-height:none}
#expand39{position:absolute;top:10px;left:10px;z-index:14;background:#123d36;color:white;border-radius:10px;padding:9px 13px}
body.drivingFocus #expand39,#stage:has(#focusGame:not([hidden])) #expand39,body.drivingFocus #stage:has(#hud:not([hidden])) #dash36{display:none}
body.wide39{overflow:hidden}
body.wide39 #stage{position:fixed;inset:0;width:100%;height:100dvh;min-height:0;z-index:5000}
@media(max-width:900px),(max-height:520px){
 #stage{height:65dvh;min-height:240px}
 #stage #focusGame,#stage #expand39{top:5px;left:5px;font-size:12px;padding:6px}
 #stage #bar39{left:5px;top:45px;padding:2px}
 #stage #kit39{left:5px;top:87px;max-width:98%;padding:3px}
 #stage #kit39 select{max-width:25vw;font-size:11px;padding:4px}
 #stage #kit39 button,#stage #bar39 button{font-size:11px;padding:5px}
 #stage #stock39{font-size:11px;padding:0}
 #stage #hud{top:88px;right:4px;font:10px/1.22 monospace;width:116px;padding:4px}
 #hud-rows div{gap:1px}
 #stage #hud-msg{font-size:10px;bottom:2px;left:3px;right:3px;padding:3px;max-height:35px;overflow:auto}
 #stage #tripBar{font-size:10px;max-height:39px;max-width:calc(100% - 105px);overflow:auto;top:3px}
 body.drivingFocus #stage #pedals,#stage #pedals{left:2px;right:2px;bottom:2px;flex-wrap:nowrap;justify-content:flex-start;overflow-x:auto;gap:3px;padding:3px;background:#142939ab;border-radius:8px}
 #stage #pedals button{flex:none;font-size:12px;padding:6px;min-height:36px}
 #stage #pedals #forward,#stage #pedals #reverse,#stage #pedals #brake,#stage #pedals #left,#stage #pedals #right,#stage #pedals #fire-weapon{order:-2}
 body.drivingFocus #stage #dash36{display:none}
 #use-notice{max-height:95dvh;overflow:auto;max-width:95vw}
 #stage #hud-alert{top:39%;font-size:13px}
}
@media(max-height:520px){#stage #hud{top:3px}#stage #bar39{top:4px;left:101px}#stage #kit39{top:46px}#stage #tripBar{display:none}}
</style><style>
@media(max-width:1160px),(max-height:520px){
 body.drivingFocus #cedar:not([open]){bottom:57px;right:5px;font-size:11px}
 body.drivingFocus #cedar:not([open]) summary{padding:6px}
 body.drivingFocus #cedar[open]{max-height:90dvh;overflow:auto}
 body.drivingFocus #stage #pedals{left:3px;right:3px;bottom:2px;overflow-x:auto;flex-wrap:nowrap;justify-content:flex-start;padding:3px}
 body.drivingFocus #stage #pedals button{flex:none}
 #stage #tripBar button{min-height:21px;padding:1px 6px;margin:0}
 body #stage #focusGame{top:5px;left:5px;padding:7px;font-size:12px}
}
@media(max-width:460px){body #stage #tripBar{font-size:10px;white-space:nowrap;text-overflow:ellipsis;max-width:calc(100% - 102px)}}
</style><style>
.tool-popup.rail-popup{overflow-y:auto;max-height:min(72dvh,660px);width:min(365px,94vw)}
#rail40{grid-column:1/-1;display:grid;gap:7px;font:13px/1.45 system-ui;padding:10px;background:#edf4ef;color:#173e38;border-radius:10px;min-width:0}
#rail40 select{width:100%;min-width:0;max-width:100%;font-size:13px}
#rail40 button{background:#174f44;color:#fff;border-radius:8px;padding:8px}
#rail40 button:disabled{opacity:.5}
#rail40 details{position:static;display:block}
#notice40{position:absolute;top:6px;right:8px;max-width:46%;background:#7c321d;color:#ffefcf;font:600 12px system-ui;border-radius:8px;padding:6px;z-index:9;pointer-events:none}
body.drivingFocus #notice40{top:32%;max-width:27%;font-size:11px}
</style><style>
.port40{grid-column:1/-1;max-width:min(340px,94vw);max-height:72dvh;overflow:auto;display:grid;gap:6px;min-width:0;font:13px/1.45 system-ui}
.port40 select,.port40 input:not([type=checkbox]),.port40 button{width:100%;min-width:0;max-width:100%;padding:6px;box-sizing:border-box}
.port40 details{position:static}
#ride40:not([hidden]){display:flex;flex-wrap:wrap;gap:4px;align-items:center;justify-content:center;position:absolute;bottom:6px;left:50%;transform:translateX(-50%);z-index:30;border-radius:12px;background:#092333ed;color:white;font:12px system-ui;padding:8px;width:min(790px,96%)}
#ride40 strong{flex-basis:100%;text-align:center}#ride40 button{touch-action:none;padding:7px;font-size:12px}
body.riding40 #focusGame,body.riding40 #dash36,body.riding40 #expand39{display:none!important}
body.riding40 #stage #bar39{top:6px}
</style><style>body.riding40 #cedar:not([open]){bottom:115px;right:7px}
body.riding40 #ride40{max-height:30dvh;overflow:auto}
.tool-popup.rail-popup{max-width:96vw;min-width:0}
</style><style>
#deck40 button[aria-pressed=true]{background:#ffd369;color:#182630}
#build-toolbar .tool-popup.port40,#build-toolbar .tool-popup.rail-popup{width:min(350px,92vw);min-width:0;max-width:94vw;max-height:64dvh;overflow:auto;box-sizing:border-box;background:#f5f8f6;border-radius:12px;padding:12px;box-shadow:0 10px 30px #001b2738}
#build-toolbar .rail-popup select{max-width:100%;min-width:0}
@media(min-width:651px){#build-toolbar .tool-popup.port40,#build-toolbar .tool-popup.rail-popup{position:fixed;inset:var(--portY,135px) auto auto var(--portX,12px);z-index:700}}
</style></head>
<body>
<style>
#cedar{position:fixed;bottom:15px;right:16px;z-index:9999;color:#effff9;background:#103d39;border-radius:14px;box-shadow:0 5px 22px #001c2240;font:14px/1.45 system-ui;max-width:calc(100vw - 32px);max-height:85vh;overflow:auto}
#cedar summary{font-weight:700;padding:10px 16px;cursor:pointer;color:#a4f7ce}
#cedar section{padding:0 16px 16px;width:min(355px,85vw);box-sizing:border-box}
#cedar textarea{display:block;width:100%;box-sizing:border-box;border:1px solid #709e95;border-radius:7px;background:#072d2a;color:white;padding:10px;font:15px/1.5 Consolas,monospace;margin:10px 0}
#cedar button{background:#a4f7ce;color:#103d39;border:none;border-radius:7px;padding:7px 12px;font-weight:bold}
#cedar output{display:block;margin-top:9px;color:#ffe7a9;white-space:pre-line}
#cedar details summary{padding:9px 0}#cedar pre{color:white;white-space:pre-wrap;font:14px/1.5 monospace}
</style>
<details id="cedar"><summary>CedarAI · <span id="caCount">0 bots</span></summary>
<section>
<b>Cedar</b> · Desktop · 50 bots
<select id="caMode" aria-label="Command mode"><option value="code">Code</option><option value="chat">English</option></select>
<div class="quickRow" id="caOrders"></div><select id="caRecipes" aria-label="Cedar example programs"><option>Load a Cedar example…</option><option>Odd-numbered patrol</option><option>Stop one at a time</option><option>Match my speed</option><option>Reverse countdown</option><option>Split turret bearings</option><option>Wait for speed</option></select><textarea id="caText" rows="5" maxlength="1800" aria-label="CedarAI program" spellcheck="false">.bots(12)
.follow()
bots.bot1-3.patrol()</textarea>
<button id="caRun">Run</button> <button id="caStop">Stop all</button> <button id="caClear">Clear box</button><p>Play offline or use Host Wi-Fi for nearby friends. Internet rooms open in your browser.</p><button id="caOnline">Play online</button> <button id="caHelp" aria-expanded="false">Help</button>
<div class="quickRow"><button id="caCheck">Check code</button><button id="caSave">Save code</button><button id="caLoad">Load code</button><button id="caTrip">Bridge run</button></div><a id="caDownload" download="Cedar.txt" style="color:#a4f7ce">Download manual (.txt)</a><output id="caLog" aria-live="polite">Choose Drive and click the map. Turn off Road lock to start off-road.</output>
<div id="caGuide" hidden style="margin-top:12px">
<b>Cedar · Quick guide</b>
<pre>.action()           .fire()
.action(number)     .bots(12)
bots.bot3.stop()
bots.bot1-5.follow()
map.generatemap.l10()</pre>
<p>Want more commands and detailed examples? Open the Cedar.txt manual.</p>
<button id="caOpen" type="button">Open file</button> 
<pre id="caManual" hidden style="max-height:42vh;overflow:auto;background:#072d2a;padding:10px" tabindex="0"></pre>
<p>Start small. Clear the box, type one command and click Run. Or click a shortcut below to add it to your code.</p>
<pre>.bots(50)
.follow()
bots.bot1-5.patrol()
.wait(3)
.stop()</pre>
<b>Boat and train</b><p>boat.launch(8) · boat.power(4) · boat.turn(15) · boat.sos()<br>train.board(1) · train.power(3) · train.brake()<br>More in section 21 of the manual.</p><b>Angles and events</b>
<pre>let angle = 30
.bots(6)
bots.bot1-3.turretset($angle)
bots.bot4-6.turretrotate(-30)</pre>
Set chooses a bearing from the front. Rotate adds degrees. Use wait until aimed for your own turret. See manual sections 14–18.
<p><b>Loops</b></p><pre>for 3
  .follow()
  .wait(2)
end</pre>Try while driving, while moving or while stopped instead of for 3. Repeat 1–50 times. Stop all cancels loops. See sections 11 and 13 in Open file.<pre>for each bot
  bots.bot$i.follow()
end</pre>Use $i for the current bot. Try repeat 3, for i from 6 to 1, until moving, or if speed > 30 with else. Close each block with end. Use break to leave a loop or continue to skip a pass.<p><b>Easy commands</b></p>
<p>.bots(0) removes bots. .map(1) to .map(10) builds a map. Use it alone. .wait(2) waits two driving seconds. .follow(), .patrol(), .explore(), .fast(), .slow(), .stop() and .resume() control all bots.</p>
<p>Drive controls last one second. Try .forward(3) for three seconds (1–10). .revernd() also backs up. Use .turretrotate(-90) for left, .turretrotate(90) for right, then wait for the turret to turn. Range −360 to 360. Fire needs a military vehicle and peaceful mode off.</p>
<div id="caQuick"></div>
<p>To direct bots, put bots.bot1-5 before .forward(), .reverse(), .left(), .right(), .turnaround(), .turretrotate(), .aimreset() or .fire(). They move 250 map units or rotate 45° by default. You can specify an angle instead. Bot fire uses a Recon buggy while driving and respects peaceful mode. Bots use simple steering and may get stuck near water.</p>
<b>Long commands</b><p>Write function.subfunction.option() on each line. The first word names the system, the second tells it what to do, and the third chooses one allowed setting or target. Finish with empty parentheses. Use # for comments.</p>
<pre>map.generatemap.l10()</pre>
Map is the system. Generatemap builds a new world. The lowercase letter l means detail level, from l1 to l10. Level 10 makes the busiest map. Save your old map first. Run map generation alone.
<pre>bots.create.n50()</pre>
Set the total from n0 to n50. Zero removes all bots. Start Drive to see them. You can also create bots while driving.
<p>You can put the target first too. Use bots.bot3.stop() for one bot or bots.bot1-50.follow() for a range. Replace follow with any action below. The final () is optional in target-first form. The blank action clears orders and parks the selected bots.</p><pre>bots.bot1-8.slow()</pre><p>For each action below, replace all with b3 for one bot or b2to6 for a range. Only existing bot numbers work.</p>
<div id="caActions"></div>
<pre>bots.goto.x10000y15000()
bots.speed.v160()
time.wait.s5()</pre>
Goto sends all bots to coordinates x0–20000 and y0–30000 from the upper left. Speed sets the whole fleet’s limit from v10 to v500 in map units per second. Wait pauses the program from s0 to s60 seconds of driving. A new program replaces pending steps.
<p>Run with Ctrl+Enter. Up to 80 instructions. English uses a 200M transformer with a trained classifier and fixed seeded layers. It may use about 200 MB of memory. A compact model handles fallback. English mode accepts one request per line, like “bots 2-6 circle me”. Start with “bots 12” if no bots exist. The transformer recognizes the seven movement actions (blank is code only). Use Code for precise control.</p>
<button id="caDemo">Load example</button></div></section></details>
<header>
  <div class="brand"><span class="logo" aria-hidden="true">↗</span><h1>Cedarmille <small style="font-size:.55em;font-weight:500">v3.10.0</small></h1></div>
  <div class="metrics" aria-label="Project costs">
    <div>Base cost<strong id="base">$0.00</strong></div>
    <div>Terrain surcharge<strong id="surcharge">$0.00</strong></div>
    <div class="total">Total<strong id="total">$0.00</strong></div>
  </div>
</header>
<main>
  <aside id="build-toolbar" aria-label="Build tools">
    <div class="section">
      <h2>Build</h2>
      <div class="field-row">
        <div><label for="category">Class</label><select id="category"></select></div>
        <div><label for="variant">Type</label><select id="variant"></select></div>
      </div>
      <div class="field-row">
        <div><label for="lane-width">Lane width</label><select id="lane-width" title="Width of each lane on new roads"><option value="0.75">Narrow</option><option value="1" selected>Standard</option><option value="1.25">Wide</option><option value="1.5">Extra wide</option></select></div>
        <div><label for="lane-width-tool">Existing road</label><button id="lane-width-tool" aria-pressed="false" title="Click roads to give them the chosen lane width">Apply width</button></div>
      </div>
      <div id="rate"></div>
      <button class="primary" id="finish" disabled>Finish path <kbd>Enter</kbd></button>
    </div>
    <details class="tool-menu"><summary>Connect</summary><div class="tool-popup">
      <label class="toggle"><input id="roundabout" type="checkbox"> Roundabout</label>
      <label class="toggle"><input id="join" type="checkbox"> Join roads</label></div></details>
    <details class="tool-menu"><summary>Edit &amp; label</summary><div class="tool-popup">
      <button id="edit" aria-pressed="false">Edit</button>
      <button id="resize-road" aria-pressed="false" title="Click a road end, then where it should reach. Click inside a road to trim it.">Extend or trim road</button>
      <button id="delete" aria-pressed="false">Delete mode</button>
      <button id="undo" disabled>Undo <kbd>Ctrl Z</kbd></button></div></details>
    <label class="toggle"><input id="name" type="checkbox"> Name road or city</label>
    <button id="logo-editor" aria-pressed="false">Road badge &amp; name</button>
    <button id="starter-map">Starter map</button>
    <button id="clear-wrecks">Remove wreckage</button>
    <details class="tool-menu"><summary>Traffic vehicles</summary><div id="traffic-vehicles" class="tool-popup"></div></details>
    <details class="tool-menu"><summary>Map</summary><div class="tool-popup">
      <button id="map-summary">Map summary</button>
      <div class="map-actions"><button id="save-map">Save</button><button id="load-map">Load</button></div>
      <input id="map-file" type="file" accept=".json,application/json" hidden>
      <div class="map-actions"><button id="blank">New blank</button><button id="terrain">New terrain</button></div>
      <button id="generate-world" class="primary" title="New terrain with towns, roads, bridges and railways">Generate map</button>
      <label for="gen-detail">Map detail <output id="gen-detail-out">5 · Medium</output></label><input type="range" id="gen-detail" min="1" max="10" step="1" value="5" aria-describedby="gen-detail-out" title="1 is basic and easy; 10 fills the whole map with towns, country roads, highways, tunnels, bridges and railways">
      <button id="generate-cities">Generate cities</button>
      <label for="seed">Terrain seed <span>(optional)</span></label>
      <input id="seed" type="number" step="1" placeholder="Random"></div></details>
    <details class="tool-menu"><summary>Budgets</summary><div class="tool-popup">
      <label for="budget-cap">Absolute cap ($)</label><input id="budget-cap" type="number" min="0" step=".01" placeholder="Off">
      <label for="budget-guide">Guideline ($)</label><input id="budget-guide" type="number" min="0" step=".01" placeholder="Off">
      <div class="map-actions budget-actions"><button id="budget-apply">Apply</button><button id="budget-generate">Generate</button></div>
      <div id="budget-status" role="status">Leave an amount blank to turn it off.</div></div></details>
    <details class="tool-menu"><summary>Signs</summary><div class="tool-popup port40">
<b>Numbered signs and buoys</b><label>Network <select id="group40"></select></label>
<select aria-label="Marker type" id="kind40"></select><label>Number <input id="num40" type="number" min="0" max="9999" value="1"></label>
<input id="name40" aria-label="Marker label" maxlength="24" placeholder="Optional name">
<label><input type="checkbox" checked id="auto40"> Advance number</label><button id="markPlace">Place on map</button><button id="markRemove">Remove marker</button>
<small>Click near the base to remove. These are visual markers.</small></div></details>
<details class="tool-menu"><summary>Harbor</summary><div class="tool-popup port40">
<b>Choose a boat</b><select id="ship40" aria-label="Boat type"></select>
<label>Hull color <input type="range" id="paint40" min="0" max="199" value="112"></label>
<label>Trim color <input type="range" id="trim40" min="0" max="199" value="19"></label>
<button id="sail40">Launch near map center</button><small id="harborMsg40">W / S change throttle. A / D turn. B brakes. Avoid the shore and traffic.</small>
</div></details>
<details class="tool-menu"><summary>Railways</summary><div class="tool-popup rail-popup">
      <label for="rail-gauge">Gauge</label><select id="rail-gauge"></select>
      <label for="end40">End gauge</label><select id="end40" aria-label="End gauge"></select>
<div id="split40" hidden style="grid-column:1/-1"><label for="cut40">Change at <output id="length40">50%</output></label><input id="cut40" type="range" min="5" max="95" step="1" value="50" style="width:100%"></div>
<label for="rail-tracks">Track</label><select id="rail-tracks"><option value="1">Single</option><option value="2" selected>Double</option><option value="3">Triple</option><option value="4">Quadruple</option></select>
      <div class="map-actions"><button id="rail-build" aria-pressed="false">Build railway</button><button id="rail-finish" disabled>Finish railway</button></div>
      <label for="rail-traffic">Trains</label><select id="rail-traffic"><option>Off</option><option>Light</option><option selected>Normal</option><option>Busy</option></select>
      <div class="rail-style" role="group" aria-label="Train style"><button id="rail-eu" aria-pressed="true">European</button><button id="rail-eu-help" class="rail-q" aria-label="About European trains" title="About European trains">?</button><button id="rail-us" aria-pressed="false">American</button><button id="rail-us-help" class="rail-q" aria-label="About American trains" title="About American trains">?</button></div>
      <section id="lines40" class="port40"><b>Line and conductor</b><select id="line40" aria-label="Railway line"></select>
<button id="board40">Drive train</button><small>W / S power · B brake · Space emergency · R reverse when stopped · H horn with sound on · J route</small>
<details id="edit40"><summary>Convert or build parallel</summary>
<select id="side40" aria-label="Railway work"><option value="0">Convert existing line</option><option value="-1">Parallel on left</option><option value="1">Parallel on right</option></select>
<select id="to40" aria-label="Target gauge"></select>
<label>Gap in map pixels <select id="gap40"><option>60</option><option selected>120</option><option>200</option><option>320</option><option>500</option></select></label>
<button id="commit40">Convert track</button></details>
<small id="cost40"></small></section>
<section id="rail40">
<b>Gauge workshop</b>
<div id="lesson40">Turn trains off to practise. Join Standard to Irish by snapping two endpoints. Select the junction and install a layout. Green means the two base gauges can cross.</div>
<select id="junction40" aria-label="Mixed gauge junction"></select>
<select id="gear40" aria-label="Gauge equipment"><option value="">Choose equipment…</option><option value="three">Three rails · shared rail</option><option value="four">Four rails · separate pairs</option><option value="bogie">Bogie exchange · 8.5s</option><option value="change">Gauge changer · 3s</option></select>
<div id="result40"></div>
<button id="apply40" type="button">Install at junction</button>
<div id="crew40"></div>
<details><summary>Learn gauge changes</summary>
<p>Try three running rails when the gap is at least 125 mm in this game. Try four for Russian and Imperial. Both keep the train’s wheels unchanged. A power rail does not count.</p>
<p>Check the next exit too. To change wheels, fit a bogie exchange or gauge changer. A train entering an unsupported gauge derails. A crew clears the line in 45 seconds.</p>
<p>One scheduled incident per local half-day with trains running. Unsafe junctions can cause extra incidents.</p></details></section>
<p id="rail-help"  class="rail-help" hidden></p></div></details>
    <details class="section"><summary>Controls</summary>
      <p>Click to start and finish a line. Shift-click to add waypoints. Esc cancels the current line. Choose a Lane width before building, or press Apply width and click existing roads to change them. Wider lanes cost more.</p>
      <p>In Edit, drag a line to bend it or drag an endpoint to move it. Bridges bend through straight spans.</p>
      <p>Check Name road or city to name several items in a row. Check Roundabout, click the center, then click the edge. New roads snap to its circle. With Road lock on, hold Left or Right as you reach a junction to turn.</p>
      <p>Check Join roads and click two different roads or bridges. The connector snaps to both points and uses the chosen road type.</p>
      <p>Turn on Drive and click anywhere on the map. Steer with WASD or arrows. Road lock is optional, and Q/E moves across every lane, including oncoming lanes. Press U to turn around. Hold Space to brake and stay stopped. Release S or ↓ and press again to reverse. Select Construction crew from the vehicle menu and click a worn road to repair it, or tick Auto send crews to have crews fix problems on their own. Traffic brakes for your vehicle, changes lanes around it, and passes a stopped car when the oncoming lane is clear. Military turrets swivel all the way round to follow the mouse. Police pursue traffic violations even off-road. Stop near police for two seconds to surrender.</p>
      <p>Hold Shift while moving forward to boost. F fires the selected military vehicle; fleeing or firing raises the wanted level to five stars and brings additional patrols and helicopters.</p><p>Use Bomb area or F to damage roads, vehicles and facilities. Bomb or fire at wrecks to remove them. Driving gradually wears roads. Dispatch construction to a road or facility to service, repair or rebuild it. Longer, more serious damage takes more time.</p>
      <p>A car sinks after five seconds in water. Bridges and tunnels keep it dry while it follows them.</p><p>Service lots: with Service lots ticked, a few EMS stations, tow lots, wreck yards and crew depots appear beside roads near cities, spread far apart. Ambulances and tow trucks leave from their lots, tow trucks haul wrecks to the wreck yard, and construction crews drive out from depots. You can still drop a towed wreck on the shoulder with Shift+W, or press R at a wreck yard or Repair shop to deliver it. Delete mode removes a lot.</p><p>Railways: open Railways, choose a gauge and Single, Double, Triple or Quadruple track, press Build railway and click points on the map. Click the last point again or press Enter to finish. Start a new railway on the end of another one to join them. Where a railway crosses a road you get a level crossing with lights and barriers, and traffic waits for trains. Trains can’t stop quickly: if one hits your vehicle, it is wrecked. Choose European or American trains, and press ? for what each one means.</p>
      <p>Pause (or P) stops everything: traffic, trains, crews, aircraft and your vehicle. Idle pause stops the game by itself after the chosen minutes without input, and the game also pauses while its window is minimized, which keeps the laptop cool. Click or press a key to carry on.</p><p>EMS, tow trucks and construction crews drive in the right-hand lane along the real roads and steer around closed roads, wrecks and roadblocks. Where no road reaches, an air ambulance or heavy-lift helicopter flies in. Service lots get a gravel access track out the back, and you can build more under Class → Service access. Normal traffic never uses access roads. Blasts and gunfire wreck service vehicles.</p><p>Map → Generate map builds a fresh terrain with towns, highways, bridges, local streets and a railway; press it again for a new one. The Map detail slider goes from 1 (Basic) through 6 (Fair amount), 7 (Complex), 8 (More complex) and 9 (Even more complex) to 10 (Super super complex: about 110 towns and a country-road network across the whole map, with highways, ring roads, street grids, tunnels, bridges and many railway lines). The Sound button turns engine, siren, crossing bell, train, horn and crash sounds on or off.</p><p>Scroll or use + and − to zoom. Space-drag, right-drag, or use the Pan button to move the map.</p>
    </details>
    <details class="section" id="sandbox-tools"><summary>Terrain paint, traffic &amp; units</summary>
      <div class="map-actions"><select id="terrain-brush" aria-label="Terrain brush"></select><button id="paint-map" aria-pressed="false">Paint</button><button id="fill-map">Fill</button><select id="zone-density" aria-label="Residential density"><option>Low</option><option selected>Medium</option><option>High</option></select><button id="zone-map">Residential zone</button><select id="sign-kind" aria-label="Road sign type"><option value="speed">Speed limit</option><option value="0">No entry</option><option value="-1">Stop sign</option><option value="-2">Traffic light</option><option value="-3">Roadworks (15 mph)</option><option value="-4">Yield</option><option value="-5">School zone (20 mph)</option></select><label for="sign-limit">mph</label><input id="sign-limit" type="number" min="0" max="1000" value="35"><button id="road-sign">Road sign</button></div>
      <div class="map-actions"><button id="bomb-road" aria-pressed="false">Bomb area</button><button id="roadblock" aria-pressed="false">Roadblock</button><button id="repair-road" aria-pressed="false">Dispatch construction</button><button id="fix-all">Fix all issues</button></div>
      <div class="map-actions"><button id="new-unit">Add branch, command or unit</button><select id="unit-list" aria-label="Select a unit or parent"></select><button id="unit-place">Place / move</button><button id="unit-hold">Halt</button><button id="unit-battle">Battle</button><button id="unit-surrender">Surrender</button><select id="weather" aria-label="Weather"><option selected>Auto</option><option>Clear</option><option>Cloudy</option><option>Rain</option><option>Snow</option></select></div>
    </details>
  </aside>
  <section class="workspace" aria-label="Map workspace">
    <div class="map-header"><div><h2 id="map-name">Blank map</h2><div id="counts">0 roads · 0 bridges · 0 boundaries · 0 cities</div></div><div class="map-modes"><button id="toggle-toolbar" aria-controls="build-toolbar" aria-expanded="true">Hide tools</button><button id="pan" aria-pressed="false">Pan</button><button id="drive" aria-pressed="false">Drive</button><label class="auto-crews" title="Construction crews go to worn roads, damaged roads and damaged facilities on their own"><input type="checkbox" id="auto-crews" checked> Auto send crews</label><label class="auto-crews" title="Place a few EMS stations, tow lots, wreck yards and crew depots beside roads near cities"><input type="checkbox" id="service-lots" checked> Service lots</label><button id="pause-toggle" aria-pressed="false" title="Stop everything (P)">⏸ Pause</button><label class="auto-crews" title="Pause by itself when nobody touches the keyboard or mouse"><select id="idle-pause" aria-label="Idle pause"><option value="0">Never</option><option value="2">2 min</option><option value="5" selected>5 min</option><option value="10">10 min</option><option value="20">20 min</option></select> Idle pause</label><button id="sound-toggle" aria-pressed="true" title="Turn game sound on or off">Sound on</button><button id="admin-open">Host controls</button><button id="host-room">Host Wi-Fi</button><label><input type="checkbox" id="duo"> 2 players</label>
<label id="partner-choice" hidden>P2 <select id="partner-model"><option>Sports car</option><option>Pickup</option><option>Rally car</option><option>Off-road 4×4</option><option>Motorcycle</option><option>Supercar</option><option>Tow truck</option></select></label>
<select id="vehicle" aria-label="Vehicle"><optgroup label="Original vehicles"><option>Hatchback</option><option>Sports car</option><option>Pickup</option><option>Delivery van</option></optgroup><optgroup label="Everyday"><option>Compact sedan</option><option>Station wagon</option><option>Minivan</option><option>Crossover</option><option>SUV</option><option>Hybrid sedan</option><option>Taxi</option><option>Limousine</option><option>Camper van</option></optgroup><optgroup label="Performance"><option>Muscle car</option><option>Hot hatch</option><option>Rally car</option><option>Supercar</option><option>Electric coupe</option><option>Convertible</option><option>Hypercar</option><option>Track racer</option></optgroup><optgroup label="Utility"><option>Construction crew</option><option>Off-road 4×4</option><option>Box truck</option><option>18-wheeler</option><option>Tow truck</option><option>Flatbed truck</option><option>City bus</option><option>Tractor unit</option><option>Ambulance</option><option>Fire engine</option><option>Garbage truck</option><option>Cement mixer</option><option>School bus</option><option>Police interceptor</option></optgroup><optgroup label="Military"><option>Recon buggy</option><option>Military 4×4</option><option>Armored assault truck</option><option>Armored carrier</option><option>Light tank</option><option>Main battle tank</option><option>Heavy tank</option><option>Self-propelled artillery</option><option>Rocket launcher truck</option><option>Missile carrier</option><option>Anti-aircraft gun truck</option><option>Mortar carrier</option></optgroup><optgroup label="Aircraft"><option>Light prop plane</option><option>Bush plane</option><option>Vintage biplane</option><option>Twin turboprop</option><option>Business jet</option><option>Regional jet</option><option>Narrow-body airliner</option><option>Wide-body jumbo jet</option><option>Cargo freighter</option><option>Military transport</option><option>Trainer jet</option><option>Warbird fighter-bomber</option><option>Fighter jet</option><option>Strike fighter</option><option>Close-support attack plane</option><option>Flying-wing bomber</option><option>Heavy bomber</option><option>Stealth fighter</option></optgroup><optgroup label="More aircraft"><option>Aerobatic plane</option><option>Crop duster</option><option>Single turboprop</option><option>Firefighting air tanker</option><option>Double-deck superjumbo</option><option>Supersonic airliner</option></optgroup><optgroup label="Two wheels"><option>Motorcycle</option><option>Scooter</option><option>Sport bike</option><option>Quad bike</option></optgroup></select><select id="trailer-type" aria-label="Trailer type" hidden><option>Dry van</option><option>Refrigerated</option><option>Flatbed</option><option>Tanker</option><option>Lowboy</option></select><select id="trailer-length" aria-label="Trailer length" hidden><option value="28">28 ft</option><option value="40">40 ft</option><option value="48">48 ft</option><option value="53" selected>53 ft</option></select><select id="trailer-count" aria-label="Number of trailers" hidden><option value="1">Single</option><option value="2">Double</option><option value="3">Triple</option></select><label><input id="police-enabled" type="checkbox" checked> Police</label><label><input id="road-lock" type="checkbox"> Road lock</label><label>Traffic <select id="traffic-density"><option>None</option><option>Light</option><option>Medium</option><option>Heavy</option><option>Very heavy</option><option>Extreme</option></select></label><div class="zoom"><button id="out" aria-label="Zoom out">−</button><output id="zoom">20%</output><button id="in" aria-label="Zoom in">+</button><button id="fit">Fit map</button></div></div></div>
    <div id="room-info" hidden style="background:#173934;color:white;padding:6px 12px">Join on the same Wi-Fi · <strong id="room-address" style="color:#ffdc85"></strong> · <span id="room-count"></span></div>
<div id="duo-info" hidden><span><b>P1</b> WASD · Space brake · U turn</span><span><b>P2</b> Arrows · K brake · I turn · J regroup · L tow trailer</span><span id="partner-speed">Choose Drive and click the map</span></div>
    <div id="stage"><div id="ride40" hidden><span id="deck40" hidden><button data-gun="0">Bow cannon</button> <button data-gun="1">Port</button> <button data-gun="2">Starboard</button> <button id="fire40" disabled>Select a gun</button></span><strong id="rideMsg40"></strong>
<button data-action="sos" data-sea>SOS</button><button data-action="a" data-sea>◀</button><button data-action="d" data-sea>▶</button>
<button data-action="w">Power +</button><button data-action="s">Power −</button><button data-action="b">Brake</button>
<button data-action=" " data-rail>Emergency</button><button data-action="j" data-rail>Route</button><button data-action="r" data-rail>Reverse</button><button data-action="h" data-rail>Horn</button><button data-action="exit">Exit</button></div><div id="notice40" hidden></div><button id="expand39" type="button">Wide map</button><div id="kit39" hidden><select id="mount39" aria-label="Weapon"></select><select id="ammo" aria-label="Ammunition"></select><span id="stock39" title="Loaded / reserve"></span><button id="supply39" title="Stop and stay still for 8 seconds">Resupply · 8s</button></div><div id="bar39"  hidden><button id="seat39">First person</button><button id="low39" aria-pressed="false">Low use</button><button id="viewMode" hidden aria-pressed="true">2D view</button></div><button id="focusGame" hidden>Focus view</button><div id="dash36"><strong id="dashSpeed">0</strong> mph<meter min="0" max="100" value="0" id="dashMeter"></meter><span id="dashMeta"></span></div><div id="tripBar" hidden><b id="tripText"></b> <button id="tripAgain" hidden>Retry</button><button id="tripExit">Exit</button></div>
      <canvas id="map" tabindex="0" aria-label="Interactive Cedarmille map"></canvas>
      <div id="hud" hidden aria-live="off"><div id="hud-rows"></div></div>
      <div id="hud-msg" role="status" data-tone="info"></div>
      <div id="hud-alert" hidden></div>
      <div id="flight-help" hidden><b>Flying</b> · W/S throttle · ↑/↓ or Q/E pitch · A/D bank and turn · Space brake · M parking brake · G gear · X/Z flaps · T assist · C level off · H help<br><b>Weapons</b> (military aircraft, in flight, not in Peaceful mode) · F machine gun · R rockets below 4,500 ft · B bomb. Press R after a crash to respawn.<br><b>Landing</b> on a runway with gear down scores your touchdown. Park on the apron to refuel and rearm. Stay on the runway or the pavement; off-field landings are rough.<br><b>Ground</b> · Press P while driving off-road to pave new road behind you.</div>
      <div id="pedals" aria-label="Driving controls" hidden><button id="left" aria-label="Steer left">←</button><button id="right" aria-label="Steer right">→</button><button id="lane-left" aria-label="Change lane left">Q</button><button id="lane-right" aria-label="Change lane right">E</button><button id="tow-action" aria-label="Hook or deliver wreck">Tow / deliver</button><button id="drop-tow" title="Shift+W">Drop tow</button><button id="u-turn" title="U">U-turn</button><button id="brake" title="Space">Brake</button><button id="reverse">Reverse</button><button id="forward">Forward</button><button id="boost">Boost</button><button id="fire-weapon" hidden title="F">Fire weapon</button></div>
    </div>
    <div class="status"><span id="status" role="status">Click the map to start a road.</span><span id="legend" hidden>Grassland · Hills · Mountains · Water</span></div>
  </section>
</main>
<dialog id="admin">
<form method="dialog"><button style="float:right">Done</button></form>
<h2>Host controls</h2>
<label><input type="checkbox" id="peaceful">Peaceful mode</label>
<p>Disables firing, bombing and unit battles. Driving, traffic and towing stay active.</p>
<button id="protect">Protect / unlock road</button>
<p>Click roads or bridges to toggle protection. Teal edges mark protected roads. Press Esc to finish. Protection prevents damage, wear, reshaping and deletion.</p>
<section id="online-options" hidden>
<h2>Wi-Fi guests</h2>
<label><input type="checkbox" id="locked">Lock room to new players</label>
<label><input type="checkbox" id="guest-impact" checked>Allow guest collisions with traffic and road wear</label>
<label><input type="checkbox" id="guest-towing" checked>Allow guests to tow trailers</label><label><input type="checkbox" id="guest-reset" checked>Allow guest regrouping</label>
<div id="roster"></div>
<h2>Banned IP addresses</h2>
<p>Kicking ends one session. A ban disconnects everyone at that IP and persists on this computer until removed.</p>
<footer><input id="ban-ip" aria-label="Local IPv4 address" placeholder="192.168.1.20"><button id="ban-submit">Ban IP</button></footer>
<div id="bans"></div><p id="admin-error" role="status"></p>
</section></dialog>
<dialog id="summary-dialog"><form method="dialog"><h2>Map summary</h2><pre id="summary-report"></pre><button class="primary">Close</button></form></dialog>
<style>
#use-notice{padding:0;overflow:auto;width:min(490px,94vw);max-width:94vw;max-height:94dvh;border:0;border-radius:20px;background:#faf9f2;color:#143e38;box-shadow:0 18px 65px #061f2c55;font:16px/1.4 system-ui}
#use-notice::backdrop{background:#082d32ad;backdrop-filter:blur(4px)}
#use-notice form{padding:0;display:block;margin:0}
#use-notice svg{width:100%;display:block;background:#18493f}
#use-notice .startCopy{padding:20px 24px}
#use-notice h2{font-size:1.65rem;letter-spacing:-.04em;line-height:1.15;margin:5px 0 8px;color:#163e37;text-transform:none}
#use-notice p{margin:0 0 16px;color:#435e54;font-size:1rem}
#use-notice small{display:block;font-size:14px;margin-top:14px;color:#506660}
#use-notice .startButtons{display:grid;gap:8px;grid-template-columns:1fr 1fr}
#use-notice button,#use-notice a{box-sizing:border-box;min-height:44px;display:grid;place-items:center;text-decoration:none;border-radius:10px;border:1px solid #b5ccc1;background:#fff;color:#144439;font:650 15px system-ui;padding:9px}
#use-notice #quickTrip{grid-column:1/-1;background:#145442;color:white;border-color:#145442}
#use-notice :is(button,a):hover,#cedar button:hover{filter:brightness(.93)}
#use-notice :is(button,a):active,#cedar button:active,.map-modes button:active{transform:translateY(1px);box-shadow:inset 0 2px 4px #1233}
#cedar button{margin:2px 0;min-height:32px}
#cedar .quickRow{display:flex;gap:4px;flex-wrap:wrap;margin:8px 0}
#cedar .quickRow button{background:#246358;color:#fff;border:1px solid #509484;font-size:14px}
#cedar .quickRow button[aria-pressed=true]{background:#ffdb85;color:#103d39}
#tripBar{position:absolute;z-index:12;top:10px;left:50%;transform:translateX(-50%);width:max-content;max-width:94%;background:#123d36f5;color:white;border-radius:12px;padding:9px 13px;box-shadow:0 4px 16px #1233;font:14px/1.45 system-ui;text-align:center}
#tripBar b{color:#ffda82;font-variant-numeric:tabular-nums}#tripBar button{color:#123d36;background:#c2edcf;border:0;min-height:30px;margin:3px;padding:3px 9px;border-radius:7px}
@media(max-height:570px){#use-notice svg{display:none}}
</style>
<style>
body{background:#e6eee9}
body>header{background:linear-gradient(105deg,#0d3732,#225349);box-shadow:0 2px 7px #17382d22}
#build-toolbar,.map-header{background:#f4f7f3;border-color:#c4d4c9}
#build-toolbar button,.map-modes button,#build-toolbar summary,.map-modes select,#build-toolbar select{border-radius:7px;border-color:#b6c9c1;min-height:32px;font-weight:550}
#build-toolbar button:hover,.map-modes button:hover{border-color:#288574}
#stage{isolation:isolate}
#stage #focusGame{position:absolute;z-index:15;top:10px;left:10px;border:1px solid #bdddd3;background:#103d39;color:white;border-radius:10px;padding:9px 13px;font:600 14px system-ui}
body.drivingFocus{overflow:hidden}
body.drivingFocus #stage{position:fixed!important;inset:0!important;width:100vw!important;height:100dvh!important;min-height:0!important;max-height:none!important;z-index:5000;border:0}
body.drivingFocus #pedals{bottom:16px;left:155px;right:182px;justify-content:center}
#pedals button{border-radius:12px;background:#102e2cf2;border:1px solid #ccede7;color:white;box-shadow:0 3px 8px #04252633;min-height:40px;font-weight:650}
#pedals button:active{background:#ffce71;color:#15322b;transform:translateY(2px)}
#dash36{position:absolute;left:14px;bottom:14px;pointer-events:none;color:white;background:#103432f2;padding:10px 15px;border-radius:14px;min-width:110px;box-shadow:0 3px 15px #0d2b2933;font:600 14px system-ui;z-index:11;display:none}
body.drivingFocus #dash36{display:block}
#dash36 strong{font:750 30px/1 system-ui;font-variant-numeric:tabular-nums}
#dash36 span{display:block;color:#a8e4c7}
#dash36 meter{width:100%;display:block;height:9px;accent-color:#ffce71}
#tripBar{max-width:calc(100% - 220px)}
#cedar #caRecipes{padding:7px;width:100%;border-radius:7px;background:#effaf5;color:#164638;margin-top:8px}
@media(max-width:760px){#tripBar{max-width:calc(100% - 115px);left:auto;right:6px;transform:none;font-size:12px;padding:6px}body.drivingFocus #pedals{left:6px;right:6px;bottom:64px;gap:3px}body.drivingFocus #pedals button{min-height:32px;font-size:13px;padding:4px}#dash36{padding:5px 9px;bottom:7px;left:6px}#dash36 strong{font-size:20px}#dash36 span{display:inline;margin-left:6px}#dash36 meter{display:none}}
</style>
<dialog id="use-notice"><form method="dialog">
<svg viewBox="0 0 480 144" role="img" aria-label="Cedar Crossing, a winding highway over a river">
<path d="M0 90Q70 12 168 35T340 20L480 0V144H0Z" fill="#236052"/>
<path d="M315 -30Q224 31 294 76T298 180" fill="none" stroke="#75bbae" stroke-width="54"/>
<path d="M315 -30Q224 31 294 76T298 180" fill="none" stroke="#307987" stroke-width="45"/>
<g fill="none" stroke-linejoin="round"><path id="tripRoad" d="M-10 110H135Q163 110 179 91L195 72Q212 54 242 54H367Q400 54 413 83L455 160" stroke="#ffe7aa" stroke-width="23"/>
<use href="#tripRoad" stroke="#244241" stroke-width="16"/><use href="#tripRoad" stroke="#fff0c5" stroke-width="2" stroke-dasharray="9 7"/>
<path d="M234 40H304M234 68H304" stroke="#fff0c5" stroke-width="3"/></g>
<g fill="#98d6a1"><path id="pineTrip" d="M0 0l-11 20h6l-8 12H13L5 20h6Z"/><use href="#pineTrip" x="200" y="101"/><use href="#pineTrip" x="226" y="90"/><use href="#pineTrip" x="431" y="12"/><use href="#pineTrip" x="457" y="20"/></g>
<g fill="#ffbf54" stroke="#183b35" stroke-width="2"><rect x="105" y="98" width="26" height="14" rx="5"/><rect x="340" y="43" width="26" height="14" rx="5"/></g>
<text x="27" y="42" font-family="system-ui" font-size="25" font-weight="750" fill="#fff9e2">Cedarmille</text>
<text x="29" y="63" font-family="system-ui" font-size="12" letter-spacing="2" fill="#b9ebcb">3.10 · CEDAR CROSSING</text>
</svg>
<div class="startCopy"><h2>Take the bridge run</h2><p>Lead six cars from West Market to Cedar Mill. Pass three checkpoints and beat your best time.</p>
<div class="startButtons"><button id="quickTrip" type="button">Start guided drive</button><button value="sandbox">Build freely</button><button type="button" id="quickRoom">Play with friends</button></div>
<small>Play responsibly. Use the sandbox fairly and respectfully.</small></div></form></dialog>
<dialog id="logo-dialog" aria-labelledby="logo-title">
  <form method="dialog">
    <h2 id="logo-title">Map item design</h2>
    <p id="logo-instructions">Draw in the pad with a mouse or touch. Drag the bottom corner to resize this window.</p>
    <div class="logo-workspace">
      <canvas id="logo-preview" width="260" height="260" aria-label="Draw your road logo" aria-describedby="logo-instructions"></canvas>
      <div>
        <div id="logo-palette" class="logo-palette" aria-label="Preset colors"></div>
        <div class="logo-rgb">
          <label>R<input id="logo-red" type="number" min="0" max="255" step="1"></label>
          <label>G<input id="logo-green" type="number" min="0" max="255" step="1"></label>
          <label>B<input id="logo-blue" type="number" min="0" max="255" step="1"></label>
        </div>
        <div class="logo-tools"><button type="button" id="logo-undo">Undo stroke</button><button type="button" id="logo-clear">Clear drawing</button></div>
        <label for="logo-label">Map label</label>
        <input id="logo-label" maxlength="60" placeholder="e.g. Oak Road or County boundary">
        <div class="logo-tools box-tools"><button type="button" id="logo-add-text">Add text box</button><button type="button" id="logo-add-name">Add road name</button><button type="button" id="logo-remove-box" disabled>Remove box</button></div>
        <label for="logo-box-text">Selected box text</label>
        <input id="logo-box-text" maxlength="60" placeholder="Select a custom text box" disabled>
        <p class="box-help">Drag a box to move it, or drag its bottom-right handle to stretch it.</p>
        <label for="logo-number">Map number</label>
        <input id="logo-number" maxlength="12" placeholder="e.g. A12 or US 20">
      </div>
    </div>
    <p id="logo-feedback" role="status"></p>
    <div class="logo-actions"><button type="button" id="logo-cancel">Cancel</button><button type="button" class="primary" id="logo-save">Save design</button></div>
  </form>
</dialog>
<script>
'use strict';
const W = 20000, H = 30000, CELL = 100, COLS = W / CELL, ROWS = H / CELL;
const METERS_PER_MAP_PIXEL=.1;
const TYPES = {
  Primary: [['Tunnel',2,115,'#8b4059'],['Tunnel',4,190,'#8b4059'],['Highway',4,55,'#a64726'],['Highway',6,80,'#a64726'],['Highway',8,105,'#a64726']],
  Secondary: [['Tunnel',2,95,'#63538d'],['Highway',2,30,'#435c91'],['Highway',4,48,'#435c91'],['Road',2,18,'#435c91']],
  Tertiary: [['Tunnel',2,75,'#275f55'],['Gravel road',1,4,'#876342'],['Gravel road',2,7,'#876342'],['Paved road',1,8,'#376857'],['Paved road',2,13,'#376857']],
  Quaternary: [["Neighborhood lane",1,4,"#717953"],["Alley",1,3,"#7a7167"],["Access road",2,8,"#526d59"],["Cul-de-sac",2,10,"#576d77"],["Farm track",1,2,"#8a704d"],["Forest road",2,6,"#4a7251"]],
  Bridges: [['Beam','#495765',65,110,155],['Arch','#934b32',95,150,205],['Truss','#2f6557',85,140,195],['Suspension','#604681',135,215,295],['Cable-stayed','#305f89',125,200,275],['Cantilever','#825d29',105,165,225]]
    .flatMap(([name,color,...rates])=>rates.map((rate,i)=>[name,2+i*2,rate,color])),
  Boundaries: [['Purple',0,0,'#663399'],['Orange',0,0,'#c45100'],['Teal',0,0,'#00786d']],
  Cities: [['Small',0,0,'#ff1493',6],['Medium',0,0,'#ff1493',9],['Large',0,0,'#ff1493',18]],
  "Infra: Fuel & transport": [["Gas station",0,0,"#875329"],["EV charging",0,0,"#875329"],["Bus terminal",0,0,"#875329"],["Train station",0,0,"#875329"],["Airport",0,0,"#875329"],["Ferry terminal",0,0,"#875329"],["Truck stop",0,0,"#875329"],["Parking garage",0,0,"#875329"]],
  "Infra: Emergency & health": [["Hospital",0,0,"#a83248"],["Clinic",0,0,"#a83248"],["Fire station",0,0,"#a83248"],["Police station",0,0,"#a83248"],["Ambulance station",0,0,"#a83248"],["Emergency shelter",0,0,"#a83248"]],
  "Infra: Schools & civic": [["School",0,0,"#57458b"],["University",0,0,"#57458b"],["Library",0,0,"#57458b"],["City hall",0,0,"#57458b"],["Post office",0,0,"#57458b"],["Community center",0,0,"#57458b"],["Courthouse",0,0,"#57458b"]],
  "Infra: Utilities & water": [["Dam",0,0,"#1b6180"],["Power station",0,0,"#1b6180"],["Solar farm",0,0,"#1b6180"],["Wind farm",0,0,"#1b6180"],["Substation",0,0,"#1b6180"],["Water treatment",0,0,"#1b6180"],["Water tower",0,0,"#1b6180"],["Wastewater plant",0,0,"#1b6180"],["Recycling center",0,0,"#1b6180"]],
  "Infra: Commerce & recreation": [["Grocery store",0,0,"#39734b"],["Shopping center",0,0,"#39734b"],["Hotel",0,0,"#39734b"],["Warehouse",0,0,"#39734b"],["Factory",0,0,"#39734b"],["Stadium",0,0,"#39734b"],["Park",0,0,"#39734b"],["Marina",0,0,"#39734b"]]
};
TYPES.Primary.push(['Expressway',6,92,'#944325']);
TYPES["Infra: Fuel & transport"].push(['Airstrip',0,0,'#875329'],['Military airbase',0,0,'#875329']);
TYPES.Secondary.push(['Boulevard',4,42,'#565486']);
TYPES.Tertiary.push(['Local street',2,11,'#476446'],['Service road',1,6,'#686650'],['Cycleway',2,5,'#267069']);
for(const [name,color,...rates] of [['Viaduct','#605a78',105,165,225],['Covered bridge','#805941',85,135,185],['Bascule bridge','#496b72',130,195,260]])
  TYPES.Bridges.push(...rates.map((rate,index)=>[name,2+index*2,rate,color]));
function crossesWater(line,map){
  if(!map||['Bridges','Boundaries'].includes(line.kind.category))return false;
  for(let i=1;i<line.points.length;i++){
    const a=line.points[i-1],b=line.points[i],count=Math.max(1,Math.ceil(distance(a,b)/2));
    for(let step=0;step<=count;step++)if([0,9].includes(terrainAt(map,interpolate(a,b,step/count))))return true;
  }
  return false;
}
TYPES.Primary.push(['Ring road',6,100,'#9c522a'],['Collector-distributor',4,61,'#b15c38']);
TYPES.Secondary.push(['Parkway',4,38,'#547043'],['Bus corridor',2,23,'#46639a']);
TYPES.Quaternary.push(['Pedestrian street',1,5,'#647052'],['Shared street',2,9,'#7b6753']);
for(const [group,items] of Object.entries({'Fuel & transport':['Freight depot','Helipad'],'Emergency & health':['Rescue center','Urgent care'],'Utilities & water':['Pumping station','Floodgate','Reservoir'],'Commerce & recreation':['Campground','Repair shop','Market']}))
  TYPES['Infra: '+group].push(...items.map(name=>[name,0,0,'#57645f']));
TYPES["Infra: Housing"]=[["Detached house", 0, 0, "#845d45"], ["Townhouse", 0, 0, "#845d45"], ["Duplex", 0, 0, "#845d45"], ["Apartment building", 0, 0, "#845d45"], ["Mobile home", 0, 0, "#845d45"], ["Cabin", 0, 0, "#845d45"]];
const COLORS = ['#28647b','#668d76','#91a86a','#b7ae76','#456b43','#c9b58a','#827e59','#77736b','#c4c3bb','#397e98'];
const MULTIPLIERS = [8,2.5,1,1.2,1.5,1.3,1.8,4,6,5];
const TERRAIN_NAMES = ['Sea','Wetland','Grassland','Farmland','Forest','Desert','Hills','Mountains','High mountains','River'];
const clamp = (value,min,max) => Math.max(min,Math.min(max,value));
const distance = (a,b) => Math.hypot(a.x-b.x,a.y-b.y);
const worldPoint = (x,y) => ({x:clamp(x,0,W),y:clamp(y,0,H)});
const interpolate = (a,b,t) => ({x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t});
const samples = (a,b) => Math.max(8,Math.ceil(distance(a,b)/12));
function project(point,a,b) {
  const dx=b.x-a.x,dy=b.y-a.y;
  const t=dx||dy ? clamp(((point.x-a.x)*dx+(point.y-a.y)*dy)/(dx*dx+dy*dy),0,1) : 0;
  const nearest=interpolate(a,b,t);
  return {point:nearest,distance:distance(point,nearest)};
}
function curve(points) {
  if(points.length<3)return points.slice();
  const result=[points[0]];
  for(let i=0;i<points.length-1;i++){
    const a=points[Math.max(0,i-1)],b=points[i],c=points[i+1],d=points[Math.min(points.length-1,i+2)];
    const n=samples(b,c);
    for(let j=1;j<n;j++){
      const t=j/n;
      const axis=k=>.5*(2*b[k]+(-a[k]+c[k])*t+(2*a[k]-5*b[k]+4*c[k]-d[k])*t*t+(-a[k]+3*b[k]-3*c[k]+d[k])*t*t*t);
      result.push(worldPoint(axis('x'),axis('y')));
    }
    result.push(c);
  }
  return result;
}
function makeLine(kind,controls,bent=false) {
  const points=kind.category==='Bridges'||(kind.category==='Boundaries'&&!bent)?controls.slice():curve(controls);
  return {kind,controls:controls.slice(),points};
}
function seeded(seed) {
  let state=2166136261;
  for(const char of String(seed))state=Math.imul(state^char.charCodeAt(0),16777619);
  return (low=0,high=1)=>{
    state=(state+0x6D2B79F5)|0;
    let t=Math.imul(state^state>>>15,1|state);
    t^=t+Math.imul(t^t>>>7,61|t);
    return low+(high-low)*((t^t>>>14)>>>0)/4294967296;
  };
}
function terrainMap(seed,varied=false) {
  const biomeRandom=seeded(seed+':biomes');
  const waves=varied?Array.from({length:5},()=>[biomeRandom(-1,1),biomeRandom(-1,1),biomeRandom(500,2400),biomeRandom(0,Math.PI*2)]):[];
  const rng=seeded(seed),phase=rng(0,Math.PI*2),ridges=[];
  const ridgeCount=Math.floor(rng(12,29)), terrainScale=rng(.65,1.8), terrainOffset=rng(0,Math.PI*2);
  for(let i=0;i<ridgeCount;i++){
    const x=rng(500,W-700),y=rng(400,H-400),angle=rng(0,Math.PI*2);
    for(let j=-3;j<=3;j++)ridges.push([x+j*180*Math.cos(angle),y+j*180*Math.sin(angle),rng(650,1250)]);
  }
  const bays=(extent,shift,minWidth,maxWidth,minDepth,maxDepth)=>Array.from({length:4},(_,i)=>[(i+.5)*extent/4+rng(-shift,shift),rng(minWidth,maxWidth),rng(minDepth,maxDepth)]);
  const westBays=bays(H,280,220,560,520,1250),southBays=bays(W,420,210,550,260,830);
  const depth=(x,coast)=>coast.reduce((sum,[center,spread,d])=>sum+d*Math.exp(-(((x-center)/spread)**2)),0);
  const west=y=>370+155*Math.sin(y/420+phase)+80*Math.sin(y/136)+depth(y,westBays);
  const south=x=>H-155-85*Math.sin(x/270+phase)-depth(x,southBays);
  const westCells=Array.from({length:ROWS},(_,j)=>west((j+.5)*CELL)),southCells=Array.from({length:COLS},(_,i)=>south((i+.5)*CELL));
  const cells=new Uint8Array(COLS*ROWS),heights=new Uint8Array(cells.length);
  for(let j=0;j<ROWS;j++)for(let i=0;i<COLS;i++){
    const x=(i+.5)*CELL,y=(j+.5)*CELL,k=j*COLS+i;
    if(x<westCells[j]||y>southCells[i])continue;
    let h=0;
    for(const [cx,cy,summit] of ridges)h=Math.max(h,summit*Math.exp(-((x-cx)**2+(y-cy)**2)/105000));
    heights[k]=Math.floor(h/150);
    const moisture=varied?waves.reduce((sum,[dx,dy,w,phase])=>sum+Math.sin((x*dx+y*dy)/w+phase),0)*.65:Math.sin(x/(420*terrainScale)+phase)+Math.cos(y/(350*terrainScale)+terrainOffset)+.45*Math.sin((x+y)/130);
    cells[k]=h>950?8:h>580?7:h>300?6:x<westCells[j]+90||y>southCells[i]-90?1:moisture>.65?4:moisture< -1.25?5:moisture<.05?3:2;
  }
  const rivers=[], riverCells=new Map(), count=Math.floor(rng(9,14));
  for(let i=0;i<count;i++){
    const x=rng(1200,W-450),y=rng(300,H-650),southbound=rng()<.36;
    const mouth=southbound?worldPoint(x,south(x)+100):worldPoint(west(y)-100,y);
    const head=southbound?worldPoint(rng(1100,W-250),rng(500,H*.63)):worldPoint(rng(W*.28,W-300),rng(250,H-550));
    const length=distance(head,mouth),nx=(head.y-mouth.y)/length,ny=(mouth.x-head.x)/length;
    const controls=[head],turns=Math.floor(rng(4,10));
    for(let j=1;j<turns;j++){
      const t=(j+rng(-.3,.3))/turns,mid=interpolate(head,mouth,t),offset=rng(-1,1)*Math.min(750,length*.23)*Math.sin(Math.PI*t);
      controls.push(worldPoint(mid.x+nx*offset,mid.y+ny*offset));
    }
    const points=curve([...controls,mouth]);
    rivers.push({points,width:rng(18,49)});
    if(rng()<.65){
      const join=points[Math.floor(rng(points.length/3,points.length*.75))], reach=rng(380,1100)*(rng()<.5?-1:1);
      const fork=worldPoint(join.x+nx*reach,join.y+ny*reach),mid=interpolate(fork,join,.5);
      rivers.push({points:curve([fork,worldPoint(mid.x-ny*160,mid.y+nx*160),join]),width:rng(10,23)});
    }
  }
  for(const {points,width} of rivers)for(let i=1;i<points.length;i++){
    const a=points[i-1],b=points[i],radius=width/2;
    const x0=Math.max(0,Math.floor((Math.min(a.x,b.x)-radius)/CELL)),x1=Math.min(COLS-1,Math.floor((Math.max(a.x,b.x)+radius)/CELL));
    const y0=Math.max(0,Math.floor((Math.min(a.y,b.y)-radius)/CELL)),y1=Math.min(ROWS-1,Math.floor((Math.max(a.y,b.y)+radius)/CELL));
    for(let y=y0;y<=y1;y++)for(let x=x0;x<=x1;x++){
      const id=y*COLS+x;
      if(!riverCells.has(id))riverCells.set(id,[]);
      riverCells.get(id).push({a,b,radius});
    }
  }
  return {cells,heights,rivers,riverCells};
}
function terrainAt(map,point) {
  const painted=map?.paint?.[Math.floor(point.y/CELL)*COLS+Math.floor(point.x/CELL)];
  if(painted!==undefined)return painted;
  if(!map)return 2;
  const key=clamp(Math.floor(point.y/CELL),0,ROWS-1)*COLS+clamp(Math.floor(point.x/CELL),0,COLS-1), land=map.cells[key];
  return land&&map.riverCells.get(key)?.some(({a,b,radius})=>project(point,a,b).distance<radius)?9:land;
}
function zoneAt(cities,point) {
  for(const city of cities){
    const d=distance(city,point),r=city.radius;
    if(r>=13&&d<r*4)return 2.4;
    if(r>=9&&d<r*10)return 1.5;
    if(d<r*3)return 1.2;
  }
  return 1;
}
function price(line,map,cities) {
  let base=0,surcharge=0,length=0;
  const orderedCities=cities.slice().sort((a,b)=>b.radius-a.radius);
  for(let i=1;i<line.points.length;i++){
    const a=line.points[i-1],b=line.points[i],span=distance(a,b);
    length+=span;
    if(!line.kind.rate)continue;
    const n=Math.max(1,Math.ceil(span/10));
    for(let j=0;j<n;j++){
      const p=interpolate(a,b,(j+.5)/n),land=terrainAt(map,p);
      let multiplier=MULTIPLIERS[land];
      if(line.kind.category==='Bridges'&&(land===0||land===9))multiplier=1.6;
      if(line.kind.name==='Tunnel')multiplier=1+(multiplier-1)*.45;
      const part=span/n*line.kind.rate*(Number(line.kind.laneScale)||1)*zoneAt(orderedCities,p);
      base+=part;
      surcharge+=part*(multiplier-1);
    }
  }
  return {base,surcharge,length,total:base+surcharge};
}
function driveVelocity(speed,throttle,dt) {
  if(!throttle)return speed-Math.sign(speed)*Math.min(Math.abs(speed),(120+Math.abs(speed)*.22)*dt);
  const direction=Math.sign(throttle);
  if(speed*direction<0)return speed+direction*Math.min(Math.abs(speed),1000*dt);
  const acceleration=(throttle===2?170:throttle>0?125:80)/(1+(Math.abs(speed)/1400)**2);
  return speed+direction*acceleration*dt;
}
const turnAngle=(a,b)=>Math.acos(clamp(Math.cos(b-a),-1,1));
const wrap=(position,length)=>(position%length+length)%length;
function paintLogo(context,strokes,x,y,size,width){
  context.save();context.lineWidth=width;context.lineCap='round';context.lineJoin='round';
  for(const {color,points} of strokes){
    context.beginPath();
    if(points.length===1){
      const p=points[0];
      context.arc(x+p.x*size,y+p.y*size,width/2,0,2*Math.PI);
      context.fillStyle=color;context.fill();
    }else if(points.length){
      points.forEach((p,i)=>i?context.lineTo(x+p.x*size,y+p.y*size):context.moveTo(x+p.x*size,y+p.y*size));
      context.strokeStyle=color;context.stroke();
    }
  }
  context.restore();
}
</script>
<script>
'use strict';
const $=id=>document.getElementById(id), canvas=$('map'), ctx=canvas.getContext('2d');
const currency=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'});
const dollars=value=>currency.format(value);
const number=value=>value.toLocaleString('en-US',{maximumFractionDigits:1});
const state={map:null,texture:null,lines:[],cities:[],facilities:[],zones:[],signs:[],wrecks:[],rails:[],lots:[],lotOptOut:{},history:[],waypoints:[],mode:'build',joinFirst:null,hover:null,down:null,space:false,drive:null,driveFrame:null,driveKeys:new Set()};
const WATER_LIMIT=5;
function speedLabel(speed){
  const metersPerSecond=Math.abs(speed)*METERS_PER_MAP_PIXEL;
  return `${Math.round(metersPerSecond*3600/1609.344).toLocaleString('en-US')} mph / ${Math.round(metersPerSecond*3.6).toLocaleString('en-US')} km/h`;
}
const budgets={cap:null,guideline:null};
let citySeed=String(Math.floor(Math.random()*1e9));
const view={w:1,h:1,fit:1,zoom:1,x:0,y:0,dpr:1};
const labels={protect:'Click a road to toggle protection. Esc finishes.',build:'Click the map to start a line.',edit:'Drag a line to reshape it.',delete:'Click a line, city, or facility to delete it.',name:'Click a road, bridge, or city to name it.',design:'Click a road, bridge, or boundary to design it.',roundabout:'Click the center of the roundabout.',join:'Click the first road or bridge to join.',pan:'Drag the map to move it.',resize:'Click a road end to resize it. Esc cancels.',drive:'Click anywhere on the map to start driving.',bomb:'Click an area to damage vehicles, roads and facilities.','repair-road':'Click a road or facility to dispatch construction.','lane-width':'Click a road to give it the chosen lane width. Esc finishes.',rail:'Click points to lay a railway. Click the last point again or press Enter to finish. Esc cancels.',paint:'Drag on the map to paint terrain.',unit:'Click to place or move the selected unit.',zone:'Drag to mark a residential area.',sign:'Click a road to place the sign.'};
const logoColors=[['Dark green','#203431'],['Red','#d63e44'],['Orange','#f5a12b'],['Yellow','#e7c52f'],['Green','#2f8b55'],['Blue','#2879bd'],['Purple','#8249a0'],['White','#ffffff']];
const rgbFields=['logo-red','logo-green','logo-blue'].map($);
let designIndex=null;
let logoDraft=[],logoPointer=null;
let logoBoxes=[],selectedLogoBox=null,logoBoxDrag=null;
const active=()=>{
  const category=$('category').value,[name,lanes,rate,color,radius]=TYPES[category][Number($('variant').value)];
  return {category,name,lanes,rate,color,radius,laneScale:lanes?Number($('lane-width').value)||1:1,label:lanes?`${name} · ${lanes} ${lanes===1?'lane':'lanes'}`:name};
};
let queued=false;
function repaint(){
  if(queued)return;
  queued=true;
  requestAnimationFrame(()=>{queued=false;draw();});
}
const scale=()=>view.fit*view.zoom;
const laneScale=kind=>clamp(Number(kind?.laneScale)||1,.6,1.6);
const laneWidth=kind=>18*clamp(view.zoom/8,.26,1)*laneScale(kind);
const screen=p=>({x:view.x+p.x*scale(),y:view.y+p.y*scale()});
const world=p=>worldPoint((p.x-view.x)/scale(),(p.y-view.y)/scale());
const inside=p=>p.x>=view.x&&p.y>=view.y&&p.x<=view.x+W*scale()&&p.y<=view.y+H*scale();
function pointer(event){
  const box=canvas.getBoundingClientRect();
  return {x:event.clientX-box.left,y:event.clientY-box.top};
}
function boundView(){
  for(const [axis,size,extent] of [['x','w',W],['y','h',H]]){
    const spare=view[size]-extent*scale();
    view[axis]=spare>=0?spare/2:clamp(view[axis],spare-12,12);
  }
}
function fit(){
  view.zoom=1;
  boundView();
  $('zoom').textContent='20%';
  repaint();
}
function zoom(factor,anchor={x:view.w/2,y:view.h/2}){
  const old=scale(),x=(anchor.x-view.x)/old,y=(anchor.y-view.y)/old;
  view.zoom=clamp(view.zoom*factor,.0625,320);
  if(hosting)roomZoom=view.zoom;
  if(partner)soloZoom=view.zoom;
  view.x=anchor.x-x*scale();view.y=anchor.y-y*scale();
  boundView();
  $('zoom').textContent=`${Math.round(view.zoom*200)/10}%`;
  repaint();
}
function resize(){
  const box=canvas.getBoundingClientRect();
  if(!box.width||!box.height)return;
  const center=world({x:view.w/2,y:view.h/2});
  view.w=box.width;view.h=box.height;view.dpr=Math.min(document.body.classList.contains('low39')?1:2,window.devicePixelRatio||1);
  view.fit=Math.min(view.w/W,view.h/H);
  canvas.width=Math.round(view.w*view.dpr);canvas.height=Math.round(view.h*view.dpr);
  view.x=view.w/2-center.x*scale();view.y=view.h/2-center.y*scale();
  boundView();
  repaint();
}
function path(context,points){
  context.beginPath();
  points.forEach((p,i)=>i?context.lineTo(p.x,p.y):context.moveTo(p.x,p.y));
}
function mapTexture(map){
  const img=document.createElement('canvas');img.width=W/10;img.height=H/10;
  const g=img.getContext('2d'),unit=CELL/10;
  const paint=(i,j,color)=>{g.fillStyle=color;g.fillRect(i*unit,j*unit,unit,unit);};
  for(let j=0;j<ROWS;j++)for(let i=0;i<COLS;i++)paint(i,j,COLORS[map.cells[j*COLS+i]]);
  g.strokeStyle='#534e3d55';g.lineWidth=.65;g.beginPath();
  for(let j=0;j<ROWS-1;j++)for(let i=0;i<COLS-1;i++){
    const id=j*COLS+i,x=i*unit,y=j*unit;
    if(!map.cells[id])continue;
    if(map.cells[id+1]&&map.heights[id]!==map.heights[id+1]){g.moveTo(x+unit,y);g.lineTo(x+unit,y+unit);}
    if(map.cells[id+COLS]&&map.heights[id]!==map.heights[id+COLS]){g.moveTo(x,y+unit);g.lineTo(x+unit,y+unit);}
  }
  g.stroke();
  g.strokeStyle=COLORS[9];g.lineCap='round';g.lineJoin='round';
  for(const river of map.rivers){path(g,river.points.map(p=>({x:p.x/10,y:p.y/10})));g.lineWidth=river.width/10;g.stroke();}
  for(let j=0;j<ROWS;j++)for(let i=0;i<COLS;i++)if(!map.cells[j*COLS+i])paint(i,j,COLORS[0]);
  return img;
}
function stroke(points,color,width,dash=[]){
  path(ctx,points);
  ctx.strokeStyle=color;ctx.lineWidth=width;ctx.setLineDash(dash);ctx.stroke();ctx.setLineDash([]);
}
const lineBounds=new WeakMap();
function drawLine(line,preview=false){
  if(!preview){let b=lineBounds.get(line.points);if(!b){b={x0:Infinity,y0:Infinity,x1:-Infinity,y1:-Infinity};for(const q of line.points){b.x0=Math.min(b.x0,q.x);b.y0=Math.min(b.y0,q.y);b.x1=Math.max(b.x1,q.x);b.y1=Math.max(b.y1,q.y);}lineBounds.set(line.points,b);}const a=screen({x:b.x0,y:b.y0}),c=screen({x:b.x1,y:b.y1}),m=60;if(c.x<-m||c.y<-m||a.x>view.w+m||a.y>view.h+m)return;}
  const {kind}=line,pts=line.points.map(screen);
  if(pts.length<2)return;
  const width=kind.category==='Boundaries'?2.5:2+kind.lanes*laneWidth(kind);
  const dash=preview?[5,4]:kind.name==='Tunnel'?[7,5]:[];
  if(!preview&&kind.category!=='Boundaries'&&kind.name!=='Tunnel')roadSurface(pts,width,line);
  else{
    stroke(pts,line.protected?'#009e93':'#fffaf0',width+2,dash);
    stroke(pts,kind.color,width,dash);
  }
  if(!preview&&kind.category!=='Boundaries'){
    drawCondition(line,pts,width);
    for(let lane=1;lane<kind.lanes;lane++){
      const offset=(lane-kind.lanes/2)*laneWidth(kind);
      const markings=pts.map((point,i)=>{
        const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)],span=distance(a,b)||1;
        return {x:point.x-(b.y-a.y)*offset/span,y:point.y+(b.x-a.x)*offset/span};
      });
      stroke(markings,lane*2===kind.lanes?'#efc66e':'#fffaf0',1,[5,5]);
    }
  }
  if(kind.category==='Service access'&&!preview&&window.V3?.drawAccess)V3.drawAccess(pts,width);
  if(kind.category==='Bridges'&&!preview){
    for(let i=1;i<pts.length;i++){
      const a=pts[i-1],b=pts[i],len=distance(a,b);
      if(len<14)continue;
      const nx=(b.y-a.y)/len,ny=(a.x-b.x)/len,rail=width/2+2;
      for(const side of [-1,1]){
        const n=rail*side;
        stroke([a,b].map(p=>({x:p.x+nx*n,y:p.y+ny*n})),kind.color,1);
      }
      const supports=Math.min(12,Math.max(2,Math.floor(len/25)));
      for(let j=1;j<supports;j++){
        const p=interpolate(a,b,j/supports),n=rail+(kind.name==='Suspension'||kind.name==='Cable-stayed'?4:1);
        stroke([-n,n].map(k=>({x:p.x+nx*k,y:p.y+ny*k})),kind.color,1.2);
      }
    }
  }
}
function circle(p,r,fill,strokeColor){
  ctx.beginPath();ctx.arc(p.x,p.y,r,0,Math.PI*2);
  if(fill){ctx.fillStyle=fill;ctx.fill();}
  if(strokeColor){ctx.strokeStyle=strokeColor;ctx.lineWidth=1;ctx.stroke();}
}
function mapLabel(text,p,color='#203431'){
  if(!text)return;
  if(document.body.classList.contains('drivingFocus')&&typeof text==='string'&&/working|responding|returning|en route|Flooding|Storm|Wreckyard|Crew depot|EMS station|Tow ·/.test(text))return;
  ctx.font='600 12px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';
  ctx.lineWidth=3;ctx.strokeStyle='#fff9eb';ctx.strokeText(text,p.x,p.y);
  ctx.fillStyle=color;ctx.fillText(text,p.x,p.y);
}
function roadLabel(line){
  const points=line.points.map(screen);
  const lengths=points.slice(1).map((point,i)=>distance(points[i],point));
  let remaining=lengths.reduce((sum,n)=>sum+n,0)/2;
  for(let i=0;i<lengths.length;i++){
    const span=lengths[i];
    if(span&&remaining<=span){
      const a=points[i],b=points[i+1],p=interpolate(a,b,remaining/span);
      let angle=Math.atan2(b.y-a.y,b.x-a.x);
      if(angle>Math.PI/2||angle< -Math.PI/2)angle+=Math.PI;
      ctx.save();ctx.translate(p.x,p.y);ctx.rotate(angle);
      ctx.font='700 10px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';
      ctx.lineWidth=2;ctx.strokeStyle='#203431';ctx.fillStyle='#fffaf0';
      const label=line.name+(roadWear(line)>=15?' · '+Math.round(roadWear(line))+'% wear':'');
      ctx.strokeText(label,0,0);ctx.fillText(label,0,0);ctx.restore();
      break;
    }
    remaining-=span;
  }
}
function roadLogo(line){
  const saved=line.design;
  if(!saved)return;
  const points=line.points,i=Math.floor((points.length-1)/4);
  const p=screen(points.length===2?interpolate(points[0],points[1],.25):points[i]);
  const {strokes,number,boxes=[]}=saved,hasArt=strokes.length||boxes.length;
  const y=p.y;
  let right=p.x;
  if(hasArt){
    let left=Infinity,top=Infinity,maxX=-Infinity,maxY=-Infinity;
    function include(x,y){left=Math.min(left,x);top=Math.min(top,y);maxX=Math.max(maxX,x);maxY=Math.max(maxY,y);}
    for(const stroke of strokes)for(const point of stroke.points)include(point.x,point.y);
    for(const box of boxes){include(box.x,box.y);include(box.x+box.w,box.y+box.h);}
    const width=Math.max(.035,maxX-left),height=Math.max(.035,maxY-top);
    const scale=(boxes.length?42:20)/Math.max(width,height),w=width*scale+6,h=height*scale+6;
    const x=p.x-w/2,base=y-h/2,ox=x+3-left*scale,oy=base+3-top*scale;
    paintLogo(ctx,strokes,ox,oy,scale,1.25);
    paintLogoBoxes(ctx,boxes,line.name,ox,oy,scale,scale);
    right=x+w+2;
  }
  if(number){
    ctx.save();
    ctx.font='700 10px system-ui';
    const width=Math.max(22,ctx.measureText(number).width+10),x=hasArt?right:p.x-width/2;
    ctx.fillStyle='#fffaf0';ctx.fillRect(x,y-8,width,16);
    ctx.strokeStyle=line.kind.color;ctx.lineWidth=1;ctx.strokeRect(x,y-8,width,16);
    ctx.fillStyle='#203431';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(number,x+width/2,y);
    ctx.restore();
  }
}
const cityRadius=city=>city.radius*Math.max(.65,scale());
function draw(){
  ctx.setTransform(view.dpr,0,0,view.dpr,0,0);
  ctx.clearRect(0,0,view.w,view.h);
  ctx.save();
  ctx.beginPath();ctx.rect(view.x,view.y,W*scale(),H*scale());ctx.clip();
  ctx.fillStyle='#e6ead7';ctx.fillRect(view.x,view.y,W*scale(),H*scale());
  if(state.texture)ctx.drawImage(state.texture,view.x,view.y,W*scale(),H*scale());
  else{
    const step=400*scale();ctx.beginPath();ctx.strokeStyle='#d8d9c860';ctx.lineWidth=1;
    for(let x=view.x;x<view.x+W*scale();x+=step){ctx.moveTo(x,view.y);ctx.lineTo(x,view.y+H*scale());}
    for(let y=view.y;y<view.y+H*scale();y+=step){ctx.moveTo(view.x,y);ctx.lineTo(view.x+W*scale(),y);}
    ctx.stroke();
  }
  for(const [id,type] of Object.entries(state.map?.paint||{})){
    const x=Number(id)%COLS,y=Math.floor(Number(id)/COLS),p=screen({x:x*CELL,y:y*CELL});
    ctx.fillStyle=COLORS[type];ctx.fillRect(p.x,p.y,CELL*scale()+.25,CELL*scale()+.25);
  }
  terrainDetail();
  ctx.lineCap='round';ctx.lineJoin='round';
  ctx.setLineDash([4,4]);
  for(const city of state.cities){
    if(city.radius>=9)circle(screen(city),city.radius*10*scale(),null,'#70716490');
    if(city.radius>=13)circle(screen(city),city.radius*4*scale(),null,'#514d468f');
  }
  ctx.setLineDash([]);
  const edit=state.down?.edit;
  for(const zone of state.zones){
    const a=screen(zone.a),b=screen(zone.b);
    ctx.fillStyle='#89b78645';ctx.fillRect(a.x,a.y,b.x-a.x,b.y-a.y);
    ctx.strokeStyle='#4e875c';ctx.lineWidth=1;ctx.strokeRect(a.x,a.y,b.x-a.x,b.y-a.y);
    const left=Math.min(zone.a.x,zone.b.x),top=Math.min(zone.a.y,zone.b.y);
    const width=Math.abs(zone.a.x-zone.b.x),height=Math.abs(zone.a.y-zone.b.y);
    const spacing=({Low:320,Medium:200,High:125})[zone.density]??200;
    const cols=Math.max(1,Math.floor(width/spacing)),rows=Math.max(1,Math.floor(height/spacing));
    const stride=Math.max(1,Math.ceil(Math.sqrt(cols*rows/400)));
    for(let row=0;row<rows;row+=stride)for(let col=0;col<cols;col+=stride){
      const point={x:left+(col+.5)*width/cols,y:top+(row+.5)*height/rows};
      if([0,9].includes(terrainAt(state.map,point)))continue;
      const p=screen(point),w=Math.min(40,width/cols*.32)*scale(),h=Math.min(28,height/rows*.28)*scale();
      path(ctx,[{x:p.x-w,y:p.y+h},{x:p.x-w,y:p.y},{x:p.x,y:p.y-h},{x:p.x+w,y:p.y},{x:p.x+w,y:p.y+h}]);
      ctx.closePath();ctx.fillStyle='#a16b50';ctx.fill();
    }
  }
  if(window.V3?.drawRailTracks)V3.drawRailTracks();
  state.lines.forEach((line,index)=>{
    const current=index===edit?.index&&edit.next?edit.next:line;
    drawLine(current);
    if(current.name)roadLabel(current);
    roadLogo(current);
  });
  if(window.V3?.drawRailCrossings)V3.drawRailCrossings();
  if(window.V3?.drawLots)V3.drawLots();
  for(const facility of state.facilities)drawFacilityCondition(facility);
  for(const city of state.cities){
    const p=screen(city),r=cityRadius(city);
    circle(p,r,'#ff1493','#fff4fa');
    mapLabel(city.name,{x:p.x,y:p.y+r+10});
  }
  if(window.V3)V3.drawGround();
  drawSandboxObjects();
  if(window.V3?.drawTrains)V3.drawTrains();
  if(state.drive){window.cedarFleet?.draw();drawCar(state.drive);}
  if(guests.size){
    for(const car of guests.values()){
      drawCar(car);
      const p=screen(car.free.point);
      mapLabel('P'+car.id,{x:p.x,y:p.y-19},'#642b93');
    }
    if(!partner&&state.drive?.free){
      const p=screen(state.drive.free.point);
      mapLabel('P1',{x:p.x,y:p.y-19},'#155b57');
    }
  }
  if(state.drive&&partner){
    drawCar(partner);
    for(const [car,label,color] of [[state.drive,'P1','#155b57'],[partner,'P2','#a33c18']]){
      const p=screen(car.free.point);
      mapLabel(label,{x:p.x,y:p.y-19},color);
    }
  }
  if(state.resizeEnd){
    const {index,first}=state.resizeEnd,points=state.lines[index]?.points;
    if(points)circle(screen(first?points[0]:points.at(-1)),5,'#fff','#a7542d');
  }
  if(edit?.next)edit.next.controls.forEach(point=>circle(screen(point),3,'#fff','#214c41'));
  if(state.mode==='join'&&state.joinFirst){
    const first=state.joinFirst,hit=state.hover?nearestLine(state.hover,18,-1,true):null;
    if(hit&&hit.index!==first.index)drawLine(makeLine(connectorKind(),[first.point,hit.point]),true);
    circle(screen(first.point),5,'#fffaf0','#a7542d');
  }
  if(state.mode==='roundabout'&&state.waypoints.length){
    const center=state.waypoints[0];
    if(state.hover&&inside(state.hover)){
      const preview=roundaboutLine(center,roundaboutEdge(state.hover));
      if(preview)drawLine(preview,true);
    }
    circle(screen(center),4,'#fffaf0','#a7542d');
  }
  if(state.mode==='build'){
    const kind=active();
    if(state.waypoints.length){
      const points=state.hover&&inside(state.hover)?[...state.waypoints,drawPoint(state.hover)]:state.waypoints;
      drawLine(makeLine(kind,points),true);
      state.waypoints.forEach((p,i)=>circle(screen(p),i?3:4,'#fffaf0',kind.color));
    }else if(kind.category==='Cities'&&state.hover&&inside(state.hover)){
      circle(state.hover,cityRadius(kind),'#ff149360','#fff4fa');
    }
  }
  if(window.V3)V3.drawAir();
  ctx.restore();
  window.cedarView?.paint();
}
function nearestCity(p,tolerance=Infinity){
  let best=null,min=tolerance;
  state.cities.forEach(city=>{
    const d=distance(screen(city),p);
    if(d<=cityRadius(city)&&d<=min){min=d;best=city;}
  });
  return best;
}
function nearestLine(p,tolerance=9,exclude=-1,drivable=false){
  let hit=null;
  for(let index=state.lines.length-1;index>=0;index--){
    if(index===exclude||(drivable&&state.lines[index].kind.category==='Boundaries'))continue;
    const {points}=state.lines[index];
    for(let segment=0;segment<points.length-1;segment++){
      const a=screen(points[segment]),b=screen(points[segment+1]);
      if(p.x<Math.min(a.x,b.x)-tolerance||p.x>Math.max(a.x,b.x)+tolerance||p.y<Math.min(a.y,b.y)-tolerance||p.y>Math.max(a.y,b.y)+tolerance)continue;
      const found=project(p,a,b);
      if(found.distance<tolerance){
        tolerance=found.distance;
        hit={index,segment,point:world(found.point)};
      }
    }
  }
  return hit;
}
function snap(p,boundary,exclude=-1){
  const city=nearestCity(p,boundary?4:Infinity);
  if(city)return {x:city.x,y:city.y};
  return (boundary&&nearestLine(p,4,exclude)?.point)||world(p);
}
function roadSnap(p,exclude=-1){
  const hit=nearestLine(p,12,exclude,true);
  if(!hit)return null;
  const points=state.lines[hit.index].points;
  const ends=[points[0],points.at(-1)];
  const gaps=ends.map(point=>distance(p,screen(point)));
  const index=gaps[0]<=gaps[1]?0:1;
  return gaps[index]<=7?ends[index]:hit.point;
}
function drawPoint(p){
  const boundary=active().category==='Boundaries',first=state.waypoints[0];
  if(!boundary)return roadSnap(p)||snap(p,false);
  if(boundary&&state.waypoints.length>=3&&distance(screen(first),p)<=4)return first;
  const point=snap(p,boundary),last=state.waypoints.at(-1);
  return boundary&&last&&distance(point,last)<.0001?world(p):point;
}
const roundaboutEdge=p=>nearestLine(p,10,-1,true)?.point||world(p);
function roundaboutLine(center,edge){
  const {x,y}=center,r=Math.min(distance(center,edge),x,y,W-x,H-y);
  if(r<8)return null;
  const steps=clamp(Math.ceil(2*Math.PI*r/10),48,240);
  const angle=Math.atan2(edge.y-y,edge.x-x);
  const points=Array.from({length:steps},(_,i)=>{
    const a=angle+i*2*Math.PI/steps;
    return {x:x+r*Math.cos(a),y:y+r*Math.sin(a)};
  });
  points.push(points[0]);
  const selected=active();
  const kind=['Primary','Secondary','Tertiary','Quaternary'].includes(selected.category)&&selected.name!=='Tunnel'?selected:
    {category:'Tertiary',name:'Paved road',lanes:1,rate:8,color:'#376857',label:'Paved road · 1 lane'};
  return {kind,points,controls:points.slice(),roundabout:true};
}
function info(cost){
  return `${number(cost.length)} px · Base ${dollars(cost.base)} · Terrain surcharge ${dollars(cost.surcharge)} · Total ${dollars(cost.total)}`;
}
function status(message){$('status').textContent=message;}
const cents=value=>Math.round((value+Number.EPSILON)*100);
function spending(){
  return state.lines.reduce((total,line)=>total+(line.cost??=price(line,state.map,state.cities)).total,0)+(window.V3?.railCost?V3.railCost():0);
}
function projectedSpending(cities){
  return state.lines.reduce((total,line)=>total+price(line,state.map,cities).total,0)+(window.V3?.railCost?V3.railCost():0);
}
function budgetAllows(projected){
  if(budgets.cap===null||cents(projected)<=cents(budgets.cap))return true;
  status(`Budget cap ${dollars(budgets.cap)} · this change would total ${dollars(projected)}.`);
  return false;
}
function budgetMessage(message,warning=false){
  const text=$('budget-status');
  text.textContent=message;
  text.classList.toggle('over',warning);
}
function updateBudget(total){
  const over=budgets.guideline!==null&&cents(total)>cents(budgets.guideline);
  const cap=budgets.cap===null?'Cap off':`${dollars(Math.max(0,budgets.cap-total))} left under cap`;
  budgetMessage(over?`Over guideline by ${dollars(total-budgets.guideline)} · ${cap}`:
    budgets.guideline!==null?`Within ${dollars(budgets.guideline)} guideline · ${cap}`:cap,over);
}
function applyBudgets(){
  const fields=[$('budget-cap'),$('budget-guide')];
  const values=fields.map(field=>field.value.trim()===''?null:Number(field.value));
  if(fields.some(field=>field.validity?.badInput)||values.some(value=>value!==null&&(!Number.isFinite(value)||value<0))){
    budgetMessage('Enter nonnegative amounts or leave the fields blank.',true);return;
  }
  const [cap,guideline]=values.map(value=>value===null?null:cents(value)/100);
  const total=spending();
  if(cap!==null&&cents(total)>cents(cap)){budgetMessage(`Cap must cover current spending of ${dollars(total)}.`,true);return;}
  Object.assign(budgets,{cap,guideline});
  updateBudget(total);
}
function generateBudgets(){
  const guideline=Math.max(25000,Math.ceil(spending()*1.25/1000)*1000);
  $('budget-guide').value=String(guideline);
  $('budget-cap').value=String(Math.ceil(guideline*1.25/1000)*1000);
  applyBudgets();
}
function updateTotals(){
  let base=0,surcharge=0,roads=0,bridges=0,boundaries=0;
  for(const line of state.lines){
    if(line.kind.category==='Boundaries'){boundaries++;continue;}
    if(line.kind.category==='Bridges')bridges++;else roads++;
    const cost=line.cost??=price(line,state.map,state.cities);
    base+=cost.base;surcharge+=cost.surcharge;
  }
  base+=window.V3?.railCost?V3.railCost():0;
  $('base').textContent=dollars(base);$('surcharge').textContent=dollars(surcharge);$('total').textContent=dollars(base+surcharge);
  const count=(n,one,many=one+'s')=>`${n} ${n===1?one:many}`;
  $('counts').textContent=[count(roads,'road'),count(bridges,'bridge'),count(boundaries,'boundary','boundaries'),count(state.cities.length,'city','cities'),count(state.facilities.length,'facility','facilities')].concat(state.rails.length?[count(state.rails.length,'railway')]:[]).join(' · ');
  $('undo').disabled=!state.history.length;
  updateBudget(base+surcharge);
}
function record(collection,index,previous){
  state.history.push({collection,index,previous,added:previous===undefined});
  if(collection==='cities')state.lines.forEach(line=>delete line.cost);
  updateTotals();repaint();
}
function undo(){
  const change=state.history.at(-1);
  if(!change)return;
  const {collection,index,previous,added,removed,count=1}=change;
  if(collection==='lines'&&!removed&&state.lines.slice(index,index+count).some(line=>line.protected))return protectedNotice();
  if(budgets.cap!==null&&!added){
    if(collection==='cities'){
      const cities=state.cities.slice();
      cities.splice(index,removed?0:1,previous);
      if(!budgetAllows(projectedSpending(cities)))return;
    }else if(collection==='lines'){
      const replaced=removed?0:(state.lines[index].cost??=price(state.lines[index],state.map,state.cities)).total;
      if(!budgetAllows(spending()+price(previous,state.map,state.cities).total-replaced))return;
    }
  }
  state.history.pop();
  stopDrive();
  if(added)state[collection].splice(index,count);
  else if(removed)state[collection].splice(index,0,previous);
  else state[collection][index]=previous;
  if(collection==='cities')state.lines.forEach(line=>delete line.cost);
  cancelPath();updateTotals();status('Last change undone.');
}
function cancelPath(){
  state.resizeEnd=null;state.joinFirst=null;state.waypoints=[];state.down=null;state.hover=null;
  $('finish').disabled=true;
  const category=active().category;
  status(state.mode==='build'&&category==='Cities'?'Choose a size and click to place a city.':
    state.mode==='build'&&category.startsWith('Infra: ')?'Choose a facility and click to place it.':labels[state.mode]);
  repaint();
}
function finish(){
  if(!['build','roundabout'].includes(state.mode)||state.waypoints.length<2)return;
  const line=state.mode==='roundabout'?roundaboutLine(...state.waypoints):makeLine(active(),state.waypoints);
  if(!line){state.waypoints.pop();$('finish').disabled=true;status('Choose an edge farther from the center.');repaint();return;}
  const cost=price(line,state.map,state.cities);
  if(cost.length<1){state.waypoints.pop();$('finish').disabled=state.waypoints.length<2;status('Choose a different end point.');repaint();return;}
  if(!commitLine(line,cost)){state.waypoints.pop();$('finish').disabled=state.waypoints.length<2;repaint();}
}
function crossingAllowed(line){
  if(!crossesWater(line,state.map))return true;
  status('Water crossing requires a bridge. Place the bridge ends on land.');
  return false;
}
function commitLine(line,cost){
  if(!crossingAllowed(line))return false;
  if(!budgetAllows(spending()+cost.total))return false;
  const kind=line.kind;
  line.cost=cost;state.lines.push(line);record('lines',state.lines.length-1);
  cancelPath();status(kind.category==='Boundaries'?`${kind.name} boundary drawn.`:`Built ${line.roundabout?'roundabout':kind.label} · ${info(cost)}`);
  return true;
}
function connectorKind(){
  const kind=active();
  return ['Primary','Secondary','Tertiary','Quaternary'].includes(kind.category)?kind:
    {category:'Tertiary',name:'Paved road',lanes:1,rate:8,color:'#376857',label:'Paved road · 1 lane'};
}
function joinAt(p){
  if(!inside(p))return;
  const hit=nearestLine(p,18,-1,true);
  if(!hit){status('Click closer to a road or bridge.');return;}
  if(!state.joinFirst){
    state.joinFirst=hit;status('Click a different road or bridge to connect.');repaint();return;
  }
  if(hit.index===state.joinFirst.index){status('Click a different road or bridge to connect.');return;}
  const line=makeLine(connectorKind(),[state.joinFirst.point,hit.point]);
  const cost=price(line,state.map,state.cities);
  if(cost.length<1){cancelPath();status('Those roads already meet at this point.');return;}
  commitLine(line,cost);
}
function designAt(point){
  const hit=nearestLine(point,15);
  if(!hit)return;
  designIndex=hit.index;
  const line=state.lines[designIndex],kind=line.kind;
  $('logo-title').textContent=kind.category==='Boundaries'?'Boundary design':kind.category==='Bridges'?'Bridge design':'Road design';
  const saved=line.design;
  logoDraft=saved?saved.strokes.map(stroke=>({...stroke,points:stroke.points.slice()})):[];
  logoBoxes=saved?.boxes?.map(box=>({...box}))||[];
  logoPointer=null;
  logoBoxDrag=null;
  selectLogoBox(null);
  $('logo-label').value=line.name||'';
  $('logo-number').value=saved?.number||'';
  selectLogoColor(kind.color);
  $('logo-dialog').showModal();
  renderLogoPad();
}
function selectLogoColor(color){
  rgbFields.forEach((field,i)=>{field.value=String(parseInt(color.slice(1+i*2,3+i*2),16));});
  $('logo-feedback').textContent='';
}
function renderLogoPad(){
  const canvas=$('logo-preview'),context=canvas.getContext('2d');
  context.clearRect(0,0,canvas.width,canvas.height);
  paintLogo(context,logoDraft,0,0,canvas.width,4);
  paintLogoBoxes(context,logoBoxes,$('logo-label').value,0,0,canvas.width,canvas.height,true);
  $('logo-undo').disabled=!logoDraft.length;
  $('logo-clear').disabled=!logoDraft.length;
}
function paintLogoBoxes(context,boxes,name,x,y,width,height,editing=false){
  context.save();
  for(const [index,box] of boxes.entries()){
    const left=x+box.x*width,top=y+box.y*height,w=box.w*width,h=box.h*height;
    const text=box.linked?(name||(editing?'Road name':'')):box.text;
    if(!text&&!editing)continue;
    const selected=editing&&index===selectedLogoBox;
    if(editing){
      context.fillStyle='#fffaf0';context.fillRect(left,top,w,h);
      context.strokeStyle=selected?'#2879bd':'#617d71';context.lineWidth=1;context.strokeRect(left,top,w,h);
    }
    context.fillStyle='#203431';context.textAlign='center';context.textBaseline='middle';
    const fontSize=clamp(Math.min(h*.62,w/(.62*Math.max(1,text.length))),3,24);
    context.font=`700 ${fontSize}px system-ui`;
    if(text)context.fillText(text,left+w/2,top+h/2,Math.max(1,w-2));
    if(selected){context.fillStyle='#2879bd';context.fillRect(left+w-4,top+h-4,8,8);}
  }
  context.restore();
}
function selectLogoBox(index){
  selectedLogoBox=index;
  const box=logoBoxes[index],field=$('logo-box-text');
  field.value=box&&!box.linked?box.text:'';
  field.disabled=!box||box.linked;
  $('logo-remove-box').disabled=!box;
}
function addLogoBox(linked){
  const existing=linked?logoBoxes.findIndex(box=>box.linked):-1;
  if(existing>=0)selectLogoBox(existing);
  else{
    logoBoxes.push({x:.18,y:.23+.08*(logoBoxes.length%4),w:.62,h:.18,linked,text:linked?'':'Your text'});
    selectLogoBox(logoBoxes.length-1);
  }
  renderLogoPad();
  if(!linked){$('logo-box-text').focus();$('logo-box-text').select();}
}
function logoPoint(event){
  const bounds=$('logo-preview').getBoundingClientRect();
  return {x:clamp((event.clientX-bounds.left)/bounds.width,0,1),y:clamp((event.clientY-bounds.top)/bounds.height,0,1)};
}
function startLogoStroke(event){
  if(logoPointer!==null||event.button!==0)return;
  const point=logoPoint(event),pad=$('logo-preview'),bounds=pad.getBoundingClientRect();
  let index=selectedLogoBox,box=logoBoxes[index],type='move';
  if(box&&Math.abs(point.x-box.x-box.w)*bounds.width<=10&&Math.abs(point.y-box.y-box.h)*bounds.height<=10)type='size';
  else index=logoBoxes.findLastIndex(b=>point.x>=b.x&&point.x<=b.x+b.w&&point.y>=b.y&&point.y<=b.y+b.h);
  if(index!==null&&index>=0){
    event.preventDefault();
    selectLogoBox(index);
    logoPointer=event.pointerId;pad.setPointerCapture(logoPointer);
    logoBoxDrag={type,point,original:{...logoBoxes[index]}};
    renderLogoPad();return;
  }
  selectLogoBox(null);
  const rgb=rgbFields.map(field=>field.value.trim()===''?NaN:Number(field.value));
  if(rgb.some(value=>!Number.isInteger(value)||value<0||value>255)){
    $('logo-feedback').textContent='Enter whole RGB values from 0 to 255.';
    return;
  }
  event.preventDefault();
  $('logo-feedback').textContent='';
  logoPointer=event.pointerId;
  $('logo-preview').setPointerCapture(logoPointer);
  const color='#'+rgb.map(value=>value.toString(16).padStart(2,'0')).join('');
  logoDraft.push({color,points:[point]});
  renderLogoPad();
}
function extendLogoStroke(event){
  if(event.pointerId!==logoPointer)return;
  const p=logoPoint(event);
  if(logoBoxDrag){
    const {type,point,original}=logoBoxDrag,box=logoBoxes[selectedLogoBox],dx=p.x-point.x,dy=p.y-point.y;
    if(type==='size'){
      box.w=clamp(original.w+dx,.12,1-box.x);box.h=clamp(original.h+dy,.07,1-box.y);
    }else{
      box.x=clamp(original.x+dx,0,1-box.w);box.y=clamp(original.y+dy,0,1-box.h);
    }
    renderLogoPad();return;
  }
  const points=logoDraft.at(-1).points;
  if(distance(p,points.at(-1))>=.002){points.push(p);renderLogoPad();}
}
function endLogoStroke(event){
  if(event.pointerId===logoPointer){
    if(event.type==='pointerup')extendLogoStroke(event);
    logoPointer=null;logoBoxDrag=null;
  }
}
function saveLogo(){
  const number=$('logo-number').value.trim();
  if(number.length>12){
    $('logo-feedback').textContent='Use up to 12 characters for the road number.';
    return;
  }
  const label=$('logo-label').value.trim();
  if(label.length>60){
    $('logo-feedback').textContent='Use up to 60 characters for the map label.';
    return;
  }
  const line=state.lines[designIndex];
  if(!line)return;
  const design=logoDraft.length||number||logoBoxes.length?{strokes:logoDraft,number,boxes:logoBoxes}:undefined;
  state.lines[designIndex]={...line,name:label,design};
  record('lines',designIndex,line);
  $('logo-dialog').close();
  if(state.mode==='design')setMode('design');
  status('Map item design updated.');repaint();
}
function placeRoundabout(p){
  if(!inside(p))return;
  if(state.waypoints.length){
    state.waypoints.push(roundaboutEdge(p));
    finish();
  }else{
    state.waypoints.push(world(p));
    status('Click the edge to set the roundabout radius.');
  }
  repaint();
}
function place(p,waypoint){
  if(!inside(p))return;
  const kind=active();
  if(kind.category==='Cities'){
    const city={...world(p),radius:kind.radius};
    if(addCities([city]))status(`${kind.name} city placed.`);
    return;
  }
  if(kind.category.startsWith('Infra: ')){
    const point=world(p);
    if(kind.name==='Dam'&&![0,9].includes(terrainAt(state.map,point))){status('Place dams on water.');return;}
    state.facilities.push({...point,name:kind.name,color:kind.color});
    record('facilities',state.facilities.length-1);status(`Placed ${kind.name.toLowerCase()}.`);
    return;
  }
  state.waypoints.push(drawPoint(p));
  $('finish').disabled=state.waypoints.length<2;
  if(state.waypoints.length>1&&!waypoint)finish();
  else status('Click the end point to finish. Shift-click adds a waypoint.');
  repaint();
}
function addCities(batch){
  if(budgets.cap!==null&&!budgetAllows(projectedSpending([...state.cities,...batch])))return false;
  const index=state.cities.length;
  state.cities.push(...batch);
  record('cities',index);
  state.history.at(-1).count=batch.length;
  return true;
}
function generateCities(){
  const rng=seeded(citySeed+':settlements'),batch=[],radii=[18,9,6,6,9,6];
  for(let attempt=0;attempt<800&&batch.length<18;attempt++){
    const point={x:rng(100,W-100),y:rng(100,H-100)};
    if([0,1,7,8,9].includes(terrainAt(state.map,point)))continue;
    if(state.cities.some(city=>distance(city,point)<280)||batch.some(city=>distance(city,point)<280))continue;
    batch.push({...point,radius:radii[batch.length%radii.length]});
  }
  if(!batch.length)status('No room for more generated cities.');
  else if(addCities(batch))status(`Placed ${batch.length} cities. Undo removes the whole batch.`);
}
function setMode(mode){
  stopDrive();
  if($('vehicle').value==='Construction crew'&&mode!=='repair-road')$('vehicle').value='Hatchback';
  state.mode=state.mode===mode?'build':mode;
  for(const name of ['edit','delete','pan','drive'])$(name).setAttribute('aria-pressed',state.mode===name);
  $('resize-road').setAttribute('aria-pressed',state.mode==='resize');
  for(const name of ['bomb','repair-road'])$(name==='bomb'?'bomb-road':name).setAttribute('aria-pressed',state.mode===name);
  $('paint-map').setAttribute('aria-pressed',state.mode==='paint');
  $('lane-width-tool').setAttribute('aria-pressed',state.mode==='lane-width');
  $('rail-build')?.setAttribute('aria-pressed',state.mode==='rail');
  $('logo-editor').setAttribute('aria-pressed',state.mode==='design');
  for(const name of ['name','roundabout','join'])$(name).checked=state.mode===name;
  canvas.style.cursor={build:'crosshair',edit:'move',resize:'crosshair',delete:'crosshair',name:'crosshair',design:'crosshair',roundabout:'crosshair',join:'crosshair',pan:'grab',drive:'crosshair',paint:'crosshair',unit:'crosshair',zone:'crosshair',sign:'crosshair',bomb:'crosshair','repair-road':'crosshair','lane-width':'crosshair',rail:'crosshair'}[state.mode];
  cancelPath();
}
function stopDrive(){window.V3?.exit40?.();if(document.body.classList.contains('wide39'))$('expand39').click();
  window.cedarView?.reset();
  window.cedarFleet?.reset();
  guests.clear();
  if(partner)endDuo();
  if(state.driveFrame!==null)cancelAnimationFrame(state.driveFrame);
  state.drive=null;state.driveFrame=null;state.driveKeys.clear();resetPursuit();
  $('pedals').hidden=true;
}
const trailers={"Dry van":"#b9babb","Refrigerated":"#e1f0ed","Flatbed":"#9b795d","Tanker":"#91aab7","Lowboy":"#c58c59"};
const vehicles={'Anti-aircraft gun truck':[.57,.76,103,150,'#627364'],'Mortar carrier':[.68,.81,105,155,'#928570'],
  "18-wheeler":[.48,.54,86,129,"#58758c"],
  Hatchback:[1,1,62,100,'#ebae54'],
  'Sports car':[1.32,1.15,56,92,'#d85c57'],
  Pickup:[.79,.80,72,112,'#82a8a0'],
  'Delivery van':[.65,.68,65,105,'#d2d6da'],
  "Compact sedan":[0.97,0.94,65,103,"#8ba4c1"],
  "Station wagon":[0.91,0.88,68,107,"#a08069"],
  "Minivan":[0.76,0.77,69,108,"#a28db2"],
  "Crossover":[0.88,0.86,70,110,"#97a577"],
  "SUV":[0.83,0.78,75,114,"#566f91"],
  "Muscle car":[1.2,0.88,61,98,"#ab4c36"],
  "Hot hatch":[1.13,1.13,60,97,"#df9250"],
  "Rally car":[1.18,1.24,63,101,"#7e69b1"],
  "Supercar":[1.46,1.1,53,90,"#d8ac38"],
  "Electric coupe":[1.41,1.04,60,98,"#81c1bd"],
  "Off-road 4×4":[0.86,1.02,77,118,"#667b48"],
  "Box truck":[0.48,0.55,83,126,"#bdb8a6"],
  "Tow truck":[0.6,0.65,81,124,"#c18c36"],
  "Flatbed truck":[0.51,0.58,82,125,"#84675c"],
  "City bus":[0.43,0.49,86,129,"#466aa2"],
  "Tractor unit":[0.45,0.52,90,132,"#756e83"],
  "Recon buggy":[1.25,1.25,72,108,"#7d925c"],
  "Military 4×4":[.94,1.12,88,140,"#637950"],
  "Armored assault truck":[.78,.88,99,145,"#8a8c56"],
  "Light tank":[.72,.87,105,153,"#718765"],
  "Heavy tank":[.38,.56,140,190,"#45543d"],
  "Self-propelled artillery":[.43,.55,120,171,"#797b61"],
  "Missile carrier":[.49,.63,107,156,"#777b51"],
  "Armored carrier":[.74,.9,104,150,"#7b8159"],
  "Main battle tank":[.53,.65,125,170,"#586748"],
  "Rocket launcher truck":[.62,.75,92,142,"#75785f"],
  "Motorcycle":[1.22,1.32,39,65,"#bb4a4d"],
  "Scooter":[0.73,1.25,31,57,"#76aec6"],
  "Convertible":[1.16,1.08,58,96,"#2e6fb5"],"Hypercar":[1.6,1.14,50,88,"#7cc832"],"Track racer":[1.75,1.4,46,82,"#d92b2b"],
  "Hybrid sedan":[0.95,0.95,64,102,"#c9d1d6"],"Taxi":[0.94,0.93,66,104,"#f2c230"],"Limousine":[0.7,0.68,70,110,"#1b1b1b"],"Camper van":[0.55,0.6,78,118,"#e8e2cf"],
  "Ambulance":[0.72,0.74,70,110,"#f4f4f0"],"Fire engine":[0.42,0.48,88,130,"#c8282e"],"Garbage truck":[0.4,0.46,90,132,"#3f7a4a"],"Cement mixer":[0.38,0.45,92,134,"#e0e0d8"],
  "School bus":[0.42,0.48,86,129,"#f2b81f"],"Police interceptor":[1.25,1.08,60,98,"#1f2b3a"],"Sport bike":[1.5,1.35,36,62,"#2c55c9"],"Quad bike":[0.9,1.1,45,70,"#c77d2a"]
};
let vehicleLocked=false,speedTax=0;
$('vehicle').onchange=()=>{
  for(const id of ['trailer-type','trailer-length','trailer-count'])$(id).hidden=$('vehicle').value!=='18-wheeler';
  if(state.drive)stopDrive();
  if($('vehicle').value==='Construction crew'){
    if(state.mode!=='repair-road')setMode('repair-road');
    status('Click a worn or damaged road to place a crew. Flaggers will direct traffic.');
    return;
  }
  if(state.mode==='repair-road')setMode('drive');
  vehicleLocked=false;status($('vehicle').value+' selected. Click the map to start driving.');repaint();
};
function selectDriveRoad(point){
  if(window.V3&&V3.isAircraft($('vehicle').value)){V3.startFlight(point);return;}
  if(vehicleLocked){status('Choose another vehicle before driving.');return;}
  speedTax=0;
  laneSlot=0;laneOffset=null;laneKey=null;impactUntil=0;damage=0;signalUntil=0;signalSide=0;
  tickets=0;ticketAt=0;stoppedSign=null;
  const hit=nearestLine(point,13,-1,true);
  if(!inside(point)){status('Click inside the map.');return;}
  const freePoint=world(point);
  if(!hit&&$('road-lock').checked){status('Turn Road lock off to start off-road.');return;}
  stopDrive();
  if(hit)attachDriveRoad(hit,0,null);
  else state.drive={line:null,free:{point:freePoint,angle:0},speed:0,time:null,water:0,needsLock:true};
  $('pedals').hidden=false;$('focusGame').hidden=false;
  $('fire-weapon').hidden=!militaryVehicles[$('vehicle').value];
  if(view.zoom<8)zoom(8/view.zoom);
  state.drive.free=carPose(state.drive);state.drive.laneShift=0;state.drive.tow=null;state.drive.towKey=false;state.drive.trailerCount=$('vehicle').value==='18-wheeler'?Number($('trailer-count').value):0;
  if(hosting)roomZoom=view.zoom;
  if($('duo').checked)spawnPartner();
  if(document.body.classList.contains('wide39'))$('expand39').click();window.focus39?.(true);tickDrive(performance.now());
}
function attachDriveRoad(hit,speed,time,heading=null,water=0){
  const line=state.lines[hit.index],points=line.points;
  const distances=roadDistances(line);
  const a=points[hit.segment],b=points[hit.segment+1],angle=Math.atan2(b.y-a.y,b.x-a.x);
  const direction=heading!==null&&Math.cos(heading-angle)<0?-1:1;
  state.drive={line,points,distances,position:distances[hit.segment]+distance(a,hit.point),
               speed,direction,segment:hit.segment,time,water};
}
const driveDistances=new WeakMap();
function roadDistances(line){
  if(!driveDistances.has(line)){
    const distances=[0];
    for(let i=1;i<line.points.length;i++)distances.push(distances.at(-1)+distance(line.points[i-1],line.points[i]));
    driveDistances.set(line,distances);
  }
  return driveDistances.get(line);
}
function carPose(drive){
  if(drive.free)return drive.free;
  return lanePose(roadPose(drive,drive.position),drive.line.kind.lanes,laneOffset??laneTarget(drive.line.kind.lanes,0,drive.line.kind));
}
let laneSlot=0,laneOffset=null,laneKey=null,impactUntil=0,damage=0,signalUntil=0,signalSide=0;
function laneTarget(lanes,slot,kind){
  return lanes<=1?0:(lanes/2-.5-clamp(slot,0,lanes-1))*laneWidth(kind);
}
function lanePose(pose,lanes,offset){
  if(lanes<=1)return pose;
  const {point,angle}=pose;
  return {point:{x:point.x-Math.sin(angle)*offset/scale(),y:point.y+Math.cos(angle)*offset/scale()},angle};
}
function adaptiveLimit(line,posted=null){
  const defaults={Primary:65,Secondary:50,Tertiary:35,Quaternary:25,Bridges:45};
  const dry=posted??defaults[line?.kind.category]??25;
  return Math.max(5,Math.floor(dry*({Rain:.8,Snow:.6}[weather]??1)));
}
function groundGrip(point){
  return ({Grassland:.68,Forest:.48,Farmland:.55,Hills:.55,Mountains:.38,'High mountains':.32,Wetland:.36,Desert:.50})[TERRAIN_NAMES[terrainAt(state.map,point)]]??.65;
}
function roadPose(drive,position){
  const {points,distances}=drive;
  let low=0,high=points.length-2;
  while(low<high){
    const mid=Math.ceil((low+high)/2);
    if(distances[mid]<=position)low=mid;else high=mid-1;
  }
  const i=low;
  const a=points[i],b=points[i+1],span=distances[i+1]-distances[i];
  const point=interpolate(a,b,span?(position-distances[i])/span:0);
  const angle=Math.atan2(b.y-a.y,b.x-a.x)+(drive.direction<0?Math.PI:0);
  return {point,angle};
}
function nextDrivableRoad(line,point,heading){
  let best=null;
  for(const candidate of state.lines){
    if(candidate===line||candidate.kind.category==='Boundaries')continue;
    const {points}=candidate;
    for(let i=0;i<points.length-1;i++){
      const a=points[i],b=points[i+1];
      if(point.x<Math.min(a.x,b.x)-1.5||point.x>Math.max(a.x,b.x)+1.5||
         point.y<Math.min(a.y,b.y)-1.5||point.y>Math.max(a.y,b.y)+1.5)continue;
      const span=distance(a,b);
      if(!span)continue;
      const join=project(point,a,b);
      if(join.distance>1.5)continue;
      const distances=roadDistances(candidate),position=distances[i]+distance(a,join.point);
      for(const direction of [1,-1]){
        if((direction>0?distances.at(-1)-position:position)<.1)continue;
        const angle=Math.atan2(b.y-a.y,b.x-a.x)+(direction<0?Math.PI:0),turn=turnAngle(heading,angle);
        if(turn>Math.PI*.72)continue;
        const score=turn+join.distance*.12;
        if(!best||score<best.score)best={score,line:candidate,points,distances,position,direction,turn};
      }
    }
  }
  return best;
}
function roadTurn(car,endpoint,steer){
  const {line,points,distances}=car,start=car.position;
  const low=Math.min(start,endpoint),high=Math.max(start,endpoint);
  if(high-low<1e-8)return null;
  let best=null;
  for(let i=0;i<points.length-1&&distances[i]<=high;i++){
    if(distances[i+1]<low)continue;
    const a=points[i],b=points[i+1],dx=b.x-a.x,dy=b.y-a.y;
    const span=distances[i+1]-distances[i];
    const heading=Math.atan2(dy,dx)+(car.direction<0?Math.PI:0);
    for(const other of state.lines){
      if(other===line||other.kind.category==='Boundaries')continue;
      const branch=other.points,along=roadDistances(other),length=along.at(-1);
      for(let j=0;j<branch.length-1;j++){
        const c=branch[j],e=branch[j+1],vx=e.x-c.x,vy=e.y-c.y,cross=dx*vy-dy*vx;
        if(Math.abs(cross)<1e-8)continue;
        const t=((c.x-a.x)*vy-(c.y-a.y)*vx)/cross,u=((c.x-a.x)*dy-(c.y-a.y)*dx)/cross;
        const position=distances[i]+t*span;
        if(t < -1e-8||t>1+1e-8||u < -1e-8||u>1+1e-8||position<low-1e-8||position>high+1e-8)continue;
        const entry=along[j]+clamp(u,0,1)*Math.hypot(vx,vy);
        if((line.kind.category==='Bridges'||other.kind.category==='Bridges')&&
           Math.min(position,distances.at(-1)-position,entry,length-entry)>1.5)continue;
        for(const direction of [1,-1]){
          if((direction>0?length-entry:entry)<.1)continue;
          const angle=Math.atan2(vy,vx)+(direction<0?Math.PI:0)-heading;
          const signed=Math.atan2(Math.sin(angle),Math.cos(angle)),turn=Math.abs(signed);
          if(signed*steer<=.15||turn>=Math.PI*.85)continue;
          const gap=Math.abs(position-start),choice=Math.abs(turn-Math.PI/2);
          if(!best||gap<best.gap||(gap===best.gap&&choice<best.choice)){
            best={line:other,points:branch,distances:along,position:entry,direction,turn,gap,choice};
          }
        }
      }
    }
  }
  return best;
}
function drawCar(drive){
  const pose=carPose(drive),p=screen(pose.point);
  for(const trailer of drive.trailers??[]){
    ctx.save();ctx.translate(trailer.front.x,trailer.front.y);ctx.rotate(trailer.angle);
    drawDeck(trailer.length,trailers[$('trailer-type').value]);ctx.restore();
  }
  ctx.save();ctx.translate(p.x,p.y);ctx.rotate(pose.angle);ctx.scale(laneWidth()/18,laneWidth()/18);
  const name=drive.model??$('vehicle').value,now=performance.now();
  let length=10,width=6;
  if(['Motorcycle','Scooter','Sport bike'].includes(name)){length=7;width=2.8;}
  else if(name==='Quad bike'){length=6.5;width=4;}
  else if(['City bus','School bus','Fire engine','Garbage truck','Cement mixer','Delivery van','Box truck','Flatbed truck'].includes(name)){length=['City bus','School bus','Fire engine'].includes(name)?17:13;width=7;}
  else if(['Limousine'].includes(name)){length=15;width=6.2;}
  else if(['Ambulance','Camper van'].includes(name)){length=13;width=6.8;}
  else if(['Sports car','Supercar','Electric coupe','Convertible','Hypercar','Track racer'].includes(name)){length=11;width=6.5;}
  else if(['18-wheeler','Tractor unit','Tow truck'].includes(name)){length=12;width=7;}
  else if(militaryVehicles[name]){const heavy=/tank|artillery|carrier|launcher/i.test(name);length=heavy?15:11;width=heavy?9:7;}
  path(ctx,[{x:-length,y:-width},{x:length-4,y:-width},{x:length,y:-width*.7},{x:length,y:width*.7},{x:length-4,y:width},{x:-length,y:width}]);
  ctx.closePath();ctx.save();ctx.shadowColor='#061f2e88';ctx.shadowOffsetY=2;ctx.shadowBlur=3;
  ctx.fillStyle=drive.fleet?['#47beb4','#65abe5','#e69259','#e7d797'][drive.id%4]:drive===state.drive&&name==='Hatchback'?'#ffbd49':vehicles[name]?.[4]||vehicles.Hatchback[4];ctx.fill();ctx.restore();
  ctx.strokeStyle='#203431';ctx.lineWidth=2;ctx.stroke();
  const cab=Math.min(4,width*.7);
  ctx.fillStyle='#294953';ctx.fillRect(2,-cab,4,2*cab);
  const cargo={'Pickup':'#725846','Tow truck':'#333d40','Flatbed truck':'#536065',
    'Box truck':'#e5e0cf','City bus':'#acc6cd','18-wheeler':'#535e65','Tractor unit':'#535e65',
    'School bus':'#e0a915','Fire engine':'#9da3a6','Garbage truck':'#2f5f3a','Cement mixer':'#b9b9b0','Ambulance':'#ffffff','Camper van':'#d8cfb6','Convertible':'#3d2b22'};
  if(name==='Taxi'){ctx.fillStyle='#222';ctx.fillRect(-3,-1.5,4,3);}
  if(name==='Ambulance'||name==='Police interceptor'){ctx.fillStyle=Math.floor(now/250)%2?'#ff2b2b':'#2b6bff';ctx.fillRect(-1,-width*.6,3,width*1.2);}
  if(cargo[name]){
    ctx.fillStyle=cargo[name];ctx.fillRect(-length+2,-width*.74,length-2,width*1.48);
  }
  if(militaryVehicles[name]){
    ctx.fillStyle='#333f31';
    if(/tank|artillery/i.test(name)){ctx.fillRect(-length,-width,2*length,3);ctx.fillRect(-length,width-3,2*length,3);}
    // The whole turret (or launcher rack) swivels on its ring; only the tracks stay with the hull.
    const rack=/launcher|missile/i.test(name),pivot=rack?-length/2+1:-1;
    const swivel=drive===state.drive&&window.V3?V3.updateTurret(drive,now)-pose.angle:(drive.swivel||0);
    ctx.save();ctx.translate(pivot,0);ctx.rotate(swivel);ctx.translate(-pivot,0);
    if(rack){ctx.fillStyle='#333f31';ctx.fillRect(-length+1,-width+2,length,2*width-4);ctx.fillStyle='#263727';for(let i=-2;i<=2;i++)ctx.fillRect(-length+3,i*2,10,1);}
    else{const big=/tank|artillery/i.test(name);circle({x:-1,y:0},big?6:4,'#91a17b','#394938');ctx.fillStyle='#28382b';ctx.fillRect(-1,-1.6,big?length+6:length+1,3.2);ctx.fillStyle='#394938';ctx.fillRect(-4,-1,2,2);}
    ctx.restore();
  }
  if(name==='Tow truck'){
    ctx.fillStyle='#f5cb65';ctx.fillRect(-length+2,-1,length-2,2);
  }
  if(width>4&&!cargo[name]&&!militaryVehicles[name]){
    ctx.fillStyle='#162f40';ctx.fillRect(-6,-width*.68,3,width*1.36);
    ctx.fillStyle='#b5e6ec';ctx.fillRect(3,-width*.55,1,width*.95);
    ctx.fillStyle='#ffffff62';ctx.fillRect(-2,-width*.67,3,1);
    for(const side of [-1,1]){ctx.fillStyle='#182b35';ctx.fillRect(-7,side*width-1,4,2);ctx.fillRect(4,side*width-1,4,2)}
  }
  vehicleTrim(length,width,drive.braking);
  if(drive===state.drive&&now<signalUntil&&Math.floor(now/200)%2===0)circle({x:8,y:signalSide*6},2,'#ff9c24');
  ctx.restore();
}
$('police-enabled').onchange=()=>{
  if(!$('police-enabled').checked){resetPursuit();repaint();}
};
$('road-lock').onchange=()=>{
  if(state.drive){state.drive.needsLock=true;state.drive.laneShift=0;}
};
function lockDrivePose(drive,hit,travel,dt,now,steer=0){
  if(!$('road-lock').checked)return null;
  if(drive.needsLock){
    if(!hit)return null;
    const line=state.lines[hit.index],points=line.points,distances=roadDistances(line);
    const a=points[hit.segment],b=points[hit.segment+1];
    const heading=Math.atan2(b.y-a.y,b.x-a.x);
    Object.assign(drive,{line,points,distances,position:distances[hit.segment]+distance(a,hit.point),
      direction:Math.cos(drive.free.angle-heading)>=0?1:-1,needsLock:false});
  }
  drive.lockedPath=true;drive.atDeadEnd=false;
  const direction=travel>=0?1:-1;
  drive.direction*=direction;
  if(travel)advanceTraffic(drive,Math.abs(travel),now,steer);
  drive.direction*=direction;
  const lanes=drive.line.kind.lanes,target=laneTarget(lanes,laneSlot,drive.line.kind);
  laneOffset=laneOffset===null?target:laneOffset+(target-laneOffset)*Math.min(1,dt*8);
  return lanePose(roadPose(drive,drive.position),lanes,Math.min(laneOffset,laneTarget(lanes,0,drive.line.kind)));
}
const peaceful=()=>$('peaceful').checked;
function applyPeace(){
  for(const id of ['bomb-road','unit-battle','fire-weapon'])$(id).disabled=peaceful();
  if(peaceful()){
    shots=[];
    state.driveKeys.delete('f');
    if(state.mode==='bomb')setMode('bomb');
  }
  repaint();
}
$('peaceful').onchange=applyPeace;
$('protect').onclick=()=>{setMode('protect');$('admin').close();};
function protectAt(p){
  const hit=nearestLine(p,18,-1,true);
  if(!hit){status('Click a road or bridge.');return;}
  const line=state.lines[hit.index];
  line.protected=!line.protected;
  status(line.protected?'Protected · click again to unlock.':'Road unlocked.');
  repaint();
}
function protectedNotice(){
  status('Protected road · unlock it in Host controls first.');
}
function adminButton(label,data){
  const button=document.createElement('button');
  button.textContent=label;
  button.onclick=()=>manageRoom(data);
  return button;
}
let lastRoster='';
async function manageRoom(data={}){
  if(location.hostname!=='127.0.0.1')return;
  try{
    const info=await roomPost('manage',JSON.stringify(data));
    $('admin-error').textContent='';
    const signature=JSON.stringify(info);
    if(signature===lastRoster)return;
    lastRoster=signature;
    $('locked').checked=info.locked;
    $('roster').replaceChildren();
    for(const p of info.players){
      const row=document.createElement('div');
      row.append('P'+p.id+' · '+p.ip,
        adminButton(p.paused?'Resume':'Pause',{action:p.paused?'resume':'pause',session:p.session}),
        adminButton('Kick',{action:'kick',session:p.session}),
        adminButton('Ban IP',{action:'ban',ip:p.ip}));
      $('roster').append(row);
    }
    if(!info.players.length)$('roster').textContent='No connected guests';
    $('bans').replaceChildren();
    for(const ip of info.bans){
      const row=document.createElement('div');
      row.append(ip,adminButton('Unban',{action:'unban',ip}));
      $('bans').append(row);
    }
  }catch(error){$('admin-error').textContent=error.message;}
}
$('admin-open').onclick=()=>{
  $('online-options').hidden=location.hostname!=='127.0.0.1';
  $('locked').disabled=!hosting;
  $('admin').showModal();
  manageRoom();
};
$('admin').onclose=()=>canvas.focus({preventScroll:true});
$('locked').onchange=()=>manageRoom({action:'lock',locked:$('locked').checked});
$('ban-submit').onclick=()=>manageRoom({action:'ban',ip:$('ban-ip').value.trim()});
setInterval(()=>{if($('admin').open&&hosting)manageRoom();},1500);
function trailerLocal(wreck,p){
  const dx=(p.x-wreck.x)*scale(),dy=(p.y-wreck.y)*scale();
  const c=Math.cos(wreck.angle),s=Math.sin(wreck.angle);
  return {x:dx*c+dy*s,y:dy*c-dx*s};
}
function trailerGap(wreck,p){
  const local=trailerLocal(wreck,p);
  return Math.hypot(Math.max(0,Math.abs(local.x)-wreck.deck/2),Math.max(0,Math.abs(local.y)-6));
}
// Clip each swept vehicle path against the trailer in its own coordinate frame.
function blockedByTrailer(from,to,padding=5,ignore=null){
  return state.wrecks.some((wreck,index)=>{
    if(!wreck.deck||index===ignore)return false;
    const a=trailerLocal(wreck,from),b=trailerLocal(wreck,to);
    let entry=0,exit=1;
    for(const axis of ['x','y']){
      const limit=(axis==='x'?wreck.deck/2:6)+padding;
      const delta=b[axis]-a[axis];
      if(Math.abs(delta)<1e-8){
        if(Math.abs(a[axis])>limit)return false;
        continue;
      }
      const u=(-limit-a[axis])/delta,v=(limit-a[axis])/delta;
      entry=Math.max(entry,Math.min(u,v));
      exit=Math.min(exit,Math.max(u,v));
      if(entry>exit)return false;
    }
    if(entry===0){
      const depth=p=>Math.min(wreck.deck/2+padding-Math.abs(p.x),6+padding-Math.abs(p.y));
      return depth(b)>depth(a);
    }
    return true;
  });
}
function drawDeck(length,color){
  ctx.save();
  ctx.fillStyle='#14222655';ctx.fillRect(-length+2,-4,length,13);
  ctx.fillStyle='#182328';
  for(const side of [-7,5])for(const axle of [3,8])ctx.fillRect(-length+axle,side,4,2);
  const metal=ctx.createLinearGradient(0,-6,0,6);
  metal.addColorStop(0,'#ffffff');metal.addColorStop(.22,color);metal.addColorStop(.8,color);metal.addColorStop(1,'#525b61');
  ctx.fillStyle=metal;ctx.fillRect(-length,-6,length,12);
  ctx.strokeStyle='#273238';ctx.lineWidth=1;ctx.strokeRect(-length,-6,length,12);
  ctx.fillStyle='#26333a44';
  for(let i=4;i<length-3;i+=4)ctx.fillRect(-i,-5,1,10);
  ctx.fillStyle='#f44024';ctx.fillRect(-length,-5,2,3);ctx.fillRect(-length,2,2,3);
  ctx.restore();
}
function drawWreck(wreck){
  const p=screen(wreck);
  ctx.save();ctx.translate(p.x,p.y);ctx.rotate(wreck.angle);
  if(wreck.deck){
    ctx.translate(wreck.deck/2,0);
    drawDeck(wreck.deck,trailers[wreck.style]||'#c5c4bc');
    if(Math.floor(performance.now()/450)%2){
      for(const x of [-wreck.deck,0])circle({x,y:0},2.4,'#ffae25','#7c4207');
    }
  }else{
    ctx.fillStyle='#625754';ctx.fillRect(-9,-5,18,10);vehicleTrim(9,5,false);
  }
  ctx.restore();
  if(!wreck.deck)mapLabel('×',p,'#a84f21');
}
function roadSurface(pts,width,line){
  ctx.save();
  ctx.shadowColor='#19212266';ctx.shadowOffsetY=2;ctx.shadowBlur=3;
  stroke(pts,line.protected?'#019d99':'#394344',width+4);
  ctx.restore();
  stroke(pts,'#d6d1bc',width+1);
  stroke(pts,line.kind.category==='Bridges'?'#646c75':line.kind.category==='Service access'?'#7d6b52':'#484f53',width-1);
  stroke(pts,line.kind.color+'33',width-2);
  const lane=laneWidth(line.kind);
  if(lane<8)return;
  for(let i=1;i<pts.length;i++){
    const a=pts[i-1],b=pts[i],len=distance(a,b);
    if(len<2)continue;
    ctx.save();ctx.translate(a.x,a.y);ctx.rotate(Math.atan2(b.y-a.y,b.x-a.x));
    if(width>12){
      const roadLight=ctx.createLinearGradient(0,-width/2,0,width/2);
      roadLight.addColorStop(0,'#a8bfd530');roadLight.addColorStop(.42,'#67859b15');roadLight.addColorStop(1,'#101c304d');
      ctx.fillStyle=roadLight;ctx.fillRect(0,1-width/2,len,width-2);
      for(const side of [-1,1]){
        ctx.fillStyle='#e3e6d4bf';ctx.fillRect(0,side*(width*.5-2.5),len,1);
        if(line.kind.category==='Bridges'){
          ctx.fillStyle='#ffcf74';ctx.fillRect(0,side*(width*.5+2)-1,len,2);
          for(let t=4;t<len;t+=Math.max(15,len/80)){ctx.fillStyle='#314358';ctx.fillRect(t,side*(width*.5+2)-2,3,5)}
        }
      }
    }
    ctx.fillStyle='#111b201b';
    for(let j=0;j<line.kind.lanes;j++){
      const center=(j+.5-line.kind.lanes/2)*lane;
      for(const side of [-1,1])ctx.fillRect(0,center+side*lane*.23-1,len,2);
    }
    ctx.restore();
  }
}
function partnerTow(car){
  if(car.model!=='Tow truck'||car.paused||car.respawn||(car.id&&!$('guest-towing').checked)){
    car.load=null;
    car.towRequest=false;
    return;
  }
  const {point,angle}=car.free;
  if(car.load&&!state.wrecks.includes(car.load))car.load=null;
  if(car.towRequest&&Math.abs(car.speed)<45){
    if(car.load){
      const hook={tow:state.wrecks.indexOf(car.load)};
      dropTow(hook,point,angle);
      if(hook.tow==null)car.load=null;
    }else{
      let best=25;
      for(const [index,wreck] of state.wrecks.entries()){
        if(!wreck.deck||state.drive?.tow===index||claimedLoad(wreck))continue;
        const gap=trailerGap(wreck,point);
        if(gap<best){car.load=wreck;best=gap;}
      }
    }
  }
  car.towRequest=false;
  if(car.load){
    const span=(16+car.load.deck/2)/scale();
    Object.assign(car.load,worldPoint(point.x-span*Math.cos(angle),point.y-span*Math.sin(angle)),{angle});
  }
}
function claimedLoad(wreck){
  if(partner?.load===wreck)return true;
  for(const car of guests.values())if(car.load===wreck)return true;
  return false;
}
function terrainDetail(){
 const step=CELL*scale();if(step<9)return;
 const left=Math.max(0,Math.floor(-view.x/step)),top=Math.max(0,Math.floor(-view.y/step));
 const right=Math.min(COLS,Math.ceil((view.w-view.x)/step)),bottom=Math.min(ROWS,Math.ceil((view.h-view.y)/step));
 const tile=(x,y)=>state.map?.paint?.[y*COLS+x]??state.map?.cells?.[y*COLS+x]??2;
 const aqua=(x,y)=>[0,9].includes(tile(x,y)),phase=performance.now()/1250;
 ctx.save();
 if(!state.texture&&state.map){ctx.fillStyle='#c6d9ab';ctx.fillRect(view.x,view.y,W*scale(),H*scale())}
 for(let y=top;y<bottom;y++)for(let x=left;x<right;x++){
 const id=y*COLS+x,k=tile(x,y),a=view.x+x*step,b=view.y+y*step;
 let seed=(Math.imul(id+19,2654435761)>>>0);
 const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
 if(k===0||k===9){
 ctx.fillStyle=k===9?'#3595a6':'#387e9c';ctx.fillRect(a,b,step+.6,step+.6);
 ctx.fillStyle='rgba(10,69,108,'+(rand()*.12)+')';ctx.fillRect(a,b,step,step);
 for(const [dx,dy] of [[1,0],[-1,0],[0,1],[0,-1]]){
 if(aqua(x+dx,y+dy))continue;
 const edge=Math.min(9,step*.18);
 for(const [size,color] of [[edge,'#79cebe'],[edge*.32,'#f2e5b5']]){
 ctx.fillStyle=color;ctx.fillRect(a+(dx>0?step-size:0),b+(dy>0?step-size:0),dx?size:step+.5,dy?size:step+.5)
 }}
 if(step>17){ctx.fillStyle='#daf6ee88';for(let i=0;i<3;i++)ctx.fillRect(a+step*(.06+.62*rand())+Math.sin(phase+id+i)*2,b+step*rand(),step*(.07+rand()*.18),1.25)}
 continue
 }
 if(k===3){ctx.fillStyle='#cdba77';ctx.fillRect(a,b,step+.4,step+.4);ctx.fillStyle='#a38b5488';for(let j=1;j<8;j++)ctx.fillRect(a+1,b+j*step/8,step-2,1.5)}
 if(k===4&&!state.texture){ctx.fillStyle='#689361';ctx.fillRect(a,b,step+.5,step+.5)}
 if(k===2||k===4){
 if(step>20){
 ctx.fillStyle='#72974d27';
 for(let i=0;i<3;i++)ctx.fillRect(a+rand()*step,b+rand()*step,1+step*.05,1.6);
 }
 const cluster=k===4?(step>22?4:1):rand()<.14?1:0;
 for(let i=0;i<cluster;i++){
 const px=a+step*(.12+rand()*.76),py=b+step*(.12+rand()*.76),r=Math.min(15,step*(.11+.14*rand()));
 ctx.fillStyle='#20483944';ctx.beginPath();ctx.ellipse(px+r*.42,py+r*.56,r*1.15,r*.82,.45,0,Math.PI*2);ctx.fill();
 circle({x:px,y:py},r,'#265d49');
 circle({x:px-r*.14,y:py-r*.22},r*.82,rand()>.5?'#43885b':'#519369');
 if(step>20)circle({x:px-r*.35,y:py-r*.4},r*.46,'#95bd6f')
 }}
 if(k===6||k===7||k===8){
 path(ctx,[{x:a,y:b+step},{x:a+step*.47,y:b+step*.17},{x:a+step,y:b+step}]);ctx.fillStyle='#fdf4d350';ctx.fill();
 path(ctx,[{x:a+step*.47,y:b+step*.17},{x:a+step,y:b+step},{x:a+step*.47,y:b+step}]);ctx.fillStyle='#3a364339';ctx.fill()
 }
 }
 ctx.restore()
}
const guests=new Map();
let hosting=false,roomZoom=1,occupied=0;
const broadcast=document.createElement('canvas');
const hostButton=$('host-room');
async function roomPost(path,body){
  const response=await fetch('/'+path,{method:'POST',headers:{'X-Room':location.pathname.slice(1)},body});
  const result=await response.json();
  if(!response.ok)throw Error(result.error||'Room unavailable');
  return result;
}
hostButton.onclick=async()=>{
  if(location.hostname!=='127.0.0.1'){
    status('Open cedarmille.py to host a Wi-Fi room. Guests use the address shown there.');
    return;
  }
  hostButton.disabled=true;
  try{
    if(hosting){
      await roomPost('stop','');
      hosting=false;guests.clear();occupied=0;
      view.zoom=roomZoom;
      $('room-info').hidden=true;
      $('duo').disabled=false;
      hostButton.textContent='Host Wi-Fi';
      repaint();
    }else{
      const room=await roomPost('start',partner||$('duo').checked?'2':'1');
      hosting=true;roomZoom=view.zoom;
      $('duo').disabled=true;
      $('room-info').hidden=false;
      $('room-address').textContent=room.url+'   ·   Code '+room.code;
      hostButton.textContent='Close room';
      syncRoom();
    }
    canvas.focus({preventScroll:true});
  }catch(error){status(error.message);}
  finally{hostButton.disabled=false;}
};
async function syncRoom(){
  if(!hosting)return;
  try{
    let frame='';
    if(occupied){
      const ratio=Math.min(1,1152/canvas.width);
      if(broadcast.width!==Math.round(canvas.width*ratio)||broadcast.height!==Math.round(canvas.height*ratio)){
        broadcast.width=Math.round(canvas.width*ratio);
        broadcast.height=Math.round(canvas.height*ratio);
      }
      broadcast.getContext('2d').drawImage(canvas,0,0,broadcast.width,broadcast.height);
      frame=await new Promise(resolve=>broadcast.toBlob(resolve,'image/jpeg',.77));
    }
    if(!hosting)return;
    const people=await roomPost('sync',frame);
    if(!hosting)return;
    occupied=people.length;
    $('room-count').textContent=(occupied+1+Number($('duo').checked))+'/8 · '+(state.drive?'Driving':'Choose Drive and click the map');
    for(const id of guests.keys())if(!people.some(p=>p.id===id))guests.delete(id);
    if(hosting)for(const person of people){
      const current=guests.get(person.id);
      const old=current?.session===person.session?current:null;
      const car=(!old||($('guest-reset').checked&&old.reset!==person.reset))?newGuest(person.id):old;
      if(old&&old.turn!==person.turn){car.free.angle+=Math.PI;car.speed=0;}
      car.session=person.session;
      car.paused=person.paused;
      car.turn=person.turn;car.reset=person.reset;
      car.keys=new Set(person.keys);
      car.model=$('partner-model').options[person.model].value;
      car.towRequest=Boolean(old&&old.towCounter!==person.tow);
      car.towCounter=person.tow;
      guests.set(person.id,car);
    }
  }catch{
    $('room-count').textContent='Reconnecting…';
    for(const car of guests.values())car.keys.clear();
  }
  if(hosting)setTimeout(syncRoom,occupied?55:300);
}
function newGuest(id){
  const ride=V3.ride40;
  const {point,angle}=state.drive?.free||ride?.free||(V3.f?{point:V3.f,angle:V3.f.hdg}:{point:world({x:view.w/2,y:view.h/2}),angle:0});
  const offset=distanceAlong(angle+(id-1)*Math.PI/4,Math.min(350,55/scale()));
  const start=worldPoint(point.x+offset.x,point.y+offset.y);
  return {id,free:{point:ride&&!ride.train&&!V3.wet40(start)?{...point}:start,angle},speed:0,damage:0,water:0,impactUntil:0};
}
function driveGuests40(){
 if(!hosting||state.drive||!guests.size||V3.paused)return;
 for(const g of guests.values()){
 if(V3.ride40&&!V3.ride40.train){
 V3.guestBoat40(g,V3.ride40);const a=g.free;
 g.speed+=(Number(g.keys.has('ArrowUp'))*166-Number(g.keys.has('ArrowDown'))*62-g.speed)*.07;
 if(g.keys.has('k'))g.speed=0;
 a.angle+=(Number(g.keys.has('ArrowRight'))-Number(g.keys.has('ArrowLeft')))*.042;
 const p={x:a.point.x+Math.cos(a.angle)*g.speed*.033,y:a.point.y+Math.sin(a.angle)*g.speed*.033};
 if(V3.wet40(p))a.point=p;else g.speed=0
 }else movePartner(.033,performance.now(),g,g.keys)
 }
 repaint()
}
setInterval(driveGuests40,33);
function followRoom(point){
  const points=[point,...Array.from(guests.values(),car=>car.free.point)];
  if(partner)points.push(partner.free.point);
  const xs=points.map(p=>p.x),ys=points.map(p=>p.y);
  const left=Math.min(...xs),right=Math.max(...xs),top=Math.min(...ys),bottom=Math.max(...ys);
  const fit=Math.min((view.w-110)/(right-left+1),(view.h-155)/(bottom-top+1));
  view.zoom=clamp(fit/view.fit,.0625,roomZoom);
  $('zoom').textContent=Math.round(view.zoom*200)/10+'%';
  return {x:(left+right)/2,y:(top+bottom)/2};
}
let partner=null;
let soloZoom=1;
const partnerKeys=new Set();
const localKeys=partnerKeys;
function endDuo(){
  partner=null;
  partnerKeys.clear();
  view.zoom=soloZoom;
  $('zoom').textContent=Math.round(view.zoom*200)/10+'%';
  $('partner-speed').textContent='Choose Drive and click the map';
}
function spawnPartner(){
  if(!state.drive)return;
  if(!partner)soloZoom=view.zoom;
  const {point,angle}=state.drive.free;
  const gap=38/scale();
  const positions=[Math.PI/2,-Math.PI/2,Math.PI,0].map(turn=>{
    const offset=distanceAlong(angle+turn,gap);
    return worldPoint(point.x+offset.x,point.y+offset.y);
  });
  const start=positions.find(p=>distance(p,point)>gap*.8&&![0,9].includes(terrainAt(state.map,p)))??positions[0];
  partner={model:$('partner-model').value,free:{point:start,angle},speed:0,water:0,damage:0,impactUntil:0};
  partnerKeys.clear();
  canvas.focus({preventScroll:true});
}
$('duo').onchange=()=>{
  const enabled=$('duo').checked;
  $('partner-choice').hidden=$('duo-info').hidden=!enabled;
  state.driveKeys.clear();
  if(enabled){
    if(state.mode!=='drive')setMode('drive');
    spawnPartner();
  }else if(partner)endDuo();
  canvas.focus({preventScroll:true});
  repaint();
};
$('partner-model').onchange=()=>{
  if(partner)partner.model=$('partner-model').value;
  canvas.focus({preventScroll:true});
};
function movePartner(dt,now,car=partner,partnerKeys=car.keys??localKeys){
  if(car.respawn){
    if(now>=car.respawn){
      if(car===partner)spawnPartner();
      else Object.assign(car,newGuest(car.id),{respawn:0});
    }
    return;
  }
  if(car.paused){car.speed=0;return;}
  partnerTow(car);
  const {point,angle}=car.free;
  const hit=nearestLine(screen(point),laneWidth()*6,-1,true);
  const line=hit&&state.lines[hit.index];
  const road=line&&distance(point,hit.point)*scale()<=line.kind.lanes*laneWidth(line.kind)/2+2?line:null;
  const [acceleration,handling]=vehicles[car.model];
  const ground=road?wearFactor(road):Math.min(1,groundGrip(point)*(car.model==='Off-road 4×4'?1.4:1));
  const grip=roadGrip()*ground;
  const down=partnerKeys.has('ArrowDown');
  if(!down)car.holdStop=false;
  if(down&&car.speed>0)car.holdStop=true;
  car.braking=partnerKeys.has('k')||car.holdStop;
  const throttle=Number(partnerKeys.has('ArrowUp'))-Number(down);
  let speed=driveVelocity(car.speed,throttle,dt*grip*acceleration/(1+car.damage*.32));
  if(car.braking)speed=Math.sign(car.speed)*Math.max(0,Math.abs(car.speed)-2150*(.62+.38*grip)*dt);
  speed*=Math.max(0,1-(1-ground)*dt*1.6);
  const steer=Number(partnerKeys.has('ArrowRight'))-Number(partnerKeys.has('ArrowLeft'));
  const turn=steer*1.8*grip*handling*dt*clamp(speed/50,-1,1)/(1+(Math.abs(speed)/260)**1.5);
  const offset=distanceAlong(angle+turn/2,(speed+car.speed)*dt/2);
  let next=worldPoint(point.x+offset.x,point.y+offset.y);
  if(road&&roadDamage.some(site=>(site.severity===3||site.crew?.phase==='work')&&distance(next,site.point)<site.radius&&distance(next,site.point)<distance(point,site.point))){
    next=point;
    speed=0;
  }
  if(blockedByTrailer(point,next,5,car.load?state.wrecks.indexOf(car.load):null)){speed=0;next=point;}
  const affectsWorld=!car.id||$('guest-impact').checked;
  if(affectsWorld&&now>=car.impactUntil&&Math.abs(speed)>30){
    const obstacle=traffic.find(other=>other.point&&!other.crash&&project(other.point,point,next).distance<12);
    if(obstacle||state.wrecks.some(wreck=>!wreck.deck&&project(wreck,point,next).distance<14)){
      if(obstacle)crashTraffic(obstacle);
      car.damage++;
      car.impactUntil=now+650;
      speed*=.22;
    }
  }
  if(road?.kind.category!=='Bridges'&&road?.kind.name!=='Tunnel'&&[0,9].includes(terrainAt(state.map,next)))car.water+=dt;
  if(affectsWorld)wearRoad(road,distance(point,next),car.model);
  car.free={point:next,angle:angle+turn};
  car.speed=speed;
  if(car.water>=WATER_LIMIT||car.damage>=3){
    if(affectsWorld)state.wrecks.push({...next,angle:car.free.angle});
    car.respawn=now+2000;
    car.speed=0;
  }
}
function followPair(point){
  const other=partner.free.point;
  const fit=Math.min((view.w-100)/(Math.abs(point.x-other.x)+1),(view.h-150)/(Math.abs(point.y-other.y)+1));
  view.zoom=clamp(fit/view.fit,.0625,soloZoom);
  $('zoom').textContent=Math.round(view.zoom*200)/10+'%';
  $('partner-speed').textContent=partner.respawn?'P2 returning…':'P2 · '+speedLabel(partner.speed)+' · Damage '+partner.damage;
  return interpolate(point,other,.5);
}
function turnAround(){
  const drive=state.drive;
  if(!drive)return;
  drive.speed=0;
  drive.laneShift=0;
  drive.atDeadEnd=false;
  drive.junctionAt=performance.now()+350;
  const previousSlot=laneSlot;
  laneSlot=0;
  laneOffset=null;
  signalUntil=0;
  if($('road-lock').checked&&drive.line&&!drive.needsLock){
    drive.direction*=-1;
    const lanes=drive.line.kind.lanes;
    drive.free=lanePose(roadPose(drive,drive.position),lanes,laneTarget(lanes,0,drive.line.kind));
  }else{
    drive.free.angle+=Math.PI;
    if(drive.surfaceRoad)laneSlot=Math.max(0,drive.surfaceRoad.kind.lanes-1-previousSlot);
  }
  canvas.focus({preventScroll:true});
  repaint();
}
$('u-turn').onclick=turnAround;
function tickDrive(now){
  let drive=state.drive;
  if(!drive)return;
  if(window.V3?.paused){drive.time=null;state.driveFrame=requestAnimationFrame(tickDrive);return;}
  const dropHeld=state.driveKeys.has('w')&&state.driveKeys.has('Shift')&&(drive.tow!=null||drive.dropKey);
  const forward=!dropHeld&&['w','ArrowUp','forward','boost'].some(key=>state.driveKeys.has(key));
  const reverse=['s','ArrowDown','reverse'].some(key=>state.driveKeys.has(key));
  const left=['a','ArrowLeft','left'].some(key=>state.driveKeys.has(key));
  const right=['d','ArrowRight','right'].some(key=>state.driveKeys.has(key));
  const dt=clamp(drive.time===null?0:(now-drive.time)/1000,0,.1);
  const boosting=forward&&!reverse&&(state.driveKeys.has('Shift')||state.driveKeys.has('boost'));
  const throttle=now<impactUntil?0:boosting?2:Number(forward)-Number(reverse),steer=now<impactUntil?0:Number(right)-Number(left);
  const {point:previous,angle}=drive.free;
  const hit=nearestLine(screen(previous),Math.max(22,6*laneWidth()+2),-1,true);
  const candidate=hit?state.lines[hit.index]:null;
  let road=$('road-lock').checked&&!drive.needsLock?drive.line:
    candidate&&distance(screen(previous),screen(hit.point))<=Math.max(4,candidate.kind.lanes*laneWidth(candidate.kind)/2+2)?candidate:null;
  drive.surfaceRoad=road;
  const lanes=road?.kind.lanes??1,limit=Math.max(0,lanes-1);
  const key=['q','lane-left'].some(k=>state.driveKeys.has(k))?'q':['e','lane-right'].some(k=>state.driveKeys.has(k))?'e':null;
  if(key&&key!==laneKey&&now>=impactUntil){
    const requested=clamp(laneSlot+(key==='q'?1:-1),0,limit);
    if(requested!==laneSlot){
      signalSide=key==='q'?-1:1;signalUntil=now+1600;drive.laneShift=(drive.laneShift||0)+signalSide*laneWidth(road?.kind);
    }
    laneSlot=requested;
  }
  laneKey=key;laneSlot=clamp(laneSlot,0,limit);
  let [acceleration,handling]=vehicles[$('vehicle').value]||vehicles.Hatchback;
  if($('vehicle').value==='18-wheeler'){const load=Number($('trailer-length').value)/53*(drive.trailerCount??0);acceleration/=1+.35*load;handling/=1+.45*load;}
  let ground=road?wearFactor(road):groundGrip(previous);
  if(!road)ground=Math.min(1,ground*(militaryVehicles[$('vehicle').value]?.grip??({'Off-road 4×4':1.4,'Rally car':1.25,Pickup:1.15,'18-wheeler':.76,'City bus':.7,Supercar:.72,Scooter:.68}[$('vehicle').value]??1)));
  if(drive.tow!==null&&drive.tow!==undefined){acceleration*=.67;handling*=.75;}
  const grip=roadGrip()*ground;
  let speed=driveVelocity(drive.speed,throttle,dt*grip*acceleration/(1+damage*.32));
  if(!reverse)drive.holdStop=false;
  if(reverse&&drive.speed>0)drive.holdStop=true;
  drive.braking=state.driveKeys.has('brake')||drive.holdStop;
  if(drive.braking){
    const brakingForce=2150*(.62+.38*grip);
    speed=Math.sign(drive.speed)*Math.max(0,Math.abs(drive.speed)-brakingForce*dt);
  }
  speed*=Math.max(0,1-(1-ground)*dt*1.6);
  const travel=(drive.speed+speed)*.5*dt;
  const turn=steer*1.8*grip*handling*dt*Math.min(1,Math.abs(speed)/50)/(1+(Math.abs(speed)/260)**1.5)*(speed<0?-1:1);
  if($('road-lock').checked)drive.laneShift=0;
  const heading=angle+turn*.5,shift=(drive.laneShift??0)*Math.min(1,dt*7);
  drive.laneShift=(drive.laneShift??0)-shift;
  const x=previous.x+Math.cos(heading)*travel-Math.sin(heading)*shift/scale();
  const y=previous.y+Math.sin(heading)*travel+Math.cos(heading)*shift/scale();
  let point=worldPoint(x,y),newAngle=angle+turn;
  const beforeLock={line:drive.line,points:drive.points,distances:drive.distances,position:drive.position,direction:drive.direction,needsLock:drive.needsLock};
  const locked=lockDrivePose(drive,hit,travel,dt,now,steer);
  if(locked){
    ({point,angle:newAngle}=locked);
    road=drive.surfaceRoad=drive.line;
    if(drive.atDeadEnd)speed=0;
  }
  speed=playerRoadDamage(drive,previous,point,road,speed,now);
  if(speed===null)return;
  if(drive.blockedByWorks||blockedByTrailer(previous,point,5,drive.tow)){
    point=previous;speed=0;
    if(locked)Object.assign(drive,beforeLock);
  }
  if(now>=impactUntil&&Math.abs(speed)>30){
    const officer=pursuit?.officers.find(item=>!item.crash&&project(item.point,previous,point).distance<11);
    const car=traffic.find(item=>item.point&&!item.crash&&project(item.point,previous,point).distance<Math.min(12,3/scale()));
    const wreck=state.wrecks.some((item,i)=>!item.deck&&i!==drive.tow&&project(item,previous,point).distance<Math.min(14,4/scale()));
    if(car||officer||wreck||(!locked&&(x!==point.x||y!==point.y)&&Math.abs(speed)>45)){
      if(car)crashTraffic(car);
      if(officer)wreckOfficer(officer);
      speed=applyImpact(point,newAngle,speed,now);
      if(speed===null)return;
    }
  }
  speed=updateTrailers(drive,point,newAngle,speed,dt);
  drive.free={point,angle:newAngle};drive.speed=speed;drive.time=now;updateTow(drive,point,newAngle,speed);
  wearRoad(road,distance(previous,point),$('vehicle').value);
  if(state.driveKeys.has('f'))fireMilitary(drive,now);
  const lawMessage=enforceSigns(point,drive.speed,dt,now);
  if(lawMessage==='Arrested'){stopDrive();status('Arrested in the game. Click the map to start a new drive.');repaint();return;}
  const protectedCrossing=road&&(road.kind.category==='Bridges'||road.kind.name==='Tunnel');
  if(!protectedCrossing&&[0,9].includes(terrainAt(state.map,point)))drive.water+=dt;
  if(drive.water>=WATER_LIMIT-1e-8){
    leaveWreck(point,drive.free.angle,'Vehicle sank. Choose another vehicle.');return;
  }
  window.cedarFleet?.tick(dt);
  if(partner)movePartner(dt,now);
  for(const car of guests.values())movePartner(dt,now,car,car.keys);
  const focus=guests.size?followRoom(point):partner?followPair(point):point;
  view.x=view.w/2-focus.x*scale();view.y=view.h/2-focus.y*scale();boundView();
  const message=`${road?.name||road?.kind.name||'Off-road'} · ${speedLabel(drive.speed)} · Water ${Math.floor(100*drive.water/WATER_LIMIT)}% · ${weather} · ${lawMessage} · ${drive.towNotice??drive.trailerNotice??''} · Damage ${damage}${road?' · Road wear '+Math.round(roadWear(road))+'%':''} · Speed tax ${Math.round(speedTax)} mph · U turn around · Q/E lanes${militaryVehicles[$('vehicle').value]?' · F fire · loaded / reserve':''}`;
  if($('status').textContent!==message)status(message);
  repaint();
  state.driveFrame=requestAnimationFrame(tickDrive);
}
function removeAt(p){
  if(window.V3?.removeRailOrLotAt?.(p))return;
  const facility=state.facilities.findIndex(item=>distance(screen(item),p)<=12);
  const hit=nearestLine(p),city=hit?null:nearestCity(p);
  const collection=facility>=0?'facilities':hit?'lines':'cities',index=facility>=0?facility:hit?hit.index:state.cities.indexOf(city);
  if(index<0){status('Click closer to a line or city.');return;}
  if(collection==='lines'&&state.lines[index].protected)return protectedNotice();
  const [previous]=state[collection].splice(index,1);
  record(collection,index,previous);state.history.at(-1).removed=true;
  status(collection==='facilities'?'Facility removed.':collection==='cities'?'City removed.':'Line removed.');
}
function nameAt(p){
  const city=nearestCity(p),hit=city?null:nearestLine(p,13,-1,true);
  if(!city&&!hit)return;
  const collection=city?'cities':'lines',index=city?state.cities.indexOf(city):hit.index;
  const item=state[collection][index];
  const value=window.prompt('Enter a name. Leave blank to clear it.',item.name||'');
  if(value===null)return;
  const name=value.trim().slice(0,60);
  if(name===(item.name||''))return;
  state[collection][index]={...item,name};
  record(collection,index,item);
  status('Name updated. Click another road, bridge, or city to name it.');
}
function resizeAt(p){
  if(!inside(p))return;
  if(!state.resizeEnd){
    let best=14;
    for(const [index,line] of state.lines.entries()){
      const {points}=line;
      if(line.kind.category==='Boundaries'||line.roundabout||distance(points[0],points.at(-1))<1e-8)continue;
      for(const first of [true,false]){
        const gap=distance(p,screen(first?points[0]:points.at(-1)));
        if(gap<best){best=gap;state.resizeEnd={index,first};}
      }
    }
    status(state.resizeEnd?'Click farther out to extend, or click back along this road to trim.':'Click closer to the end of an open road or bridge.');
    return;
  }
  const {index,first}=state.resizeEnd,old=state.lines[index];
  if(old.protected){state.resizeEnd=null;return protectedNotice();}
  let trim,best=7,points,controls;
  for(let segment=0;segment<old.points.length-1;segment++){
    const hit=project(p,screen(old.points[segment]),screen(old.points[segment+1]));
    if(hit.distance<best){best=hit.distance;trim={segment,target:world(hit.point)};}
  }
  if(trim){
    const {segment,target}=trim;
    const retained=first?old.points.slice(segment+1):old.points.slice(0,segment+1);
    const kept=new Set(retained.map(point=>`${point.x},${point.y}`));
    const anchors=old.controls.filter(point=>kept.has(`${point.x},${point.y}`)&&distance(point,target)>1e-8);
    points=first?[target,...retained]:[...retained,target];
    controls=first?[target,...anchors]:[...anchors,target];
  }else{
    const target=roadSnap(p,index)||snap(p,false);
    points=first?[target,...old.points]:[...old.points,target];
    controls=first?[target,...old.controls]:[...old.controls,target];
  }
  points=points.filter((point,i)=>!i||distance(point,points[i-1])>1e-8);
  if(points.length===old.points.length&&points.every((point,i)=>distance(point,old.points[i])<1e-8)){
    status('Choose a different point to extend or trim the road.');return;
  }
  if(points.length<2){status('Leave at least one segment, or use Delete mode.');return;}
  if(controls.length<2)controls=[points[0],points.at(-1)];
  const next={...old,points,controls};
  const cost=price(next,state.map,state.cities);
  if(cost.length<1||!budgetAllows(spending()+cost.total-(old.cost??price(old,state.map,state.cities)).total)||!crossingAllowed(next))return;
  next.cost=cost;state.lines[index]=next;state.resizeEnd=null;
  record('lines',index,old);
  status(`Road ${trim?'trimmed':'extended'} · Click another end to resize.`);
}
function editAt(p){
  const hit=nearestLine(p);
  if(!hit)return null;
  if(state.lines[hit.index].protected){protectedNotice();return null;}
  const line=state.lines[hit.index],controls=line.controls.slice();
  let corner=controls.findIndex(point=>distance(screen(point),p)<=8);
  const closed=controls.length>2&&distance(controls[0],controls.at(-1))<.0001;
  if(corner<0){
    corner=hit.segment+1;
    if(line.points.length!==controls.length){
      let end=0;
      for(corner=1;corner<controls.length-1;corner++){
        end+=samples(controls[corner-1],controls[corner]);
        if(hit.segment<end)break;
      }
    }
    controls.splice(corner,0,hit.point);
  }
  return {index:hit.index,controls,corner,closed,next:null};
}
function reshape(edit,p){
  const line=state.lines[edit.index],controls=edit.controls.slice();
  const boundary=line.kind.category==='Boundaries',endpoint=edit.corner===0||edit.corner===controls.length-1;
  const target=(!boundary&&!edit.closed&&endpoint?roadSnap(p,edit.index):null)||snap(p,boundary,edit.index);
  controls[edit.corner]=target;
  if(edit.closed&&(edit.corner===0||edit.corner===controls.length-1))controls[0]=controls[controls.length-1]=target;
  return {...makeLine(line.kind,controls,true),name:line.name,roundabout:line.roundabout,design:line.design,wear:roadWear(line)};
}
function hoverStatus(p){
  if(state.mode==='join'&&state.joinFirst){
    const hit=nearestLine(p,18,-1,true);
    if(hit&&hit.index!==state.joinFirst.index){
      const estimate=price(makeLine(connectorKind(),[state.joinFirst.point,hit.point]),state.map,state.cities);
      status(`Click to connect · ${info(estimate)}`);
    }
    return;
  }
  if(state.mode==='roundabout'&&state.waypoints.length&&inside(p)){
    const line=roundaboutLine(state.waypoints[0],roundaboutEdge(p));
    if(line)status(`Click the edge to build · ${info(price(line,state.map,state.cities))}`);
    return;
  }
  if(state.mode!=='build'||!inside(p))return;
  const kind=active(),terrain=TERRAIN_NAMES[terrainAt(state.map,world(p))];
  if(state.waypoints.length){
    const estimate=price(makeLine(kind,[...state.waypoints,drawPoint(p)]),state.map,state.cities);
    status(kind.category==='Boundaries'?`${number(estimate.length)} px · Click to finish the boundary.`:`${terrain} · ${info(estimate)}`);
  }
}
canvas.addEventListener('pointerdown',event=>{
  if(state.down||![0,1,2].includes(event.button))return;
  const p=pointer(event),pan=event.button!==0||state.space||state.mode==='pan';
  canvas.focus({preventScroll:true});canvas.setPointerCapture(event.pointerId);
  state.down={id:event.pointerId,p,pan,x:view.x,y:view.y,edit:!pan&&state.mode==='edit'?editAt(p):null};
  if(!pan&&state.mode==='edit'){
    const facility=state.facilities.findLastIndex(item=>distance(screen(item),p)<=14);
    if(facility>=0){state.down.facility=facility;state.down.edit=null;}
  }
  if(!pan&&state.mode==='paint')paintAt(p);
  if(pan)canvas.style.cursor='grabbing';
});
canvas.addEventListener('pointermove',event=>{
  const p=pointer(event),down=state.down;
  state.hover=p;
  if(down){
    if(down.id!==event.pointerId)return;
    if(down.pan){view.x=down.x+p.x-down.p.x;view.y=down.y+p.y-down.p.y;boundView();}
    else if(state.mode==='paint')paintAt(p);
    else if(down.edit&&distance(p,down.p)>=3){
      down.edit.next=reshape(down.edit,p);
      const cost=price(down.edit.next,state.map,state.cities);
      status(down.edit.next.kind.category==='Boundaries'?'Release to apply the new boundary shape.':info(cost));
    }
  }else hoverStatus(p);
  repaint();
});
canvas.addEventListener('pointerup',event=>{
  const down=state.down;
  if(!down||down.id!==event.pointerId)return;
  const p=pointer(event);
  state.down=null;
  if(down.pan){canvas.style.cursor=state.mode==='pan'?'grab':state.mode==='edit'?'move':'crosshair';repaint();return;}
  if(state.mode==='sign'){placeSign(p);return;}
  if(state.mode==='protect'){protectAt(p);return;}
  if(state.mode==='bomb'){bombRoadAt(p);return;}
  if(state.mode==='roadblock'){V3.placeRoadblock(p);return;}
  if(state.mode==='repair-road'){dispatchCrewAt(p);return;}
  if(state.mode==='lane-width'){setLaneWidthAt(p);return;}
  if(state.mode==='rail'){V3.railClick(p);return;}
  if(state.mode==='zone'){
    const a=world(down.p),b=world(p);
    if(inside(down.p)&&Math.abs(a.x-b.x)>=CELL&&Math.abs(a.y-b.y)>=CELL){
      state.zones.push({a,b,density:$('zone-density').value});record('zones',state.zones.length-1);status('Residential zone added.');
    }
    return;
  }
  if(state.mode==='paint'){refreshPaintCosts();return;}
  if(state.mode==='unit'){placeUnit(p);return;}
  if(state.mode==='edit'){
    if(down.facility!==undefined){
      if(inside(p)&&distance(p,down.p)>=3){
        const old=state.facilities[down.facility],point=world(p);
        if(old.name==='Dam'&&![0,9].includes(terrainAt(state.map,point))){status('Place dams on water.');return;}
        state.facilities[down.facility]={...old,...point};
        record('facilities',down.facility,old);
        status('Building moved.');
      }
      return;
    }
    if(!down.edit||distance(p,down.p)<3){status(labels.edit);repaint();return;}
    const {index}=down.edit,next=reshape(down.edit,p),cost=price(next,state.map,state.cities);
    if(cost.length<1){repaint();return;}
    const previous=state.lines[index],oldCost=(previous.cost??=price(previous,state.map,state.cities)).total;
    if(!budgetAllows(spending()+cost.total-oldCost)){repaint();return;}
    if(!crossingAllowed(next)){repaint();return;}
    next.cost=cost;state.lines[index]=next;record('lines',index,previous);
    status(next.kind.category==='Boundaries'?'Boundary reshaped.':`Line reshaped · ${info(cost)}`);
  }else if(distance(p,down.p)<7){
    if(state.mode==='resize')resizeAt(p);
    else if(state.mode==='delete')removeAt(p);
    else if(state.mode==='name')nameAt(p);
    else if(state.mode==='design')designAt(p);
    else if(state.mode==='roundabout')placeRoundabout(p);
    else if(state.mode==='join')joinAt(p);
    else if(state.mode==='drive')selectDriveRoad(p);
    else place(p,event.shiftKey);
  }
  repaint();
});
canvas.addEventListener('pointercancel',()=>{state.down=null;state.hover=null;repaint();});
canvas.addEventListener('pointerleave',()=>{if(!state.down){state.hover=null;repaint();}});
canvas.addEventListener('contextmenu',event=>event.preventDefault());
canvas.addEventListener('wheel',event=>{
  event.preventDefault();
  if(event.shiftKey){view.x-=event.deltaY;boundView();repaint();return;}
  zoom(event.deltaY<0?1.25:.8,pointer(event));
},{passive:false});
function newMap(withTerrain){
  if((state.lines.length||state.rails.length||state.cities.length||state.facilities.length||state.zones.length||state.signs.length||state.wrecks.length||roadDamage.length||units.length||Object.keys(state.map?.paint||{}).length)&&!window.confirm('Start a new map? Your current lines, cities, and facilities will be cleared.'))return;
  if(['drive','name','design','roundabout','join','resize','bomb','repair-road','protect','lane-width','rail'].includes(state.mode))setMode(state.mode);
  const seed=$('seed').value||String(Math.floor(Math.random()*1e9));
  citySeed=seed;
  state.map=withTerrain?terrainMap(seed,true):null;
  if(state.map)state.map.varied=true;
  state.texture=state.map?mapTexture(state.map):null;
  state.cities=[];state.lines=[];state.facilities=[];state.zones=[];state.signs=[];state.wrecks=[];state.rails=[];state.lots=[];state.lotOptOut={};if(window.V3?.resetRail)V3.resetRail();vehicleLocked=false;state.history=[]; units=[];traffic=[];roadDamage=[];shots=[];blasts=[];resetPursuit();frontline=null;conflict=null;weather='Clear';autoWeather=true;$('weather').value='Auto';blankCanvas=!withTerrain;refreshUnits();
  $('map-name').textContent=withTerrain?`Terrain map · ${seed}`:'Blank map';
  $('legend').hidden=!withTerrain;
  cancelPath();fit();updateTotals();
  return true;
}
function openStarterMap(){
  if(!newMap(false))return;
  if(state.mode!=='build')setMode(state.mode);
  const paint={};
  for(let row=134;row<167;row++){
    paint[row*COLS+99]=9;paint[row*COLS+100]=9;
  }
  for(let col=105;col<116;col++)for(let row=138;row<144;row++)paint[row*COLS+col]=4;
  for(let col=85;col<93;col++)for(let row=154;row<161;row++)paint[row*COLS+col]=3;
  state.map={cells:new Uint8Array(COLS*ROWS).fill(2),riverCells:new Map(),paint};
  const paved={category:'Tertiary',name:'Paved road',lanes:2,rate:13,color:'#376857'};
  const bridge={category:'Bridges',name:'Beam',lanes:2,rate:65,color:'#495765'};
  state.lines=[
    ['Market Road',paved,[[8500,14500],[9500,14500],[9800,14500]],'12'],
    ['Cedar Bridge',bridge,[[9800,14500],[10200,14500]]],
    ['Mill Avenue',paved,[[10200,14500],[11000,14500],[11500,14500]]],
    ['Riverside Drive',paved,[[9500,14500],[9500,15700],[9800,15700]]],
    ['Mill Bridge',bridge,[[9800,15700],[10200,15700]]],
    ['Orchard Lane',paved,[[10200,15700],[11000,15700],[11000,14500]]],
  ].map(([name,kind,coords,number])=>{
    const points=coords.map(([x,y])=>({x,y}));
    return {kind,points,controls:points.slice(),name,design:number?{strokes:[],boxes:[],number}:undefined};
  });
  state.cities=[{x:8500,y:14500,radius:9,name:'West Market'},{x:11500,y:14500,radius:18,name:'Cedar Mill'}];
  state.facilities=[{x:11000,y:15620,name:'Repair shop',color:'#57645f'}];
  state.signs=[{point:{x:9500,y:14500},limit:-1},{point:{x:11000,y:14500},limit:-2},{point:{x:10750,y:15700},limit:30}];
  state.wrecks=[{x:10900,y:15700,angle:0}];
  state.zones=[{a:{x:11150,y:14700},b:{x:11550,y:15200},density:'Medium'}];
  {const controls=[{x:9250,y:12400},{x:9250,y:17600}];state.rails=[{controls,points:controls.slice(),gauge:'Standard (1435 mm)',tracks:2}];}
  $('map-name').textContent='Cedar Crossing';
  $('traffic-density').value='Light';
  view.zoom=5;view.x=view.w/2-10000*scale();view.y=view.h/2-15100*scale();
  boundView();$('zoom').textContent='100%';
  updateTotals();repaint();
  status('Cedar Crossing · Choose Drive and click a road, or tow the wreck on Orchard Lane to the Repair shop.');
}
function variantChanged(){
  const kind=active();
  $('rate').textContent=kind.rate?`${dollars(kind.rate)} / map pixel`:kind.category==='Cities'?'Click the map to place a city.':'Free to draw.';
  cancelPath();
}
function categoryChanged(){
  $('variant').replaceChildren(...TYPES[$('category').value].map(([name,lanes],i)=>new Option(lanes?`${name} · ${lanes} ${lanes===1?'lane':'lanes'}`:name,i)));
  variantChanged();
}
TYPES['Service access']=[['Gravel access track',1,9,'#9a7b4f'],['Paved access road',2,15,'#8f6d3f']];
const infrastructure=document.createElement('optgroup');
infrastructure.label='Infrastructure folders';
for(const category of Object.keys(TYPES)){
  if(category.startsWith('Infra: '))infrastructure.append(new Option(category.slice(7),category));
  else $('category').add(new Option(category,category));
}
$('category').append(infrastructure);
$('toggle-toolbar').onclick=()=>{
  const toolbar=$('build-toolbar');
  toolbar.hidden=!toolbar.hidden;
  $('toggle-toolbar').textContent=toolbar.hidden?'Show tools':'Hide tools';
  $('toggle-toolbar').setAttribute('aria-expanded',String(!toolbar.hidden));
};
$('category').value='Tertiary';categoryChanged();
$('variant').value='1';variantChanged();
$('category').addEventListener('change',categoryChanged);
$('variant').addEventListener('change',variantChanged);
for(const mode of ['edit','delete','pan','drive'])$(mode).onclick=()=>setMode(mode);
$('resize-road').onclick=()=>setMode('resize');
$('clear-wrecks').onclick=()=>{
  if(!state.wrecks.length){status('No wrecks to clear.');return;}
  if(!window.confirm('Remove ordinary wrecks? Detached trailers require towing.'))return;
  const attached=state.wrecks[state.drive?.tow];
  state.wrecks=state.wrecks.filter(w=>w.deck);traffic=traffic.filter(car=>!car.crash);
  if(state.drive)state.drive.tow=attached?.deck?state.wrecks.indexOf(attached):null;
  status('Ordinary wrecks removed. Tow detached trailers.');repaint();
};
for(const mode of ['name','roundabout','join'])$(mode).onchange=()=>setMode(mode);
$('logo-editor').onclick=()=>setMode('design');$('logo-save').onclick=saveLogo;
$('logo-cancel').onclick=()=>$('logo-dialog').close();
for(const [name,color] of logoColors){
  const button=document.createElement('button');
  button.type='button';button.title=name;button.setAttribute('aria-label',name);button.style.setProperty('--swatch',color);
  button.onclick=()=>selectLogoColor(color);
  $('logo-palette').append(button);
}
$('logo-preview').addEventListener('pointerdown',startLogoStroke);
$('logo-preview').addEventListener('pointermove',extendLogoStroke);
for(const type of ['pointerup','pointercancel','lostpointercapture'])$('logo-preview').addEventListener(type,endLogoStroke);
$('logo-undo').onclick=()=>{if(logoPointer===null){logoDraft.pop();renderLogoPad();}};
$('logo-clear').onclick=()=>{if(logoPointer===null){logoDraft=[];renderLogoPad();}};
$('logo-add-text').onclick=()=>addLogoBox(false);
$('logo-add-name').onclick=()=>addLogoBox(true);
$('logo-remove-box').onclick=()=>{
  if(selectedLogoBox!==null&&logoPointer===null){logoBoxes.splice(selectedLogoBox,1);selectLogoBox(null);renderLogoPad();}
};
$('logo-box-text').addEventListener('input',()=>{
  const box=logoBoxes[selectedLogoBox];
  if(box&&!box.linked){box.text=$('logo-box-text').value.slice(0,60);renderLogoPad();}
});
$('logo-label').addEventListener('input',renderLogoPad);
$('logo-number').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();saveLogo();}});
$('logo-label').addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();saveLogo();}});
$('logo-dialog').addEventListener('close',()=>{designIndex=null;logoPointer=null;if(state.mode==='design')setMode('design');});
for(const pedal of ['forward','brake','reverse','left','right','boost','lane-left','lane-right']){
  const button=$(pedal);
  button.addEventListener('pointerdown',event=>{
    event.preventDefault();button.setPointerCapture(event.pointerId);state.driveKeys.add(pedal);
  });
  for(const type of ['pointerup','pointercancel','lostpointercapture','blur'])button.addEventListener(type,()=>state.driveKeys.delete(pedal));
}
$('finish').onclick=finish;$('undo').onclick=undo;
$('budget-apply').onclick=applyBudgets;$('budget-generate').onclick=generateBudgets;
for(const field of ['budget-cap','budget-guide'])$(field).addEventListener('keydown',event=>{
  if(event.key==='Enter'){event.preventDefault();applyBudgets();}
});
$('starter-map').onclick=openStarterMap;
$('blank').onclick=()=>newMap(false);$('terrain').onclick=()=>newMap(true);
$('generate-cities').onclick=generateCities;
$('out').onclick=()=>zoom(.8);$('in').onclick=()=>zoom(1.25);$('fit').onclick=fit;
const drivingKey=key=>key.length===1?key.toLowerCase():key;
window.addEventListener('keydown',event=>{
  if($('logo-dialog').open||$('admin').open)return;
  if(event.key==='Escape'){if(['drive','name','design','roundabout','join','resize','bomb','repair-road','protect','lane-width','rail'].includes(state.mode))setMode(state.mode);else cancelPath();return;}
  if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'&&!['INPUT','TEXTAREA'].includes(event.target.tagName)){event.preventDefault();undo();return;}
  if(['INPUT','SELECT','BUTTON','SUMMARY'].includes(event.target.tagName))return;
  const key=drivingKey(event.key);
  if(partner&&key==='l'&&!event.repeat){partner.towRequest=true;return;}
  if(partner&&['ArrowUp','ArrowDown','ArrowLeft','ArrowRight','i','j','k'].includes(key)&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
    event.preventDefault();
    if(key==='j'&&!event.repeat)spawnPartner();
    if(key==='i'&&!event.repeat){partner.free.angle+=Math.PI;partner.speed=0;}
    partnerKeys.add(key);
    return;
  }
  if(state.drive&&key==='u'&&!event.ctrlKey&&!event.metaKey&&!event.altKey){
    event.preventDefault();
    if(!event.repeat)turnAround();
    return;
  }
  if(state.mode==='drive'&&['w','s','a','d','q','e','r','f','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Shift'].includes(key)){event.preventDefault();state.driveKeys.add(key);return;}
  if(event.key===' '&&state.drive){event.preventDefault();state.driveKeys.add('brake');return;}
  if(event.key===' '){event.preventDefault();state.space=true;}
  if(event.key==='Enter'){event.preventDefault();finish();}
  if(event.key==='+'||event.key==='=')zoom(1.25);
  if(event.key==='-')zoom(.8);
  if(event.key.startsWith('Arrow')&&document.activeElement===canvas){
    event.preventDefault();view.x+=({ArrowLeft:35,ArrowRight:-35}[event.key]||0);view.y+=({ArrowUp:35,ArrowDown:-35}[event.key]||0);
    boundView();repaint();
  }
});
window.addEventListener('keyup',event=>{partnerKeys.delete(drivingKey(event.key));if(event.key===' '){state.space=false;state.driveKeys.delete('brake');}state.driveKeys.delete(drivingKey(event.key));});
window.addEventListener('blur',()=>{partnerKeys.clear();state.space=false;state.driveKeys.clear();});
new ResizeObserver(resize).observe(canvas);resize();updateTotals();
let frontline=null,conflict=null,weather='Clear';
let blankCanvas=true,units=[],traffic=[];
const paintKinds=[2,4,3,5,6,7,0,9,1];
for(const id of paintKinds)$('terrain-brush').add(new Option(TERRAIN_NAMES[id],String(id)));
let fillBrush=false;
$('zone-map').onclick=()=>setMode('zone');
$('fill-map').onclick=()=>{
  if(!blankCanvas){status('Choose New blank to paint your own terrain.');return;}
  const already=state.mode==='paint'&&fillBrush;
  if(state.mode==='paint')setMode('paint');
  fillBrush=!already;
  if(fillBrush){setMode('paint');status('Click a terrain patch to fill it.');}
};
function fillTerrain(paint,start,type){
  const before=paint[start]??2;
  if(before===type)return;
  const pending=[start],seen=new Uint8Array(COLS*ROWS);
  seen[start]=1;
  while(pending.length){
    const id=pending.pop();
    if((paint[id]??2)!==before)continue;
    paint[id]=type;
    const x=id%COLS,y=Math.floor(id/COLS);
    const neighbors=[];
    if(x>0)neighbors.push(id-1);
    if(x+1<COLS)neighbors.push(id+1);
    if(y>0)neighbors.push(id-COLS);
    if(y+1<ROWS)neighbors.push(id+COLS);
    for(const next of neighbors)if(!seen[next]){seen[next]=1;pending.push(next);}
  }
}
function paintAt(screenPoint){
  if(!blankCanvas||!inside(screenPoint))return;
  const p=world(screenPoint),col=Math.min(COLS-1,Math.floor(p.x/CELL)),row=Math.min(ROWS-1,Math.floor(p.y/CELL));
  if(!state.map)state.map={cells:new Uint8Array(COLS*ROWS).fill(2),riverCells:new Map(),paint:{}};
  const id=row*COLS+col,type=Number($('terrain-brush').value);
  if(fillBrush){
    if(state.down?.filled)return;
    if(state.down)state.down.filled=true;
    fillTerrain(state.map.paint,id,type);
  }else state.map.paint[id]=type;
  repaint();
}
function refreshPaintCosts(){
  for(const line of state.lines)delete line.cost;
  updateTotals();
}
$('paint-map').onclick=()=>{
  if(fillBrush&&state.mode==='paint')setMode('paint');
  fillBrush=false;
  if(!blankCanvas){status('Choose New blank to paint your own terrain.');return;}
  setMode('paint');
};
function saveMap(){
  const data={version:1,v3:V3.saveState(),title:$('map-name').textContent,blank:blankCanvas,seed:citySeed,varied:state.map?.varied===true,paint:state.map?.paint||{},lines:state.lines.map(({cost,...line})=>line),cities:state.cities,facilities:state.facilities,zones:state.zones,frontline,conflict,weather,autoWeather,signs:state.signs,wrecks:state.wrecks,roadDamage,units,budgets};
  const url=URL.createObjectURL(new Blob([JSON.stringify(data)],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='road-builder-map.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}
function restoreMap(data){
  const point=p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=0&&p.x<=W&&p.y>=0&&p.y<=H;
  if(data?.version!==1||typeof data.seed!=='string'||typeof data.blank!=='boolean'||
    !Array.isArray(data.lines)||!data.lines.every(line=>line?.kind&&Number.isFinite(line.kind.rate)&&line.kind.rate>=0&&Array.isArray(line.points)&&line.points.length>=2&&line.points.every(point)&&Array.isArray(line.controls)&&line.controls.every(point))||
    !Array.isArray(data.cities)||!data.cities.every(city=>point(city)&&[6,9,18].includes(city.radius))||
    !Array.isArray(data.facilities)||!data.facilities.every(place=>point(place)&&typeof place.name==='string')||!Array.isArray(data.units)||!data.units.every(unit=>unit&&typeof unit.name==='string'&&typeof unit.label==='string'&&(unit.position===null||point(unit.position))&&(unit.target===null||point(unit.target))))throw Error('Invalid map file.');
  const wrecks=(Array.isArray(data.wrecks)?data.wrecks:[]).filter(wreck=>point(wreck)&&Number.isFinite(wreck.angle));
  for(const wreck of wrecks)if(!Number.isFinite(wreck.deck)||wreck.deck<15||wreck.deck>36)delete wreck.deck;
  vehicleLocked=false;
  V3.loadState(data.v3);
  const signs=data.signs??[];
  if(!Array.isArray(signs)||!signs.every(sign=>sign&&point(sign.point)&&Number.isInteger(sign.limit)&&sign.limit>= -5&&sign.limit<=1000))throw Error('Invalid road signs.');
  const zones=data.zones??[];
  if(!Array.isArray(zones)||!zones.every(zone=>zone&&point(zone.a)&&point(zone.b)))throw Error('Invalid residential zones.');
  const paint=Object.fromEntries(Object.entries(data.paint||{}).filter(([id,type])=>/^[0-9]+$/.test(id)&&Number(id)<COLS*ROWS&&paintKinds.includes(type)));
  const map=data.blank?(Object.keys(paint).length?{cells:new Uint8Array(COLS*ROWS).fill(2),riverCells:new Map(),paint}:null):terrainMap(data.seed,data.varied===true);
  if(map)map.varied=data.varied===true;
  const texture=data.blank?null:mapTexture(map);
  stopDrive();state.mode='build';blankCanvas=data.blank;citySeed=data.seed;
  roadDamage=restoreRoadDamage(data,point);shots=[];blasts=[];
  for(const line of data.lines)line.wear=roadWear(line);
  for(const facility of data.facilities){facility.damage=facilityDamage(facility);facility.crew=validatedCrew(facility.crew,point);}
  Object.assign(state,{map,texture,lines:data.lines,cities:data.cities,facilities:data.facilities,zones,signs,wrecks,history:[]});
  units=data.units;
  const savedConflict=data.conflict;
  conflict=savedConflict&&typeof savedConflict.name==='string'&&Array.isArray(savedConflict.sides)&&savedConflict.sides.length===2&&savedConflict.sides.every(index=>Number.isInteger(index)&&units[index])?savedConflict:null;
  weather=['Clear','Cloudy','Rain','Snow'].includes(data.weather)?data.weather:'Clear';autoWeather=data.autoWeather!==false;$('weather').value=autoWeather?'Auto':weather;
  frontline=Array.isArray(data.frontline)&&data.frontline.length===2&&data.frontline.every(point)?data.frontline:null;traffic=[];$('map-name').textContent=typeof data.title==='string'&&data.title?data.title.slice(0,60):blankCanvas?'Blank map':'Terrain map · '+citySeed;
  $('legend').hidden=blankCanvas;
  for(const [key,id] of [['cap','budget-cap'],['guideline','budget-guide']]){
    const value=data.budgets?.[key];budgets[key]=Number.isFinite(value)&&value>=0?value:null;$(id).value=budgets[key]??'';
  }
  refreshUnits();cancelPath();fit();updateTotals();status('Map loaded.');
}
$('save-map').onclick=saveMap;
$('load-map').onclick=()=>$('map-file').click();
$('map-file').onchange=async event=>{
  const file=event.target.files[0];
  if(!file)return;
  try{restoreMap(JSON.parse(await file.text()));}catch(error){status(error.message);}
  finally{event.target.value='';}
};
function refreshUnits(){
  $('unit-list').replaceChildren(new Option('No parent / select unit',''),...units.map((unit,i)=>new Option(unit.label,String(i))));
}
$('new-unit').onclick=()=>{
  const index=$('unit-list').value, parent=index===''?null:Number(index);
  const type=window.prompt(parent===null?'Branch type':'Command or unit type','');
  if(!type?.trim())return;
  const name=window.prompt('Name this branch, command, or unit',type.trim());
  if(!name?.trim())return;
  const depth=parent===null?0:units[parent].depth+1;
  units.push({name:name.trim(),type:type.trim(),parent,depth,label:'· '.repeat(depth)+name.trim()+' ['+type.trim()+']',position:null,target:null});
  refreshUnits();$('unit-list').value=String(units.length-1);
};
function selectedUnit(){const value=$('unit-list').value;return value===''?null:units[Number(value)];}
$('unit-place').onclick=()=>{if(selectedUnit())setMode('unit');else status('Select a unit to place or move.');};
$('unit-hold').onclick=()=>{const unit=selectedUnit();if(unit){unit.target=null;status(unit.name+' is holding.');}};
$('unit-battle').onclick=()=>{
  if(peaceful())return;
  const first=selectedUnit();
  if(!first||units.length<2){status('Select one of at least two fictional units.');return;}
  const answer=window.prompt('Opponent number:\n'+units.map((unit,i)=>(i+1)+'. '+unit.name).join('\n'));
  if(answer===null)return;
  const second=units[Number(answer)-1];
  if(!second||first===second){status('Choose a different unit.');return;}
  const name=window.prompt('Name this fictional conflict',conflict?.name||'');
  if(!name?.trim())return;
  conflict={name:name.trim().slice(0,60),sides:[units.indexOf(first),units.indexOf(second)],ended:null};
  frontline=null;
  const a=1+Math.floor(Math.random()*6),b=1+Math.floor(Math.random()*6);
  let result='Draw.';
  if(a!==b){
    const [winner,loser]=a>b?[first,second]:[second,first];
    winner.wins=(winner.wins||0)+1;loser.losses=(loser.losses||0)+1;
    const retreats=markBattle(first,second,loser);
    result=winner.name+' wins.'+(retreats?' '+loser.name+' retreats.':'');
  }
  if(a===b)markBattle(first,second,null);
  status(first.name+' rolled '+a+', '+second.name+' rolled '+b+'. '+result);
};
let autoWeather=true,weatherAt=performance.now()+15000,tickets=0,ticketAt=0,stoppedSign=null;
const roadGrip=()=>weather==='Rain'?.62:weather==='Snow'?.36:1;
$('weather').onchange=()=>{
  autoWeather=$('weather').value==='Auto';
  if(!autoWeather)weather=$('weather').value;
  weatherAt=performance.now()+12000;
  repaint();
};
$('road-sign').onclick=()=>setMode('sign');
function placeSign(p){
  const hit=nearestLine(p,16,-1,true),raw=$('sign-kind').value==='speed'?$('sign-limit').value:$('sign-kind').value;
  const limit=Number(raw);
  if(!hit){status('Click closer to a road.');return;}
  if(raw===''||!Number.isInteger(limit)||limit< -5||limit>1000){status('Enter a speed from 5 to 1,000 mph.');return;}
  state.signs.push({point:hit.point,limit});
  record('signs',state.signs.length-1);
  status('Road sign placed.');
}
function nearSign(point){
  let nearest=401,sign=null;
  for(const candidate of state.signs){
    const span=distance(point,candidate.point);
    if(span<nearest&&span<=([-1,-2,-4].includes(candidate.limit)?55:400)){sign=candidate;nearest=span;}
  }
  return sign;
}
const lightRed=(point,now)=>(now/1000+(point.x+point.y)/100)%10<5;
$('tow-action').onclick=()=>{
  if(state.drive){state.drive.towKey=false;state.drive.towPulse=true;}
};
$('drop-tow').onclick=()=>{
  if(state.drive)state.drive.dropPulse=true;
};
function dropTow(drive,point,angle){
  const near=nearestLine(screen(point),Math.max(28,6*laneWidth()+2),-1,true);
  const center=screen(near?.point??point);
  const offset=Math.max(28,near?state.lines[near.index].kind.lanes*laneWidth(state.lines[near.index].kind)/2+15:0);
  const ux=Math.cos(angle),uy=Math.sin(angle);
  for(const side of [1,-1]){
    const shoulder={x:center.x-18*ux-offset*side*uy,y:center.y-18*uy+offset*side*ux};
    if(!inside(shoulder))continue;
    const hit=nearestLine(shoulder,6*laneWidth()+12,-1,true);
    if(hit&&distance(shoulder,screen(hit.point))<state.lines[hit.index].kind.lanes*laneWidth(state.lines[hit.index].kind)/2+10)continue;
    const candidate=world(shoulder);
    if([0,9].includes(terrainAt(state.map,candidate)))continue;
    const load=state.wrecks[drive.tow];
    if(load.deck){
      const half=load.deck/2;
      const ends=[-half,half].map(d=>({x:shoulder.x+d*ux,y:shoulder.y+d*uy}));
      if(ends.some(end=>!inside(end)||nearestLine(end,laneWidth()+6,-1,true)))continue;
    }
    state.wrecks[drive.tow]={...load,...candidate,angle};drive.tow=null;
    drive.towNotice='Wreck dropped on the shoulder';
    return;
  }
  drive.towNotice='No clear shoulder here. Try another spot.';
}
function updateTow(drive,point,angle,speed){
  if($('vehicle').value!=='Tow truck')return;
  const held=state.driveKeys.has('r')||drive.towPulse;
  let index=drive.tow;
  const dropHeld=state.driveKeys.has('w')&&state.driveKeys.has('Shift');
  if(index!=null&&(drive.dropPulse||(dropHeld&&!drive.dropKey))){
    if(Math.abs(speed)<45){dropTow(drive,point,angle);index=drive.tow;}
    else drive.towNotice='Slow down before dropping the wreck';
  }
  drive.dropKey=dropHeld&&(index!=null||drive.dropKey||drive.towNotice==='Wreck dropped on the shoulder');
  drive.dropPulse=false;
  if(held&&!dropHeld&&!drive.towKey&&Math.abs(speed)<45){
    if(index==null){
      let nearest=100;
      for(const [i,wreck] of state.wrecks.entries()){
        if(claimedLoad(wreck))continue;
        const gap=wreck.deck?trailerGap(wreck,point)/scale():distance(wreck,point);
        if(gap<=nearest||(index==null&&wreck.deck&&gap*scale()<24)){index=i;nearest=gap;}
      }
      drive.tow=index;
      drive.towNotice=index==null?'Stop near a wreck and press R':'Wreck attached · R at a wreck yard or Repair shop · Shift+W drops on shoulder';
    }else if(window.V3?.yardNear?.(point)){
      const yard=V3.yardNear(point);yard.count=(yard.count||0)+1;
      state.wrecks.splice(index,1);drive.tow=index=null;drive.towNotice='Delivered to the wreck yard';
    }else if(state.facilities.some(item=>item.name==='Repair shop'&&facilityDamage(item)<100&&distance(item,point)<=130)){
      state.wrecks.splice(index,1);drive.tow=index=null;drive.towNotice='Delivered to repair shop';
    }else drive.towNotice='Drive to a wreck yard or Repair shop, then press R';
  }
  drive.towPulse=false;drive.towKey=held;
  if(index!=null){
    const load=state.wrecks[index],span=(load.deck?16+load.deck/2:25)/scale();
    Object.assign(load,worldPoint(point.x-span*Math.cos(angle),point.y-span*Math.sin(angle)),{angle});
  }
}
function updateTrailers(drive,point,angle,speed,dt){
  const count=drive.trailerCount??0;
  if(!count)return speed;
  const p=screen(point),length=Number($('trailer-length').value)*.65;
  let front={x:p.x-12*Math.cos(angle),y:p.y-12*Math.sin(angle)},parent=angle;
  const angles=drive.trailerAngles??=Array(count).fill(angle);
  drive.trailers=[];
  for(let i=0;i<count;i++){
    const heading=angles[i]+=clamp(speed*dt*scale()/length*Math.sin(parent-angles[i]),-.16,.16);
    const bend=Math.abs(Math.atan2(Math.sin(parent-heading),Math.cos(parent-heading)));
    const jackknife=speed<0&&bend>1.15;
    if(jackknife){
      for(let j=i;j<count;j++){
        const a=angles[j],x=front.x-length/2*Math.cos(a),y=front.y-length/2*Math.sin(a);
        state.wrecks.push({...world({x,y}),angle:a,deck:length,style:$('trailer-type').value});
        front={x:front.x-(length+3)*Math.cos(a),y:front.y-(length+3)*Math.sin(a)};
      }
      drive.trailerCount=i;
      drive.trailerNotice='Jackknife · trailer detached';
      return speed*.45;
    }
    drive.trailers.push({front,angle:heading,length});
    front={x:front.x-(length+3)*Math.cos(heading),y:front.y-(length+3)*Math.sin(heading)};
    parent=heading;
  }
  return speed;
}
function crashTraffic(car){
  if(car.crash)return;
  car.crash=Date.now()+2500;
  if(car.point)state.wrecks.push({...car.point,angle:roadPose(car,car.position).angle});
}
function leaveWreck(point,angle,message){
  state.wrecks.push({...point,angle});vehicleLocked=true;stopDrive();status(message);repaint();
}
function applyImpact(point,angle,speed,now){
  damage++;impactUntil=now+650;
  const mph=Math.abs(speed)*METERS_PER_MAP_PIXEL*3600/1609.344;
  speedTax+=mph*.78;
  const [,,wreckLimit,fatalLimit]=vehicles[$('vehicle').value]||vehicles.Hatchback;
  if(mph>=fatalLimit){leaveWreck(point,angle,'Fatal crash in this drive. Choose another vehicle to restart.');return null;}
  if(mph>=wreckLimit||damage>=3){leaveWreck(point,angle,'Vehicle wrecked. Choose another vehicle.');return null;}
  return speed*.22;
}
function yieldTraffic(center,point,ignore){
  return traffic.some(car=>car!==ignore&&car.point&&!car.crash&&distance(car.point,point)>5&&distance(car.point,center)<32);
}
function enforceSigns(point,speed,dt,now){
  const sign=nearSign(point);
  const mph=Math.abs(speed)*METERS_PER_MAP_PIXEL*3600/1609.344;
  const road=state.drive?.surfaceRoad??null;
  const defaultLimit=adaptiveLimit(road);
  let violation=Boolean(!sign&&road&&mph>defaultLimit+2),label=tickets+' tickets · '+defaultLimit+' mph';
  if(sign){
    const gap=distance(point,sign.point),limit=sign.limit;
    if(limit===-1){
      label+=' · Stop';
      if(gap<=32&&mph<1)stoppedSign=sign;
      violation=gap<=12&&mph>3&&stoppedSign!==sign;
    }else if(limit===-2){
      const red=lightRed(sign.point,now);label+=' · '+(red?'Red light':'Green light');
      violation=red&&gap<=12&&mph>3;
    }else if(limit===-4){
      label+=' · Yield';
      violation=gap<=14&&mph>5&&yieldTraffic(sign.point,point);
    }else{
      const cap=limit?adaptiveLimit(road,limit===-3?15:limit===-5?20:limit):0;
      label+=' · '+(limit===-3?'Roadworks 15 mph':cap?cap+' mph zone':'No entry');
      violation=cap?mph>cap+2:mph>1;
    }
  }
  if(stoppedSign!==sign)stoppedSign=null;
  if(violation&&now>=ticketAt){
    tickets++;ticketAt=now+5000;label='Ticket issued · '+tickets+' total';
    if($('police-enabled').checked)startRoadPursuit(point,pursuit?2:0);
  }
  if(pursuit){
    const chase=updatePursuit(point,speed,dt,now);
    if(chase==='Arrested')return chase;
    label=chase+' · '+label;
  }
  return label;
}
$('unit-surrender').onclick=()=>{
  if(!conflict||conflict.ended){status('Start a conflict before surrendering.');return;}
  const unit=selectedUnit();
  if(!unit||!conflict.sides.includes(units.indexOf(unit))){status('Select one of the two sides to surrender.');return;}
  for(const index of conflict.sides)units[index].target=null;
  conflict.ended=unit.name;
  status(unit.name+' surrendered. '+conflict.name+' ended.');
  repaint();
};
function updateFrontline(){
  if(!conflict||conflict.ended)return;
  const [a,b]=conflict.sides.map(index=>units[index]?.position);
  if(!a||!b){frontline=null;return;}
  const span=distance(a,b),ux=span?(b.x-a.x)/span:1,uy=span?(b.y-a.y)/span:0;
  const center=interpolate(a,b,.5),half=clamp(span/2,100,500);
  frontline=[worldPoint(center.x-uy*half,center.y+ux*half),worldPoint(center.x+uy*half,center.y-ux*half)];
}
function markBattle(left,right,loser){
  const a=left.position,b=right.position;
  if(!a||!b)return false;
  const span=distance(a,b),ux=span?(b.x-a.x)/span:1,uy=span?(b.y-a.y)/span:0;
  const center=interpolate(a,b,.5),half=clamp(span/2,100,500);
  frontline=[worldPoint(center.x-uy*half,center.y+ux*half),worldPoint(center.x+uy*half,center.y-ux*half)];
  if(loser){
    const sign=loser===left?-1:1,p=loser.position;
    loser.target=worldPoint(p.x+sign*ux*250,p.y+sign*uy*250);
  }
  repaint();
  return Boolean(loser);
}
function placeUnit(p){
  const unit=selectedUnit();
  if(!unit||!inside(p))return;
  if(unit.position)unit.target=world(p);else unit.position=world(p);
  setMode('unit');repaint();
}
$('traffic-density').onchange=()=>{
  if($('traffic-density').value==='None'){traffic=[];repaint();}
};
const trafficModels=[
  ['Hatchback',8,4.8,88],['Compact sedan',9,5.1,95],['SUV',10.5,6.2,84],
  ['Pickup',11,6,82],['Sports car',9,5.3,112],['Delivery van',11,6.1,76],
  ['Box truck',13,7,66],['City bus',17,7.2,62],['Motorcycle',6,2.2,104],
  ['Police car',9,5.1,95],
];
const trafficDensities={Light:1000,Medium:600,Heavy:260,'Very heavy':140,Extreme:70};
const trafficTypes=new Map();
for(const [name] of trafficModels){
  const label=document.createElement('label'),box=document.createElement('input');
  box.type='checkbox';box.checked=true;
  box.onchange=()=>{traffic=traffic.filter(car=>trafficTypes.get(car.model[0]).checked);repaint();};
  label.className='toggle';label.append(box,' '+name);$('traffic-vehicles').append(label);
  trafficTypes.set(name,box);
}
function drawSandboxObjects(){
  for(const wreck of state.wrecks)drawWreck(wreck);
  updateFrontline();
  for(const sign of state.signs){
    const p=screen(sign.point);
    const labels={0:'×',[-1]:'STOP',[-2]:'●',[-3]:'WORK',[-4]:'YIELD',[-5]:'SCHOOL'};
    const color=sign.limit===-3?'#ffb962':sign.limit===-1||sign.limit===-2&&lightRed(sign.point,performance.now())?'#d74c4c':sign.limit===-2?'#67ab70':'#fffaf0';
    circle(p,12,color,'#a63232');
    mapLabel(labels[sign.limit]||String(sign.limit),p,'#501b1b');
  }
  drawIncidents();
  if(frontline){
    stroke(frontline.map(screen),'#923c59',3,[5,4]);
    if(conflict){
      const p=screen(interpolate(frontline[0],frontline[1],.5));
      mapLabel(conflict.name+(conflict.ended?' (ended)':''),{x:p.x,y:p.y-12},'#923c59');
    }
  }
  if(weather!=='Clear'){
    const phase=performance.now()/1000;
    for(let i=0;i<(weather==='Cloudy'?9:48);i++){
      const x=(i*149+phase*22)%view.w,y=(i*97+phase*(weather==='Rain'?120:27))%view.h;
      if(weather==='Rain')stroke([{x,y},{x:x-3,y:y+9}],'#739aaa',1);
      else if(weather==='Snow')circle({x,y},1.5,'#fbffff');
      else{ctx.fillStyle='#b5beb950';ctx.beginPath();ctx.ellipse(x,y,47,15,0,0,Math.PI*2);ctx.fill();}
    }
  }
  for(const car of traffic)if(car.point){
    const p=screen(car.point);
    if(p.x< -20||p.x>view.w+20||p.y< -20||p.y>view.h+20)continue;
    const {angle}=roadPose(car,car.position);
    let [name,length,width]=car.model;
    const detail=laneWidth()/18;length*=detail;width*=detail;
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(angle);
    ctx.fillStyle=car.crash?'#c0442d':car.police?'#2879bd':vehicles[name][4];
    ctx.fillRect(-length,-width,2*length,2*width);
    if(!car.crash&&length>4)vehicleTrim(length,width,car.flagStop);
    if(car.police&&!car.crash){ctx.fillStyle='#fff';ctx.fillRect(-1,-width,2,2*width);}
    if(performance.now()<car.signalUntil&&Math.floor(performance.now()/200)%2===0){
      circle({x:length,y:car.signalSide*width},1,'#ff9c24');
    }
    ctx.restore();
    if(!car.crash)drawDamageBar(p,combatDamage(car));
  }
  for(const unit of units)if(unit.position){
    const p=screen(unit.position);
    ctx.fillStyle='#51458a';ctx.fillRect(p.x-5,p.y-5,10,10);
    mapLabel(unit.name,{x:p.x,y:p.y-12});
  }
}
function trafficHeadways(){
  const lanes=new Map();
  function add(car,player=false){
    if(!lanes.has(car.line))lanes.set(car.line,new Map());
    const group=lanes.get(car.line),key=car.direction*10+(player?laneSlot:car.laneSlot??0);
    if(!group.has(key))group.set(key,[]);
    group.get(key).push({position:car.position*car.direction,car:player?null:car});
  }
  for(const car of traffic)if(!car.crash)add(car);
  if(state.drive?.line&&$('road-lock').checked&&!state.drive.needsLock&&state.drive.speed>=0)add(state.drive,true);
  const gaps=new Map(),buffer=weather==='Clear'?24:34;
  for(const group of lanes.values())for(const lane of group.values()){
    lane.sort((a,b)=>a.position-b.position);
    for(let i=0;i<lane.length-1;i++){
      const {position,car}=lane[i];
      // Faster cars keep a longer following distance, which spreads traffic out.
      if(car)gaps.set(car,Math.max(0,lane[i+1].position-position-buffer-(car.speed||0)*.3));
    }
  }
  return gaps;
}
// Player, partner and guest vehicles are solid: traffic brakes for them instead of passing through.
function playerBlockers(){
  const list=[];
  if(state.drive&&!(window.V3&&V3.f)){const pose=carPose(state.drive);if(pose?.point)list.push(pose.point);}
  if(partner?.free&&!partner.respawn)list.push(partner.free.point);
  for(const car of guests.values())if(car.free)list.push(car.free.point);
  return list;
}
function blockerGap(car,pose,blockers){
  if(!blockers.length)return Infinity;
  const kind=car.line.kind,k=scale(),c=Math.cos(pose.angle),s=Math.sin(pose.angle);
  const mine=kind.lanes>1?(car.laneOffset??laneTarget(kind.lanes,car.laneSlot??0,kind))/k:0;
  const half=laneWidth(kind)*.8/k,reach=Math.max(90,(car.speed||0)*3);
  const clearance=(car.model[1]+12)*laneWidth()/18/k+3;
  let best=Infinity;
  for(const point of blockers){
    const vx=point.x-pose.point.x,vy=point.y-pose.point.y,along=vx*c+vy*s;
    if(along< -clearance*.5||along>reach)continue;
    if(Math.abs(-vx*s+vy*c-mine)>half)continue;
    best=Math.min(best,Math.max(0,along-clearance));
  }
  return best;
}
function advanceTraffic(car,step,now,steer=0){
  const length=car.distances.at(-1),position=car.position+car.direction*step;
  const edge=position<0||position>=length,endpoint=clamp(position,0,length);
  const {point,angle}=roadPose(car,endpoint);
  let hit=steer&&now>=(car.junctionAt??0)?roadTurn(car,endpoint,steer):null;
  if(!hit&&car.line.roundabout){car.position=wrap(position,length);return;}
  if(!hit&&edge)hit=nextDrivableRoad(car.line,point,angle);
  if(!hit&&!edge&&!car.lockedPath&&now>=(car.junctionAt??0)){
    const start=roadPose(car,car.position).point,cands=[];
    for(const line of state.lines){
      if(line===car.line||line.kind.category==='Boundaries')continue;
      const points=line.points,distances=roadDistances(line);
      if(distances.at(-1)<1)continue;
      for(const direction of [1,-1]){
        const a=direction>0?points[0]:points.at(-1),b=direction>0?points[1]:points.at(-2);
        const vx=point.x-start.x,vy=point.y-start.y,len=vx*vx+vy*vy;
        if(!len)continue;
        const t=((a.x-start.x)*vx+(a.y-start.y)*vy)/len;
        if(t<=0||t>1||distance(a,interpolate(start,point,t))>2)continue;
        const turn=turnAngle(angle,Math.atan2(b.y-a.y,b.x-a.x));
        if(turn<Math.PI*.72)cands.push({line,points,distances,direction,position:direction>0?0:distances.at(-1),turn,far:direction>0?points.at(-1):points[0]});
      }
    }
    const ahead=car.direction>0?car.points.at(-1):car.points[0];
    const chosen=V3.chooseBranch(car,cands,ahead,now);
    if(chosen)hit=chosen;
  }
  if(hit){
    const {line,points,distances,direction,position,turn}=hit;
    Object.assign(car,{line,points,distances,direction,position,laneSlot:0,laneOffset:laneTarget(line.kind.lanes,0,line.kind),junctionAt:now+1200});
    if(turn>.12){car.signalSide=Math.sin(roadPose(car,position).angle-angle)>0?1:-1;car.signalUntil=now+1600;}
    return;
  }
  if(edge){
    if(car.lockedPath)car.atDeadEnd=true;
    else car.direction*=-1;
  }
  car.position=endpoint;
}
// Pursuits, military vehicles and persistent road damage.
// Vehicle, infrastructure and pavement condition.
const militaryVehicles={
  'Recon buggy':{reload:270,range:410,radius:24,velocity:920,grip:1.65,power:22},
  'Military 4×4':{reload:450,range:540,radius:36,velocity:780,grip:1.5,power:38},
  'Armored assault truck':{reload:600,range:620,radius:43,velocity:760,grip:1.35,power:55},
  'Armored carrier':{reload:800,range:680,radius:52,velocity:640,grip:1.65,power:68},
  'Light tank':{reload:1050,range:800,radius:65,velocity:670,grip:1.75,power:90},
  'Main battle tank':{reload:1500,range:950,radius:84,velocity:520,grip:1.85,power:125},
  'Heavy tank':{reload:1900,range:1050,radius:100,velocity:500,grip:1.9,power:165},
  'Self-propelled artillery':{reload:2300,range:1400,radius:115,velocity:480,grip:1.4,power:185},
  'Rocket launcher truck':{reload:2100,range:1150,radius:115,velocity:460,grip:1.1,power:175},
  'Missile carrier':{reload:2800,range:1700,radius:145,velocity:430,grip:1.2,power:220},
  'Anti-aircraft gun truck':{reload:260,range:700,radius:30,velocity:900,grip:1.5,power:35},
  'Mortar carrier':{reload:1600,range:1200,radius:90,velocity:300,grip:1.2,power:150}
};
function roadWear(line){return clamp(Number(line?.wear)||0,0,100);}
function wearFactor(line){return 1-roadWear(line)*.004;}
function vehicleWeight(name){return /tank|artillery|carrier|truck|bus|18-wheeler|tractor/i.test(name)?2.5:/van|pickup|SUV/i.test(name)?1.4:1;}
function wearRoad(line,travel,name){
  if(line?.protected)return;
  if(!line||line.kind.category==='Boundaries'||travel<=0)return;
  const before=roadWear(line),weatherFactor=weather==='Rain'?1.3:weather==='Snow'?1.6:1;
  line.wear=clamp(before+travel/Math.max(200,roadDistances(line).at(-1))*.22*vehicleWeight(name)*weatherFactor,0,100);
  if(before<85&&line.wear>=85){
    const distances=roadDistances(line),pose=roadPose({points:line.points,distances,direction:1},distances.at(-1)/2);
    if(!roadDamage.some(site=>distance(site.point,pose.point)<site.radius))roadDamage.push({point:pose.point,angle:pose.angle,radius:55,damage:48,severity:2,maintenance:true,crew:null});
  }
}
function conditionColor(value){return value>=75?'#a64230':value>=40?'#c77e35':'#927a41';}
function drawCondition(line,points,width){
  const amount=roadWear(line);
  if(amount<8)return;
  stroke(points,`rgba(53,42,33,${Math.min(.65,amount/140)})`,Math.max(2,width*.55),[3,Math.max(3,13-amount/12)]);
}
function combatDamage(car){return clamp(Number(car.combatDamage)||0,0,100);}
function vehicleDamageFactor(car){return Math.max(.25,1-combatDamage(car)*.007);}
function damageVehicle(car,power,policeOfficer=false){
  if(car.crash)return;
  const armor=policeOfficer?1.15:vehicleWeight(car.model?.[0]??'')>1.5?1.3:1;
  car.combatDamage=clamp(combatDamage(car)+power/armor,0,100);
  if(car.combatDamage>=100){if(policeOfficer)wreckOfficer(car);else crashTraffic(car);}
}
function drawDamageBar(p,amount,width=18){
  if(amount<=0||amount>=100)return;
  ctx.fillStyle='#24332f';ctx.fillRect(p.x-width/2,p.y-11,width,3);
  ctx.fillStyle=conditionColor(amount);ctx.fillRect(p.x-width/2,p.y-11,width*amount/100,3);
}
function facilityDamage(facility){return clamp(Number(facility.damage)||0,0,100);}
function damageFacility(facility,power){
  if(facilityDamage(facility)>=100)return;
  facility.damage=clamp(facilityDamage(facility)+power,0,100);
  facility.crew=null;
}
function drawFacilityCondition(facility){
  const p=screen(facility),amount=facilityDamage(facility),crew=facility.crew;
  if(amount>=100){
    ctx.fillStyle='#766d64';ctx.fillRect(p.x-10,p.y-8,20,16);
    stroke([{x:p.x-9,y:p.y-6},{x:p.x+8,y:p.y+6}],'#392f2d',3);
    stroke([{x:p.x+7,y:p.y-7},{x:p.x-7,y:p.y+6}],'#392f2d',3);
    mapLabel(`${facility.name} · RUIN`,{x:p.x,y:p.y+16},'#9a402d');
  }else{
    mapLabel('◆ '+facility.name+(amount>=5?` · ${Math.ceil(amount)}% damage`:''),p,amount?conditionColor(amount):facility.color);
  }
  if(crew){drawCrew(crew);mapLabel(crew.phase==='travel'?'Crew en route':`${amount>=100?'REBUILD':'REPAIR'} ${Math.ceil(crew.remaining)}s`,{x:p.x,y:p.y-18},'#a64d1d');}
}
function vaporizeWrecks(point,radius){
  for(let i=state.wrecks.length-1;i>=0;i--){
    if(distance(state.wrecks[i],point)>radius)continue;
    const wreck=state.wrecks[i];
    if(wreck.deck)continue;
    state.wrecks.splice(i,1);
    traffic=traffic.filter(car=>!car.crash||!car.point||distance(car.point,wreck)>12);
    const drive=state.drive;
    if(drive?.tow===i){drive.tow=null;drive.towNotice='Towed wreck destroyed';}
    else if(drive?.tow>i)drive.tow--;
  }
}
function damageSeverity(amount){return amount>=95?3:amount>=43?2:1;}
function siteDamage(site){return clamp(Number(site.damage)||[0,25,65,110][site.severity]||25,1,180);}
function siteWorkTime(site,line){
  const amount=siteDamage(site),bridgeFactor=line?.kind.category==='Bridges'?1.4:1;
  return Math.ceil((site.maintenance?6+roadWear(line)*.15:7+amount*.18+(site.severity===3?13:0))*bridgeFactor);
}
function facilityWorkTime(facility){const amount=facilityDamage(facility);return Math.ceil(7+amount*.22+(amount>=100?18:0));}
const siteLines=new WeakMap();
function roadForSite(site){const known=siteLines.get(site);if(known&&state.lines.includes(known))return known;const hit=nearestLine(screen(site.point),Math.max(4,site.radius*scale()),-1,true);return hit&&distance(site.point,hit.point)<=site.radius?state.lines[hit.index]:null;}
function makeCrew(point,angle,total){
  const depot=window.V3?.lotFor?V3.lotFor('crew',point):null;
  if(depot)return {point:{x:depot.x,y:depot.y},phase:'travel',remaining:0,total,route:{x:depot.x,y:depot.y,node:null,path:[]}};
  const offset=distanceAlong(angle,-200);
  return {point:worldPoint(point.x+offset.x,point.y+offset.y),phase:'travel',remaining:0,total};
}
function stepCrew(crew,target,dt){
  if(crew.phase==='travel'&&crew.route&&window.V3?.driveToward){
    if(V3.driveToward(crew.route,target,dt,210,14)){crew.phase='work';crew.remaining=crew.total;}
    crew.point=V3.lanePoint?V3.lanePoint(crew.route):{x:crew.route.x,y:crew.route.y};
  }else if(crew.phase==='travel'){
    const gap=distance(crew.point,target);
    crew.point=interpolate(crew.point,target,gap?Math.min(1,70*dt/gap):1);
    if(gap<8){crew.phase='work';crew.remaining=crew.total;}
  }else crew.remaining=Math.max(0,crew.remaining-dt);
  return crew.phase==='work'&&crew.remaining<=0;
}
function vehicleTrim(length,width,braking){
  const gloss=ctx.createLinearGradient(0,-width,0,width);
  gloss.addColorStop(0,'#ffffff66');gloss.addColorStop(.45,'#ffffff08');gloss.addColorStop(1,'#081c3066');
  ctx.fillStyle=gloss;
  ctx.fillRect(-length,-width,length*1.75,2*width);
  ctx.fillStyle='#182d38';
  ctx.fillRect(length*.27,-width*.72,length*.28,width*1.44);
  ctx.fillStyle='#91c7d6';
  ctx.fillRect(length*.32,-width*.6,length*.08,width);
  for(const side of [-1,1]){
    ctx.fillStyle='#192526';
    for(const axle of [-.7,.48])ctx.fillRect(length*axle,side*width-1,length*.4,2);
    ctx.fillStyle='#fff6bb';ctx.fillRect(length-2,side*width*.58-1,2,2);
    ctx.fillStyle=braking?'#ff2929':'#923633';
    ctx.fillRect(-length,side*width*.58-1,2,2);
    if(braking)circle({x:-length,y:side*width*.58},4,'#ff351f66');
  }
}
function drawCrew(crew){
  const c=screen(crew.point);
  if(crew.route?.air&&crew.phase==='travel'&&window.V3?.drawHeli){V3.drawHeli(c,crew.route.ang||0,'#f2a516');return;}
  ctx.save();ctx.translate(c.x,c.y);ctx.rotate(crew.phase==='travel'?crew.route?.ang||0:0);ctx.translate(-c.x,-c.y);ctx.fillStyle='#efad39';ctx.fillRect(c.x-10,c.y-6,20,12);
  ctx.strokeStyle='#714d23';ctx.strokeRect(c.x-10,c.y-6,20,12);
  ctx.save();ctx.translate(c.x,c.y);vehicleTrim(10,6,false);
  ctx.fillStyle='#684421';ctx.fillRect(-8,-4,8,8);
  ctx.fillStyle='#ffdc55';ctx.fillRect(-7,-3,6,6);
  circle({x:1,y:0},3,Math.floor(performance.now()/350)%2?'#fff6ab':'#f87518');
  ctx.restore();
  ctx.restore();
}
function validatedCrew(crew,validPoint){
  if(!crew||!validPoint(crew.point)||!['travel','work'].includes(crew.phase)||!Number.isFinite(crew.remaining)||!Number.isFinite(crew.total))return null;
  return {point:crew.point,phase:crew.phase,remaining:clamp(crew.remaining,0,120),total:clamp(crew.total,1,120)};
}
let pursuit=null;
let roadDamage=[],shots=[],blasts=[];
const angleDelta=(a,b)=>Math.atan2(Math.sin(a-b),Math.cos(a-b));
const distanceAlong=(a,b)=>({x:Math.cos(a)*b,y:Math.sin(a)*b});
function resetPursuit(){pursuit=null;}
function startRoadPursuit(point,extraHeat=0){
  if(!$('police-enabled').checked||!state.drive)return;
  if(!pursuit)pursuit={heat:0,level:1,officers:[],helicopters:[],nextDispatch:0,compliance:0};
  pursuit.heat+=extraHeat;
  if(!pursuit.officers.length&&performance.now()>=pursuit.nextDispatch)dispatchPolice(point,performance.now());
}
function dispatchPolice(point,now){
  const angle=state.drive?.free.angle??0;
  const spread=(pursuit.officers.length%2?1:-1)*(0.6+Math.random()*.5);
  const offset=distanceAlong(angle+Math.PI+spread,250+pursuit.officers.length*42);
  let spawn=worldPoint(point.x+offset.x,point.y+offset.y);
  const hit=nearestLine(screen(spawn),Math.max(35,150*scale()),-1,true);
  if(hit&&distance(hit.point,point)>90)spawn=hit.point;
  if(distance(spawn,point)<90){
    const other=distanceAlong(angle+spread,270);
    spawn=worldPoint(point.x+other.x,point.y+other.y);
  }
  pursuit.officers.push({point:{...spawn},angle:Math.atan2(point.y-spawn.y,point.x-spawn.x),speed:45,water:0,damage:0,hitAt:0});
  pursuit.nextDispatch=now+650;
}
function wreckOfficer(officer){
  if(officer.crash)return;
  officer.crash=true;
  state.wrecks.push({...officer.point,angle:officer.angle});
  if(pursuit)pursuit.heat+=3;
}
function updatePursuit(point,speed,dt,now){
  if(!pursuit)return '';
  const chase=pursuit;
  const moving=Math.abs(speed)>32;
  if(moving){chase.heat+=dt*(Math.abs(speed)>150?1.4:1);chase.compliance=0;}
  chase.level=clamp(1+Math.floor(chase.heat/9),1,5);
  chase.officers=chase.officers.filter(officer=>!officer.crash);
  const targetCount=[0,1,3,5,7,10][chase.level];
  if(chase.officers.length<targetCount&&now>=chase.nextDispatch)dispatchPolice(point,now);
  const airCount=chase.level===5?2:chase.level>=3?1:0;
  while(chase.helicopters.length<airCount){
    const i=chase.helicopters.length;
    const offset=distanceAlong(i*Math.PI,260);
    chase.helicopters.push({point:worldPoint(point.x+offset.x,point.y+offset.y),angle:0});
  }
  chase.helicopters.forEach((heli,i)=>{
    const offset=distanceAlong(now/1800+i*Math.PI,100+40*i);
    const target=worldPoint(point.x+offset.x,point.y+offset.y),span=distance(heli.point,target);
    if(span>1){heli.angle=Math.atan2(target.y-heli.point.y,target.x-heli.point.x);heli.point=interpolate(heli.point,target,Math.min(1,450*dt/span));}
  });
  let nearby=false;
  for(const officer of chase.officers){
    if(officer.crash)continue;
    const previous=officer.point,gap=distance(previous,point);
    const surface=nearestLine(screen(previous),Math.max(4,6*laneWidth()),-1,true);
    const onRoad=surface&&distance(screen(previous),screen(surface.point))<=state.lines[surface.index].kind.lanes*laneWidth(state.lines[surface.index].kind)/2;
    const lead=state.drive?.free.angle??0;
    const ahead=gap>75?Math.min(110,Math.abs(speed)*.35):0;
    const target={x:point.x+Math.cos(lead)*ahead,y:point.y+Math.sin(lead)*ahead};
    const desired=Math.atan2(target.y-previous.y,target.x-previous.x);
    const grip=onRoad?roadGrip():Math.min(.95,groundGrip(previous)*1.5);
    const turn=clamp(angleDelta(desired,officer.angle),-2.9*grip*dt,2.9*grip*dt);
    officer.angle+=turn;
    const stopping=!moving&&gap<42;
    const maxSpeed=(295+chase.level*34)*grip*vehicleDamageFactor(officer);
    const aiming=Math.max(.26,Math.cos(angleDelta(desired,officer.angle)));
    const targetSpeed=stopping?0:Math.min(maxSpeed,25+gap*2.1)*aiming;
    officer.speed+=clamp(targetSpeed-officer.speed,-350*dt,210*dt);
    const travel=distanceAlong(officer.angle,officer.speed*dt);
    const next=worldPoint(previous.x+travel.x,previous.y+travel.y);
    if(blockedByTrailer(previous,next)){officer.speed=0;continue;}
    if(officer.speed>75&&distance(next,{x:previous.x+travel.x,y:previous.y+travel.y})>0.1){wreckOfficer(officer);continue;}
    const kind=surface?state.lines[surface.index].kind:null;
    const crossing=onRoad&&(kind.category==='Bridges'||kind.name==='Tunnel');
    officer.water=!crossing&&[0,9].includes(terrainAt(state.map,next))?officer.water+dt:Math.max(0,officer.water-dt);
    officer.point=next;
    if(officer.water>3){wreckOfficer(officer);continue;}
    if(officer.speed>65&&now>=officer.hitAt){
      const struck=traffic.find(car=>car.point&&!car.crash&&project(car.point,previous,next).distance<10);
      const obstacle=state.wrecks.some(wreck=>project(wreck,previous,next).distance<12)||roadDamage.some(site=>distance(site.point,next)<site.radius*.35);
      const other=chase.officers.find(car=>car!==officer&&!car.crash&&project(car.point,previous,next).distance<7&&Math.abs(angleDelta(car.angle,officer.angle))>1.2);
      if(struck||obstacle||other){
        if(struck)crashTraffic(struck);
        if(other&&officer.speed>145)wreckOfficer(other);
        officer.damage++;officer.hitAt=now+850;
        if(officer.speed>160||officer.damage>=2){wreckOfficer(officer);continue;}
        officer.speed*=.25;
      }
    }
    if(distance(officer.point,point)<48)nearby=true;
  }
  if(!moving&&nearby)chase.compliance+=dt;
  else if(!nearby)chase.compliance=0;
  if(chase.compliance>=2){resetPursuit();return 'Arrested';}
  return `Wanted ${'★'.repeat(chase.level)}${'☆'.repeat(5-chase.level)} · ${chase.officers.filter(car=>!car.crash).length} police${airCount?' · '+airCount+' helicopter'+(airCount>1?'s':''):''}${!moving&&nearby?' · Pulling over':''}`;
}
function damageRoad(point,radius=75,power=90){
  const hit=nearestLine(screen(point),Math.max(6,radius*scale()),-1,true);
  if(!hit||state.lines[hit.index].protected||distance(point,hit.point)>radius)return false;
  const line=state.lines[hit.index],a=line.points[hit.segment],b=line.points[hit.segment+1];
  const angle=Math.atan2(b.y-a.y,b.x-a.x);
  const amount=Math.max(6,power*.62*(1-distance(point,hit.point)/Math.max(radius*1.7,1)));
  const existing=roadDamage.find(site=>distance(site.point,hit.point)<Math.max(site.radius,radius)*.8);
  if(existing){
    existing.radius=Math.max(existing.radius,radius);
    existing.damage=clamp(siteDamage(existing)+amount,1,180);
    existing.severity=damageSeverity(existing.damage);
    existing.maintenance=false;existing.crew=null;
  }else roadDamage.push({point:hit.point,angle,radius,damage:amount,severity:damageSeverity(amount),crew:null});
  return true;
}
function explode(point,radius,fromPlayer=false,power=125){
  if(peaceful())return;
  // Existing wrecks vanish; vehicles wrecked by this blast remain for later cleanup.
  vaporizeWrecks(point,radius*.75);
  const damaged=damageRoad(point,radius,power);
  const blastPower=target=>{const gap=distance(target,point);return gap<=radius?power*(1-.72*gap/radius):0;};
  for(const car of traffic)if(car.point&&!car.crash){const hit=blastPower(car.point);if(hit>0)damageVehicle(car,hit);}
  for(const officer of pursuit?.officers??[])if(!officer.crash){const hit=blastPower(officer.point);if(hit>0)damageVehicle(officer,hit,true);}
  for(const facility of state.facilities){const hit=blastPower(facility);if(hit>0)damageFacility(facility,hit);}
  if(window.V3?.blastServices)V3.blastServices(point,radius);
  blasts.push({point:{...point},radius,expires:performance.now()+720});
  if(fromPlayer&&state.drive)startRoadPursuit(state.drive.free.point,damaged?9:3);
  repaint();
  return damaged;
}
function bombRoadAt(p){
  if(peaceful())return;
  if(!inside(p)){status('Click inside the map to bomb an area.');return;}
  const targets=[...state.wrecks,...state.facilities,...traffic.filter(car=>car.point&&!car.crash).map(car=>car.point)];
  let point=world(p),nearest=14;
  for(const target of targets){const gap=distance(screen(target),p);if(gap<nearest){nearest=gap;point=target;}}
  if(nearest===14){const hit=nearestLine(p,18,-1,true);if(hit)point=hit.point;}
  explode(point,100,false,150);
  status('Area bombed · dispatch construction to damaged roads or facilities.');
}
function dispatchCrewAt(p){
  let site=null,facility=null,closest=27;
  for(const candidate of roadDamage){const d=distance(screen(candidate.point),p);if(d<closest){site=candidate;closest=d;}}
  for(const candidate of state.facilities)if(facilityDamage(candidate)>0){const d=distance(screen(candidate),p);if(d<closest){facility=candidate;closest=d;site=null;}}
  if(facility){
    if(facility.crew){status('A construction crew is already assigned.');return;}
    facility.crew=makeCrew(facility,0,facilityWorkTime(facility));
    status(`Crew dispatched · ${facilityDamage(facility)>=100?'rebuild':'repair'} ${facility.name} · ${facility.crew.total}s work after arrival.`);
    repaint();return;
  }
  if(!site){
    const hit=nearestLine(p,20,-1,true);
    const line=hit?state.lines[hit.index]:null;
    if(!line||roadWear(line)<.5){status('Click a worn or damaged road, bridge or facility.');return;}
    if(roadDamage.some(item=>item.maintenance&&roadForSite(item)===line)){status('A maintenance site is already assigned to this road.');return;}
    const a=line.points[hit.segment],b=line.points[hit.segment+1];
    site={point:hit.point,angle:Math.atan2(b.y-a.y,b.x-a.x),radius:65,damage:Math.max(8,roadWear(line)),severity:damageSeverity(Math.max(8,roadWear(line))),maintenance:true,crew:null};
    roadDamage.push(site);
  }
  if(site.roadblock){status('Roadblocks stay until you click them to remove them.');return;}
  if(site.crew){status('A construction crew is already assigned.');return;}
  site.crew=makeCrew(site.point,site.angle,siteWorkTime(site,roadForSite(site)));
  if($('vehicle').value==='Construction crew'){
    site.crew.point={...site.point};
    site.crew.phase='work';
    site.crew.remaining=site.crew.total;
    status('Crew placed · '+site.crew.total+' seconds of work');
    repaint();return;
  }
  status(`Crew dispatched · ${site.maintenance?'resurface':site.severity===3?'rebuild':'repair'} roadway · ${site.crew.total}s work after arrival.`);
  repaint();
}
function updateConstruction(dt){
  let changed=false;
  roadDamage=roadDamage.filter(site=>{
    if(!site.crew)return true;
    changed=true;
    if(!stepCrew(site.crew,site.point,dt))return true;
    const line=roadForSite(site);
    if(line)line.wear=site.maintenance?0:Math.max(0,roadWear(line)-siteDamage(site)*.5);
    return false;
  });
  for(const facility of state.facilities)if(facility.crew){
    changed=true;
    if(stepCrew(facility.crew,facility,dt)){facility.damage=0;facility.crew=null;}
  }
  return changed;
}
function approachingDamage(car,step){
  if(!roadDamage.length||!car.line)return null;
  const point=roadPose(car,car.position).point;
  const ahead=roadPose(car,clamp(car.position+car.direction*Math.max(30,step),0,car.distances.at(-1))).point;
  return roadDamage.find(site=>distance(ahead,site.point)<site.radius+20&&distance(point,site.point)>distance(ahead,site.point));
}
function trafficWorks(car,step,now){
  car.flagStop=false;
  if(window.V3){const w=V3.wreckResponse(car,step,now);if(w!==null)return w;}
  if(window.V3){const here=car.point??roadPose(car,car.position).point;const ahead=roadPose(car,clamp(car.position+car.direction*Math.max(30,step),0,car.distances.at(-1))).point;if(V3.floodAt(ahead)&&!V3.floodAt(here)){car.flagStop=true;return 0;}}
  car.flagOffset=null;
  for(const zone of roadDamage){
    if(zone.crew?.phase!=='work'||distance(car.point??roadPose(car,car.position).point,zone.point)>zone.radius+120)continue;
    const pose=roadPose(car,car.position);
    const facing=Math.cos(pose.angle-zone.angle);
    if(Math.abs(facing)<.7)continue;
    const direction=Math.sign(facing);
    const gap=(zone.point.x-pose.point.x)*Math.cos(pose.angle)+(zone.point.y-pose.point.y)*Math.sin(pose.angle);
    const lanes=car.line.kind.lanes;
    const closed=zone.severity===3||lanes===1;
    if(gap>zone.radius+15&&(closed||(lanes<4&&direction!==flagDirection(zone,now)))){
      car.flagStop=true;
      return 0;
    }
    if(!closed){
      car.flagOffset=lanes>=4?laneTarget(lanes,1,car.line.kind):-direction*laneWidth(car.line.kind)*.5;
      if(lanes>=4)car.laneSlot=1;
      car.laneAt=now+900;
      return step*.65;
    }
  }
  const site=approachingDamage(car,step);
  if(!site)return step;
  if(car.line.kind.lanes>=4&&site.severity<3){
    const slot=Math.max(1,Math.floor(car.line.kind.lanes/2)-1);
    car.laneSlot=slot;car.laneAt=now+1200;
    return step*.35;
  }
  return 0;
}
function playerRoadDamage(drive,previous,point,road,speed,now){
  drive.blockedByWorks=false;
  if(window.V3&&road&&V3.floodAt(point)&&!V3.floodAt(previous)){drive.blockedByWorks=true;return 0;}
  if(window.V3&&road&&V3.stormAt(point))speed*=.55;
  if(!road||!roadDamage.length)return speed;
  const site=roadDamage.find(item=>{
    const dx=point.x-item.point.x,dy=point.y-item.point.y;
    const lateral=dy*Math.cos(item.angle)-dx*Math.sin(item.angle);
    const along=dx*Math.cos(item.angle)+dy*Math.sin(item.angle);
    if(Math.abs(along)>item.radius||Math.abs(lateral)*scale()>road.kind.lanes*laneWidth(road.kind)/2+2)return false;
    if(item.severity===3||road.kind.lanes===1)return true;
    if(item.crew?.phase==='work'){
      if(road.kind.lanes>=4)return Math.abs(lateral)*scale()>(road.kind.lanes/2-1)*laneWidth(road.kind);
      return lateral>=0;
    }
    return true;
  });
  if(!site){drive.damageSite=null;return speed;}
  const along=p=>(p.x-site.point.x)*Math.cos(site.angle)+(p.y-site.point.y)*Math.sin(site.angle);
  if((site.severity===3||site.crew?.phase==='work')&&Math.abs(along(point))<Math.abs(along(previous))){
    drive.blockedByWorks=true;
    return 0;
  }
  if(!site.maintenance&&drive.damageSite!==site&&Math.abs(speed)>75&&now>=impactUntil){
    drive.damageSite=site;
    return applyImpact(point,drive.free.angle,speed,now);
  }
  const cap=site.crew?.phase==='work'?35:65;
  return clamp(speed,-cap,cap);
}
function fireMilitary(drive,now){return window.CedarKit.fire(drive,now)}
function updateShots(dt,now){
  const changed=shots.length>0||blasts.length>0;
  for(const shot of shots){
    const travel=Math.min(shot.remaining,shot.speed*dt),offset=distanceAlong(shot.angle,travel);
    const intended={x:shot.point.x+offset.x,y:shot.point.y+offset.y};
    const next=worldPoint(intended.x,intended.y);
    let impact=null,closest=Infinity;
    function target(point,width){
      const hit=project(point,shot.point,next),along=distance(shot.point,hit.point);
      if(hit.distance<width&&along<closest){closest=along;impact=point;}
    }
    for(const car of traffic)if(car.point&&!car.crash)target(car.point,12);
    for(const car of pursuit?.officers??[])if(!car.crash)target(car.point,14);
    for(const wreck of state.wrecks)target(wreck,15);
    for(const facility of state.facilities)target(facility,Math.max(20,9/scale()));
    const onRoad=shot.remaining<shot.radius*3&&nearestLine(screen(next),Math.max(2,shot.radius*scale()*.22),-1,true);
    shot.point=next;shot.remaining-=travel;
    if(impact||onRoad||shot.remaining<=0||distance(next,intended)>0.1){
      explode(impact??next,shot.radius,true,shot.power);shot.remaining=0;
    }
  }
  shots=shots.filter(shot=>shot.remaining>0);
  blasts=blasts.filter(blast=>blast.expires>now);
  return changed;
}
function flagDirection(zone,now){
  const phase=now%16000;
  const open=phase<5000?1:phase>=8000&&phase<13000?-1:0;
  if(!open)return 0;
  for(const car of traffic){
    if(car.crash||car.flagOffset==null||!car.point)continue;
    const pose=roadPose(car,car.position);
    if(distance(pose.point,zone.point)<zone.radius+18&&Math.cos(pose.angle-zone.angle)*open<0)return 0;
  }
  return open;
  return 0;
}
function drawFlaggers(site,r){
  const siteRoad=roadForSite(site),lanes=siteRoad?.kind.lanes??2;
  const now=performance.now();
  for(const side of [-1,1]){
    const go=site.severity<3&&lanes>1&&(lanes>=4||flagDirection(site,now)===-side);
    ctx.save();
    ctx.translate(side*(r+15),-side*(lanes*laneWidth(siteRoad?.kind)/2+7));
    ctx.rotate(-site.angle);
    ctx.fillStyle='#203c4c';ctx.fillRect(-3,1,2,6);ctx.fillRect(1,1,2,6);
    ctx.fillStyle='#ff781c';ctx.fillRect(-4,-5,8,8);
    ctx.fillStyle='#fff5ad';ctx.fillRect(-4,-2,8,2);
    circle({x:0,y:-7},3,'#ffcf45','#704521');
    const hand={x:side*9,y:go?-5+3*Math.sin(now/190):-9};
    stroke([{x:0,y:-2},hand],'#553b25',2);
    circle(hand,5,go?'#178750':'#c82c2a','#fff');
    stroke([{x:hand.x-2,y:hand.y},{x:hand.x+2,y:hand.y}],'white',1.5);
    if(go)stroke([{x:hand.x,y:hand.y-2},{x:hand.x+2,y:hand.y},{x:hand.x,y:hand.y+2}],'white',1);
    ctx.restore();
  }
}
function drawIncidents(){
  for(const site of roadDamage){
    const p=screen(site.point),r=Math.max(7,site.radius*scale());
    if(p.x< -r-50||p.y< -r-50||p.x>view.w+r+50||p.y>view.h+r+50)continue;
    const width=Math.max(5,laneWidth()*.42);
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(site.angle);
    ctx.fillStyle=site.severity===3?'#352d29':site.maintenance?'#84745f':'#584842';ctx.fillRect(-r,-width,2*r,2*width);
    ctx.strokeStyle='#221d1a';ctx.lineWidth=1;
    for(let i=-1;i<=1;i++){ctx.beginPath();ctx.moveTo(i*r*.57-width*.45,-width);ctx.lineTo(i*r*.57+width*.4,width);ctx.stroke();}
    if(site.crew?.phase==='work'){
      drawFlaggers(site,r);
      ctx.fillStyle='#e98d31';ctx.fillRect(-r,-width-3,2*r,3);
      for(let i=-1;i<=1;i++)circle({x:i*r*.7,y:0},3,'#ffca48','#754414');
    }
    ctx.restore();
    const label=site.maintenance?'RESURFACE':site.severity===3?'REBUILD':site.severity===2?'REPAIR':'PATCH';
    mapLabel(site.crew?.phase==='work'?`${label} ${Math.ceil(site.crew.remaining)}s`:site.crew?'Crew en route':site.roadblock?'ROADBLOCK':site.severity===3?'ROAD DESTROYED':site.maintenance?'WORN ROAD':`${Math.round(siteDamage(site))}% DAMAGE`,{x:p.x,y:p.y-width-12},'#a64d1d');
    if(site.crew)drawCrew(site.crew);
  }
  for(const officer of pursuit?.officers??[]){
    if(officer.crash)continue;
    const p=screen(officer.point),size=laneWidth()/18;
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(officer.angle);ctx.scale(size,size);
    ctx.fillStyle='#254f87';ctx.fillRect(-10,-6,20,12);ctx.strokeStyle='#182e43';ctx.strokeRect(-10,-6,20,12);
    ctx.fillStyle='#e9f2ed';ctx.fillRect(-2,-6,5,12);ctx.fillStyle='#222c37';ctx.fillRect(4,-4,4,8);
    ctx.fillStyle=Math.floor(performance.now()/130)%2?'#fb3d49':'#36b8ff';ctx.fillRect(-2,-6,3,6);
    ctx.fillStyle=Math.floor(performance.now()/130)%2?'#36b8ff':'#fb3d49';ctx.fillRect(-2,0,3,6);
    ctx.restore();
    drawDamageBar(p,combatDamage(officer));
  }
  for(const heli of pursuit?.helicopters??[]){
    const p=screen(heli.point),target=state.drive?screen(state.drive.free.point):p;
    ctx.fillStyle='#dbedfb38';ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(target.x-23,target.y+13);ctx.lineTo(target.x+23,target.y+13);ctx.closePath();ctx.fill();
    circle(target,22,null,'#e2f3ff9a');
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(heli.angle);ctx.fillStyle='#233d54';ctx.fillRect(-10,-5,20,10);ctx.fillRect(-21,-2,12,4);ctx.fillStyle='#73a9ca';ctx.fillRect(3,-4,6,8);ctx.rotate(performance.now()/32);stroke([{x:-22,y:0},{x:22,y:0}],'#273e47',2);stroke([{x:0,y:-22},{x:0,y:22}],'#273e47',2);ctx.restore();
  }
  for(const shot of shots){const p=screen(shot.point);circle(p,shot.orb?5:3,shot.tint||'#f6cd59','#ad7321');}
  for(const blast of blasts){const p=screen(blast.point),life=clamp((blast.expires-performance.now())/720,0,1),r=Math.max(8,blast.radius*scale())*(1.2-life*.5);circle(p,r,`rgba(231,104,44,${life*.65})`,`rgba(253,205,91,${life})`);circle(p,r*.42,`rgba(255,222,128,${life})`);}
}
function restoreRoadDamage(data,validPoint){
  const records=Array.isArray(data.roadDamage)?data.roadDamage:[];
  return records.filter(item=>item&&validPoint(item.point)&&Number.isFinite(item.angle)&&Number.isFinite(item.radius)&&item.radius>=20&&item.radius<=150)
    .slice(0,5000).map(item=>{
      const damage=siteDamage(item);
      return {point:item.point,angle:item.angle,radius:item.radius,damage,severity:damageSeverity(damage),maintenance:item.maintenance===true,roadblock:item.roadblock===true,crew:validatedCrew(item.crew,validPoint)};
    });
}
$('bomb-road').onclick=()=>setMode('bomb');
$('roadblock').onclick=()=>setMode('roadblock');
$('repair-road').onclick=()=>setMode('repair-road');
$('lane-width-tool').onclick=()=>setMode('lane-width');
function setLaneWidthAt(p){
  const hit=nearestLine(p,20,-1,true);
  const index=hit?hit.index:-1,previous=state.lines[index];
  if(!previous||previous.kind.category==='Boundaries'||!previous.kind.lanes){status('Click a road or bridge to change its lane width.');return;}
  if(previous.protected){protectedNotice();return;}
  const value=Number($('lane-width').value)||1,choice=$('lane-width').selectedOptions[0].textContent;
  if(laneScale(previous.kind)===value){status(`That road already has ${choice.toLowerCase()} lanes.`);return;}
  const next={...previous,kind:{...previous.kind,laneScale:value}};
  delete next.cost;
  const cost=price(next,state.map,state.cities),oldCost=(previous.cost??=price(previous,state.map,state.cities)).total;
  if(!budgetAllows(spending()+cost.total-oldCost))return;
  next.cost=cost;state.lines[index]=next;record('lines',index,previous);
  status(`${choice} lanes · ${info(cost)}`);
}
const fireButton=$('fire-weapon');
fireButton.addEventListener('pointerdown',event=>{event.preventDefault();fireButton.setPointerCapture(event.pointerId);state.driveKeys.add('f');});
for(const type of ['pointerup','pointercancel','lostpointercapture','blur'])fireButton.addEventListener(type,()=>state.driveKeys.delete('f'));
setInterval(()=>{
  if(window.V3?.paused)return;
  let changed=updateConstruction(.05);
  if(updateShots(.05,performance.now()))changed=true;
  if(autoWeather&&performance.now()>=weatherAt){
    const choices=['Clear','Cloudy','Rain','Snow'].filter(kind=>kind!==weather);
    weather=choices[Math.floor(Math.random()*choices.length)];
    weatherAt=performance.now()+12000+Math.random()*12000;changed=true;
  }
  for(const unit of units)if(unit.position&&unit.target){
    const span=distance(unit.position,unit.target);
    unit.position=interpolate(unit.position,unit.target,span<=8?1:8/span);
    if(span<=8)unit.target=null;
    changed=true;
  }
  const density=$('traffic-density').value;
  const models=trafficModels.filter(([name])=>trafficTypes.get(name).checked);
  if(density!=='None'&&models.length){
    const roads=state.lines.filter(line=>line.kind.category!=='Boundaries'&&line.kind.category!=='Service access'&&roadDistances(line).at(-1)>0);
    const activeRoads=new Set(roads);
    traffic=traffic.filter(car=>activeRoads.has(car.line)&&(!car.crash||car.crash>Date.now()));
    const spacing=trafficDensities[density];
    const total=roads.reduce((sum,line)=>sum+roadDistances(line).at(-1),0);
    const target=Math.floor(total/spacing),slots=new Map();
    let covered=0,allocated=0;
    if(target)for(const line of roads){
      covered+=roadDistances(line).at(-1);
      const cumulative=Math.floor(covered*target/total+1e-9),count=cumulative-allocated;
      if(count)slots.set(line,count);
      allocated=cumulative;
    }
    if(traffic.length>target)traffic.length=target;
    if(traffic.length<target){
      const occupied=new Map();
      for(const car of traffic){
        const count=slots.get(car.line);
        if(!count)continue;
        if(!occupied.has(car.line))occupied.set(car.line,new Set());
        occupied.get(car.line).add(Math.min(count-1,Math.floor(car.position/car.distances.at(-1)*count)));
      }
      for(const [line,count] of slots){
        const distances=roadDistances(line),length=distances.at(-1);
        for(let slot=0;slot<count&&traffic.length<target;slot++){
          if(occupied.get(line)?.has(slot))continue;
          // Random placement inside each slot and across every lane in the car's direction.
          const position=clamp((slot+.5+(Math.random()-.5)*.6)*length/count,0,length),direction=slot%2===0?1:-1;
          if(traffic.some(other=>!other.crash&&other.line===line&&other.direction===direction&&Math.abs(other.position-position)<60))continue;
          const model=models[Math.floor(Math.random()*models.length)];
          const car={line,points:line.points,distances,direction,position,model,police:model[0]==='Police car',
            speed:model[3]*(.85+Math.random()*.3),reckless:Math.random()<.20};
          const lanes=line.kind.lanes;
          car.laneSlot=lanes>=4?Math.floor(Math.random()*Math.floor(lanes/2)):0;
          car.point=lanePose(roadPose(car,position),lanes,laneTarget(lanes,car.laneSlot,line.kind)).point;
          if(state.wrecks.some(w=>w.deck&&trailerGap(w,car.point)<10))continue;
          if(state.drive&&distance(car.point,carPose(state.drive).point)<120)continue;
          traffic.push(car);
        }
      }
    }
    const now=performance.now(),headways=trafficHeadways(),hasDeck=state.wrecks.some(w=>w.deck),blockers=playerBlockers();
    for(const car of traffic)if(!car.crash){
      const was=car.lastStep;car.lastStep=0;
      car.point=roadPose(car,car.position).point;
      if(car.pulled>now)continue;
      const length=car.distances.at(-1);
      const sign=nearSign(car.point),limit=sign?.limit,gap=sign?distance(car.point,sign.point):Infinity;
      const ahead=roadPose(car,clamp(car.position+car.direction*8,0,length)).point;
      const approaching=sign&&distance(ahead,sign.point)<gap;
      if(state.wrecks.some(wreck=>!wreck.deck&&distance(ahead,wreck)<12&&distance(ahead,wreck)<distance(car.point,wreck)))continue;
      if(car.stopSign!==sign){car.stopSign=sign;car.waitUntil=0;}
      if(limit===-1&&gap<=24&&approaching&&!car.waitUntil)car.waitUntil=now+800;
      const waiting=car.waitUntil>now;
      const blocked=limit===0&&gap<=32||limit===-2&&gap<=24&&lightRed(sign.point,now)||limit===-4&&gap<=24&&yieldTraffic(sign.point,car.point,car);
      const mph=car.speed*METERS_PER_MAP_PIXEL*3600/1609.344;
      const cap=limit===-3||limit===-5||limit>0?adaptiveLimit(car.line,limit===-3?15:limit===-5?20:limit):adaptiveLimit(car.line),breaking=(blocked&&approaching)||waiting||(cap>0&&mph>cap);
      let speed=car.speed*vehicleDamageFactor(car)*wearFactor(car.line);
      if(car.reckless&&!car.police&&breaking)car.wanted=true;
      else if(!car.police){
        if(limit===0&&gap<=32&&approaching){car.direction*=-1;continue;}
        if((blocked&&approaching)||waiting)continue;
        if(cap>0)speed=Math.min(speed,cap*1609.344/(3600*METERS_PER_MAP_PIXEL));
      }
      const playerGap=blockerGap(car,roadPose(car,car.position),blockers);
      car.playerBlocked=playerGap<40;
      if(playerGap<25)car.blockedSince??=now;else car.blockedSince=null;
      // On a two-way road, pass a stopped player through the oncoming lane once it is clear.
      if(car.line.kind.lanes===2&&car.blockedSince&&now-car.blockedSince>2500&&!(car.passUntil>now)&&
        !traffic.some(o=>o!==car&&!o.crash&&o.line===car.line&&o.direction!==car.direction&&o.point&&distance(o.point,car.point)<220))car.passUntil=now+3500;
      let step=trafficWorks(car,Math.min(speed*.05,(headways.get(car)??Infinity)*.2,playerGap*.2,(window.V3?.railGap?V3.railGap(car,now):Infinity)*.2),now)*(window.V3?V3.trafficSlow(car):1);
      if(playerGap<6)car.flagStop=true;
      if(car.passUntil>now&&car.flagOffset==null)car.flagOffset=-laneWidth(car.line.kind)*.5;
      // Brake at once, but pull away gradually instead of jumping to full speed.
      if(Number.isFinite(was))step=Math.min(step,was+speed*.05*.06);
      car.lastStep=step;
      if(step>0){
        const offset=car.laneOffset??laneTarget(car.line.kind.lanes,car.laneSlot??0,car.line.kind);
        const from=lanePose(roadPose(car,car.position),car.line.kind.lanes,offset).point;
        const saved=hasDeck?{...car}:null;
        advanceTraffic(car,step,now);
        const to=lanePose(roadPose(car,car.position),car.line.kind.lanes,offset).point;
        if(saved&&blockedByTrailer(from,to,car.model[2])){
          Object.assign(car,saved);car.flagStop=true;
        }else wearRoad(car.line,step,car.model[0]);
      }
      car.point=roadPose(car,car.position).point;
    }
    const byPosition=new Map(),wantedByRoad=new Map();
    for(const car of traffic)if(!car.crash){
      if(!byPosition.has(car.line))byPosition.set(car.line,new Map());
      const positions=byPosition.get(car.line),block=Math.floor(car.position/45);
      if(!positions.has(block))positions.set(block,[]);
      positions.get(block).push(car);
      if(car.wanted){
        if(!wantedByRoad.has(car.line))wantedByRoad.set(car.line,[]);
        wantedByRoad.get(car.line).push(car);
      }
    }
    for(const car of traffic)if(!car.crash){
      const lanes=car.line.kind.lanes,slot=car.laneSlot??0;
      const positions=byPosition.get(car.line),block=Math.floor(car.position/45);
      const ahead=lanes>=4&&now>=(car.laneAt??0)&&[block,block+car.direction].some(index=>
        positions.get(index)?.some(other=>other.direction===car.direction&&(other.laneSlot??0)===slot&&
          (other.position-car.position)*car.direction>0&&(other.position-car.position)*car.direction<45));
      const blockedByPlayer=lanes>=4&&car.playerBlocked&&now>=(car.laneAt??0);
      if(ahead||blockedByPlayer){
        const own=Math.floor(lanes/2),free=index=>index>=0&&index<own&&![block-1,block,block+1].some(b=>
          positions.get(b)?.some(other=>other!==car&&other.direction===car.direction&&(other.laneSlot??0)===index&&Math.abs(other.position-car.position)<50));
        const choice=[slot+1,slot-1].find(free);
        if(choice!==undefined){car.signalSide=choice>slot?-1:1;car.laneSlot=choice;car.signalUntil=now+1600;car.laneAt=now+2000;}
        else car.laneAt=now+600;
      }
      const target=car.flagOffset??laneTarget(lanes,car.laneSlot??0,car.line.kind);
      const previous=Math.min(laneTarget(lanes,0,car.line.kind),car.laneOffset??target);
      const nextOffset=previous+(target-previous)*.28;
      const pose=roadPose(car,car.position);
      car.laneOffset=hasDeck&&blockedByTrailer(lanePose(pose,lanes,previous).point,lanePose(pose,lanes,nextOffset).point,car.model[2])?previous:nextOffset;
      car.point=lanePose(roadPose(car,car.position),lanes,car.laneOffset).point;
    }
    for(const officer of traffic)if($('police-enabled').checked&&officer.police&&!officer.crash){
      let wanted=null,span=Infinity;
      for(const candidate of wantedByRoad.get(officer.line)??[])if(candidate.wanted){
        const gap=Math.abs(candidate.position-officer.position);
        if(gap<span){span=gap;wanted=candidate;}
      }
      if(!wanted)continue;
      if(span<=22){wanted.wanted=false;wanted.reckless=false;wanted.pulled=now+4000;}
      else officer.direction=wanted.position>officer.position?1:-1;
    }
    const collisionRange=Math.min(7,3/scale()),collisionCells=new Map();
    for(const car of traffic){
      if(car.pulled>now||car.crash)continue;
      const cx=Math.floor(car.point.x/collisionRange),cy=Math.floor(car.point.y/collisionRange);
      let other;
      for(let dx=-1;dx<=1&&!other;dx++)for(let dy=-1;dy<=1&&!other;dy++){
        other=collisionCells.get(`${cx+dx},${cy+dy}`)?.find(candidate=>!candidate.crash&&distance(car.point,candidate.point)<collisionRange);
      }
      if(other){crashTraffic(car);crashTraffic(other);}
      else{
        const cell=`${cx},${cy}`;
        if(!collisionCells.has(cell))collisionCells.set(cell,[]);
        collisionCells.get(cell).push(car);
      }
    }
    changed=true;
  }
  if(changed||pursuit||state.wrecks.some(w=>w.deck)||weather!=='Clear'||state.signs.some(sign=>sign.limit===-2))repaint();
},50);
$('use-notice').addEventListener('cancel',event=>event.preventDefault());
refreshUnits();
$('use-notice').showModal();
function mapSummary(lines,cities,facilities,unitList,terrain,limits){
  let length=0,base=0,surcharge=0,roads=0,bridges=0,boundaries=0;
  for(const line of lines){
    if(line.kind.category==='Boundaries'){boundaries++;continue;}
    if(line.kind.category==='Bridges')bridges++;else roads++;
    const cost=price(line,terrain,cities);
    length+=cost.length;base+=cost.base;surcharge+=cost.surcharge;
  }
  const total=base+surcharge;
  const money=amount=>amount===null?'Off':dollars(amount);
  const report=[
    'Roads: '+roads+'  Bridges: '+bridges+'  Boundaries: '+boundaries,
    'Cities: '+cities.length+'  Facilities: '+facilities.length+'  Units: '+unitList.length,
    'Road and bridge length: '+Math.round(length).toLocaleString('en-US')+' map pixels',
    '',
    'Base construction: '+money(base),
    'Terrain surcharge: '+money(surcharge),
    'Total construction: '+money(total),
    'Budget guideline: '+money(limits.guideline),
    'Absolute cap: '+money(limits.cap),
  ];
  if(limits.cap!==null)report.push((total<=limits.cap?'Remaining under cap: ':'Over cap: ')+money(Math.abs(limits.cap-total)));
  return report.join('\n');
}
$('map-summary').onclick=()=>{
  $('summary-report').textContent=mapSummary(state.lines,state.cities,state.facilities,units,state.map,budgets);
  $('summary-dialog').showModal();
};
(function(){
'use strict';
/* ===== Cedarmille 3.0.0 : aircraft, airports, munitions, roadworks, graphics ===== */
const V3=window.V3={version:'3.0.0',gfx:'real',keys:new Set(),f:null,bombs:[],fx:[],trails:[],
  stats:{landings:0,best:0,bombs:0,takeoffs:0,workPasses:0},wind:{from:rad0(),kt:7},clock:{hour:13,mode:'Auto'}};
function rad0(){return Math.random()*Math.PI*2;}
const rad=d=>d*Math.PI/180,deg=r=>r*180/Math.PI;
const wrapA=a=>Math.atan2(Math.sin(a),Math.cos(a));
const lerp=(a,b,t)=>a+(b-a)*t;
const rnd=(a,b)=>a+Math.random()*(b-a);
const compass=a=>((deg(a)+90)%360+360)%360;
const hash2=(x,y)=>{let h=Math.imul(Math.round(x)|0,374761393)^Math.imul(Math.round(y)|0,668265263);h=Math.imul(h^(h>>>13),1274126177);return (h^(h>>>16))>>>0;};
const isAirfield=f=>/^(Airport|Military airbase|Airstrip)$/.test(f.name);
const airfields=()=>state.facilities.filter(isAirfield);
V3.rad=rad;V3.deg=deg;
function shade(hex,amt){
  const n=parseInt(hex.slice(1),16),r=n>>16&255,g=n>>8&255,b=n&255;
  const f=c=>Math.round(clamp(amt<0?c*(1+amt):c+(255-c)*amt,0,255));
  return `rgb(${f(r)},${f(g)},${f(b)})`;
}
/* ---------- Aircraft ---------- */
const GEO={fw:.05,nose:.2,tail:.28,wr:0,wc:.18,wt:.08,ws:.6,sw:.2,tx:-.4,tc:.12,tt:.07,ts:.2,tsw:.1,eng:[],props:[],canopy:null,windows:false,twinTail:false,bi:false,wing:false,ramp:false,noTail:false};
const geo=o=>({...GEO,...o});
const noseProp={x:.5,y:0,r:.2};
const AIRCRAFT={
 'Light prop plane':{grp:'Civil',lenU:75,body:'#eef0ec',acc:'#c8372d',fixed:true,prop:true,vs0:40,vs1:48,vr:55,vc:110,vne:163,k:5.5,turn:16,bank:45,climb:900,desc:2500,fuel:150,ceil:13000,brake:4,dc:1.4,sink:1100,rough:70,appr:450,
   geo:geo({fw:.075,nose:.17,tail:.34,wr:.10,wc:.20,wt:.17,ws:.68,sw:.01,tx:-.40,tc:.14,tt:.11,ts:.26,tsw:.02,props:[noseProp],canopy:{x:.13,l:.22,w:.06}})},
 'Bush plane':{grp:'Civil',lenU:72,body:'#f1d36b',acc:'#2d5a8a',fixed:true,prop:true,vs0:32,vs1:38,vr:42,vc:90,vne:140,k:5.5,turn:18,bank:45,climb:1000,desc:2200,fuel:160,ceil:12000,brake:4,dc:1.5,sink:1300,rough:85,appr:400,
   geo:geo({fw:.08,nose:.17,tail:.34,wr:.10,wc:.21,wt:.2,ws:.74,sw:0,tx:-.40,tc:.15,tt:.12,ts:.27,tsw:0,props:[noseProp],canopy:{x:.13,l:.22,w:.065}})},
 'Vintage biplane':{grp:'Civil',lenU:62,body:'#d9463b',acc:'#f3e9c6',fixed:true,prop:true,vs0:36,vs1:42,vr:48,vc:85,vne:135,k:5.5,turn:24,bank:70,climb:1200,desc:2500,fuel:120,ceil:10000,brake:3.5,dc:1.8,sink:900,rough:60,appr:450,
   geo:geo({fw:.07,nose:.18,tail:.33,wr:.08,wc:.2,wt:.2,ws:.56,sw:0,tx:-.42,tc:.14,tt:.1,ts:.22,tsw:0,props:[noseProp],canopy:{x:.0,l:.14,w:.045},bi:true})},
 'Twin turboprop':{grp:'Civil',lenU:150,body:'#f4f6f7',acc:'#1d6fa3',prop:true,vs0:62,vs1:74,vr:88,vc:250,vne:300,k:3.6,turn:11,bank:40,climb:2200,desc:3000,fuel:300,ceil:25000,brake:4.5,dc:1.4,sink:900,rough:0,appr:550,
   geo:geo({fw:.055,nose:.15,tail:.28,wr:.06,wc:.17,wt:.08,ws:.62,sw:.06,tx:-.42,tc:.1,tt:.06,ts:.2,tsw:.05,eng:[{y:.33,len:.2,r:.035,prop:.09}],windows:true,canopy:{x:.38,l:.06,w:.03}})},
 'Business jet':{grp:'Civil',lenU:140,body:'#f2f2f0',acc:'#8a6d2f',jet:true,vs0:80,vs1:98,vr:112,vc:430,vne:490,k:2.7,turn:10,bank:40,climb:3500,desc:4000,fuel:280,ceil:45000,brake:5,dc:1.3,sink:800,rough:0,appr:650,
   geo:geo({fw:.05,nose:.2,tail:.3,wr:-.02,wc:.2,wt:.07,ws:.5,sw:.25,tx:-.43,tc:.12,tt:.06,ts:.19,tsw:.1,eng:[{x:-.3,y:.085,len:.19,r:.03,abs:true}],windows:true,canopy:{x:.37,l:.07,w:.03}})},
 'Regional jet':{grp:'Civil',lenU:190,body:'#f5f7f8',acc:'#2c8a54',jet:true,vs0:100,vs1:118,vr:130,vc:440,vne:500,k:2.6,turn:8,bank:35,climb:3000,desc:4000,fuel:300,ceil:37000,brake:5,dc:1.1,sink:700,rough:0,appr:700,
   geo:geo({fw:.05,nose:.17,tail:.3,wr:.03,wc:.16,wt:.06,ws:.5,sw:.22,tx:-.43,tc:.11,tt:.06,ts:.19,tsw:.1,eng:[{x:-.3,y:.075,len:.17,r:.028,abs:true}],windows:true,canopy:{x:.4,l:.05,w:.028}})},
 'Narrow-body airliner':{grp:'Civil',lenU:220,body:'#f6f7f9',acc:'#c0392b',jet:true,vs0:112,vs1:132,vr:145,vc:450,vne:515,k:2.5,turn:7,bank:33,climb:2800,desc:3800,fuel:420,ceil:39000,brake:5.5,dc:1.0,sink:700,rough:0,appr:700,
   geo:geo({fw:.045,nose:.16,tail:.3,wr:.02,wc:.16,wt:.055,ws:.52,sw:.26,tx:-.42,tc:.1,tt:.055,ts:.19,tsw:.1,eng:[{y:.34,len:.11,r:.03}],windows:true,canopy:{x:.41,l:.04,w:.025}})},
 'Wide-body jumbo jet':{grp:'Civil',lenU:300,body:'#f3f5f7',acc:'#23468f',jet:true,vs0:122,vs1:145,vr:155,vc:490,vne:540,k:2.3,turn:5.5,bank:30,climb:2200,desc:3500,fuel:600,ceil:41000,brake:5,dc:.9,sink:650,rough:0,appr:700,
   geo:geo({fw:.05,nose:.15,tail:.3,wr:.0,wc:.15,wt:.05,ws:.55,sw:.27,tx:-.42,tc:.1,tt:.05,ts:.2,tsw:.1,eng:[{y:.26,len:.1,r:.03},{y:.5,len:.1,r:.03}],windows:true,canopy:{x:.41,l:.04,w:.025}})},
 'Cargo freighter':{grp:'Civil',lenU:280,body:'#e3e0d6',acc:'#d98c1f',jet:true,vs0:118,vs1:140,vr:150,vc:470,vne:520,k:2.4,turn:6,bank:30,climb:2200,desc:3500,fuel:540,ceil:40000,brake:5,dc:1.0,sink:650,rough:0,appr:700,
   geo:geo({fw:.058,nose:.14,tail:.3,wr:.0,wc:.15,wt:.05,ws:.52,sw:.26,tx:-.43,tc:.1,tt:.05,ts:.19,tsw:.1,eng:[{y:.27,len:.1,r:.03},{y:.5,len:.1,r:.03}],canopy:{x:.43,l:.035,w:.03}})},
 'Warbird fighter-bomber':{grp:'Military',mil:true,lenU:85,body:'#7f8c63',acc:'#f1ede0',prop:true,vs0:70,vs1:82,vr:98,vc:300,vne:440,k:3.6,turn:20,bank:70,climb:3000,desc:4500,fuel:150,ceil:36000,brake:4.5,dc:2.2,sink:900,rough:60,appr:600,gun:400,rockets:6,bombs:2,bomb:'light',
   geo:geo({fw:.075,nose:.22,tail:.34,wr:.04,wc:.22,wt:.1,ws:.62,sw:.02,tx:-.4,tc:.13,tt:.08,ts:.24,tsw:.04,props:[noseProp],canopy:{x:.0,l:.2,w:.05}})},
 'Trainer jet':{grp:'Military',mil:true,lenU:110,body:'#d9dee2',acc:'#d9442a',jet:true,vs0:85,vs1:100,vr:115,vc:350,vne:460,k:3.0,turn:18,bank:60,climb:4000,desc:5000,fuel:120,ceil:40000,brake:5,dc:2.0,sink:800,rough:0,appr:650,gun:200,rockets:4,bombs:0,
   geo:geo({fw:.06,nose:.25,tail:.3,wr:-.03,wc:.2,wt:.1,ws:.38,sw:.08,tx:-.4,tc:.12,tt:.06,ts:.16,tsw:.07,canopy:{x:.17,l:.26,w:.045}})},
 'Fighter jet':{grp:'Military',mil:true,lenU:140,body:'#8b99a6',acc:'#3c4650',jet:true,ab:true,vs0:105,vs1:125,vr:140,vc:520,vne:700,k:2.8,turn:26,bank:75,climb:15000,desc:8000,fuel:90,ceil:55000,brake:6,dc:3.8,sink:900,rough:0,appr:600,gun:500,rockets:8,bombs:4,bomb:'medium',
   geo:geo({fw:.055,nose:.3,tail:.3,wr:-.12,wc:.34,wt:.05,ws:.34,sw:.24,tx:-.42,tc:.12,tt:.05,ts:.17,tsw:.1,twinTail:true,canopy:{x:.2,l:.22,w:.04}})},
 'Strike fighter':{grp:'Military',mil:true,lenU:150,body:'#6f7a86',acc:'#2d353d',jet:true,ab:true,vs0:110,vs1:130,vr:145,vc:500,vne:650,k:2.8,turn:22,bank:70,climb:10000,desc:7000,fuel:110,ceil:50000,brake:6,dc:3.4,sink:900,rough:0,appr:600,gun:400,rockets:14,bombs:6,bomb:'medium',
   geo:geo({fw:.058,nose:.28,tail:.3,wr:-.1,wc:.3,wt:.07,ws:.38,sw:.17,tx:-.42,tc:.13,tt:.06,ts:.18,tsw:.1,twinTail:true,canopy:{x:.2,l:.2,w:.042}})},
 'Close-support attack plane':{grp:'Military',mil:true,lenU:135,body:'#6d7b5a',acc:'#2f3a2a',jet:true,vs0:85,vs1:100,vr:115,vc:330,vne:450,k:3.2,turn:18,bank:60,climb:5000,desc:5000,fuel:200,ceil:30000,brake:5,dc:2.4,sink:1200,rough:70,appr:600,gun:1000,rockets:14,bombs:8,bomb:'medium',
   geo:geo({fw:.06,nose:.22,tail:.3,wr:.0,wc:.22,wt:.17,ws:.58,sw:0,tx:-.42,tc:.13,tt:.1,ts:.17,tsw:0,twinTail:true,eng:[{x:-.3,y:.1,len:.2,r:.04,abs:true}],canopy:{x:.24,l:.18,w:.045}})},
 'Flying-wing bomber':{grp:'Military',mil:true,lenU:140,body:'#4a525b',acc:'#2a3036',jet:true,vs0:115,vs1:135,vr:150,vc:470,vne:540,k:2.5,turn:7,bank:35,climb:6000,desc:5000,fuel:300,ceil:50000,brake:5,dc:1.6,sink:700,rough:0,appr:700,bombs:16,bomb:'heavy',
   geo:geo({fw:.05,nose:.3,tail:.0,wr:.0,wc:.62,wt:.04,ws:1.28,sw:.55,noTail:true,wing:true,canopy:{x:.28,l:.14,w:.03}})},
 'Heavy bomber':{grp:'Military',mil:true,lenU:300,body:'#7b8268',acc:'#40463a',jet:true,vs0:120,vs1:142,vr:152,vc:440,vne:520,k:2.3,turn:5.5,bank:30,climb:3500,desc:4000,fuel:420,ceil:45000,brake:5,dc:1.2,sink:650,rough:0,appr:700,bombs:28,bomb:'heavy',
   geo:geo({fw:.038,nose:.15,tail:.3,wr:.02,wc:.13,wt:.05,ws:.62,sw:.22,tx:-.42,tc:.1,tt:.05,ts:.17,tsw:.08,eng:[{y:.22,len:.11,r:.025},{y:.4,len:.11,r:.025}],canopy:{x:.38,l:.06,w:.025}})},
 'Military transport':{grp:'Military',mil:true,lenU:280,body:'#8a917a',acc:'#464d3c',prop:true,vs0:100,vs1:120,vr:128,vc:380,vne:440,k:2.7,turn:8,bank:35,climb:3000,desc:3500,fuel:400,ceil:36000,brake:5,dc:1.1,sink:900,rough:0,appr:650,
   geo:geo({fw:.078,nose:.14,tail:.3,wr:.05,wc:.15,wt:.1,ws:.62,sw:.03,tx:-.44,tc:.14,tt:.1,ts:.23,tsw:.02,ramp:true,eng:[{y:.22,len:.16,r:.032,prop:.09},{y:.46,len:.16,r:.032,prop:.09}],canopy:{x:.4,l:.05,w:.04}})}
};
Object.assign(AIRCRAFT,{
 'Aerobatic plane':{...AIRCRAFT['Light prop plane'],lenU:66,body:'#f4f4f4',acc:'#e63b2e',vc:150,vne:220,turn:30,bank:85,climb:2600},
 'Crop duster':{...AIRCRAFT['Bush plane'],lenU:80,body:'#f1c40f',acc:'#1e8449',vc:110,rough:90},
 'Single turboprop':{...AIRCRAFT['Light prop plane'],lenU:96,body:'#ffffff',acc:'#2c3e50',vs0:55,vs1:63,vr:75,vc:210,vne:270,climb:1800,ceil:25000,fuel:250},
 'Firefighting air tanker':{...AIRCRAFT['Military transport'],grp:'Civil',mil:false,body:'#d63a2f',acc:'#f4f4f4'},
 'Double-deck superjumbo':{...AIRCRAFT['Wide-body jumbo jet'],lenU:330,body:'#f8f8f8',acc:'#6c3483',turn:5,climb:2000},
 'Supersonic airliner':{...AIRCRAFT['Strike fighter'],grp:'Civil',mil:false,gun:0,rockets:0,bombs:0,lenU:260,body:'#f6f6f6',acc:'#1f3b73',vc:590,vne:760,turn:6,bank:30,climb:5000,ceil:60000,fuel:500},
 'Stealth fighter':{...AIRCRAFT['Strike fighter'],body:'#3b4048',acc:'#22262b',turn:24}
});
for(const [name,s] of Object.entries(AIRCRAFT)){
  s.name=name;s.vTmax=s.vne*1.2;
  s.Tm=s.dc/(.75*(1-(s.vc/s.vTmax)**2));
  s.roll=s.lenU>200?22:s.lenU>120?45:s.mil?110:70;
  s.minPx=14+s.lenU*.09;
}
V3.AIRCRAFT=AIRCRAFT;
V3.isAircraft=name=>!!AIRCRAFT[name];
/* ---------- Terrain elevation (feet) ---------- */
const ELEV={0:0,1:8,2:350,3:300,4:450,5:500,6:2300,7:4800,8:8200,9:0};
function cellElev(i,j){
  i=clamp(i,0,COLS-1);j=clamp(j,0,ROWS-1);
  const m=state.map,id=j*COLS+i;
  if(!m)return 250;
  const painted=m.paint?.[id];
  if(painted!==undefined)return ELEV[painted]??300;
  if(m.heights&&m.cells){const t=m.cells[id];return t===0?0:Math.max(ELEV[t]??300,m.heights[id]*900);}
  return 300;
}
function terrainElev(p){
  const fx=p.x/CELL-.5,fy=p.y/CELL-.5,i=Math.floor(fx),j=Math.floor(fy),tx=fx-i,ty=fy-j;
  const a=cellElev(i,j),b=cellElev(i+1,j),c=cellElev(i,j+1),d=cellElev(i+1,j+1);
  return (a*(1-tx)+b*tx)*(1-ty)+(c*(1-tx)+d*tx)*ty;
}
/* ---------- Airfield geometry ---------- */
const geoCache=new WeakMap();
function airGeo(f){
  let g=geoCache.get(f);
  if(g&&g.x===f.x&&g.y===f.y&&g.fname===f.name)return g;
  const h=hash2(f.x,f.y),mil=f.name==='Military airbase',strip=f.name==='Airstrip';
  const hdgA=(h%18)*10,theta=rad(hdgA-90);
  const u={x:Math.cos(theta),y:Math.sin(theta)},n={x:-Math.sin(theta),y:Math.cos(theta)};
  const L=strip?3600:mil?9500:7600,Wd=strip?110:mil?250:220;
  const side=(h>>>5)&1?1:-1;
  const taxiW=strip?0:80,taxiOff=Wd/2+200;
  const nA=Math.round(hdgA/10)||36,nB=((nA+17)%36)+1;
  const apron={hl:strip?420:mil?1250:950,hw:strip?170:mil?330:280};
  apron.off=taxiOff+60+apron.hw;apron.t=-L*.04;
  const elev=Math.max(12,terrainElev(f));
  g={x:f.x,y:f.y,fname:f.name,f,h,mil,strip,hdgA,theta,u,n,L,Wd,side,taxiW,taxiOff,nA,nB,apron,elev,
     nameStr:f.name==='Airport'?'Airport':f.name};
  geoCache.set(f,g);
  return g;
}
V3.airGeo=airGeo;V3.fields3=airfields;
const inRect=(p,cx,cy,g,hl,hw)=>{
  const dx=p.x-cx,dy=p.y-cy,a=dx*g.u.x+dy*g.u.y,b=dx*g.n.x+dy*g.n.y;
  return Math.abs(a)<=hl&&Math.abs(b)<=hw;
};
const localOf=(g,p)=>{const dx=p.x-g.x,dy=p.y-g.y;return {a:dx*g.u.x+dy*g.u.y,b:dx*g.n.x+dy*g.n.y};};
const worldOfLocal=(g,a,b)=>({x:g.x+g.u.x*a+g.n.x*b,y:g.y+g.u.y*a+g.n.y*b});
function surfaceAt(p){
  for(const f of airfields()){
    const g=airGeo(f),r=g.L/2+1600;
    if(Math.abs(p.x-g.x)>r||Math.abs(p.y-g.y)>r)continue;
    if(inRect(p,g.x,g.y,g,g.L/2+120,g.Wd/2))return {kind:'runway',g};
    if(g.taxiW){
      const c=worldOfLocal(g,0,g.side*g.taxiOff);
      if(inRect(p,c.x,c.y,g,g.L*.42+40,g.taxiW/2))return {kind:'taxiway',g};
      for(const t of g.mil?[-.42,-.14,.14,.42]:[-.42,0,.42]){
        const m=worldOfLocal(g,g.L*t,g.side*(g.Wd/2+g.taxiOff)/2);
        if(inRect(p,m.x,m.y,g,g.taxiW/2,(g.taxiOff-g.Wd/2)/2+30))return {kind:'taxiway',g};
      }
    }
    const ap=worldOfLocal(g,g.apron.t,g.side*g.apron.off);
    if(inRect(p,ap.x,ap.y,g,g.apron.hl,g.apron.hw))return {kind:'apron',g};
  }
  return null;
}
function groundElev(p){
  for(const f of airfields()){
    const g=airGeo(f),r=g.L/2+1700;
    if(Math.abs(p.x-g.x)>r||Math.abs(p.y-g.y)>r)continue;
    const c=worldOfLocal(g,0,g.side*(g.taxiOff+g.apron.hw));
    if(inRect(p,c.x,c.y,g,g.L/2+350,g.taxiOff+g.apron.hw*2+200))return g.elev;
  }
  return terrainElev(p);
}
V3.surfaceAt=surfaceAt;V3.groundElev=groundElev;V3.terrainElev=terrainElev;
V3.isClosed=g=>facilityDamage(g.f)>=50;
/* ---------- Names, wind, helpers ---------- */
const AIRPORT_NAMES=['Cedarmille Regional','Cedar Valley','Maple Ridge','Riverbend','Lakeview','Stonebrook','Fairhaven','Pinecrest','Harbor Point','Summit Field'];
V3.title=g=>{
  if(!g.title){const base=AIRPORT_NAMES[g.h%AIRPORT_NAMES.length];g.title=`${base} ${g.mil?'Airbase':g.strip?'Airstrip':'Airport'}`;}
  return g.title;
};
const BOMBS={light:{r:70,p:110,label:'light bomb'},medium:{r:100,p:150,label:'500-lb class bomb'},heavy:{r:145,p:215,label:'heavy bomb'}};
const WIND_BASE={Clear:6,Cloudy:9,Rain:14,Snow:12};
function windVec(){
  const to=V3.wind.from+Math.PI-Math.PI/2,sp=V3.wind.kt*2.2;
  return {x:Math.cos(to)*sp,y:Math.sin(to)*sp};
}
function say(f,text,ms=4500,tone='info'){f.msg=text;f.msgTone=tone;f.msgUntil=performance.now()+ms;}
V3.say=say;
/* ---------- Starting a flight ---------- */
function openGround(w,tries=240){
  for(let i=0;i<tries;i++){
    const p={x:w.x+(i?rnd(-1,1)*Math.min(5000,200+i*50):0),y:w.y+(i?rnd(-1,1)*Math.min(5000,200+i*50):0)};
    if(p.x<4200||p.x>W-4200||p.y<4200||p.y>H-4200)continue;
    const t=terrainAt(state.map,p);
    if(![2,3,5].includes(t))continue;
    const e=[0,.25,.5,.75,1].map(k=>terrainElev({x:p.x+(k-.5)*5200,y:p.y}));
    if(Math.max(...e)-Math.min(...e)>50)continue;
    return p;
  }
  return null;
}
function ensureAirfields(w){
  if(airfields().length>=2)return false;
  const placed=airfields().map(f=>({x:f.x,y:f.y}));
  // Keep searching until two airfields exist, at least 7 km apart and on open land.
  for(let attempt=0;attempt<120&&placed.length<2;attempt++){
    const seed=attempt===0?{x:w.x,y:w.y}:{x:W*rnd(.15,.85),y:H*rnd(.15,.85)};
    const p=openGround(seed,240);
    if(!p)continue;
    if(placed.every(q=>distance(p,q)>7000)){
      placed.push(p);
      state.facilities.push({x:p.x,y:p.y,name:placed.length===1?'Airport':'Military airbase',color:'#875329'});
    }
  }
  if(placed.length<2)return placed.length>0;
  return true;
}
function newFlight(name,x,y,hdg,alt,onGround){
  const s=AIRCRAFT[name];
  return {name,s,x,y,hdg,v:0,alt,vs:0,vsCmd:0,bank:0,thr:0,flaps:0,flapsPos:0,gear:true,gearPos:1,brake:false,ab:false,
    onGround,fuel:1,gun:s.gun||0,rockets:s.rockets||0,bombs:s.bombs||0,dmg:0,crashed:false,stalled:false,belly:false,
    msg:'',msgUntil:0,msgTone:'info',t:0,airT:0,assist:true,last:0,hudAt:0,cool:{gun:0,rocket:0,bomb:0},
    service:0,warnAt:0,terrainWarn:false,lastTower:-1e9,spin:0,agl:0,tAt:0,bombAt:0};
}
function launch(w,spawnFresh){
  const name=$('vehicle').value,s=AIRCRAFT[name];
  stopDrive();
  const made=ensureAirfields(w);
  let near=null,nd=Infinity;
  for(const f of airfields()){const d=distance(f,w);if(d<nd){nd=d;near=f;}}
  if(near&&V3.floodAt(near)){status('The runway is flooded. Wait for the weather zone to clear before taking off.');return;}
  let f;
  if(near&&nd<airGeo(near).L/2+900){
    const g=airGeo(near);
    // choose the runway end with the best headwind
    const endA=Math.cos(rad(g.hdgA)-V3.wind.from),endB=Math.cos(rad(g.hdgA+180)-V3.wind.from);
    const useA=endA>=endB;
    const p=worldOfLocal(g,useA?-g.L/2+260:g.L/2-260,0);
    f=newFlight(name,p.x,p.y,useA?g.theta:g.theta+Math.PI,g.elev,true);
    f.airport=g;
    say(f,`${V3.title(g)} · runway ${useA?g.nA:g.nB} · wind ${Math.round(compass(V3.wind.from+Math.PI/2*0)||0)}° ${Math.round(V3.wind.kt)} kt. Add power (W), rotate at ${s.vr} kt with ↑.`,9000);
    if(s.mil&&near.name!=='Military airbase'&&!s.rough)say(f,`${V3.title(g)} (civil field). Military aircraft can also use it.`,5000);
  }else{
    let to=near?Math.atan2(near.y-w.y,near.x-w.x):0;
    const alt=Math.max(groundElev(w)+2200,s.jet?3500:2500);
    f=newFlight(name,w.x,w.y,to,alt,false);
    f.v=s.vc*.72;f.thr=.62;f.vsCmd=0;
    if(!s.fixed){f.gear=false;f.gearPos=0;}
    f.airT=30;
    if(near){const g=airGeo(near);say(f,`Airborne. Nearest field: ${V3.title(g)}, bearing ${Math.round(compass(to))}°, ${Math.round(nd*.1)} m. Land with gear down and flaps set.`,9000);}
  }
  if(!(s.fixed))f.gearPos=f.gear?1:0;else f.gearPos=1;
  if(made)say(f,'No airports on this map, so two were added. You can place more under Infra: Fuel & transport.',7000);
  V3.f=f;V3.keys.clear();V3.lastWorld={x:w.x,y:w.y};
  $('pedals').hidden=true;$('fire-weapon').hidden=true;
  showUi(true);if(document.body.classList.contains('wide39'))$('expand39').click();window.focus39?.(true);
  if(view.zoom<2)view.zoom=2.5;
  f.last=performance.now();
  cancelAnimationFrame(V3.raf);V3.raf=requestAnimationFrame(flightLoop);
  status(`Flying the ${name}. Press H for the flight guide.`);
  repaint();
}
V3.startFlight=function(point){
  if(!inside(point)){status('Click inside the map to start flying.');return;}
  launch(world(point));
};
V3.stopFlight=function(){
  if(!V3.f)return;
  cancelAnimationFrame(V3.raf);V3.f=null;window.cedarView?.reset();V3.keys.clear();showUi(false);if(!state.drive&&document.body.classList.contains('drivingFocus')){window.focus39?.(false);$('focusGame').hidden=true}
};
V3.respawn=function(){if(V3.f&&V3.lastWorld)launch(V3.lastWorld);};
/* ---------- Crash ---------- */
function crashFlight(f,reason,now){
  if(f.crashed)return;
  f.crashed=true;f.v=0;f.vs=0;f.thr=0;f.crashAt=now;
  const p={x:f.x,y:f.y},r=Math.max(45,f.s.lenU*.45);
  blasts.push({point:{...p},radius:r,expires:now+900});
  explode(p,r,false,55+f.s.lenU*.3);
  for(let i=0;i<26;i++)V3.fx.push({k:'smoke',x:p.x+rnd(-30,30),y:p.y+rnd(-30,30),vx:rnd(-30,30),vy:rnd(-30,30),life:rnd(5,11),age:0,r:rnd(18,40)});
  for(let i=0;i<10;i++)V3.fx.push({k:'fire',x:p.x+rnd(-24,24),y:p.y+rnd(-24,24),vx:rnd(-20,20),vy:rnd(-20,20),life:rnd(1.2,3),age:0,r:rnd(10,24)});
  f.lastCrash=reason;
  say(f,`CRASH: ${reason}. Press R or click the map to try again.`,60000,'bad');
}
/* ---------- Touchdown ---------- */
function touchdown(f,now){
  const s=f.s,pos={x:f.x,y:f.y},surf=surfaceAt(pos),sink=Math.max(0,-f.vs),speed=f.v;
  const tcode=terrainAt(state.map,pos),terr=(TERRAIN_NAMES[tcode]||'ground').toLowerCase();
  const real=f.airT>4;
  let crash=null;
  if(!surf&&real){
    if([0,9].includes(tcode))crash='Ditched in the water';
    else if([1,4,6,7,8].includes(tcode))crash=`Flew into ${terr}`;
    else if(s.rough<=0||speed>s.rough)crash=`Off-airport landing at ${Math.round(speed)} kt: gear collapsed`;
  }
  if(real&&surf&&surf.kind==='runway'&&V3.isClosed(surf.g))crash='Hit bomb craters on a closed runway';
  if(real&&surf&&surf.kind==='runway'&&V3.floodAt(pos))crash='Landed on a flooded runway';
  if(real&&!crash&&!s.fixed&&f.gearPos<.85){
    if(sink<350&&speed<95){f.belly=true;f.dmg=Math.min(100,f.dmg+55);say(f,'Gear-up belly landing! Heavy damage. Always lower the gear (G) before landing.',8000,'bad');}
    else crash='Gear-up landing at speed';
  }
  if(real&&!crash&&sink>s.sink)crash=`Hit the ground too hard (${Math.round(sink)} ft/min)`;
  if(real&&!crash&&speed>s.vr*1.9)crash=`Landed far too fast (${Math.round(speed)} kt)`;
  if(crash){f.onGround=true;crashFlight(f,crash,now);return;}
  f.onGround=true;f.vs=0;f.bank=0;f.stalled=false;f.vsCmd=0;
  if(!real)return;
  if(sink>s.sink*.55)f.dmg=Math.min(100,f.dmg+(sink-s.sink*.55)/(s.sink*.45)*38);
  // Score the landing
  let score=100,notes=[];
  const sinkRate=Math.round(sink);
  score-=clamp((sink-150)/10,0,35);
  let where='off-airport';
  if(surf&&surf.kind==='runway'){
    const g=surf.g,loc=localOf(g,pos),dir=Math.cos(f.hdg-g.theta)>=0?1:-1;
    const off=Math.min(Math.abs(deg(wrapA(f.hdg-g.theta))),Math.abs(180-Math.abs(deg(wrapA(f.hdg-g.theta)))));
    const lat=Math.abs(loc.b),thr=dir>0?loc.a+g.L/2:g.L/2-loc.a,frac=thr/g.L;
    score-=clamp(off*2.5,0,25);score-=clamp(lat/(g.Wd/2)*14,0,20);
    score-=clamp((speed-s.vs0*1.35)/s.vs0*60,0,20);
    score-=clamp((frac-.5)*40,0,15);
    if(f.approachSink&&f.approachSink>900){score-=10;notes.push('unstable approach');}
    if(off>8)notes.push(`${Math.round(off)}° off the centerline`);
    if(frac>.55)notes.push('landed long');
    if(f.flaps===0&&!s.mil)notes.push('no flaps');
    where=`${V3.title(g)} rwy ${dir>0?g.nA:g.nB}`;
  }else{score=Math.min(score-10,55);notes.push('off-airport');}
  score=Math.round(clamp(score,0,100));
  const label=score>=92?'Greaser!':score>=80?'Smooth landing':score>=65?'Firm landing':score>=45?'Hard landing':'Very hard landing';
  V3.stats.landings++;V3.stats.best=Math.max(V3.stats.best,score);
  f.landing={score,label,where,sinkRate,speed:Math.round(speed)};
  say(f,`${label} · ${score}/100 · ${where} · ${sinkRate} ft/min at ${Math.round(speed)} kt${notes.length?' · '+notes.join(', '):''}`,9000,score>=65?'good':'warn');
}
/* ---------- Takeoff ---------- */
function liftoff(f,now){
  f.onGround=false;f.vs=250;f.alt+=1;f.vsCmd=Math.max(f.vsCmd,650);f.airT=0;f.belly=false;
  const surf=surfaceAt({x:f.x,y:f.y});
  if(surf)V3.stats.takeoffs++;
  say(f,`Airborne! ${f.s.fixed?'':'Gear up (G) once you are climbing. '}Keep the nose steady above ${Math.round(f.stallV*1.2)} kt.`,6000,'good');
}
/* ---------- Weapons ---------- */
function weaponsOk(f){
  if(!f.s.mil){say(f,'This aircraft carries no weapons.',2500,'warn');return false;}
  if(peaceful()){say(f,'Peaceful mode is on: weapons are disabled.',2500,'warn');return false;}
  if(f.onGround){say(f,'Weapons are safe on the ground.',2000,'warn');return false;}
  return true;
}
function nosePoint(f,d){return {x:f.x+Math.cos(f.hdg)*d,y:f.y+Math.sin(f.hdg)*d};}
function fireGun(f,now){
  if(now<f.cool.gun||!weaponsOk(f))return;
  if(f.gun<=0){if(now>(f.warnAt||0)){say(f,'Out of cannon rounds.',1500,'warn');f.warnAt=now+1500;}return;}
  f.cool.gun=now+55;f.gun--;
  const ang=f.hdg+rnd(-.012,.012),p=nosePoint(f,f.s.lenU*.5);
  V3.fx.push({k:'tracer',x:p.x,y:p.y,ang,life:.28,age:0,len:520});
  if(f.agl<2500){
    const heavy=f.name==='Close-support attack plane';
    shots.push({point:{...p},air39:true,tint:'#ffe788',angle:ang,remaining:1100+rnd(-60,60),speed:2600,radius:heavy?22:16,power:heavy?26:16});
  }
}
function fireRocket(f,now){
  if(now<f.cool.rocket||!weaponsOk(f))return;
  if(f.rockets<=0){say(f,'Out of rockets.',1500,'warn');return;}
  if(f.agl>4500){say(f,'Rockets can only be fired below 4,500 ft.',2000,'warn');return;}
  f.cool.rocket=now+260;f.rockets--;
  const p=nosePoint(f,f.s.lenU*.4);
  shots.push({point:{...p},air39:true,tint:'#ff9162',orb:true,angle:f.hdg,remaining:2700,speed:2000,radius:58,power:92});
  for(let i=0;i<4;i++)V3.fx.push({k:'smoke',x:p.x,y:p.y,vx:rnd(-15,15),vy:rnd(-15,15),life:rnd(1,2),age:0,r:rnd(6,12)});
}
function dropBomb(f,now){
  if(now<f.cool.bomb||!weaponsOk(f))return;
  if(f.bombs<=0){say(f,f.s.bomb?'No bombs left. Land at an airport to rearm.':'This aircraft has no bombs.',2500,'warn');return;}
  f.cool.bomb=now+320;f.bombs--;V3.stats.bombs++;
  const gs=f.v*f.s.k;
  V3.bombs.push({x:f.x,y:f.y,vx:Math.cos(f.hdg)*gs*.6,vy:Math.sin(f.hdg)*gs*.6,alt:f.alt,vz:-f.vs/60,spec:BOMBS[f.s.bomb],t:0});
  say(f,`Bomb away · ${f.bombs} left`,1500,'info');
}
function predictBomb(f){
  const gs=f.v*f.s.k;let x=f.x,y=f.y,alt=f.alt,vz=-f.vs/60,vx=Math.cos(f.hdg)*gs*.6,vy=Math.sin(f.hdg)*gs*.6;
  for(let i=0;i<160;i++){
    vz=Math.min(vz+80*.1,700);alt-=vz*.1;x+=vx*.1;y+=vy*.1;vx*=1-.02;vy*=1-.02;
    if(alt<=groundElev({x,y}))return {x,y,t:i*.1};
  }
  return null;
}
V3.predictBomb=predictBomb;
function tickBombs(dt,now){
  for(const b of V3.bombs){
    b.t+=dt;b.vz=Math.min(b.vz+80*dt,700);b.alt-=b.vz*dt;b.x+=b.vx*dt;b.y+=b.vy*dt;
    b.vx*=1-.2*dt;b.vy*=1-.2*dt;
    if(Math.random()<dt*14)V3.fx.push({k:'smoke',x:b.x,y:b.y,vx:0,vy:0,life:.8,age:0,r:5});
    if(b.alt<=groundElev(b)){
      b.done=true;
      const p=worldPoint(b.x,b.y);
      explode(p,b.spec.r,false,b.spec.p);
      for(let i=0;i<14;i++)V3.fx.push({k:'smoke',x:p.x+rnd(-b.spec.r*.4,b.spec.r*.4),y:p.y+rnd(-b.spec.r*.4,b.spec.r*.4),vx:rnd(-40,40),vy:rnd(-40,40),life:rnd(2,5),age:0,r:rnd(14,30)});
    }
  }
  V3.bombs=V3.bombs.filter(b=>!b.done);
}
/* ---------- Approach information ---------- */
function approachInfo(f){
  let best=null;
  for(const fld of airfields()){
    const g=airGeo(fld),loc=localOf(g,f);
    for(const dir of [1,-1]){
      // dir=1: landing toward +u, threshold at -L/2
      const hdgR=dir>0?g.theta:g.theta+Math.PI;
      const diff=Math.abs(deg(wrapA(f.hdg-hdgR)));
      const along=dir>0?(-g.L/2-loc.a):(loc.a-g.L/2);   // distance before the threshold (positive when approaching)
      const lat=dir>0?loc.b:-loc.b;
      if(diff>45||along<-g.L||along>14000)continue;
      if(Math.abs(lat)>Math.max(500,along*.55))continue;
      const score=along+Math.abs(lat)*2+diff*40;
      if(!best||score<best.score)best={g,dir,along,lat,diff:deg(wrapA(f.hdg-hdgR)),score,num:dir>0?g.nA:g.nB};
    }
  }
  if(!best)return null;
  const s=f.s,sinkFps=s.appr/60,vref=s.vs0*1.3,slope=sinkFps/(vref*s.k);
  best.ideal=Math.max(0,best.along)*slope+30;
  best.agl=f.alt-best.g.elev;
  best.delta=best.agl-best.ideal;
  return best;
}
V3.approachInfo=approachInfo;
/* ---------- Main physics step ---------- */
function stepFlight(f,dt,now){
  const s=f.s,K=V3.keys,has=(...n)=>n.some(k=>K.has(k));
  const pos={x:f.x,y:f.y};
  f.t+=dt;
  // wind
  const wb=WIND_BASE[weather]??6;
  V3.wind.kt=lerp(V3.wind.kt,wb*(.85+.3*Math.sin(f.t*.31)*Math.cos(f.t*.13)),Math.min(1,dt*.2));
  V3.wind.from+=Math.sin(f.t*.05)*.01*dt;
  // inputs
  const pitchUp=has('ArrowUp','q','lane-left'),pitchDn=has('ArrowDown','e','lane-right');
  const left=has('a','ArrowLeft','left'),right=has('d','ArrowRight','right');
  const thrUp=has('w','forward'),thrDn=has('s','reverse');
  const boost=has('Shift','boost');
  const braking=f.brake||has(' ','brake');
  f.thr=clamp(f.thr+((thrUp?1:0)-(thrDn?1:0))*.65*dt+(boost?1.5*dt:0),0,1);
  f.ab=!!(s.ab&&boost&&f.thr>.98&&f.fuel>0);
  f.fuel=Math.max(0,f.fuel-dt/(s.fuel*60)*(.2+.8*f.thr)*(f.ab?2.2:1)*(f.onGround&&f.v<2?.4:1));
  if(f.fuel<=0&&!f.fuelOut){f.fuelOut=true;say(f,'FUEL EXHAUSTED: engine out! Glide to a landing.',8000,'bad');}
  if(f.fuel>0)f.fuelOut=false;
  const pw=(f.fuel>0?f.thr:0)*(f.ab?1.9:1)*(1-f.dmg/250);
  // gear and flaps animation
  if(!s.fixed)f.gearPos=clamp(f.gearPos+(f.gear?1:-1)*dt/3,0,1);
  f.flapsPos+=clamp(f.flaps-f.flapsPos,-dt/1.5,dt/1.5);
  // stall speed
  const flapF=f.flapsPos/3,cb=Math.max(.45,Math.cos(rad(Math.abs(f.bank))));
  const stallV=lerp(s.vs1,s.vs0,flapF)/Math.sqrt(cb)*(1+f.dmg/500);
  f.stallV=stallV;
  // forces
  const gearDrag=s.fixed?.2:f.gearPos*.55;
  const dragMul=1+gearDrag+f.flapsPos*.25+(braking&&!f.onGround?(s.prop?1.2:3):0)+f.dmg/150;
  const drag=s.dc*(f.v/s.vc)**2*dragMul;
  let thrust=s.Tm*pw*(1-Math.min(1,(f.v/s.vTmax)**2));
  if(pw<.12)thrust-=s.Tm*.5*(.12-pw)/.12*Math.min(1,f.v/s.vc)*.6;
  thrust*=clamp(1.15-f.alt/s.ceil*.6,.35,1.05);
  if(f.onGround&&f.fuel>0)thrust*=4.2;  // ground roll: engines at takeoff power
  const edge=60;
  if(!f.onGround){
    f.airT+=dt;
    const ge=groundElev(pos),agl=f.agl=f.alt-ge;
    f.vsCmd=clamp(f.vsCmd+((pitchUp?1:0)-(pitchDn?1:0))*(s.lenU>200?900:1500)*dt,-s.desc,s.climb);
    let vsT=f.vsCmd;
    if(vsT>0)vsT*=clamp((f.v-stallV)/(stallV*.35),0,1)*clamp(1.1-f.alt/(s.ceil*1.02),0,1);
    if(f.assist&&agl>45&&!f.stalled&&f.v<stallV*1.14)vsT=Math.min(vsT,-120-420*clamp((stallV*1.14-f.v)/(stallV*.14),0,1));
    if(agl<60&&vsT<0)vsT=Math.max(vsT,-(120+agl*28));
    if(f.v<stallV*.98&&agl>6)f.stalled=true;else if(f.v>stallV*1.07)f.stalled=false;
    if(f.stalled){
      vsT=-Math.min(s.desc,1500+(stallV-f.v)*70+400);
      f.bank+=Math.sin(f.t*3.1)*dt*30;
      if(now>f.warnAt){say(f,'STALL: lower the nose (↓), add power (W).',2500,'bad');f.warnAt=now+2600;}
    }
    f.vs+=clamp(vsT-f.vs,-2400*dt,2400*dt);
    const sinG=clamp(f.vs/60/(Math.max(f.v,30)*1.688),-.6,.6);
    f.v=Math.max(0,f.v+(thrust-drag-19.07*sinG)*dt);
    // turning
    const bankT=((right?1:0)-(left?1:0))*s.bank*(f.stalled?.3:1);
    f.bank+=clamp(bankT-f.bank,-s.roll*dt,s.roll*dt);
    const tf=Math.tan(rad(f.bank))/Math.tan(rad(s.bank));
    let wz=rad(s.turn)*tf*clamp(Math.pow(s.vc/Math.max(f.v,s.vs1),.7),.7,1.5);
    if(f.stalled)wz*=.4;
    // airspace edge: gently steer back
    const toCenter=Math.atan2(H/2-f.y,W/2-f.x);
    const outside=Math.max(edge-f.x,f.x-(W-edge),edge-f.y,f.y-(H-edge));
    if(outside>-700){
      const turn=wrapA(toCenter-f.hdg);
      wz+=clamp(turn,-1,1)*rad(s.turn)*.5*clamp((outside+700)/700,0,1);
      if(now>f.warnAt){say(f,'AIRSPACE LIMIT: turning back toward the map.',2500,'warn');f.warnAt=now+2600;}
    }
    f.hdg+=wz*dt;
    const gs=f.v*s.k,wv=windVec();
    f.x+=(Math.cos(f.hdg)*gs+wv.x)*dt;f.y+=(Math.sin(f.hdg)*gs+wv.y)*dt;
    f.x=clamp(f.x,0,W);f.y=clamp(f.y,0,H);
    f.alt+=f.vs/60*dt;
    f.spin+=dt;
    // overspeed
    if(f.v>s.vne){
      f.dmg=Math.min(100,f.dmg+(f.v/s.vne-1)*45*dt);
      if(now>f.warnAt){say(f,'OVERSPEED: reduce power or raise the nose.',2000,'bad');f.warnAt=now+2100;}
      if(f.v>s.vne*1.18){crashFlight(f,'Structural failure from overspeed',now);return;}
    }
    // gear checks
    if(!s.fixed&&f.gear&&f.v>s.vne*.7&&now>f.warnAt){say(f,'Gear down at high speed: slow down.',2000,'warn');f.warnAt=now+2200;}
    // terrain warning
    if(now>(f.tAt||0)){
      f.tAt=now+160;
      const ahead=t=>{const g=f.v*s.k*t;return {x:clamp(f.x+Math.cos(f.hdg)*g,0,W),y:clamp(f.y+Math.sin(f.hdg)*g,0,H)};};
      const e5=groundElev(ahead(5)),e9=groundElev(ahead(9));
      f.terrainWarn=!f.onGround&&agl>40&&(f.alt+f.vs/60*5<e5+250||f.alt+f.vs/60*9<e9+250)&&Math.max(e5,e9)>ge+250;
    }
    // ground contact
    const ge2=groundElev({x:f.x,y:f.y});
    if(f.alt<=ge2){f.alt=ge2;f.approachSink=f.approachSink||0;touchdown(f,now);}
    // track approach sink rate for stable-approach scoring
    if(f.agl<110&&f.agl>85)f.approachSink=Math.max(0,-f.vs);
    // contrails
    if(s.jet&&f.alt>24000&&Math.random()<dt*12)V3.trails.push({x:f.x-Math.cos(f.hdg)*s.lenU*.45,y:f.y-Math.sin(f.hdg)*s.lenU*.45,age:0});
    // approach callouts
    if(now>f.lastTower+30000){
      const ap=approachInfo(f);
      if(ap&&ap.along<9000&&ap.along>1500&&Math.abs(ap.lat)<500){
        f.lastTower=now;
        say(f,`Tower: ${V3.title(ap.g)}, runway ${ap.num} cleared to land${V3.isClosed(ap.g)?' (RUNWAY CLOSED: craters!)':''}. Wind ${Math.round(compass(V3.wind.from))}° at ${Math.round(V3.wind.kt)} kt.`,7000,V3.isClosed(ap.g)?'bad':'info');
      }
    }
  }else{
    const surf=f.surf=surfaceAt(pos),paved=!!surf;
    f.vs=0;f.agl=0;f.alt=groundElev(pos);f.bank=lerp(f.bank,0,Math.min(1,dt*8));f.stalled=false;
    let fr=paved?.35:2.3;if(f.belly)fr=3.5;
    const brk=braking?s.brake*(f.belly?.4:1):0;
    let dv=thrust-drag-fr-brk;
    if(f.v<.6&&dv<0)dv=-f.v/Math.max(dt,.001);
    f.v=Math.max(0,f.v+dv*dt);
    const yaw=(right?1:0)-(left?1:0);
    f.hdg+=yaw*rad(24)*Math.sqrt(s.turn/16)*clamp(f.v/6,0,1)*(1-.65*clamp(f.v/s.vr,0,1))*dt;
    const gs=f.v*s.k;
    f.x=clamp(f.x+Math.cos(f.hdg)*gs*dt,0,W);f.y=clamp(f.y+Math.sin(f.hdg)*gs*dt,0,H);
    f.vsCmd=0;
    const ready=pitchUp&&f.v>=s.vr*.98||f.v>=s.vr*1.3;
    if(ready&&f.v>stallV*1.05&&(s.fixed||f.gearPos>.9)&&!f.belly)liftoff(f,now);
    if(pitchUp&&f.v>8&&f.v<s.vr*.98&&now>f.warnAt){say(f,`Too slow to rotate. Rotation speed is ${s.vr} kt.`,1800,'warn');f.warnAt=now+1900;}
    if(!paved){
      const tcode=terrainAt(state.map,{x:f.x,y:f.y});
      if(f.v>Math.max(25,s.rough)){crashFlight(f,`Left the pavement at ${Math.round(f.v)} kt`,now);return;}
      if([0,9].includes(tcode)){crashFlight(f,'Rolled into the water',now);return;}
      if([1,4,6,7,8].includes(tcode)&&f.v>6){crashFlight(f,`Rolled into ${(TERRAIN_NAMES[tcode]||'rough ground').toLowerCase()}`,now);return;}
    }
    if(surf&&surf.kind==='runway'&&V3.isClosed(surf.g)&&f.v>25){crashFlight(f,'Hit bomb craters on the closed runway',now);return;}
    // parking and servicing
    if(f.v<1.2&&surf?.kind==='apron'&&f.thr<.12){
      f.service+=dt;
      if(f.service>2.5&&!f.serviced){
        f.serviced=true;f.fuel=1;f.gun=s.gun||0;f.rockets=s.rockets||0;f.bombs=s.bombs||0;f.dmg=0;f.belly=false;
        say(f,`Parked at ${V3.title(surf.g)}. Refueled${s.mil?', rearmed':''} and repaired. Add power to taxi, then take off.`,7000,'good');
      }
    }else if(f.v>3){f.service=0;f.serviced=false;}
    if(f.v<1.2&&surf?.kind==='runway'&&f.airT>0&&f.thr<.12&&now>f.warnAt){say(f,'Stopped on the runway. Taxi clear of it to the apron.',3000,'warn');f.warnAt=now+6000;}
    f.airT=Math.max(0,f.airT);
  }
  // continuous weapons
  if(has('f','gun'))fireGun(f,now);
}
/* ---------- Camera ---------- */
function updateCamera(f,dt){
  const s=f.s,gs=f.v*s.k,agl=Math.max(0,f.alt-groundElev(f));
  let st=.22/Math.pow(1+agl/2500,.6);
  st=Math.min(st,150/Math.max(gs,200));
  if(f.onGround)st=f.v>25?.17:.24;
  st=clamp(st,.035,.3);
  const zt=st/view.fit;
  view.zoom=clamp(view.zoom*Math.pow(zt/view.zoom,Math.min(1,dt*1.6)),.0625,320);
  if(hosting)roomZoom=view.zoom;
  const look=Math.min(500,gs*.3),fx=f.x+Math.cos(f.hdg)*look,fy=f.y+Math.sin(f.hdg)*look;
  view.x=view.w/2-fx*scale();view.y=view.h/2-fy*scale();boundView();
  const z=`${Math.round(view.zoom*200)/10}%`;if($('zoom').textContent!==z)$('zoom').textContent=z;
}
function flightLoop(now){
  const f=V3.f;if(!f)return;
  V3.raf=requestAnimationFrame(flightLoop);
  const dt=clamp((now-(f.last||now))/1000,0,.05);f.last=now;
  if(!f.crashed)stepFlight(f,dt,now);
  if(V3.f!==f)return;
  updateCamera(f,dt);
  if(now-f.hudAt>90){f.hudAt=now;updateHud(f,now);}
  repaint();
}
/* ---------- Input ---------- */
const FLIGHT_KEYS=new Set(['w','s','a','d','q','e','f','r','b','g','z','x','c','t','h','m','ArrowUp','ArrowDown','ArrowLeft','ArrowRight','Shift',' ']);
function flightActive(){return V3.f&&state.mode==='drive'&&!$('logo-dialog').open&&!$('admin').open&&!$('use-notice').open;}
window.addEventListener('keydown',event=>{
  if(!flightActive())return;
  if(['INPUT','SELECT','BUTTON','SUMMARY','TEXTAREA'].includes(event.target.tagName))return;
  if(event.ctrlKey||event.metaKey||event.altKey)return;
  const key=event.key.length===1?event.key.toLowerCase():event.key;
  if(!FLIGHT_KEYS.has(key))return;
  event.preventDefault();event.stopImmediatePropagation();
  const f=V3.f;
  if(f.crashed){if(key==='r'&&!event.repeat)V3.respawn();return;}
  if(!event.repeat){
    if(key==='g')toggleGear(f);
    else if(key==='x')setFlaps(f,1);
    else if(key==='z')setFlaps(f,-1);
    else if(key==='c'){f.vsCmd=0;say(f,'Level off',900);}
    else if(key==='t'){f.assist=!f.assist;say(f,`Flight assist ${f.assist?'ON: stall protection active':'OFF: you can stall'}`,2500);}
    else if(key==='h')toggleHelp();
    else if(key==='r')fireRocket(f,performance.now());
    else if(key==='b')dropBomb(f,performance.now());
    else if(key==='m'){f.brake=!f.brake;say(f,f.brake?'Parking brake ON':'Parking brake off',1500);}
  }
  if(key==='b'||key==='r')return;
  V3.keys.add(key);
},true);
window.addEventListener('keyup',event=>{
  if(!V3.f)return;
  const key=event.key.length===1?event.key.toLowerCase():event.key;
  V3.keys.delete(key);
},true);
window.addEventListener('blur',()=>V3.keys.clear());
function toggleGear(f){
  if(f.s.fixed){say(f,'This aircraft has fixed landing gear.',1800);return;}
  if(f.onGround){say(f,'Gear is locked while on the ground.',1800,'warn');return;}
  f.gear=!f.gear;say(f,f.gear?'Gear DOWN':'Gear UP',1500);
}
function setFlaps(f,d){
  const n=clamp(f.flaps+d,0,3);
  if(n===f.flaps)return;
  if(n>f.flaps&&f.v>f.s.vc*.75){say(f,'Too fast for flaps. Slow down first.',2000,'warn');return;}
  f.flaps=n;say(f,`Flaps ${n}${n?` · stall speed ${Math.round(lerp(f.s.vs1,f.s.vs0,n/3))} kt`:''}`,1800);
}
V3.actions={gear:()=>V3.f&&!V3.f.crashed&&toggleGear(V3.f),flapsDn:()=>V3.f&&!V3.f.crashed&&setFlaps(V3.f,1),flapsUp:()=>V3.f&&!V3.f.crashed&&setFlaps(V3.f,-1),
  rocket:()=>V3.f&&!V3.f.crashed&&fireRocket(V3.f,performance.now()),bomb:()=>V3.f&&!V3.f.crashed&&dropBomb(V3.f,performance.now()),
  level:()=>{if(V3.f){V3.f.vsCmd=0;}},respawn:()=>V3.respawn(),help:()=>toggleHelp()};
/* ---------- Drawing: ground (airfields) ---------- */
function polyScreen(pts,fill,stroke,lw){
  ctx.beginPath();
  pts.forEach((p,i)=>i?ctx.lineTo(p.x,p.y):ctx.moveTo(p.x,p.y));
  ctx.closePath();
  if(fill){ctx.fillStyle=fill;ctx.fill();}
  if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=lw||1;ctx.stroke();}
}
function rectWorld(g,a0,a1,b0,b1){
  return [worldOfLocal(g,a0,b0),worldOfLocal(g,a1,b0),worldOfLocal(g,a1,b1),worldOfLocal(g,a0,b1)].map(screen);
}
V3.drawGround=function(){
  if(V3.drawCells)V3.drawCells();
  for(const f of airfields()){
    const g=airGeo(f),r=(g.L/2+1800)*scale();
    const c=screen(f);
    if(c.x<-r||c.y<-r||c.x>view.w+r||c.y>view.h+r)continue;
    const L=g.L/2,Wh=g.Wd/2,sc=scale();
    // grass infield
    polyScreen(rectWorld(g,-L-260,L+260,-Wh-180,Wh+180),'#a9b98a','#7d8d62',Math.max(.5,sc*8));
    // apron
    const ap=g.apron;
    polyScreen(rectWorld(g,ap.t-ap.hl,ap.t+ap.hl,g.side*ap.off-ap.hw,g.side*ap.off+ap.hw),'#8a8f92','#5b6063',Math.max(.5,sc*6));
    if(!g.strip){
      // parking stands with small aircraft silhouettes
      for(let k=0;k<4;k++){
        const a=ap.t-ap.hl*.6+k*ap.hl*.4,c2=worldOfLocal(g,a,g.side*ap.off);
        const s=screen(c2);ctx.save();ctx.translate(s.x,s.y);ctx.rotate(g.theta);
        ctx.fillStyle=k%2?'#dfe4e6':'#c7ccd0';ctx.fillRect(-sc*180,-sc*90,sc*360,sc*180);ctx.restore();
      }
    }
    // taxiways
    if(g.taxiW){
      const cx=worldOfLocal(g,0,g.side*g.taxiOff);
      polyScreen(rectWorld(g,-g.L*.42-40,g.L*.42+40,g.side*g.taxiOff-g.taxiW/2,g.side*g.taxiOff+g.taxiW/2),'#4a4f52');
      const cl=[worldOfLocal(g,-g.L*.42,g.side*g.taxiOff),worldOfLocal(g,g.L*.42,g.side*g.taxiOff)].map(screen);
      stroke(cl,'#f2c230',Math.max(1,sc*14),[sc*40,sc*40]);
    }
    // runway
    polyScreen(rectWorld(g,-L,L,-Wh,Wh),'#3b4042','#22262a',Math.max(.5,sc*10));
    // centreline and threshold markings
    stroke([worldOfLocal(g,-L+200,0),worldOfLocal(g,L-200,0)].map(screen),'#f4f2ea',Math.max(1,sc*22),[sc*180,sc*140]);
    for(const end of [-1,1])for(let k=-3;k<=3;k++){
      const a=end*(L-150),b=k*Wh*.22;
      polyScreen(rectWorld(g,a-sc*0+ (end>0?-260:0),a+(end>0?0:260),b-Wh*.04,b+Wh*.04),'#f7f5ef');
    }
    if(V3.isClosed(g)){
      for(let i=0;i<7;i++){const p=screen(worldOfLocal(g,rnd(-L*.8,L*.8),rnd(-Wh*.6,Wh*.6)));circle(p,Math.max(3,sc*rnd(60,120)),'#17191a','#0a0b0c');}
    }
    // labels
    const lp=screen(worldOfLocal(g,0,g.side*(Wh+g.taxiOff+260)));
    mapLabel(V3.title(g)+(V3.isClosed(g)?' · RUNWAY CLOSED':''),lp,V3.isClosed(g)?'#8d3e22':'#203431');
    const n1=screen(worldOfLocal(g,-L-420,0)),n2=screen(worldOfLocal(g,L+420,0));
    mapLabel(String(g.nA).padStart(2,'0'),n1,'#fff');mapLabel(String(g.nB).padStart(2,'0'),n2,'#fff');
  }
};
/* ---------- Drawing: aircraft (top-down, normalised units; 1 = fuselage length) ---------- */
function drawAircraftModel(s,f){
  const G=s.geo,R=G.fw,lead=G.wr+G.wc*.5,trail=G.wr-G.wc*.5;
  const body=s.body,acc=s.acc,dark='#2b3238';
  // wings
  if(!G.noTail||G.wing){
    for(const side of [-1,1]){
      polyScreen([{x:lead,y:side*R*.7},{x:lead-G.sw,y:side*G.ws},{x:lead-G.sw-G.wt,y:side*G.ws},{x:trail,y:side*R*.7}].map(p=>({x:p.x,y:p.y})),shade(body,-.1),'rgba(20,28,34,.45)',.012);
    }
  }
  // flying-wing bodies have no separate fuselage
  if(!G.wing){
    const nose=G.nose,tl=G.tail;
    const pts=[[.5,0],[.5-nose*.5,R*.6],[.5-nose,R],[-.5+tl,R*.9],[-.5,R*.1],[-.5,-R*.1],[-.5+tl,-R*.9],[.5-nose,-R],[.5-nose*.5,-R*.6]];
    polyScreen(pts.map(([x,y])=>({x,y})),body,'rgba(20,28,34,.55)',.012);
    // accent stripe
    stroke([{x:.45,y:0},{x:-.45+tl*.6,y:0}],acc,R*.9);
  }
  // horizontal tails
  const stabs=G.twinTail?[-.11,.11]:[0];
  if(!G.noTail)for(const off of stabs){
    for(const side of [-1,1]){
      const ox=G.tx+off;
      polyScreen([{x:ox+G.tc*.5,y:side*R*.4},{x:ox+G.tc*.5-G.tsw,y:side*G.ts},{x:ox+G.tc*.5-G.tsw-G.tt,y:side*G.ts},{x:ox-G.tc*.5,y:side*R*.4}],shade(body,-.12),'rgba(20,28,34,.4)',.01);
    }
  }
  if(G.twinTail)for(const off of stabs){polyScreen([{x:G.tx+off+.05,y:-.012},{x:G.tx+off-.02,y:-.012},{x:G.tx+off-.02,y:.012},{x:G.tx+off+.05,y:.012}],dark);}
  // engines
  for(const e of G.eng){
    const ex=e.x??(lead+.02),ey=e.y??0;
    for(const side of (e.abs||!e.prop?[-1,1]:[-1,1])){
      const y=(e.y===undefined?0:e.y)*side;
      if(e.y===undefined&&side<0)continue;
      polyScreen([{x:ex+e.len*.5,y:y-e.r},{x:ex-e.len*.5,y:y-e.r*.9},{x:ex-e.len*.5,y:y+e.r*.9},{x:ex+e.len*.5,y:y+e.r}],'#c9d0d5','#4d565e',.008);
      if(e.prop){
        ctx.save();ctx.translate(ex+e.len*.5+.01,y);
        ctx.rotate(performance.now()/22);
        ctx.fillStyle='rgba(40,46,52,.55)';ctx.fillRect(-e.prop*.05,-e.prop,e.prop*.1,e.prop*2);
        ctx.restore();
      }
    }
  }
  // propellers and canopy
  for(const p of G.props||[]){
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(performance.now()/24);
    ctx.fillStyle='rgba(40,46,52,.45)';ctx.fillRect(-.01,-p.r,.02,p.r*2);ctx.fillRect(-p.r,-.012,p.r*2,.024);
    ctx.restore();
  }
  if(G.canopy){
    const c=G.canopy;
    polyScreen([{x:c.x-c.l/2,y:0},{x:c.x,y:c.w},{x:c.x+c.l/2,y:0},{x:c.x,y:-c.w}],'#3d6480','rgba(20,30,40,.5)',.008);
  }
  if(G.windows){
    for(const side of [-1,1])for(let i=0;i<6;i++)circle({x:.22+i*.05,y:side*R*.6},.008,'#2e4d66');
  }
  // military and civil markings
  if(s.mil){
    stroke([{x:-.2,y:-R*.5},{x:-.2,y:R*.5}],'#e9ebe4',.01);
  }
  // wingtip lights
  if(!s.mil){circle({x:lead-G.sw-G.wt,y:G.ws},.012,'#ff3b3b');circle({x:lead-G.sw-G.wt,y:-G.ws},.012,'#4dff7a');}
  // nav light flash
  if(Math.floor(performance.now()/500)%2){circle({x:-.5,y:0},.01,'#ffffff');}
}
function drawAircraftAt(f){
  const s=f.s,p=screen(f),sc=scale(),len=s.lenU*sc;
  if(p.x<-len||p.y<-len||p.x>view.w+len||p.y>view.h+len)return;
  // shadow, offset by altitude
  const agl=Math.max(0,f.alt-groundElev(f)),off=Math.min(16,agl/350);
  const sx=p.x+off*.55,sy=p.y+off*.75,k=clamp(1-agl/12000,.2,1);
  ctx.save();ctx.translate(sx,sy);ctx.rotate(f.hdg);ctx.scale(len,len);
  ctx.globalAlpha=.25*k;ctx.fillStyle='#0a1a14';
  ctx.beginPath();ctx.ellipse(0,0,.55,(f.s.geo.ws||.5)*1.05,0,0,Math.PI*2);ctx.fill();
  ctx.restore();
  ctx.save();ctx.translate(p.x,p.y);ctx.rotate(f.hdg);ctx.scale(len,len);
  drawAircraftModel(s,f);
  ctx.restore();
  if(f.crashed){
    for(let i=0;i<6;i++)circle({x:p.x+rnd(-len*.6,len*.6),y:p.y+rnd(-len*.6,len*.6)},Math.max(2,len*.12),'#222','#000');
  }else if(f.onGround===false&&f.s.mil&&f.gun>0){
    // no HUD marker here; the HUD carries weapon state
  }
}
V3.drawAir=function(){
  for(const t of V3.trails){const p=screen(t);ctx.globalAlpha=clamp(1-t.age/40,0,1)*.55;circle(p,Math.max(1,scale()*18),'#ffffff','');}
  ctx.globalAlpha=1;
  for(const b of V3.bombs){
    const p=screen(b),agl=Math.max(0,b.alt-groundElev(b)),sz=Math.max(2,scale()*(b.spec.r*.22));
    circle({x:p.x+agl*.004*scale(),y:p.y+agl*.006*scale()},sz*1.1,'rgba(10,20,15,.28)');
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(Math.atan2(b.vy,b.vx)||0);
    ctx.fillStyle='#3d4a3a';ctx.fillRect(-sz*1.6,-sz*.6,sz*3.2,sz*1.2);ctx.fillStyle='#8f9c7d';ctx.fillRect(-sz*1.6,-sz*.25,sz*3.2,sz*.5);
    ctx.restore();
  }
  if(V3.drawNpc)V3.drawNpc();
  if(V3.drawResponders)V3.drawResponders();
  if(V3.f)drawAircraftAt(V3.f);
  for(const e of V3.fx){
    const p=screen(e);
    if(e.k==='tracer'){
      const a=e.ang,len=(e.len||400)*scale();
      ctx.globalAlpha=clamp(1-e.age/e.life,0,1);
      stroke([p,{x:p.x+Math.cos(a)*len,y:p.y+Math.sin(a)*len}],'#ffd76a',Math.max(1,scale()*18));
      ctx.globalAlpha=1;continue;
    }
    const k=clamp(1-e.age/e.life,0,1);
    const col=e.k==='fire'?`rgba(${255},${Math.round(120+80*k)},40,${.75*k})`:`rgba(190,190,185,${.55*k})`;
    circle(p,Math.max(2,e.r*scale()*(1+e.age*.6)),col);
  }
  ctx.globalAlpha=1;
};
/* ---------- Timed systems (bombs, smoke, paving) ---------- */
V3.paving=false;V3.paveLine=null;
const DT=.033;
setInterval(()=>{
  if(!V3.f&&!V3.bombs.length&&!V3.fx.length&&!V3.paving&&!V3.trails.length)return;
  if(V3.paused)return;
  const now=performance.now();
  if(V3.f&&!V3.f.crashed&&now>(V3.f.bombAt||0))V3.f.bombAt=now;
  tickBombs(DT,now);
  for(const e of V3.fx){e.age+=DT;if(e.k==='smoke'||e.k==='fire'){e.x+=e.vx*DT;e.y+=e.vy*DT;e.vx*=.97;e.vy*=.97;}}
  V3.fx=V3.fx.filter(e=>e.age<e.life);
  for(const t of V3.trails)t.age+=DT;
  V3.trails=V3.trails.filter(t=>t.age<40);
  for(const e of V3.fx)if(e.k==='tracer')e.len=e.len;
  tickPaving();
  repaint();
},33);
/* ---------- Paving while driving ---------- */
function tickPaving(){
  const d=state.drive;
  if(!V3.paving||!d||!d.free||V3.f){return;}
  const p=d.free.point;
  if(!inside(p))return;
  const pl=V3.paveLine;
  if(!pl){V3.paveLine={points:[{...p}]};return;}
  const last=pl.points.at(-1);
  if(distance(last,p)>=70)pl.points.push({...p});
  // Pave only where there is no road yet.
  if(nearestLine(screen(p),5,-1,true)){V3.finishPaving('Merged with an existing road.');}
}
V3.finishPaving=function(note){
  const pl=V3.paveLine;V3.paveLine=null;
  if(!pl||pl.points.length<2){status(note||'Paving stopped.');return;}
  const kind={category:'Tertiary',name:'Paved road',lanes:1,rate:8,color:'#376857',radius:undefined,label:'Paved road · 1 lane'};
  const line=makeLine(kind,pl.points);
  const cost=price(line,state.map,state.cities);
  if(cost.length<1||!commitLine(line,cost)){status('Could not lay that stretch of road.');return;}
  status(`${note||'Road laid behind you'} · ${kind.label}`);
};
window.addEventListener('keydown',e=>{
  if(e.key!=='p'&&e.key!=='P')return;
  if(V3.f||state.mode!=='drive'||!state.drive)return;
  if(['INPUT','SELECT','BUTTON','TEXTAREA'].includes(e.target.tagName))return;
  togglePaving();
});
function togglePaving(){
  if(V3.paving){V3.paving=false;V3.finishPaving();}
  else{
    if(!state.drive||state.drive.line){status('Leave the road, then press P to pave new road as you drive.');return;}
    V3.paving=true;V3.paveLine=null;status('Paving: new road is laid behind you as you drive. Press P to stop.');
  }
  $('pave-toggle').textContent=V3.paving?'Stop paving':'Pave as you drive';
  $('pave-toggle').setAttribute('aria-pressed',V3.paving);
}
/* ---------- HUD and help ---------- */
function showUi(on){
  $('hud').hidden=!on;
  if(!on){$('flight-help').hidden=true;}
}
function updateHud(f,now){
  const s=f.s,flapsTxt=['UP','1','2','3'][f.flaps]??'UP';
  const agl=Math.max(0,f.alt-groundElev(f));
  const rows=[
    ['SPD',`${Math.round(f.v)} kt`],
    ['ALT',`${Math.round(f.alt).toLocaleString('en-US')} ft`],
    ['AGL',`${Math.round(agl).toLocaleString('en-US')} ft`],
    ['VS',`${Math.round(f.vs)} ft/min`],
    ['HDG',`${String(Math.round(compass(f.hdg))).padStart(3,'0')}°`],
    ['THR',`${Math.round(f.thr*100)}%${f.ab?' AB':''}`],
    ['FLP',flapsTxt],
    ['GEAR',s.fixed?'FIXED':f.gearPos>.95?'DOWN':f.gearPos<.05?'UP':'MOVING'],
    ['FUEL',`${Math.round(f.fuel*100)}%`],
    ['DMG',`${Math.round(f.dmg)}%`],
    ['WIND',`${Math.round(compass(V3.wind.from))}° ${Math.round(V3.wind.kt)} kt`],
    ['ASSIST',f.assist?'ON':'OFF'],
  ];
  if(s.mil)rows.push(['AMMO',`${f.gun} gun · ${f.rockets} rkt · ${f.bombs} bomb`]);
  $('hud-rows').innerHTML=rows.map(([a,b])=>`<div><span>${a}</span><b>${b}</b></div>`).join('');
  const m=$('hud-msg');
  if(f.msg&&now<f.msgUntil){m.textContent=f.msg;m.dataset.tone=f.msgTone;}
  else if(f.onGround&&f.v<1)m.textContent=V3.title?`${s.name} on the ground · throttle W, brake Space, taxi with ←/→`:'';
  else m.textContent='';
  if(f.terrainWarn){$('hud-alert').hidden=false;$('hud-alert').textContent='TERRAIN';}
  else if(f.stalled){$('hud-alert').hidden=false;$('hud-alert').textContent='STALL';}
  else $('hud-alert').hidden=true;
  if(f.crashed)$('hud-alert').hidden=true;
}
function toggleHelp(){
  if(!V3.f)return;
  $('flight-help').hidden=!$('flight-help').hidden;
}
V3.toggleHelp=toggleHelp;
/* ---------- Glue: pave button, stop-on-mode-change ---------- */
const paveBtn=document.createElement('button');
paveBtn.id='pave-toggle';paveBtn.textContent='Pave as you drive';paveBtn.setAttribute('aria-pressed','false');
paveBtn.onclick=togglePaving;
$('pedals').append(paveBtn);
const origFlightLoop=flightLoop;
flightLoop=function(now){
  const f=V3.f;if(!f)return;
  if(state.mode!=='drive'||!V3.isAircraft($('vehicle').value)){V3.stopFlight();return;}
  if(V3.paused){V3.raf=requestAnimationFrame(flightLoop);repaint();return;}
  origFlightLoop(now);
};
document.getElementById('vehicle').addEventListener('change',()=>{if(V3.f&&!V3.isAircraft($('vehicle').value))V3.stopFlight();});
window.V3=V3;
/* ---------- NPC air traffic ---------- */
V3.npcs=[];V3.npcAt=0;
const NPC_TYPES=['Light prop plane','Bush plane','Twin turboprop','Business jet','Regional jet','Narrow-body airliner','Narrow-body airliner','Wide-body jumbo jet','Cargo freighter','Military transport'];
function npcRoute(){
  const fields=airfields().filter(f=>!V3.isClosed(airGeo(f)));
  if(fields.length<2)return null;
  const a=fields[Math.floor(Math.random()*fields.length)];
  let b=a;while(b===a)b=fields[Math.floor(Math.random()*fields.length)];
  return {from:a,to:b};
}
function spawnNpc(){
  const r=npcRoute();if(!r)return;
  const type=NPC_TYPES[Math.floor(Math.random()*NPC_TYPES.length)];
  const s=AIRCRAFT[type],g=airGeo(r.from),dest=airGeo(r.to);
  // Depart from the threshold of the runway that faces the destination.
  const toward=Math.atan2(dest.y-g.y,dest.x-g.x);
  const useA=Math.cos(g.theta-toward)>=0;
  const p=worldOfLocal(g,useA?-g.L/2+200:g.L/2-200,0);
  const hdg=useA?g.theta:g.theta+Math.PI;
  const cruiseFt=clamp(s.ceil*rnd(.25,.5),3000,16000);
  const npc={id:Math.random().toString(36).slice(2,8),s,type,x:p.x,y:p.y,hdg,v:0,alt:g.elev,vs:0,onGround:true,
    phase:'takeoff',from:g,to:dest,cruiseAlt:Math.round(cruiseFt/500)*500,crashed:false,t:0,bank:0,
    fuel:1,stalled:false,dmg:0,gearPos:1,flapsPos:0,thr:1,agl:0,gun:0,rockets:0,bombs:0,flaps:0,fuelOut:false,
    lastRunway:useA};
  V3.npcs.push(npc);
}
function npcHeadingTo(n,tx,ty,rate,dt){
  const want=Math.atan2(ty-n.y,tx-n.x);
  const diff=wrapA(want-n.hdg);
  n.hdg+=clamp(diff,-rate*dt,rate*dt);
  n.bank=clamp(-diff*18,-s25(n),s25(n));
}
const s25=n=>Math.min(30,n.s.bank*.6);
function tickNpc(dt){
  if(airfields().length<2){V3.npcs=[];return;}
  V3.npcAt-=dt;
  if(V3.npcAt<=0&&V3.npcs.length<8){spawnNpc();V3.npcAt=rnd(18,34);}
  const keep=[];
  for(const n of V3.npcs){
    n.t+=dt;
    const s=n.s,g=n.to,L=n.to.L,elev=groundElev(n);
    if(n.phase==='takeoff'){
      // ground roll on the departure runway, then rotate and climb
      n.v=Math.min(s.vr*1.15,n.v+(s.vr*.45)*dt);
      const gs=n.v*s.k;
      n.x+=Math.cos(n.hdg)*gs*dt;n.y+=Math.sin(n.hdg)*gs*dt;
      if(n.v>=s.vr){n.onGround=false;n.alt=elev+60;n.vs=1200;n.phase='climb';}
    }else if(n.phase==='climb'){
      n.v=lerp(n.v,s.vc*.85,dt*.18);
      npcHeadingTo(n,g.x,g.y,rad(s.turn*.5),dt);
      n.vs=clamp((n.cruiseAlt-n.alt)*.8,200,s.climb*.8);
      n.alt+=n.vs/60*dt;
      if(n.alt>=n.cruiseAlt-50)n.phase='cruise';
    }else if(n.phase==='cruise'){
      n.v=lerp(n.v,s.vc*.8,dt*.2);
      npcHeadingTo(n,g.x,g.y,rad(s.turn*.6),dt);
      n.alt=lerp(n.alt,n.cruiseAlt,dt*.05);
      n.vs=0;
      const d=distance(n,g);
      if(d<11000)n.phase='descent';
    }else if(n.phase==='descent'){
      // pick the threshold closest to the aircraft, line up, then fly the 3-degree glide
      const tA=worldOfLocal(g,-g.L/2+200,0),tB=worldOfLocal(g,g.L/2-200,0);
      const useA=distance(n,tA)<=distance(n,tB);
      const thr=useA?tA:tB,finalHdg=useA?g.theta:g.theta+Math.PI;
      const dThr=distance(n,thr);
      // aim at a point on the extended centreline 4 km out until within 6 km, then the threshold
      const out=dThr>6000?{x:thr.x-Math.cos(finalHdg)*4000,y:thr.y-Math.sin(finalHdg)*4000}:thr;
      npcHeadingTo(n,out.x,out.y,rad(s.turn*.7),dt);
      if(dThr<6000)n.hdg=lerp(n.hdg,finalHdg,Math.min(1,dt*1.5));
      n.v=lerp(n.v,s.vs0*1.45,dt*.25);
      const glideAlt=elev+dThr*.0172+30;
      n.vs=clamp((glideAlt-n.alt)*.8,-s.desc*.6,-200);
      n.alt=Math.max(elev,n.alt+n.vs/60*dt);
      const gs=n.v*s.k;
      n.x+=Math.cos(n.hdg)*gs*dt*.35;n.y+=Math.sin(n.hdg)*gs*dt*.35;
      if(dThr<120||n.alt<=elev+4){n.phase='rollout';n.alt=elev;n.vs=0;n.onGround=true;}
    }else if(n.phase==='rollout'){
      n.onGround=true;n.vs=0;n.alt=elev;
      n.v=Math.max(0,n.v-(s.brake*12)*dt);
      const gs=n.v*s.k;
      n.x+=Math.cos(n.hdg)*gs*dt;n.y+=Math.sin(n.hdg)*gs*dt;
      if(n.v<=1){n.phase='parked';n.parkedAt=n.t;}
    }else if(n.phase==='parked'){
      if(n.t-n.parkedAt>3){continue;}   // taxi-in and removal are summarised as a short pause
    }
    n.agl=Math.max(0,n.alt-elev);
    n.bank=lerp(n.bank,0,Math.min(1,dt*3));
    keep.push(n);
  }
  V3.npcs=keep;
}
V3.tickNpc=tickNpc;
V3.drawNpc=function(){
  for(const n of V3.npcs){
    if(n.phase==='parked'&&n.t-n.parkedAt>1.5)continue;
    const p=screen(n);
    if(p.x<-400||p.y<-400||p.x>view.w+400||p.y>view.h+400)continue;
    drawAircraftAt(n);
  }
};
setInterval(()=>{if(V3.paused)return;if(V3.npcs.length||V3.npcAt>-1){tickNpc(DT);}repaint();},33);
/* ---------- Pause, horn, and 3.0 save state ---------- */
V3.paused=false;
V3.ac=null;
function honk(){
  if(V3.soundOn===false)return;
  try{
    const c=V3.ac||(V3.ac=new (window.AudioContext||window.webkitAudioContext)());
    if(c.state==='suspended')c.resume();
    const t=c.currentTime,g=c.createGain();
    g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(.12,t+.03);g.gain.setValueAtTime(.12,t+.42);g.gain.linearRampToValueAtTime(0,t+.5);
    g.connect(c.destination);
    for(const hz of [392,494]){
      const o=c.createOscillator();o.type='sawtooth';o.frequency.value=hz;o.connect(g);o.start(t);o.stop(t+.5);
    }
  }catch(e){/* audio unavailable: silently skip */}
}
V3.honk=honk;
function setPaused(on){
  V3.paused=on;
  $('hud-msg').textContent=on?'PAUSED · press Esc to resume':'';
  if(on)$('hud-msg').dataset.tone='warn';
  status(on?'Paused. Save with the Save button, or press Esc to resume.':'Resumed.');
}
window.addEventListener('keydown',e=>{
  if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
  if(e.key==='Escape'&&state.mode==='drive'&&V3.f){e.preventDefault();e.stopImmediatePropagation();if(!e.repeat)V3.setPause(!V3.paused,'button');return;}
  if((e.key==='n'||e.key==='N')&&!e.repeat&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&state.mode==='drive'){
    honk();
    if(V3.f&&!V3.f.crashed)say(V3.f,'HONK!',900,'info');
  }
},true);
V3.saveState=function(){
  return {version:3,stats:{...V3.stats},windFrom:V3.wind.from,windKt:V3.wind.kt};
};
V3.loadState=function(data){
  if(!data||data.version!==3){V3.stats={landings:0,best:0,bombs:0,takeoffs:0,workPasses:0};return;}
  const n=v=>Number.isFinite(v)&&v>=0?Math.min(v,1e9):0;
  V3.stats={landings:n(data.stats?.landings),best:Math.min(100,n(data.stats?.best)),bombs:n(data.stats?.bombs),takeoffs:n(data.stats?.takeoffs),workPasses:n(data.stats?.workPasses)};
  if(Number.isFinite(data.windFrom))V3.wind.from=data.windFrom;
  if(Number.isFinite(data.windKt))V3.wind.kt=clamp(data.windKt,0,80);
  V3.npcs=[];V3.bombs=[];V3.fx=[];V3.trails=[];V3.responders=[];V3.cells=[];
};
/* ---------- Destination routing for ground traffic ---------- */
V3.routeCache=null;
const nodeKey=p=>Math.round(p.x/3)+','+Math.round(p.y/3);
function polyLength(pts){let s=0;for(let i=1;i<pts.length;i++)s+=Math.hypot(pts[i].x-pts[i-1].x,pts[i].y-pts[i-1].y);return s;}
function roadGraph(){
  const lines=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Service access'&&l.points.length>=2);
  const c=V3.routeCache;
  if(c&&c.source===state.lines&&c.count===state.lines.length)return c.graph;
  const nodes=new Map(),adj=new Map();
  const add=(p)=>{const k=nodeKey(p);if(!nodes.has(k)){nodes.set(k,{x:p.x,y:p.y});adj.set(k,[]);}return k;};
  for(const l of lines){
    const a=add(l.points[0]),b=add(l.points.at(-1)),w=polyLength(l.points);
    if(a===b)continue;
    adj.get(a).push({to:b,w,line:l,fwd:true});adj.get(b).push({to:a,w,line:l,fwd:false});
  }
  V3.routeCache={source:state.lines,count:state.lines.length,graph:{nodes,adj},dist:new Map()};
  return V3.routeCache.graph;
}
// Shortest road distance from every node to the node nearest the goal (Dijkstra).
function distancesTo(goal){
  const g=roadGraph(),cache=V3.routeCache;
  if(!g.nodes.size)return null;
  let gk=null,gd=Infinity;
  for(const [k,n] of g.nodes){const d=Math.hypot(n.x-goal.x,n.y-goal.y);if(d<gd){gd=d;gk=k;}}
  if(cache.dist.has(gk))return cache.dist.get(gk);
  const dist=new Map([[gk,0]]),open=new Set([gk]);
  while(open.size){
    let cur=null,best=Infinity;
    for(const k of open){const d=dist.get(k);if(d<best){best=d;cur=k;}}
    open.delete(cur);
    for(const e of g.adj.get(cur)){
      const nd=best+e.w;
      if(nd<(dist.get(e.to)??Infinity)){dist.set(e.to,nd);open.add(e.to);}
    }
  }
  cache.dist.set(gk,dist);
  return dist;
}
V3.pickGoal=function(){
  const pool=state.cities.map(c=>({x:c.x,y:c.y})).concat(airfields().map(f=>({x:f.x,y:f.y})));
  if(!pool.length)return null;
  return pool[Math.floor(Math.random()*pool.length)];
};
// Choose which branch a car takes at a junction. Returns a candidate or null (keep going).
V3.chooseBranch=function(car,cands,ahead,now){
  if(!cands.length)return null;
  if("pursuitLine" in car)return cands.find(c=>c.line===car.pursuitLine)||null;
  if(!car.goal||distance(car.point||ahead,car.goal)<80){car.goal=V3.pickGoal();car.goalFails=0;}
  if(!car.goal)return Math.random()<.35?cands[0]:null;
  const dist=distancesTo(car.goal);
  if(!dist)return Math.random()<.35?cands[0]:null;
  const here=dist.get(nodeKey(ahead))??Infinity;
  let best=null,bestD=Infinity;
  for(const c of cands){const d=dist.get(nodeKey(c.far))??Infinity;if(d<bestD){bestD=d;best=c;}}
  // Take a side branch only when it genuinely brings the car closer to its goal.
  if(best&&bestD<here-1)return best;
  return null;
};
V3.routeDistance=distancesTo;
/* ---------- Auto-send construction crews ---------- */
// With the box ticked, crews find problems themselves: closed roads first, then facilities, then worn or damaged roads.
V3.autoCrews=true;
const AUTO_CREW_LIMIT=8,AUTO_WEAR=40;
function autoDispatchCrews(){
  const box=$('auto-crews');
  if(!box||!box.checked)return;
  const served=new Set();
  for(const site of roadDamage)if(site.maintenance){
    const line=roadForSite(site);
    if(line){siteLines.set(site,line);served.add(line);}
  }
  for(const line of state.lines){
    if(served.has(line)||line.protected||line.kind.category==='Boundaries'||roadWear(line)<AUTO_WEAR)continue;
    const distances=roadDistances(line);
    if(distances.at(-1)<1)continue;
    const pose=roadPose({points:line.points,distances,direction:1},distances.at(-1)/2),amount=Math.max(8,roadWear(line));
    const site={point:pose.point,angle:pose.angle,radius:65,damage:amount,severity:damageSeverity(amount),maintenance:true,crew:null};
    siteLines.set(site,line);roadDamage.push(site);served.add(line);
  }
  let active=roadDamage.filter(s=>s.crew).length+state.facilities.filter(f=>f.crew).length,roads=0,facs=0;
  const waiting=roadDamage.filter(s=>!s.crew&&!s.roadblock).sort((a,b)=>b.severity-a.severity||siteDamage(b)-siteDamage(a));
  const closed=waiting.filter(s=>s.severity===3),rest=waiting.filter(s=>s.severity!==3);
  const broken=state.facilities.filter(f=>!f.crew&&facilityDamage(f)>0).sort((a,b)=>facilityDamage(b)-facilityDamage(a));
  for(const item of [...closed,...broken,...rest]){
    if(active>=AUTO_CREW_LIMIT)break;
    if(roadDamage.includes(item)){item.crew=makeCrew(item.point,item.angle,siteWorkTime(item,roadForSite(item)));roads++;}
    else{item.crew=makeCrew(item,0,facilityWorkTime(item));facs++;}
    active++;
  }
  if(roads||facs){
    status(`Auto crews · ${roads} road crew${roads===1?'':'s'} and ${facs} facility crew${facs===1?'':'s'} on the way.`);
    repaint();
  }
}
setInterval(()=>{if(!V3.paused)autoDispatchCrews();},1500);
function wireAutoCrews(){
  const box=document.getElementById('auto-crews');
  if(!box||box.dataset.wired)return;
  box.dataset.wired='1';
  try{const saved=localStorage.getItem('cedarmille-auto-crews');if(saved!==null)box.checked=saved==='1';}catch{}
  V3.autoCrews=box.checked;
  box.onchange=()=>{
    V3.autoCrews=box.checked;
    try{localStorage.setItem('cedarmille-auto-crews',box.checked?'1':'0');}catch{}
    status(box.checked?'Auto send crews is on: crews fix worn roads, damaged roads and facilities by themselves.':'Auto send crews is off. Use Dispatch construction to send crews by hand.');
    if(box.checked)autoDispatchCrews();
  };
}
window.addEventListener('DOMContentLoaded',wireAutoCrews);
if(document.readyState!=='loading')wireAutoCrews();
/* ---------- Roadblocks: a closure that stays until someone removes it ---------- */
V3.placeRoadblock=function(p){
  const existing=roadDamage.find(s=>s.roadblock&&distance(screen(s.point),p)<30);
  if(existing){
    roadDamage=roadDamage.filter(s=>s!==existing);
    status('Roadblock removed. Traffic can use the road again.');
    repaint();return;
  }
  const hit=nearestLine(p,9,-1,true);
  if(!hit){status('Click a road to place a roadblock.');return;}
  const line=state.lines[hit.index];
  if(line.kind.category==='Boundaries'){status('Roadblocks go on roads, not boundaries.');return;}
  const a=line.points[hit.segment],b=line.points[hit.segment+1];
  roadDamage.push({point:hit.point,angle:Math.atan2(b.y-a.y,b.x-a.x),radius:60,damage:180,severity:3,maintenance:false,roadblock:true,crew:null});
  status('Roadblock placed. Traffic stops here until you click it again to remove it.');
  repaint();
};
/* ---------- Weather cells: separate floods and storms with their own lengths ---------- */
V3.cells=[];V3.cellAt=0;V3.maxCells=3;V3.weatherOn=true;
const CELL_KINDS={
  flood:{name:'Flooding',fill:'rgba(60,120,200,.30)',edge:'#2e6fb8',text:'#15467a'},
  storm:{name:'Storm',fill:'rgba(90,100,115,.22)',edge:'#56606e',text:'#2c3440'}
};
V3.floodAt=function(p){return V3.cells.some(c=>c.kind==='flood'&&distance(p,c)<c.r);};
V3.stormAt=function(p){return V3.cells.some(c=>c.kind==='storm'&&distance(p,c)<c.r);};
V3.trafficSlow=function(car){
  const p=car.point??roadPose(car,car.position).point;
  return V3.stormAt(p)?.55:1;
};
function spawnCell(now){
  const nodes=[...roadGraph().nodes.values()];
  if(!nodes.length)return;
  const n=nodes[Math.floor(Math.random()*nodes.length)];
  const kind=Math.random()<.4?'flood':'storm';
  const seconds=45+Math.round(Math.random()*195);   // each cell lasts 45 to 240 seconds
  const cell={kind,x:n.x,y:n.y,r:250+Math.random()*450,until:now+seconds*1000,seconds};
  V3.cells.push(cell);
  status(kind==='flood'
    ?`Flooding has closed the roads inside a zone for ${seconds} s.`
    :`A storm is slowing traffic in one zone for ${seconds} s.`);
  repaint();
}
V3.drawCells=function(){
  for(const c of V3.cells){
    const spec=CELL_KINDS[c.kind],p=screen(c),r=c.r*scale();
    ctx.save();
    ctx.beginPath();ctx.arc(p.x,p.y,r,0,Math.PI*2);
    ctx.fillStyle=spec.fill;ctx.fill();
    ctx.setLineDash([8,6]);ctx.lineWidth=2;ctx.strokeStyle=spec.edge;ctx.stroke();
    ctx.restore();
    const left=Math.max(0,Math.ceil((c.until-performance.now())/1000));
    mapLabel(`${spec.name} · ${left}s`,{x:p.x,y:p.y-r-6},spec.text);
  }
};
setInterval(()=>{
  if(V3.paused)return;
  const now=performance.now();
  const before=V3.cells.length;
  V3.cells=V3.cells.filter(c=>c.until>now);
  if(V3.cells.length<before)status('A weather zone has cleared. Roads reopen where it was.');
  if(V3.weatherOn&&V3.cells.length<V3.maxCells&&now>=V3.cellAt){
    spawnCell(now);
    V3.cellAt=now+20000+Math.random()*70000;
  }
  if(V3.cells.length)repaint();
},1000);
/* ---------- Ground traffic around ordinary wrecks: merge into open lanes or queue ---------- */
V3.wreckResponse=function(car,step,now){
  if(car.crash||!car.line)return null;
  const pose=roadPose(car,car.position),lanes=car.line.kind.lanes,a=pose.angle;
  let hit=null,hitAlong=Infinity;
  for(const w of state.wrecks){
    if(w.deck)continue;
    const vx=w.x-pose.point.x,vy=w.y-pose.point.y;
    const along=(vx*Math.cos(a)+vy*Math.sin(a))*car.direction;
    const lateral=-vx*Math.sin(a)+vy*Math.cos(a);
    if(along<0||along*scale()>140||Math.abs(lateral)*scale()>lanes*laneWidth(car.line.kind)/2+12)continue;
    if(along<hitAlong){hit=w;hitAlong=along;}
  }
  if(!hit)return null;
  // single lane: queue behind the wreck until it is removed
  if(lanes===1){car.flagStop=true;return 0;}
  // multi-lane: move into the nearest open lane
  if(lanes>=4){
    const slot=laneTarget(lanes,1,car.line.kind);
    car.flagOffset=slot;car.laneSlot=1;car.laneAt=now+900;
    return step*.6;
  }
  // two-way road: use the oncoming side only when no oncoming car is close
  const here=pose.point;
  const oncoming=traffic.some(o=>o!==car&&o.point&&!o.crash&&o.line===car.line&&o.direction!==car.direction&&distance(o.point,here)<240);
  if(oncoming){car.flagStop=true;return 0;}
  car.flagOffset=-car.direction*laneWidth(car.line.kind)*.5;
  car.laneAt=now+900;
  return step*.6;
};
/* ---------- Ammunition by calibre and turret swivel for military vehicles ---------- */
const AMMO_TIERS={
  mg:[
    {id:'ball',name:'Ball',caliber:'7.62 × 51 mm',power:.6,radius:.8,velocity:1,range:1,reloadMul:.5},
    {id:'hmg',name:'Armour-piercing',caliber:'12.7 × 99 mm',power:1.1,radius:.9,velocity:1.1,range:1.1,reloadMul:.8}
  ],
  cannon:[
    {id:'he20',name:'High explosive',caliber:'20 mm',power:1,radius:1,velocity:1,range:1,reloadMul:.8},
    {id:'ap20',name:'Armour-piercing',caliber:'20 mm APDS',power:1.3,radius:.8,velocity:1.15,range:1.1,reloadMul:.9}
  ],
  apc:[
    {id:'he25',name:'High explosive',caliber:'25 mm',power:1,radius:1,velocity:1,range:1,reloadMul:1},
    {id:'apds25',name:'Armour-piercing',caliber:'25 mm APDS',power:1.4,radius:.85,velocity:1.2,range:1.15,reloadMul:1.1}
  ],
  tank:[
    {id:'heat90',name:'HEAT',caliber:'90 mm',power:.9,radius:.9,velocity:1,range:1,reloadMul:.85},
    {id:'apfsds105',name:'APFSDS',caliber:'105 mm',power:1.35,radius:.7,velocity:1.25,range:1.2,reloadMul:1.1},
    {id:'he120',name:'High explosive',caliber:'120 mm',power:1.2,radius:1.25,velocity:.9,range:1,reloadMul:1.2}
  ],
  artillery:[
    {id:'he155',name:'High explosive',caliber:'155 mm',power:1,radius:1,velocity:1,range:1,reloadMul:1},
    {id:'bb155',name:'Base-bleed HE',caliber:'155 mm',power:.95,radius:1.1,velocity:1,range:1.25,reloadMul:1}
  ],
  rocket:[
    {id:'he122',name:'HE rocket',caliber:'122 mm',power:1,radius:1.1,velocity:1,range:1,reloadMul:1},
    {id:'frag122',name:'Fragmentation rocket',caliber:'122 mm',power:.8,radius:1.4,velocity:1,range:1,reloadMul:1}
  ],
  missile:[
    {id:'atgm',name:'Anti-tank missile (HEAT)',caliber:'150 mm class',power:1.25,radius:.9,velocity:1,range:1,reloadMul:1},
    {id:'tandem',name:'Tandem warhead missile',caliber:'150 mm class',power:1.5,radius:.85,velocity:.95,range:1.05,reloadMul:1.1}
  ]
};
const AMMO_FOR={
  'Recon buggy':'mg','Military 4×4':'mg','Armored assault truck':'cannon','Armored carrier':'apc',
  'Light tank':'tank','Main battle tank':'tank','Heavy tank':'tank','Self-propelled artillery':'artillery',
  'Rocket launcher truck':'rocket','Missile carrier':'missile','Anti-aircraft gun truck':'cannon','Mortar carrier':'artillery'
};
// Turret swivel speed in radians per second: light vehicles turn fast, artillery slowly.
const TURRET_RATE={
  'Recon buggy':3.2,'Military 4×4':2.6,'Armored assault truck':1.6,'Armored carrier':1.3,'Anti-aircraft gun truck':2.4,
  'Light tank':1.2,'Main battle tank':.9,'Heavy tank':.7,'Self-propelled artillery':.35,'Mortar carrier':.4,
  'Rocket launcher truck':.45,'Missile carrier':.4
};
V3.kind39=name=>AMMO_FOR[name];V3.types39=k=>AMMO_TIERS[k]||[];V3.ammoList=name=>AMMO_TIERS[AMMO_FOR[name]]||[];
V3.ammoFor=function(name,id){
  const list=V3.ammoList(name);
  return list.find(a=>a.id===id)||list[0]||{name:'Standard',caliber:'',power:1,radius:1,velocity:1,range:1,reloadMul:1};
};
V3.aimScreen=null;
window.addEventListener('DOMContentLoaded',()=>{
  const c=document.getElementById('map');
  if(c)c.addEventListener('mousemove',e=>{const r=c.getBoundingClientRect();V3.aimScreen={x:e.clientX-r.left,y:e.clientY-r.top};});
});
// Turret turns toward the aim point at a limited rate, so reversing direction takes real time.
V3.updateTurret=function(drive,now){
  const name=$('vehicle').value;
  const hull=drive.free.angle;
  if(drive.turret==null)drive.turret=hull;
  if(drive.cedarBearing!=null)drive.cedarAim=hull+drive.cedarBearing;
  let want=drive.cedarAim??hull;
  if(drive.cedarAim==null&&V3.aimScreen&&militaryVehicles[name]){
    const c=screen(drive.free.point);
    want=window.cedarView?.aim(V3.aimScreen)??Math.atan2(V3.aimScreen.y-c.y,V3.aimScreen.x-c.x);
  }
  const dt=Math.min(.1,Math.max(0,(now-(drive.turretAt??now))/1000));
  drive.turretAt=now;
  let diff=Math.atan2(Math.sin(want-drive.turret),Math.cos(want-drive.turret));
  const rate=TURRET_RATE[name]??1.5;
  const step=clamp(diff,-rate*dt,rate*dt);
  drive.turret+=step;
  return drive.turret;
};
V3.drawTurret=function(drive){
  const name=$('vehicle').value;
  if(!militaryVehicles[name])return;
  const angle=V3.updateTurret(drive,performance.now());
  const p=screen(drive.free.point),len=Math.max(10,scale()*40);
  ctx.save();ctx.strokeStyle='#2d3430';ctx.lineWidth=Math.max(2,scale()*6);ctx.lineCap='round';
  ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x+Math.cos(angle)*len,p.y+Math.sin(angle)*len);ctx.stroke();
  ctx.restore();
};
/* ---------- Fix all issues: one press sends crews and responders everywhere they are needed ---------- */
V3.fixAll=function(){
  let roads=0,facs=0,wrecks=0;
  for(const s of roadDamage){
    if(s.crew||s.roadblock)continue;
    s.crew=makeCrew(s.point,s.angle,siteWorkTime(s,roadForSite(s)));roads++;
  }
  for(const f of state.facilities){
    if(f.crew||!(facilityDamage(f)>0))continue;
    f.crew=makeCrew(f,0,facilityWorkTime(f));facs++;
  }
  for(const w of state.wrecks){
    if(w.deck||V3.responded.has(w))continue;
    respondTo(w);wrecks++;
  }
  const total=roads+facs+wrecks;
  status(total
    ?`Fix all issues · ${roads} road crew${roads===1?'':'s'}, ${facs} facility crew${facs===1?'':'s'}, ${wrecks} wreck response${wrecks===1?'':'s'} sent.`
    :'Nothing needs fixing right now.');
  repaint();
};
document.addEventListener('DOMContentLoaded',()=>{
  const b=document.getElementById('fix-all');
  if(b)b.onclick=()=>V3.fixAll();
});
if(document.readyState!=='loading'){const b=document.getElementById('fix-all');if(b)b.onclick=()=>V3.fixAll();}
/* ---------- Drivers honk when a road is blocked ---------- */
let lastHonkAt=0;
setInterval(()=>{
  if(V3.paused)return;
  const now=performance.now();
  for(const car of traffic){
    if(!car.point||car.crash||!car.flagStop){car.stopSince=0;continue;}
    if(!car.stopSince)car.stopSince=now;
    if(now-car.stopSince<2000||now-(car.honkAt||0)<6000||now-lastHonkAt<1500)continue;
    const p=screen(car.point);
    if(p.x<0||p.y<0||p.x>canvas.clientWidth||p.y>canvas.clientHeight)continue;
    car.honkAt=now;lastHonkAt=now;
    V3.honk();
    V3.honkCount=(V3.honkCount||0)+1;
  }
},250);
/* ================= 3.4: Service lots, railways, trains and level crossings ================= */
const lotU=()=>Math.max(.26,laneWidth()/18);
/* ---------- Service routing: stay on the roads, use access roads around blockages, or fly in ---------- */
const ACCESS='Service access';
const serviceRoads=()=>state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.lanes>0&&l.points.length>=2&&roadDistances(l).at(-1)>1);
function alongAt(line,s){return roadPose({points:line.points,distances:roadDistances(line),direction:1},clamp(s,0,roadDistances(line).at(-1))).point;}
function linePts(line,s0,s1){
  const d=roadDistances(line),pts=line.points,out=[alongAt(line,s0)];
  if(s1>s0){for(let i=0;i<pts.length;i++)if(d[i]>s0&&d[i]<s1)out.push(pts[i]);}
  else{for(let i=pts.length-1;i>=0;i--)if(d[i]<s0&&d[i]>s1)out.push(pts[i]);}
  out.push(alongAt(line,s1));
  return out.map(p=>({x:p.x,y:p.y}));
}
function anchorOn(line,p){
  const pts=line.points,d=roadDistances(line);let best=null;
  for(let i=0;i<pts.length-1;i++){const pr=project(p,pts[i],pts[i+1]);if(!best||pr.distance<best.dist)best={line,dist:pr.distance,point:pr.point,along:d[i]+distance(pts[i],pr.point)};}
  return best;
}
function roadAnchor(p,roads){
  let best=null;
  for(const line of roads){if(!inBox(p,lineBox(line.points,1600)))continue;const a=anchorOn(line,p);if(a&&(!best||a.dist<best.dist))best=a;}
  return best;
}
// Graph whose nodes include every point where one road ends on another road, not only road ends.
let svcCache=null;
function serviceGraph(){
  const roads=serviceRoads(),sig=state.lines.length+':'+state.history.length+':'+roads.length+':'+(roads[0]?.points[0].x??0);
  if(svcCache&&svcCache.lines===state.lines&&svcCache.sig===sig)return svcCache;
  const ends=[];for(const l of roads)ends.push(l.points[0],l.points.at(-1));
  const nodes=new Map(),adj=new Map(),splits=new Map();
  const add=p=>{const k=nodeKey(p);if(!nodes.has(k)){nodes.set(k,{x:p.x,y:p.y});adj.set(k,[]);}return k;};
  for(const line of roads){
    const len=roadDistances(line).at(-1),box=lineBox(line.points,10),cuts=[{s:0,k:add(line.points[0])},{s:len,k:add(line.points.at(-1))}];
    for(const e of ends){
      if(!inBox(e,box))continue;
      const a=anchorOn(line,e);
      if(a.dist<8&&a.along>4&&a.along<len-4&&!cuts.some(c=>Math.abs(c.s-a.along)<4))cuts.push({s:a.along,k:add(e)});
    }
    cuts.sort((a,b)=>a.s-b.s);splits.set(line,cuts);
    for(let i=0;i<cuts.length-1;i++){
      const a=cuts[i],b=cuts[i+1],w=b.s-a.s;
      if(a.k===b.k)continue;
      adj.get(a.k).push({to:b.k,w,line,s0:a.s,s1:b.s});adj.get(b.k).push({to:a.k,w,line,s0:b.s,s1:a.s});
    }
  }
  svcCache={lines:state.lines,sig,roads,nodes,adj,splits};
  return svcCache;
}
function blockedLines(skip){
  const out=new Map(),roads=serviceRoads();
  for(const site of roadDamage)if(site.severity>=3||site.roadblock){const l=roadForSite(site);if(l)out.set(l,30);}
  for(const w of state.wrecks){if(w===skip)continue;const a=roadAnchor(w,roads);if(a&&a.dist<160)out.set(a.line,Math.max(out.get(a.line)||1,8));}
  return out;
}
function planRoute(from,to,skip){
  const g=serviceGraph();
  if(!g.roads.length)return null;
  const A=roadAnchor(from,g.roads),B=roadAnchor(to,g.roads);
  if(!A||!B||A.dist>1500||B.dist>1500)return null;
  const block=blockedLines(skip),cost=l=>(block.get(l)||1)*(l.kind.category===ACCESS?1.5:1);
  const span=(anchor)=>{const cuts=g.splits.get(anchor.line);let i=0;while(i<cuts.length-2&&cuts[i+1].s<anchor.along)i++;return [cuts[i],cuts[i+1]];};
  const [a0,a1]=span(A),[b0,b1]=span(B);
  const dist=new Map(),prev=new Map(),done=new Set();
  const relax=(k,d,p)=>{if(d<(dist.get(k)??Infinity)){dist.set(k,d);prev.set(k,p);}};
  relax(a0.k,(A.along-a0.s)*cost(A.line),{start:a0.s});
  relax(a1.k,(a1.s-A.along)*cost(A.line),{start:a1.s});
  for(;;){
    let k=null,bd=Infinity;
    for(const [n,d] of dist)if(!done.has(n)&&d<bd){bd=d;k=n;}
    if(k===null)break;
    done.add(k);
    for(const e of g.adj.get(k)||[])if(!done.has(e.to))relax(e.to,bd+e.w*cost(e.line),{from:k,edge:e});
  }
  let best=null;
  for(const [cut,extra] of [[b0,(B.along-b0.s)*cost(B.line)],[b1,(b1.s-B.along)*cost(B.line)]]){const d=(dist.get(cut.k)??Infinity)+extra;if(!best||d<best.d)best={d,cut};}
  const direct=A.line===B.line?Math.abs(A.along-B.along)*cost(A.line):Infinity;
  let pts=[];
  if(A.dist>20)pts.push({x:A.point.x,y:A.point.y});
  if(direct<=(best?.d??Infinity))pts.push(...linePts(A.line,A.along,B.along));
  else if(best&&Number.isFinite(best.d)){
    const chain=[];let k=best.cut.k,start=null;
    while(prev.has(k)){const p=prev.get(k);if(p.edge){chain.unshift(p.edge);k=p.from;}else{start=p.start;break;}}
    pts.push(...linePts(A.line,A.along,start));
    for(const e of chain)pts.push(...linePts(e.line,e.s0,e.s1).slice(1));
    pts.push(...linePts(B.line,best.cut.s,B.along).slice(1));
  }else return null;
  if(B.dist>20)pts.push({x:to.x,y:to.y});
  return pts;
}
// r has x,y and gets path/air/ang. Returns true once r is within `near` of the goal.
V3.driveToward=function(r,goal,dt,speed,near=70){
  if(Math.hypot(r.x-goal.x,r.y-goal.y)<near)return true;
  const now=performance.now(),moved=r.goalAt&&Math.hypot(r.goalAt.x-goal.x,r.goalAt.y-goal.y)>60;
  if(!r.path||(!r.path.length&&!r.air)||moved||now>=(r.replanAt||0)){
    const pts=planRoute(r,goal,r.wreck);
    r.goalAt={x:goal.x,y:goal.y};r.replanAt=now+6000;
    if(pts&&pts.length>1){r.path=pts;r.air=false;}
    else{r.air=true;r.path=[{x:goal.x,y:goal.y}];}
  }
  if(!r.path.length)r.path=[{x:goal.x,y:goal.y}];
  let move=(r.air?Math.max(speed*2.4,520):speed)*dt;
  while(move>0&&r.path.length){
    const t=r.path[0],dx=t.x-r.x,dy=t.y-r.y,len=Math.hypot(dx,dy);
    if(len>.5)r.ang=Math.atan2(dy,dx);
    if(len<=move){r.x=t.x;r.y=t.y;move-=len;r.path.shift();}
    else{r.x+=dx/len*move;r.y+=dy/len*move;move=0;}
  }
  return Math.hypot(r.x-goal.x,r.y-goal.y)<near;
};
// Where a road vehicle is drawn: in the right-hand lane, not on the centre line.
V3.lanePoint=function(r){
  if(r.air||!Number.isFinite(r.ang))return {x:r.x,y:r.y};
  const off=laneWidth()*.5/scale();
  return {x:r.x-Math.sin(r.ang)*off,y:r.y+Math.cos(r.ang)*off};
};
V3.drawHeli=function(p,ang,color){
  const u=lotU(),r=Math.max(5,11*u),now=performance.now();
  circle({x:p.x+r*.8,y:p.y+r*1.1},r*.7,'rgba(10,20,15,.25)');
  ctx.save();ctx.translate(p.x,p.y);ctx.rotate(ang);
  ctx.fillStyle=color;ctx.beginPath();ctx.ellipse(0,0,r*.75,r*.42,0,0,7);ctx.fill();
  ctx.strokeStyle='#1d2224';ctx.lineWidth=Math.max(.8,u);ctx.stroke();
  ctx.fillStyle=color;ctx.fillRect(-r*1.7,-r*.1,r*1.1,r*.2);ctx.fillRect(-r*1.75,-r*.3,r*.15,r*.6);
  ctx.fillStyle='#2b3b48';ctx.beginPath();ctx.ellipse(r*.35,0,r*.28,r*.3,0,0,7);ctx.fill();
  ctx.rotate(now/60);ctx.strokeStyle='#1d2224aa';ctx.lineWidth=Math.max(1,1.4*u);
  ctx.beginPath();ctx.moveTo(-r*1.3,0);ctx.lineTo(r*1.3,0);ctx.moveTo(0,-r*1.3);ctx.lineTo(0,r*1.3);ctx.stroke();
  ctx.restore();
};
V3.drawAccess=function(pts,width){
  for(const side of [-1,1]){
    const edge=pts.map((p,i)=>{const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)],l=distance(a,b)||1,o=side*(width/2-1.6);return {x:p.x-(b.y-a.y)/l*o,y:p.y+(b.x-a.x)/l*o};});
    stroke(edge,'#f08a24',Math.max(1,laneWidth()*.07),[6,5]);
  }
};
/* ---------- Service lots: EMS stations, tow lots, wreck yards and crew depots ---------- */
const LOT_TYPES={
  ems:{name:'EMS station',fill:'#f4f2ec',edge:'#b8202a',fleet:2,per:3,max:4},
  tow:{name:'Tow lot',fill:'#cdc5a9',edge:'#8a6b1f',fleet:2,per:3,max:4},
  yard:{name:'Wreck yard',fill:'#9d8866',edge:'#5b4a35',fleet:0,per:5,max:2},
  crew:{name:'Crew depot',fill:'#eadba8',edge:'#b4690e',fleet:3,per:4,max:3}
};
const LOT_SAME_GAP=6000,LOT_ANY_GAP=900;
const wet=p=>!!state.map&&[0,9].includes(terrainAt(state.map,p));
const lotRoads=()=>state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Bridges'&&l.kind.name!=='Tunnel'&&l.kind.lanes>0&&l.points.length>=2);
function lotTarget(type){
  const t=LOT_TYPES[type],n=state.cities.length;
  return Math.max(0,(n?clamp(Math.ceil(n/t.per),1,t.max):1)-(state.lotOptOut?.[type]||0));
}
function lotBox(){const u=lotU();return {w:58*u,h:36*u};}
// Where the lot is drawn: beside the road edge, on the side chosen when it was placed.
function lotPos(lot){
  const off=(lot.half*laneWidth()+lotBox().h/2+5*lotU())/scale();
  return {x:lot.x+lot.nx*off,y:lot.y+lot.ny*off};
}
function lineBox(pts,pad=0){let a=Infinity,b=Infinity,c=-Infinity,d=-Infinity;for(const p of pts){if(p.x<a)a=p.x;if(p.y<b)b=p.y;if(p.x>c)c=p.x;if(p.y>d)d=p.y;}return {x0:a-pad,y0:b-pad,x1:c+pad,y1:d+pad};}
const inBox=(p,b)=>p.x>=b.x0&&p.x<=b.x1&&p.y>=b.y0&&p.y<=b.y1;
function clearOfRoads(c,gap){
  for(const line of state.lines){
    if(line.kind.category==='Boundaries')continue;
    if(!inBox(c,lineBox(line.points,gap)))continue;
    const pts=line.points;
    for(let i=0;i<pts.length-1;i++)if(project(c,pts[i],pts[i+1]).distance<gap)return false;
  }
  for(const rail of state.rails){
    const pts=rail.points;
    for(let i=0;i<pts.length-1;i++)if(project(c,pts[i],pts[i+1]).distance<gap)return false;
  }
  return true;
}
function placeOneLot(){
  const roads=lotRoads();
  if(!roads.length)return false;
  const need=Object.keys(LOT_TYPES).filter(type=>state.lots.filter(l=>l.type===type).length<lotTarget(type)&&!lotFailed.has(type+'|'+lotSig()));
  for(const type of need){if(placeLotOfType(type,roads))return true;lotFailed.add(type+'|'+lotSig());}
  return false;
}
const lotFailed=new Set();
const lotSig=()=>state.lines.length+':'+state.cities.length+':'+state.lots.length+':'+state.rails.length;
function placeLotOfType(type,roads){
  const centers=state.cities.length?state.cities.slice().sort((a,b)=>b.radius-a.radius).map(c=>({x:c.x,y:c.y,r:c.radius*10})):
    roads.map(l=>{const d=roadDistances(l);return {...roadPose({points:l.points,distances:d,direction:1},d.at(-1)/2).point,r:0};});
  // Serve the biggest place that has no lot of this kind nearby.
  const uncovered=centers.filter(c=>!state.lots.some(l=>l.type===type&&distance(l,c)<LOT_SAME_GAP*.8));
  for(const center of uncovered){
    const cands=[];
    for(const line of roads){
      if(!inBox(center,lineBox(line.points,3300)))continue;
      const d=roadDistances(line),pts=line.points,len=d.at(-1);
      for(let s=150;s<len-150;s+=260){
        const pose=roadPose({points:pts,distances:d,direction:1},s),gap=distance(pose.point,center);
        if(gap<center.r+250||gap>3200)continue;
        for(const side of [1,-1])cands.push({line,pose,side,gap});
      }
    }
    cands.sort((a,b)=>a.gap-b.gap);
    for(const {line,pose,side} of cands.slice(0,160)){
      const nx=-Math.sin(pose.angle)*side,ny=Math.cos(pose.angle)*side;
      const half=line.kind.lanes*laneScale(line.kind)/2;
      const probe={x:pose.point.x+nx*360,y:pose.point.y+ny*360};
      if(probe.x<200||probe.y<200||probe.x>W-200||probe.y>H-200)continue;
      if(state.map&&[0,9].includes(terrainAt(state.map,probe)))continue;
      if(state.lots.some(l=>distance(l,pose.point)<(l.type===type?LOT_SAME_GAP:LOT_ANY_GAP)))continue;
      if(state.facilities.some(f=>distance(f,probe)<500)||state.cities.some(c=>distance(c,probe)<c.radius*10+150))continue;
      if(!clearOfRoads(probe,240))continue;
      const lot={type,x:pose.point.x,y:pose.point.y,nx,ny,half,count:0};
      state.lots.push(lot);
      if(type!=='yard')addAccessRoad(lot,line,probe);
      return true;
    }
  }
  return false;
}
// A gravel service road from the lot to a second road, so crews have a way round when the main road is blocked.
function addAccessRoad(lot,own,probe){
  let best=null;
  for(const line of serviceRoads()){
    if(line===own||!inBox(probe,lineBox(line.points,2600)))continue;
    const a=anchorOn(line,probe),len=distance(a.point,lot);
    if(len<400||len>2600||(best&&len>=best.len))continue;
    let wetPath=false;
    for(let t=.05;t<.96;t+=.05)if(wet({x:lot.x+(a.point.x-lot.x)*t,y:lot.y+(a.point.y-lot.y)*t})){wetPath=true;break;}
    if(!wetPath)best={point:a.point,len};
  }
  if(!best)return;
  const a={x:lot.x,y:lot.y},b={x:best.point.x,y:best.point.y};
  state.lines.push({kind:{category:ACCESS,name:'Gravel access track',lanes:1,rate:9,color:'#9a7b4f',laneScale:1,label:'Gravel access track · 1 lane'},controls:[a,b],points:[a,b]});
  lot.access=true;
}
V3.lotFor=function(type,point){
  let best=null,bd=Infinity;
  for(const lot of state.lots){
    if(lot.type!==type)continue;
    if(LOT_TYPES[type].fleet&&(lot.busy||0)>=LOT_TYPES[type].fleet)continue;
    const d=distance(lot,point);if(d<bd){bd=d;best=lot;}
  }
  return best;
};
V3.yardNear=function(point){
  return state.lots.find(l=>l.type==='yard'&&(distance(l,point)<=260||distance(lotPos(l),point)<=Math.max(260,40*lotU()/scale())))||null;
};
V3.drawLots=function(){
  const u=lotU(),{w,h}=lotBox(),now=performance.now();
  for(const lot of state.lots){
    const spec=LOT_TYPES[lot.type];if(!spec)continue;
    const road=screen(lot),c=screen(lotPos(lot));
    if(c.x<-80||c.y<-80||c.x>view.w+80||c.y>view.h+80)continue;
    const ang=Math.atan2(lot.ny,lot.nx)-Math.PI/2;
    // driveway to the road
    stroke([road,c],'#6d6f6b',Math.max(2,9*u));
    ctx.save();ctx.translate(c.x,c.y);ctx.rotate(ang);
    ctx.fillStyle=spec.fill;ctx.fillRect(-w/2,-h/2,w,h);
    ctx.strokeStyle=spec.edge;ctx.lineWidth=Math.max(1,1.6*u);ctx.setLineDash(lot.type==='yard'||lot.type==='tow'?[3*u,2*u]:[]);
    ctx.strokeRect(-w/2,-h/2,w,h);ctx.setLineDash([]);
    if(u>.45){
      if(lot.type==='ems'){
        ctx.fillStyle='#ffffff';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.42,h-6*u);
        ctx.fillStyle='#d62c2c';ctx.fillRect(-w/2+3*u+w*.21-2*u,-h*.28,4*u,h*.56);ctx.fillRect(-w/2+3*u+w*.21-h*.28,-2*u,h*.56,4*u);
        const free=LOT_TYPES.ems.fleet-(lot.busy||0);
        for(let i=0;i<free;i++){ctx.fillStyle='#f7f7f2';ctx.fillRect(w*.06+i*12*u,-h*.32,9*u,h*.64);ctx.fillStyle='#d62c2c';ctx.fillRect(w*.06+i*12*u,-h*.05,9*u,2*u);}
      }else if(lot.type==='tow'){
        const free=LOT_TYPES.tow.fleet-(lot.busy||0);
        ctx.fillStyle='#7a6a4a';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.3,h-6*u);
        for(let i=0;i<free;i++){ctx.fillStyle='#f0b429';ctx.fillRect(-w*.1+i*14*u,-h*.32,10*u,h*.64);ctx.fillStyle='#333';ctx.fillRect(-w*.1+i*14*u,-h*.32,10*u,3*u);}
      }else if(lot.type==='yard'){
        const piles=Math.min(18,lot.count||0),cols=['#7d4b3a','#4f5b66','#8a8f7a','#5e3c58','#9a6b2e','#3f4d3a'];
        for(let i=0;i<piles;i++){
          const x=-w/2+4*u+(i%6)*(w-8*u)/6,y=-h/2+4*u+Math.floor(i/6)*(h-8*u)/3;
          ctx.save();ctx.translate(x+4*u,y+4*u);ctx.rotate((i*1.7)%1-.5);
          ctx.fillStyle=cols[i%cols.length];ctx.fillRect(-4*u,-2.6*u,8*u,5.2*u);ctx.fillStyle='#00000055';ctx.fillRect(-1*u,-2.6*u,2*u,5.2*u);ctx.restore();
        }
        if(!piles){ctx.fillStyle='#5b4a3588';ctx.fillRect(-w*.3,-h*.15,w*.6,h*.3);}
      }else if(lot.type==='crew'){
        ctx.fillStyle='#8c6a2c';ctx.fillRect(-w/2+3*u,-h/2+3*u,w*.28,h*.45);
        ctx.fillStyle='#f2a516';ctx.fillRect(-w*.05,-h*.3,14*u,9*u);ctx.fillStyle='#3b3b3b';ctx.fillRect(-w*.05+10*u,-h*.3+3*u,10*u,2*u);
        ctx.fillStyle='#e8b923';ctx.fillRect(w*.12,h*.02,12*u,8*u);
        for(let i=0;i<4;i++){ctx.fillStyle='#ff7a1a';ctx.beginPath();ctx.arc(-w*.4+i*6*u,h*.3,1.6*u,0,7);ctx.fill();}
      }
    }
    ctx.restore();
    const busy=lot.busy?` · ${lot.busy} out`:'';
    if(u>.38||lot.type==='yard')mapLabel(spec.name+(lot.type==='yard'&&lot.count?` · ${lot.count}`:busy),{x:c.x,y:c.y+h/2+9},spec.edge);
  }
};
let lotCheckAt=0;
function maintainLots(now){
  if(now<lotCheckAt)return;
  lotCheckAt=now+1500;
  const box=$('service-lots');
  if(box&&!box.checked)return;
  let placed=0;
  while(placed<8&&placeOneLot())placed++;
  if(placed)repaint();
}
/* ---------- Wreck response: EMS and tow trucks leave their lots, tow hauls wrecks to the yard ---------- */
V3.responders=[];V3.responded=new WeakSet();V3.responseSpeed=230;
// Responders and crews are not bulletproof: a blast wrecks them where they stand.
V3.blastServices=function(point,radius){
  const now=performance.now();let hits=0;
  for(const r of V3.responders){
    if(r.phase==='done')continue;
    const p=V3.lanePoint(r);
    if(distance(p,point)>radius*1.1)continue;
    state.wrecks.push({x:p.x,y:p.y,angle:r.ang||0});
    if(r.load)state.wrecks.push({x:p.x-Math.cos(r.ang||0)*60,y:p.y-Math.sin(r.ang||0)*60,angle:r.ang||0});
    if(r.home&&!r.released){r.released=true;r.home.busy=Math.max(0,(r.home.busy||1)-1);}
    if(state.wrecks.includes(r.wreck))V3.responded.delete(r.wreck);
    r.load=null;r.phase='done';r.doneAt=now-3000;r.home=null;hits++;
  }
  const crews=[...roadDamage,...state.facilities].filter(o=>o.crew&&o.crew.point);
  for(const o of crews)if(distance(o.crew.point,point)<=radius*1.1){state.wrecks.push({...o.crew.point,angle:o.crew.route?.ang||0});o.crew=null;hits++;}
  if(hits)status(`${hits} service vehicle${hits===1?' was':'s were'} destroyed in the blast.`);
};
const RESPONDERS={ems:{name:'EMS',fill:'#f4f4f0',mark:'#d62c2c',work:9},tow:{name:'Tow',fill:'#f0b429',mark:'#333333',work:14}};
function removeWreck(wreck){
  const i=state.wrecks.indexOf(wreck);
  if(i<0)return false;
  const drive=state.drive;
  if(drive?.tow===i||claimedLoad(wreck))return false;
  state.wrecks.splice(i,1);
  if(drive&&drive.tow!=null&&drive.tow>i)drive.tow--;
  return true;
}
function playerHasWreck(wreck){const i=state.wrecks.indexOf(wreck);return state.drive?.tow===i&&i>=0||claimedLoad(wreck);}
function respondTo(wreck){
  if(V3.responded.has(wreck))return;
  V3.responded.add(wreck);
  const dist=distancesTo(wreck);
  if(!dist&&!state.lots.length){status('No roads or service lots reach that wreck, so no response was sent.');return;}
  const g=roadGraph();
  const near=dist?[...dist.entries()].filter(([k,d])=>Number.isFinite(d)&&d>1500&&d<9000).map(([k])=>k):[];
  const pool=near.length||!dist?near:[...dist.entries()].filter(([k,d])=>d>0&&Number.isFinite(d)).map(([k])=>k);
  let fromLots=0;
  for(const [kind,type] of [['ems','ems'],['tow','tow']]){
    const lot=V3.lotFor(type,wreck);
    if(lot){
      lot.busy=(lot.busy||0)+1;fromLots++;
      V3.responders.push({kind,wreck,home:lot,x:lot.x,y:lot.y,node:null,path:[],phase:'drive',work:0,ang:0,spec:RESPONDERS[kind]});
    }else if(pool.length){
      const n=g.nodes.get(pool[Math.floor(Math.random()*pool.length)]);
      V3.responders.push({kind,wreck,home:null,x:n.x,y:n.y,node:null,path:[],phase:'drive',work:0,ang:0,spec:RESPONDERS[kind]});
    }
  }
  status(fromLots?'EMS and a tow truck are leaving their lots for the wreck.':'EMS and a tow truck are on the way to the wreck.');
}
function sendHome(r,now){
  r.path=[];r.node=null;
  if(r.home&&state.lots.includes(r.home))r.phase='return';
  else{r.phase='done';r.doneAt=now;}
}
function stepResponders(dt){
  const now=performance.now(),speed=V3.responseSpeed;
  for(const r of V3.responders){
    const gone=!state.wrecks.includes(r.wreck)||playerHasWreck(r.wreck);
    if(r.phase==='drive'){
      if(gone){sendHome(r,now);continue;}
      if(V3.driveToward(r,r.wreck,dt,speed)){r.phase=r.kind==='tow'?'wait':'work';r.work=r.spec.work;}
    }else if(r.phase==='wait'){
      if(gone){sendHome(r,now);continue;}
      // the tow truck hooks up once EMS has finished with the scene
      if(!V3.responders.some(o=>o.kind==='ems'&&o.wreck===r.wreck&&['drive','work'].includes(o.phase)))r.phase='work';
    }else if(r.phase==='work'){
      if(gone){sendHome(r,now);continue;}
      r.work-=dt;
      if(r.work>0)continue;
      if(r.kind==='ems'){sendHome(r,now);continue;}
      if(!removeWreck(r.wreck)){sendHome(r,now);continue;}
      r.load={angle:r.wreck.angle,deck:r.wreck.deck};
      const yard=V3.lotFor('yard',r);
      r.path=[];r.node=null;
      if(yard){r.yard=yard;r.phase='haul';status('Wreck hooked up · the tow truck is hauling it to the wreck yard.');}
      else{r.load=null;status('Wreck cleared. Traffic can move again.');sendHome(r,now);}
    }else if(r.phase==='haul'){
      if(!state.lots.includes(r.yard)){r.load=null;sendHome(r,now);continue;}
      if(V3.driveToward(r,r.yard,dt,speed*.85)){r.yard.count=(r.yard.count||0)+1;r.load=null;sendHome(r,now);}
    }else if(r.phase==='return'){
      if(!state.lots.includes(r.home)){r.phase='done';r.doneAt=now;continue;}
      if(V3.driveToward(r,r.home,dt,speed*.8,40)){r.phase='done';r.doneAt=now-3000;}
    }
    if(r.phase==='done'&&r.home&&!r.released){r.released=true;r.home.busy=Math.max(0,(r.home.busy||1)-1);}
  }
  V3.responders=V3.responders.filter(r=>r.phase!=='done'||now-r.doneAt<3000);
}
V3.drawResponders=function(){
  const u=lotU();
  for(const r of V3.responders){
    if(r.phase==='done'&&r.home)continue;
    const p=screen(V3.lanePoint(r)),sz=Math.max(4,10*u);
    if(p.x<-60||p.y<-60||p.x>view.w+60||p.y>view.h+60)continue;
    if(r.air&&!['work','wait'].includes(r.phase)){
      V3.drawHeli(p,r.ang||0,r.kind==='ems'?'#f4f4f0':'#f0b429');
      if(r.load){ctx.strokeStyle='#333';ctx.beginPath();ctx.moveTo(p.x,p.y);ctx.lineTo(p.x,p.y+14*u);ctx.stroke();ctx.fillStyle='#6e4a3a';ctx.fillRect(p.x-6*u,p.y+14*u,12*u,6*u);}
      if(u>.4)mapLabel(r.kind==='ems'?'Air ambulance':'Heavy-lift helicopter',{x:p.x,y:p.y-sz*2.2},'#203431');
      continue;
    }
    circle({x:p.x+sz*.3,y:p.y+sz*.4},sz*1.1,'rgba(10,20,15,.28)');
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(r.ang||0);
    if(r.load){ctx.fillStyle='#6e4a3a';ctx.fillRect(-sz*2.6,-sz*.45,sz*1.5,sz*.9);ctx.fillStyle='#00000055';ctx.fillRect(-sz*2.2,-sz*.45,sz*.4,sz*.9);}
    ctx.fillStyle=r.spec.fill;ctx.fillRect(-sz,-sz*.5,sz*2,sz);
    ctx.fillStyle=r.spec.mark;ctx.fillRect(-sz,-sz*.5,sz*2,sz*.18);
    if(r.kind==='ems'){ctx.fillStyle='#d62c2c';ctx.fillRect(-sz*.15,-sz*.4,sz*.3,sz*.8);ctx.fillRect(-sz*.4,-sz*.15,sz*.8,sz*.3);}
    if(r.phase!=='return'&&Math.floor(performance.now()/300)%2)circle({x:0,y:-sz*.7},sz*.3,r.kind==='ems'?'#ff2b2b':'#ffb300');
    ctx.restore();
    const word={drive:'en route',wait:'waiting for EMS',work:'working',haul:'to wreck yard',return:'returning'}[r.phase]||'';
    if(u>.4||r.phase==='work')mapLabel(r.spec.name+(word?' · '+word:''),{x:p.x,y:p.y-sz*2},'#203431');
  }
};
setInterval(()=>{
  if(V3.paused)return;
  if(state.wrecks.some(w=>!V3.responded.has(w)))lotCheckAt=0;
  maintainLots(performance.now());
  for(const w of state.wrecks)respondTo(w);
  stepResponders(.033);
},33);
/* ---------- Railways ---------- */
const GAUGES={
  'Standard (1435 mm)':{ratio:1,speed:1,rate:1},
  'Irish (1600 mm)':{ratio:1600/1435,speed:1.00,rate:1.07},
  'Imperial five-foot / Finnish (1524 mm)':{ratio:1524/1435,speed:1.00,rate:1.04},
  'Indian broad (1676 mm)':{ratio:1676/1435,speed:1.00,rate:1.10},
  'Three-foot (914 mm)':{ratio:914/1435,speed:0.79,rate:0.79},
  'Two-foot (610 mm)':{ratio:610/1435,speed:0.66,rate:0.67},
  'Bosnian (760 mm)':{ratio:760/1435,speed:0.72,rate:0.73},
  'Continental narrow (750 mm)':{ratio:750/1435,speed:0.72,rate:0.72},
  'Industrial (600 mm)':{ratio:600/1435,speed:0.66,rate:0.66},
  'Swedish three-foot (891 mm)':{ratio:891/1435,speed:0.78,rate:0.78},
  'Scotch (1372 mm)':{ratio:1372/1435,speed:0.98,rate:0.97},
  'Brunel broad (2140 mm)':{ratio:2140/1435,speed:1.00,rate:1.28},
  'Prototype park (381 mm)':{ratio:381/1435,speed:0.56,rate:0.57},
  'Mine (500 mm)':{ratio:500/1435,speed:0.61,rate:0.62},
  'Mountain (800 mm)':{ratio:800/1435,speed:0.74,rate:0.74},
  'Light railway (900 mm)':{ratio:900/1435,speed:0.78,rate:0.78},
  'Broad (1668 mm)':{ratio:1.16,speed:1,rate:1.12},
  'Russian broad (1520 mm)':{ratio:1.06,speed:1,rate:1.05},
  'Cape (1067 mm)':{ratio:.74,speed:.8,rate:.85},
  'Metre (1000 mm)':{ratio:.7,speed:.75,rate:.8},
  'Narrow (762 mm)':{ratio:.53,speed:.55,rate:.65}
};
const TRACK_NAMES=['Single','Double','Triple','Quadruple'];
const TRACK_DIRS={1:[0],2:[1,-1],3:[1,0,-1],4:[1,1,-1,-1]};
const RAIL_RATE=6,RAIL_GAP=10,ACCEL=26,BRAKE=40,EMERGENCY=75;
const railInfo=new WeakMap();
function railData(rail){
  let c=railInfo.get(rail);
  if(c&&c.n===rail.points.length&&c.map===state.map)return c;
  const d=[0];
  for(let i=1;i<rail.points.length;i++)d.push(d[i-1]+distance(rail.points[i-1],rail.points[i]));
  const water=rail.points.map(p=>!!state.map&&[0,9].includes(terrainAt(state.map,p)));
  c={n:rail.points.length,map:state.map,d,len:d.at(-1),water,box:lineBox(rail.points)};
  railInfo.set(rail,c);return c;
}
function railAt(rail,along){
  const {d,len}=railData(rail),pts=rail.points;
  along=clamp(along,0,len);
  let lo=0,hi=d.length-1;
  while(hi-lo>1){const m=(lo+hi)>>1;if(d[m]<=along)lo=m;else hi=m;}
  const a=pts[lo],b=pts[hi]||a,span=(d[hi]-d[lo])||1,t=clamp((along-d[lo])/span,0,1),ang=Math.atan2(b.y-a.y,b.x-a.x);
  return {x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t,nx:-Math.sin(ang),ny:Math.cos(ang),angle:ang};
}
const width40=r=>Math.max(mm40(r.gauge),mm40(r.extra40)||0)/1435;
const trackSpacingPx=r=>laneWidth()*(.47+.58*width40(r));
const gaugePx=rail=>laneWidth()*.42*(GAUGES[rail.gauge]?.ratio??1);
const railHalfPx=rail=>(rail.tracks*trackSpacingPx(rail)+trackSpacingPx(rail)*.4)/2;
const trackK=(rail,i)=>i-(rail.tracks-1)/2;
const trainHalfPx=()=>Math.max(1.6,laneWidth()*.36);
function railCost(rail){
  const g=GAUGES[rail.gauge]||GAUGES['Standard (1435 mm)'],info=railData(rail);
  const wet=info.water.filter(Boolean).length/Math.max(1,info.water.length);
  return info.len*RAIL_RATE*rail.tracks*g.rate*(1+wet*1.5);
}
V3.railCost=()=>state.rails.reduce((s,r)=>s+railCost(r),0);
let trainStyle='European';
const railBuild={controls:[]};
function sections40(r){
 const gauge=$('end40').value;
 if(!gauge||gauge===r.gauge)return [r];
 const pts=r.points,info=railData(r),along=info.len*Number($('cut40').value)/100;
 if(!along)return [r];
 const pos=railAt(r,along),joint={x:pos.x,y:pos.y};
 const i=info.d.findIndex(n=>n>=along);
 const a=pts.slice(0,i).concat(joint),b=[joint,...pts.slice(info.d[i]===along?i+1:i)];
 return [a,b].map((points,k)=>({points,controls:points.slice(),sampled40:true,tracks:r.tracks,gauge:k?gauge:r.gauge}))
}
function layout40(){
 $('split40').hidden=!$('end40').value||$('end40').value===$('rail-gauge').value;
 $('length40').textContent=$('cut40').value+'% / '+(100-Number($('cut40').value))+'%';repaint()
}
function railChoice(){return {gauge:$('rail-gauge').value,tracks:Number($('rail-tracks').value)};}
function snapRail(p){
  for(const r of state.rails)for(const e of [r.points[0],r.points.at(-1)])if(distance(screen(e),p)<=14)return {x:e.x,y:e.y};
  return world(p);
}
function railPreview(){
  const c=railBuild.controls.slice();
  if(state.hover&&inside(state.hover))c.push(snapRail(state.hover));
  return c.length>=2?{controls:c,points:curve(c),...railChoice()}:null;
}
V3.railClick=function(p){
  if(!inside(p))return;
  const c=railBuild.controls;
  if(c.length>=2&&distance(screen(c.at(-1)),p)<=10){finishRail();return;}
  const pt=snapRail(p);
  if(c.length&&distance(pt,c.at(-1))<1)return;
  c.push(pt);
  $('rail-finish').disabled=c.length<2;
  if(c.length===1)status('Railway started. Click to add points, then click the last point again or press Enter to finish.');
  else{const draft={controls:c.slice(),points:curve(c),...railChoice()};status(`Railway · ${number(railData(draft).len)} px · ${dollars(sections40(draft).reduce((sum,r)=>sum+railCost(r),0))}. Click the last point again or press Enter to finish.`);}
  repaint();
};
function finishRail(){
  const c=railBuild.controls;
  if(c.length<2){status('Click at least two points to lay a railway.');return;}
  const choice=railChoice(),rail={controls:c.slice(),points:curve(c),gauge:choice.gauge,tracks:choice.tracks};
  const sections=sections40(rail),cost=sections.reduce((n,r)=>n+railCost(r),0);
  if(sections.length>1&&sections.some(r=>railData(r).len<25)){status('Make each gauge section at least 25 map pixels long.');return}
  if(!budgetAllows(spending()+cost))return;
  const index=state.rails.length;
  state.rails.push(...sections);railBuild.controls=[];$('rail-finish').disabled=true;
  record('rails',index);state.history.at(-1).count=sections.length;
  refresh40(true);
  if(sections.length>1){
   $('junction40').value=String(junctions40.findIndex(j=>j.a===sections[0]&&j.b===sections[1]));
   $('gear40').value='';refresh40()
  }
  status('Built '+sections.map(r=>r.gauge+' · '+number(Math.round(railData(r).len))+' px').join(' / ')+' · '+dollars(cost)+(sections.length>1?' · Unsafe until you install gauge equipment in Railways.':''));
}
V3.removeRailOrLotAt=function(p){
  const {h}=lotBox();
  const li=state.lots.findIndex(l=>distance(screen(lotPos(l)),p)<=Math.max(12,h*.7));
  if(li>=0){
    const [lot]=state.lots.splice(li,1);
    state.lotOptOut[lot.type]=(state.lotOptOut[lot.type]||0)+1;
    for(const r of V3.responders)if(r.home===lot)r.home=null;
    record('lots',li,lot);state.history.at(-1).removed=true;
    status(`${LOT_TYPES[lot.type].name} removed. No replacement will be placed for it.`);
    return true;
  }
  for(let i=state.rails.length-1;i>=0;i--){
    const pts=state.rails[i].points.map(screen),reach=Math.max(8,railHalfPx(state.rails[i]));
    for(let j=0;j<pts.length-1;j++)if(project(p,pts[j],pts[j+1]).distance<=reach){
      const [rail]=state.rails.splice(i,1);
      railTrains=railTrains.filter(t=>!t.trail.some(s=>s.rail===rail));
      record('rails',i,rail);state.history.at(-1).removed=true;
      status('Railway removed.');
      return true;
    }
  }
  return false;
};
function offsetScreen(pts,off){
  if(!off)return pts;
  const out=[];
  for(let i=0;i<pts.length;i++){
    const a=pts[Math.max(0,i-1)],b=pts[Math.min(pts.length-1,i+1)],dx=b.x-a.x,dy=b.y-a.y,l=Math.hypot(dx,dy)||1;
    out.push({x:pts[i].x-dy/l*off,y:pts[i].y+dx/l*off});
  }
  return out;
}
function railOnScreen(rail){
  const b=railData(rail).box,a=screen({x:b.x0,y:b.y0}),c=screen({x:b.x1,y:b.y1}),m=60;
  return !(c.x<-m||c.y<-m||a.x>view.w+m||a.y>view.h+m);
}
function drawRail(rail,preview=false){
  if(!preview&&!railOnScreen(rail))return;
  const pts=rail.points.map(screen),lw=laneWidth(),sp=trackSpacingPx(rail),gp=gaugePx(rail),n=rail.tracks,bw=n*sp+sp*.4;
  const info=preview?null:railData(rail);
  if(info&&info.water.some(Boolean)){
    // rail bridge deck over water
    let run=[];
    for(let i=0;i<pts.length;i++){
      if(info.water[i])run.push(pts[i]);
      else if(run.length){run.unshift(pts[Math.max(0,i-run.length-1)]);run.push(pts[i]);stroke(run,'#5e646b',bw+6);run=[];}
    }
    if(run.length)stroke(run,'#5e646b',bw+6);
  }
  if(preview)ctx.globalAlpha=.6;
  if(lw<7){
    stroke(pts,'#262626',Math.max(2,(n*1.4+2)*(.42+.58*width40(rail))));
    stroke(pts,'#f3efe4',Math.max(.8,n*1.4*(.42+.58*width40(rail))),[7,7]);
    ctx.globalAlpha=1;return;
  }
  stroke(pts,'#857d69',bw);
  stroke(pts,'#a39b86',bw-2);
  for(let i=0;i<n;i++){
    const c=offsetScreen(pts,trackK(rail,i)*sp);
    stroke(c,'#5a4632',lw*(.29+.55*width40(rail)),[Math.max(1.5,lw*.12),Math.max(2.5,lw*.2)]);
    if(rail.extra40){
      const ex=gaugePx({gauge:rail.extra40});
      for(const o of rail.layout40==='three'?[ex-gp/2]:[-ex/2-gp*.24,ex/2-gp*.24])stroke(offsetScreen(c,o),'#bb7023',Math.max(1,lw*.06))
    }
    for(const s of [-1,1])stroke(offsetScreen(c,s*gp/2),'#4d5257',Math.max(1,lw*.07));
  }
  if(trainStyle==='European'&&!preview){
    // overhead line: masts with a wire over each track
    for(let i=0;i<n;i++)stroke(offsetScreen(pts,trackK(rail,i)*sp),'#2a2a2a66',Math.max(.6,lw*.03));
    let acc=0;
    for(let i=1;i<pts.length;i++){
      const a=pts[i-1],b=pts[i],seg=Math.hypot(b.x-a.x,b.y-a.y);
      acc+=seg;
      if(acc<lw*4)continue;acc=0;
      const nx=-(b.y-a.y)/(seg||1),ny=(b.x-a.x)/(seg||1);
      stroke([{x:b.x-nx*bw/2,y:b.y-ny*bw/2},{x:b.x+nx*bw/2,y:b.y+ny*bw/2}],'#55585c',Math.max(.8,lw*.05));
      circle({x:b.x+nx*(bw/2+1.5),y:b.y+ny*(bw/2+1.5)},Math.max(1,lw*.08),'#55585c');
    }
  }
  ctx.globalAlpha=1;
}
V3.drawRailTracks=function(){
  for(const rail of state.rails)drawRail(rail);
  if(state.mode==='rail'){
    const draft=railPreview();
    if(draft){
 const lines=sections40(draft);
 for(const section of lines)drawRail(section,true);
 if(lines.length>1){
 const p=screen(lines[1].points[0]);circle(p,6,'#b23b23','#fff');
 mapLabel(lines.map(r=>mm40(r.gauge)+' mm · '+Math.round(railData(r).len)+' px').join(' / '),{x:p.x,y:p.y-17},'#942816')
 }
 }
    for(const c of railBuild.controls)circle(screen(c),4,'#ffffff','#262626');
  }
};
/* ---------- Level crossings ---------- */
let railCross=[],crossByLine=new Map(),crossSig='',crossAt=0;
function crossingSignature(){
  let s=state.rails.length+'|';
  for(const r of state.rails)s+=r.points.length+','+Math.round(r.points[0].x)+','+Math.round(r.points.at(-1).y)+';';
  s+='|'+state.lines.length+'|';
  for(const l of state.lines)s+=l.points.length+','+Math.round(l.points[0].x)+','+Math.round(l.points.at(-1).y)+l.kind.category[0]+l.kind.name[0]+';';
  return s;
}
function refreshCrossings(now){
  if(now-crossAt<400)return;
  crossAt=now;
  const sig=crossingSignature();
  if(sig===crossSig)return;
  crossSig=sig;
  const old=railCross,list=[];
  const roads=state.lines.filter(l=>l.kind.category!=='Boundaries'&&l.kind.category!=='Bridges'&&l.kind.name!=='Tunnel'&&l.kind.lanes>0);
  for(const rail of state.rails){
    const rb=railData(rail).box,rd=railData(rail).d,rp=rail.points;
    for(const line of roads){
      const lb=lineBox(line.points);
      if(lb.x0>rb.x1||lb.x1<rb.x0||lb.y0>rb.y1||lb.y1<rb.y0)continue;
      const ld=roadDistances(line),lp=line.points;
      for(let i=0;i<rp.length-1;i++){
        const a=rp[i],b=rp[i+1];
        if(Math.max(a.x,b.x)<lb.x0||Math.min(a.x,b.x)>lb.x1||Math.max(a.y,b.y)<lb.y0||Math.min(a.y,b.y)>lb.y1)continue;
        const dx=b.x-a.x,dy=b.y-a.y;
        for(let j=0;j<lp.length-1;j++){
          const c=lp[j],e=lp[j+1],vx=e.x-c.x,vy=e.y-c.y,cross=dx*vy-dy*vx;
          if(Math.abs(cross)<1e-9)continue;
          const t=((c.x-a.x)*vy-(c.y-a.y)*vx)/cross,u=((c.x-a.x)*dy-(c.y-a.y)*dx)/cross;
          if(t<0||t>1||u<0||u>1)continue;
          const point={x:a.x+dx*t,y:a.y+dy*t};
          if(list.some(k=>k.rail===rail&&k.line===line&&distance(k.point,point)<40))continue;
          const prev=old.find(k=>k.rail===rail&&k.line===line&&distance(k.point,point)<40);
          list.push({rail,line,point,railAlong:rd[i]+t*Math.hypot(dx,dy),roadAlong:ld[j]+u*Math.hypot(vx,vy),
            railAngle:Math.atan2(dy,dx),roadAngle:Math.atan2(vy,vx),active:prev?.active||false,since:prev?.since||0,gate:prev?.gate||0});
        }
      }
    }
  }
  railCross=list;crossByLine=new Map();
  for(const c of list){if(!crossByLine.has(c.line))crossByLine.set(c.line,[]);crossByLine.get(c.line).push(c);}
}
V3.railGap=function(car,now){
  const list=crossByLine.get(car.line);
  if(!list)return Infinity;
  let best=Infinity;
  for(const c of list){
    if(!c.active&&c.gate<.05)continue;
    const ahead=(c.roadAlong-car.position)*car.direction,stop=(railHalfPx(c.rail)+laneWidth()*.9)/scale();
    if(ahead<stop-4||ahead>stop+900)continue;
    // a few reckless drivers try to beat the train when the lights first start
    if(car.reckless&&now-c.since<1400&&ahead<stop+140)continue;
    best=Math.min(best,Math.max(0,ahead-stop));
  }
  return best;
};
V3.drawRailCrossings=function(){
  const now=performance.now(),lw=laneWidth(),u=lw/18,flash=Math.floor(now/450)%2;
  for(const c of railCross){
    const p=screen(c.point);
    if(p.x<-80||p.y<-80||p.x>view.w+80||p.y>view.h+80)continue;
    const roadHalf=c.line.kind.lanes*laneWidth(c.line.kind)/2,railHalf=railHalfPx(c.rail);
    const sinA=Math.abs(Math.sin(c.roadAngle-c.railAngle))||.2;
    const alongRail=roadHalf/sinA+2;
    if(lw<7){circle(p,Math.max(2.5,lw*.6),c.active&&flash?'#ff2b2b':'#f3efe4','#262626');continue;}
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(c.railAngle);
    // the crossing is paved like the road, with only the rails showing through
    ctx.fillStyle='#484f53';ctx.fillRect(-alongRail,-railHalf,alongRail*2,railHalf*2);
    ctx.fillStyle=c.line.kind.color+'33';ctx.fillRect(-alongRail,-railHalf,alongRail*2,railHalf*2);
    ctx.fillStyle='#ffffff14';ctx.fillRect(-alongRail,-railHalf,alongRail*2,Math.max(1,lw*.06));ctx.fillRect(-alongRail,railHalf-Math.max(1,lw*.06),alongRail*2,Math.max(1,lw*.06));
    const sp=trackSpacingPx(c.rail),gp=gaugePx(c.rail);
    for(let i=0;i<c.rail.tracks;i++)for(const s of [-1,1]){
      const y=trackK(c.rail,i)*sp+s*gp/2;
      ctx.fillStyle='#22272a';ctx.fillRect(-alongRail,y-Math.max(.8,lw*.06),alongRail*2,Math.max(1.6,lw*.12));
      ctx.fillStyle='#8d9296';ctx.fillRect(-alongRail,y-Math.max(.4,lw*.03),alongRail*2,Math.max(.8,lw*.06));
    }
    ctx.restore();
    // signals on the right-hand side of each approach
    ctx.save();ctx.translate(p.x,p.y);ctx.rotate(c.roadAngle);
    const railAlongRoad=railHalf/sinA;
    for(const side of [-1,1]){
      const x=-side*(railAlongRoad+7*u),y=side*(roadHalf+6*u);
      if(trainStyle==='American'){
        // gate arm across the approach lanes
        if(c.gate>.02){
          const len=roadHalf*c.gate;
          ctx.strokeStyle='#ffffff';ctx.lineWidth=Math.max(1.5,2.4*u);ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y-side*len);ctx.stroke();
          ctx.strokeStyle='#d62c2c';ctx.setLineDash([3*u,3*u]);ctx.stroke();ctx.setLineDash([]);
        }
        ctx.strokeStyle='#f6f6f2';ctx.lineWidth=Math.max(1.4,2*u);
        ctx.beginPath();ctx.moveTo(x-5*u,y-5*u);ctx.lineTo(x+5*u,y+5*u);ctx.moveTo(x-5*u,y+5*u);ctx.lineTo(x+5*u,y-5*u);ctx.stroke();
        ctx.strokeStyle='#1c1c1c';ctx.lineWidth=Math.max(.6,.8*u);ctx.stroke();
      }else{
        // European half barrier and St Andrew's cross
        if(c.gate>.02){
          const len=roadHalf*.95*c.gate;
          ctx.strokeStyle='#ffffff';ctx.lineWidth=Math.max(1.5,2.4*u);ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x,y-side*len);ctx.stroke();
          ctx.strokeStyle='#d62c2c';ctx.setLineDash([2.4*u,2.4*u]);ctx.stroke();ctx.setLineDash([]);
        }
        for(const [col,wid] of [['#d62c2c',2.2],['#ffffff',.9]]){
          ctx.strokeStyle=col;ctx.lineWidth=Math.max(.8,wid*u);
          ctx.beginPath();ctx.moveTo(x-5*u,y-5*u);ctx.lineTo(x+5*u,y+5*u);ctx.moveTo(x-5*u,y+5*u);ctx.lineTo(x+5*u,y-5*u);ctx.stroke();
        }
      }
      const lit=c.active;
      circle({x:x-side*0,y:y+side*6*u},Math.max(1.2,1.9*u),lit&&flash?'#ff2b2b':'#3a1414','#111');
      circle({x:x,y:y+side*10*u},Math.max(1.2,1.9*u),lit&&!flash?'#ff2b2b':'#3a1414','#111');
      if(lit&&u>.5)circle({x,y:y+side*(flash?6:10)*u},5*u,'#ff2b2b33');
    }
    ctx.restore();
  }
};
/* ---------- Trains ---------- */
let railTrains=[],railSpawnAt=0,railTick=0;
const pick=a=>a[Math.floor(Math.random()*a.length)];
function consist(style,maxLen){
  const cars=[],add=(type,len,color,extra={})=>cars.push({type,len,color,...extra});
  let kind,name,max;
  if(style==='American'){
    kind=pick(['freight','freight','freight','coal','passenger','commuter']);
    if(kind==='freight'||kind==='coal'){
      const livery=pick([['#e06c1f','#1d1d1d','Freight'],['#e8c33a','#4b4f54','Freight'],['#1f4e8c','#f0f0f0','Freight'],['#2d6a3f','#f2c230','Freight'],['#b5242a','#f1f1f1','Freight']]);
      const locos=kind==='coal'?3:2+Math.floor(Math.random()*3);
      for(let i=0;i<locos;i++)add('diesel',220,livery[0],{trim:livery[1],loco:true});
      const n=kind==='coal'?Math.floor(rnd(40,70)):Math.floor(rnd(18,50));
      for(let i=0;i<n;i++){
        if(kind==='coal'){add('hopper',140,'#2b2b2b',{load:'#141414'});continue;}
        const r=Math.random();
        if(r<.25)add('boxcar',170,pick(['#7a3b25','#5d3a2a','#8f4a2b','#3f5a6b','#6b6f2e']));
        else if(r<.42)add('tank',150,pick(['#1f2124','#2a2c2f','#d8d8d4']));
        else if(r<.58)add('hopper',140,pick(['#8a8d8f','#6f7a85','#b4a27a']));
        else if(r<.8)add('stack',190,'#3a3d40',{boxes:[pick(['#c0392b','#1f6fb2','#2e8b57','#d68910','#7d3c98','#5d6d7e']),pick(['#c0392b','#1f6fb2','#2e8b57','#d68910','#7d3c98','#5d6d7e'])]});
        else if(r<.9)add('autorack',260,'#c9cbcf');
        else add('flat',170,'#5b5148',{load:'#c79a5b'});
      }
      name=kind==='coal'?'Coal unit train':'Freight train';max=kind==='coal'?170:rnd(190,235);
    }else if(kind==='passenger'){
      add('diesel',210,'#c9ced3',{trim:'#1c4f9c',loco:true,nose:true});
      for(let i=0,n=Math.floor(rnd(4,10));i<n;i++)add('coach',260,'#c5cacf',{trim:'#1c4f9c',windows:true});
      name='Long-distance passenger';max=340;
    }else{
      add('diesel',200,'#3d4a5a',{trim:'#e2b42b',loco:true});
      for(let i=0,n=Math.floor(rnd(3,7));i<n;i++)add('coach',260,'#b9bfc4',{trim:'#3d4a5a',windows:true,bilevel:true});
      add('coach',260,'#b9bfc4',{trim:'#e2b42b',windows:true,bilevel:true,cab:true});
      name='Commuter train';max=290;
    }
  }else{
    kind=pick(['highspeed','regional','regional','intercity','freight','freight']);
    if(kind==='highspeed'){
      add('power',200,'#f4f4f4',{trim:'#d4252c',loco:true,nose:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(6,13));i<n;i++)add('coach',250,'#f1f1f1',{trim:'#d4252c',windows:true});
      add('power',200,'#f4f4f4',{trim:'#d4252c',loco:true,nose:true,pantograph:true});
      name='High-speed train';max=rnd(480,560);
    }else if(kind==='regional'){
      const [body,trim]=pick([['#d22b2b','#f4f4f4'],['#2f7d3a','#f2d33a'],['#1d5fa8','#f4f4f4'],['#f2c600','#2b2b2b']]);
      const n=Math.floor(rnd(3,7));
      for(let i=0;i<n;i++)add('emu',240,body,{trim,windows:true,nose:i===0||i===n-1,cab:i===n-1,pantograph:i===1});
      name='Regional train';max=rnd(270,320);
    }else if(kind==='intercity'){
      add('electric',190,'#1d4f91',{trim:'#f4f4f4',loco:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(6,11));i<n;i++)add('coach',260,'#f2f2f2',{trim:'#1d4f91',windows:true});
      name='Intercity train';max=rnd(350,400);
    }else{
      add('electric',190,pick(['#c8282e','#1f5fa6','#3b7d3f','#e2a11b']),{trim:'#f4f4f4',loco:true,pantograph:true});
      for(let i=0,n=Math.floor(rnd(10,25));i<n;i++){
        const r=Math.random();
        if(r<.3)add('boxcar',150,pick(['#6b3a2a','#4e5b3a','#7a2f2f']));
        else if(r<.5)add('tank',140,pick(['#2a2c2f','#d8d8d4','#9aa3a8']));
        else if(r<.75)add('stack',180,'#3a3d40',{boxes:[pick(['#c0392b','#1f6fb2','#2e8b57','#d68910']),pick(['#5d6d7e','#7d3c98','#c0392b','#1f6fb2'])],single:true});
        else add('hopper',130,pick(['#7c7f82','#5b4a3c']),{load:'#3d3326'});
      }
      name='Freight train';max=rnd(200,240);
    }
  }
  const total=()=>cars.reduce((s,c)=>s+c.len,0)+RAIL_GAP*(cars.length-1);
  while(total()>maxLen&&cars.length>2){
    const last=cars.length-1,idx=cars[last].loco||cars[last].cab?last-1:last;
    if(cars[idx].loco&&cars.filter(c=>c.loco).length<=1)break;
    cars.splice(idx,1);
  }
  return {name,cars,max,length:total()};
}
function trackFor(rail,dir,near=0){
  const dirs=TRACK_DIRS[rail.tracks]||[0];
  const ok=dirs.map((d,i)=>i).filter(i=>dirs[i]===dir||dirs[i]===0);
  const list=ok.length?ok:dirs.map((d,i)=>i);
  return list.sort((a,b)=>Math.abs(a-near)-Math.abs(b-near))[0];
}
function connections(rail,end){
  const p=end?rail.points.at(-1):rail.points[0],out=[];
  for(const o of state.rails){
    if(o===rail)continue;
    if(distance(o.points[0],p)<25)out.push({rail:o,end:0});
    else if(distance(o.points.at(-1),p)<25)out.push({rail:o,end:1});
  }
  return out;
}
function pushTrail(t){
  const p=railAt(t.rail,t.along),last=t.trail.at(-1);
  t.dist+=last?Math.hypot(p.x-last.x,p.y-last.y):0;
  t.trail.push({x:p.x,y:p.y,nx:p.nx,ny:p.ny,k:t.k,rail:t.rail,along:t.along,dir:t.dir,d:t.dist});
}
// A point on the train's path `s` world units behind the head, shifted onto its track.
function trainPoint(t,s){
  const tr=t.trail,target=t.dist-s;
  let lo=0,hi=tr.length-1;
  if(target<=tr[0].d)hi=0;
  else{while(hi-lo>1){const m=(lo+hi)>>1;if(tr[m].d<=target)lo=m;else hi=m;}}
  const a=tr[lo],b=tr[hi],span=(b.d-a.d)||1,f=clamp((target-a.d)/span,0,1);
  const k=a.k+(b.k-a.k)*f,nx=a.nx+(b.nx-a.nx)*f,ny=a.ny+(b.ny-a.ny)*f,off=k*trackSpacingPx(a.rail||t.rail)/scale();
  return {x:a.x+(b.x-a.x)*f+nx*off,y:a.y+(b.y-a.y)*f+ny*off};
}
function trainSegments(t){
  const segs=[];let s=0;
  for(const car of t.cars){segs.push([trainPoint(t,s),trainPoint(t,s+car.len),car]);s+=car.len+RAIL_GAP;}
  return segs;
}
function railTarget(rail){
  const dens=$('rail-traffic')?.value||'Normal',len=railData(rail).len;
  if(dens==='Off'||len<1200)return 0;
  if(rail.tracks===1||dens==='Light')return 1;
  return dens==='Busy'?rail.tracks*clamp(Math.round(len/6000),1,2):rail.tracks;
}
function spawnTrain(rail){if(closed40(rail))return false;
  const info=railData(rail),len=info.len,dirs=TRACK_DIRS[rail.tracks]||[0];
  const counts=dirs.map((d,i)=>railTrains.filter(t=>t.rail===rail&&t.track===i).length);
  const track=counts.indexOf(Math.min(...counts));
  if(rail.tracks===1&&counts[0]>0)return false;
  const dir=dirs[track]||(Math.random()<.5?1:-1);
  const c=consist(trainStyle,len*.6);
  if(c.length>len*.8)return false;
  const head=dir>0?rnd(c.length+20,len-20):rnd(20,len-c.length-20);
  if(!(head>0&&head<len))return false;
  const t={rail,along:head,dir,track,k:trackK(rail,track),v:c.max*.5,...c,style:trainStyle,trail:[],dist:0,state:'run',hornAt:0,id:Math.random()};
  for(let s=c.length+80;s>0;s-=20){t.along=clamp(head-dir*s,0,len);pushTrail(t);}
  t.along=head;pushTrail(t);
  for(const o of railTrains){
    if(o.track!==track||!o.trail.some(p=>p.rail===rail))continue;
    const a=trainPoint(o,0),b=trainPoint(o,o.length);
    if(t.trail.some(p=>Math.min(distance(p,a),distance(p,b))<900||project(p,a,b).distance<60))return false;
  }
  railTrains.push(t);
  return true;
}
function reverseTrain(t,now){
  const target=t.dist-t.length;
  let idx=0;while(idx<t.trail.length-1&&t.trail[idx+1].d<=target)idx++;
  const kept=t.trail.slice(idx).reverse(),tail=kept[0];
  t.rail=tail.rail;t.along=tail.along;t.dir=-tail.dir;
  t.track=trackFor(t.rail,t.dir,t.track);
  t.trail=[];t.dist=0;
  for(const p of kept){const last=t.trail.at(-1);t.dist+=last?Math.hypot(p.x-last.x,p.y-last.y):0;t.trail.push({...p,dir:-p.dir,d:t.dist});}
  t.cars.reverse();t.state='run';t.v=0;t.blockedSince=null;t.dwellUntil=0;
}
function trainHeading(t){
  const a=trainPoint(t,0),b=trainPoint(t,Math.min(60,t.length));
  const dx=a.x-b.x,dy=a.y-b.y,l=Math.hypot(dx,dy)||1;
  return {head:a,hx:dx/l,hy:dy/l};
}
function obstacleAhead(t){
  const {head,hx,hy}=trainHeading(t),k=scale();
  const look=Math.max(900,t.v*t.v/(2*BRAKE)+500),half=trainHalfPx()/k;
  let best=null;
  const consider=(p,kind,reach)=>{
    const vx=p.x-head.x,vy=p.y-head.y;
    if(Math.abs(vx)>look+200||Math.abs(vy)>look+200)return;
    const along=vx*hx+vy*hy;
    if(along<=0||along>look)return;
    if(Math.abs(-vx*hy+vy*hx)>reach)return;
    if(!best||along<best.dist)best={dist:along,kind,other:null};
  };
  for(const o of railTrains){
    if(o===t)continue;
    const before=best;
    for(const [a,b] of o.segs||trainSegments(o)){consider(a,'train',half*2.2);consider(b,'train',half*2.2);}
    if(best!==before&&best.kind==='train')best.other=o;
  }
  const veh=(7*lotU())/k;
  if(state.drive&&!V3.f)consider(carPose(state.drive).point,'car',half+veh);
  for(const car of traffic)if(car.point&&!car.crash)consider(car.point,'car',half+veh*.8);
  for(const w of state.wrecks)if(!w.deck)consider(w,'car',half+veh);
  return best;
}
function trainHorn(t,now,pattern){
  const gap=pattern==='urgent'?2200:7000;
  if(!V3.soundOn||now-(t.hornAt||0)<gap)return;
  const p=screen(trainPoint(t,0));
  if(p.x<-40||p.y<-40||p.x>view.w+40||p.y>view.h+40)return;
  t.hornAt=now;
  try{
    const c=V3.ac||(V3.ac=new (window.AudioContext||window.webkitAudioContext)());
    if(c.state==='suspended')c.resume();
    const tones=t.style==='American'?[311,370,415,466,554]:[370,466];
    const beats=pattern==='crossing'&&t.style==='American'?[[0,.9],[1.05,.9],[2.1,.35],[2.6,1.2]]:t.style==='American'?[[0,1.1]]:[[0,.45],[.5,.5]];
    beats.forEach(([start,len],i)=>{
      const at=c.currentTime+start,g=c.createGain();
      g.gain.setValueAtTime(0,at);g.gain.linearRampToValueAtTime(.06,at+.05);g.gain.setValueAtTime(.06,at+len-.08);g.gain.linearRampToValueAtTime(0,at+len);
      g.connect(snd.master||c.destination);
      const set=t.style==='American'?tones:[tones[i%2]];
      for(const hz of set){const o=c.createOscillator();o.type='sawtooth';o.frequency.value=hz;o.connect(g);o.start(at);o.stop(at+len);}
    });
  }catch(e){/* audio unavailable */}
}
function stepTrain(t,dt,now){
  if(t.lost40||closed40(t.rail)||now<t.wait40){t.v=0;return}
  if(t.wait40)t.wait40=0;
  const cab=V3.ride40?.train===t?V3.ride40:null;
 if(cab&&t.state==='dwell'){cab.power=0;return}
 if(t.state==='dwell'){if(now>=t.dwellUntil)reverseTrain(t,now);else return;}
  let info=railData(t.rail);
  let target=t.max*(GAUGES[t.rail.gauge]?.speed??1);
  const remain=t.dir>0?info.len-t.along:t.along;
  if(!connections(t.rail,t.dir>0?1:0).length)target=Math.min(target,Math.sqrt(2*BRAKE*Math.max(0,remain-30))+4);
  // obstacle scans are the costly part, so each train looks ahead every third tick
  if(railTick%3===0||!('obs' in t))t.obs=obstacleAhead(t);
  const obs=t.obs;
  let brake=BRAKE;
  if(obs){
    if(obs.kind==='train'){
      target=Math.min(target,Math.sqrt(2*BRAKE*Math.max(0,obs.dist-300)));
      if(t.v<2){
        t.blockedSince??=now;
        // two trains nose to nose on one track: the one that waited longest backs off
        if(now-t.blockedSince>8000&&obs.other){const o=trainHeading(obs.other),me=trainHeading(t);if(o.hx*me.hx+o.hy*me.hy<0){t.state='dwell';t.dwellUntil=now+1500;t.blockedSince=null;}}
      }
    }else{
      target=Math.min(target,Math.sqrt(2*EMERGENCY*Math.max(0,obs.dist-40)));
      brake=EMERGENCY;trainHorn(t,now,'urgent');
    }
  }else t.blockedSince=null;
  if(t.style==='American'){
    for(const c of railCross)if(c.rail===t.rail){
      const ahead=(c.railAlong-t.along)*t.dir;
      if(ahead>0&&ahead<Math.max(500,t.v*5)&&t.hornCross!==c){t.hornCross=c;t.hornAt=0;trainHorn(t,now,'crossing');}
    }
  }
  if(cab){
 const limit=target,load=Math.min(2.4,1+t.length/2200);
 target=Math.min(limit,cab.brake?0:cab.power?t.max*cab.power/8:Math.max(0,t.v-dt*1.75));
 if(cab.brake===2)brake=EMERGENCY;
 t.v=t.v<target?Math.min(target,t.v+ACCEL*dt/load):Math.max(target,t.v-brake*dt);
 for(const other of railTrains)if(other!==t&&!other.lost40&&other.rail===t.rail&&other.track===t.track&&t.v>20&&(other.segs||[]).some(([a,b])=>project(trainPoint(t,0),a,b).distance<13)){
 if(derail40(t,null,'Train collision'))other.lost40=true;return
 }
 }else t.v=t.v<target?Math.min(target,t.v+ACCEL*dt):Math.max(target,t.v-brake*dt);
  const move=t.v*dt;
  t.along+=t.dir*move;
  let guard=0;
  while((t.along>info.len||t.along<0)&&guard++<4){
    const atEnd=t.along>info.len,over=atEnd?t.along-info.len:-t.along,conn=connections(t.rail,atEnd?1:0);
    if(conn.length){
      const next=cab?conn[cab.route%conn.length]:pick(conn),len2=railData(next.rail).len;
      if(cab)cab.route=0;if(!crossing40(t,next,atEnd?1:0,now)){t.along=atEnd?info.len:0;t.v=0;return}
      t.rail=next.rail;t.dir=next.end===0?1:-1;t.along=next.end===0?over:len2-over;
      t.track=trackFor(t.rail,t.dir,t.track);info=railData(t.rail);
    }else{
      t.along=clamp(t.along,0,info.len);t.v=0;t.state='dwell';t.dwellUntil=now+5000;break;
    }
  }
  const kT=trackK(t.rail,t.track);
  t.k+=clamp(kT-t.k,-dt*.6,dt*.6);
  if(move>0)pushTrail(t);
  while(t.trail.length>2&&t.trail[1].d<t.dist-t.length-300)t.trail.shift();
}
function trainHits(t,now){
  if(t.v<6)return;
  const k=scale(),half=trainHalfPx()/k,veh=(7*lotU())/k;
  const segs=t.segs||trainSegments(t);
  const box=lineBox(segs.flatMap(s=>[s[0],s[1]]),half+veh*2);
  const hit=p=>inBox(p,box)&&segs.some(([a,b])=>project(p,a,b).distance<half+veh);
  if(state.drive&&!V3.f&&!vehicleLocked){
    const pose=carPose(state.drive);
    if(pose?.point&&hit(pose.point)){
      leaveWreck(pose.point,pose.angle,`Hit by a ${t.name.toLowerCase()} at ${speedLabel(t.v)}. Your vehicle is wrecked. Choose another vehicle to drive again.`);
      trainHorn(t,now,'urgent');t.v=Math.max(0,t.v*.85);
    }
  }
  for(const car of traffic)if(car.point&&!car.crash&&hit(car.point)){crashTraffic(car);trainHorn(t,now,'urgent');}
}
V3.drawTrains=function(){draw40();
  if(!railTrains.length)return;
  const lw=laneWidth(),u=lw/18,wpx=Math.max(2.6,lw*.72),now=performance.now();
  for(const t of railTrains){
    if(t.wait40>now){const p=screen(trainPoint(t,0));mapLabel('Changing gauge · '+Math.ceil((t.wait40-now)/1000)+'s',{x:p.x,y:p.y-15})}
    const segs=trainSegments(t);
    segs.forEach(([a,b,car],i)=>{
      const pa=screen(a),pb=screen(b);
      if(Math.max(pa.x,pb.x)<-40||Math.max(pa.y,pb.y)<-40||Math.min(pa.x,pb.x)>view.w+40||Math.min(pa.y,pb.y)>view.h+40)return;
      const L=Math.hypot(pa.x-pb.x,pa.y-pb.y);
      ctx.save();ctx.translate((pa.x+pb.x)/2,(pa.y+pb.y)/2);ctx.rotate(Math.atan2(pa.y-pb.y,pa.x-pb.x));
      drawRailcar(car,L,wpx,u,i===0,i===segs.length-1,t.v>1,now);
      ctx.restore();
    });
  }
  if(state.hover){
    for(const t of railTrains){
      const head=screen(trainPoint(t,0));
      if(distance(head,state.hover)<40){mapLabel(`${t.name} · ${t.cars.length} cars · ${speedLabel(t.v)}`,{x:head.x,y:head.y-18},'#203431');break;}
    }
  }
};
function drawRailcar(car,L,w,u,lead,last,moving,now){
  const h=w/2,x0=-L/2;
  ctx.fillStyle='rgba(10,20,15,.25)';ctx.fillRect(x0+1,-h+1.5,L,w);
  if(car.type==='tank'){
    ctx.fillStyle=car.color;ctx.beginPath();ctx.roundRect?ctx.roundRect(x0,-h*.85,L,h*1.7,h*.85):ctx.rect(x0,-h*.85,L,h*1.7);ctx.fill();
    ctx.fillStyle='#ffffff22';ctx.fillRect(x0+2,-h*.5,L-4,h*.3);
  }else if(car.type==='stack'){
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h*.8,L,h*1.6);
    const boxes=car.single?[car.boxes[0]]:car.boxes,bl=(L-3)/boxes.length;
    boxes.forEach((col,i)=>{ctx.fillStyle=col;ctx.fillRect(x0+1.5+i*bl,-h*.95,bl-1,h*1.9);ctx.fillStyle='#00000022';ctx.fillRect(x0+1.5+i*bl,-h*.95,bl-1,h*.25);});
  }else if(car.type==='flat'){
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h*.7,L,h*1.4);
    ctx.fillStyle=car.load;ctx.fillRect(x0+L*.1,-h*.6,L*.8,h*1.2);ctx.fillStyle='#8b6a3e';for(let i=1;i<4;i++)ctx.fillRect(x0+L*.1+i*L*.2,-h*.6,1,h*1.2);
  }else{
    ctx.fillStyle=car.color;ctx.fillRect(x0,-h,L,w);
    ctx.strokeStyle='#1d2224';ctx.lineWidth=Math.max(.5,.7*u);ctx.strokeRect(x0,-h,L,w);
    if(car.type==='hopper'){
      ctx.fillStyle=car.load||'#00000044';
      for(let i=0;i<3;i++)ctx.fillRect(x0+L*(.08+i*.31),-h*.7,L*.25,h*1.4);
    }else if(car.type==='boxcar'||car.type==='autorack'){
      ctx.fillStyle='#00000026';
      const ribs=car.type==='autorack'?10:6;for(let i=1;i<ribs;i++)ctx.fillRect(x0+i*L/ribs,-h,Math.max(.6,.5*u),w);
    }
    if(car.trim){ctx.fillStyle=car.trim;ctx.fillRect(x0,-h*.18,L,h*.36);}
    if(car.windows&&L>16){
      ctx.fillStyle='#2b3b48';const n=Math.max(2,Math.floor(L/(6*Math.max(.5,u))));
      for(let i=0;i<n;i++){const x=x0+L*(i+.3)/n;ctx.fillRect(x,-h*.92,L/n*.5,h*.22);ctx.fillRect(x,h*.7,L/n*.5,h*.22);}
      if(car.bilevel){ctx.fillStyle='#ffffff30';ctx.fillRect(x0+2,-h*.45,L-4,h*.18);}
    }
    if(car.type==='diesel'){
      ctx.fillStyle='#00000030';ctx.fillRect(x0+L*.08,-h*.55,L*.55,h*1.1);
      ctx.fillStyle='#2b2f33';for(let i=0;i<3;i++)circle({x:x0+L*(.2+i*.17),y:0},Math.max(.8,h*.22),'#2b2f33');
      ctx.fillStyle='#22333d';ctx.fillRect(x0+L*.72,-h*.75,L*.14,h*1.5);
    }
    if(car.pantograph&&L>10){
      ctx.strokeStyle='#2a2a2a';ctx.lineWidth=Math.max(.6,.7*u);
      ctx.beginPath();ctx.moveTo(x0+L*.35,-h*.5);ctx.lineTo(x0+L*.45,h*.5);ctx.lineTo(x0+L*.55,-h*.5);ctx.lineTo(x0+L*.65,h*.5);ctx.stroke();
    }
    if(car.nose&&(lead||last)){
      // tapered cab end
      const front=lead?L/2:-L/2,dir=lead?1:-1;
      ctx.fillStyle=car.color;ctx.beginPath();ctx.moveTo(front,-h);ctx.lineTo(front+dir*h*.9,-h*.45);ctx.lineTo(front+dir*h*.9,h*.45);ctx.lineTo(front,h);ctx.closePath();ctx.fill();
      ctx.fillStyle='#1f2a33';ctx.fillRect(front-(lead?h*.5:-h*.1),-h*.6,h*.4,h*1.2);
    }
  }
  if(lead){
    const fx=L/2+(car.nose?h*.9:0);
    circle({x:fx,y:-h*.45},Math.max(.8,1.1*u),moving?'#fff6bb':'#c8c2a0');circle({x:fx,y:h*.45},Math.max(.8,1.1*u),moving?'#fff6bb':'#c8c2a0');
    if(moving&&u>.5){ctx.fillStyle='#fff6bb22';ctx.beginPath();ctx.moveTo(fx,-h*.6);ctx.lineTo(fx+28*u,-h*2.2);ctx.lineTo(fx+28*u,h*2.2);ctx.lineTo(fx,h*.6);ctx.fill();}
  }
  if(last){const bx=-L/2-(car.nose?h*.9:0);circle({x:bx,y:0},Math.max(.8,1*u),'#ff3b2f');}
}
setInterval(()=>{
  if(V3.paused)return;
  const now=performance.now(),dt=.033;
  refreshCrossings(now);
  railTrains=railTrains.filter(t=>t.trail.every(p=>state.rails.includes(p.rail)));
  if(($('rail-traffic')?.value||'Normal')==='Off')railTrains=[];
  if(now>=railSpawnAt&&railTrains.length<30){
    railSpawnAt=now+1200;
    for(const rail of state.rails){
      if(railTrains.filter(t=>t.rail===rail).length<railTarget(rail)&&spawnTrain(rail))break;
    }
  }
  railTick++;
  for(const t of railTrains)t.segs=trainSegments(t);
  for(const t of railTrains)stepTrain(t,dt,now);railTrains=railTrains.filter(t=>!t.lost40);
  for(const t of railTrains)t.segs=trainSegments(t);
  for(const t of railTrains)trainHits(t,now);
  for(const c of railCross){
    let near=false;
    for(const t of railTrains){
      if(t.rail===c.rail){const ahead=(c.railAlong-t.along)*t.dir;if(ahead>=-60&&ahead<Math.max(700,t.v*7)){near=true;break;}}
      const roadHalf=c.line.kind.lanes*laneWidth(c.line.kind)/2/scale()+160;
      const segs=t.segs||trainSegments(t);
      if(segs.some(([a,b])=>project(c.point,a,b).distance<roadHalf)){near=true;break;}
      // a train about to come off a connected line onto this one
      const remain=t.dir>0?railData(t.rail).len-t.along:t.along;
      if(connections(t.rail,t.dir>0?1:0).some(n=>n.rail===c.rail&&(n.end===0?c.railAlong:railData(c.rail).len-c.railAlong)+remain<Math.max(700,t.v*7))){near=true;break;}
    }
    if(near&&!c.active){c.active=true;c.since=now;}
    else if(!near&&c.active)c.active=false;
    const lower=trainStyle==='American'?2500:1500,want=c.active&&now-c.since>lower?1:0;
    c.gate=clamp(c.gate+(want?dt/2.5:-dt/2),0,1);
  }
},33);
/* ---------- Railway controls ---------- */
const RAIL_HELP={
  European:'European trains: electric high-speed, intercity and regional passenger trains, plus shorter freight trains with one electric locomotive. Railways get overhead wires on masts. Level crossings get a red-and-white St Andrew\u2019s cross, alternating red lights and half barriers that drop about 1.5 seconds after the lights start.',
  American:'American trains: diesel freight with two to four locomotives pulling long strings of boxcars, tank cars, hoppers, autoracks and double-stack containers, long coal trains, plus long-distance and commuter passenger trains. No overhead wires. Level crossings get white crossbucks, flashing red lights and gates that drop after about 2.5 seconds, and engineers sound the horn (long, long, short, long) before every crossing.'
};
function setTrainStyle(style){
  trainStyle=style;
  $('rail-eu').setAttribute('aria-pressed',style==='European');
  $('rail-us').setAttribute('aria-pressed',style==='American');
  railTrains=[];
  status(`${style} trains selected. New trains are on their way.`);
  repaint();
}
function showRailHelp(style){
  const box=$('rail-help');
  const same=!box.hidden&&box.dataset.style===style;
  box.hidden=same;box.dataset.style=style;box.textContent=RAIL_HELP[style];
}
const mm40=name=>Number(name?.match(/(\d+) mm/)?.[1]);
const types40={three:'3 rails',four:'4 rails',bogie:'Bogie exchange',change:'Gauge changer'};
const gear40=(rail,end)=>rail.gear40?.[end]||'';
const accepts40=(rail,gauge)=>rail.gauge===gauge||rail.extra40===gauge;
const jobs40=[];
let junctions40=[],last40='',lastPanel40='',seen40='',next40=Date.now()+90000;
const slot40=d=>[d.getFullYear(),d.getMonth()+1,d.getDate(),d.getHours()<12?'AM':'PM'].join('-');
const key40='cedarRail40.slot';
function daily40(d,t){
 const slot=slot40(d);
 if(!t||slot===seen40||jobs40.length||t.state!=='run'||t.v<1)return false;
 try{if(localStorage.getItem(key40)===slot){seen40=slot;return false}}catch{}
 if(!derail40(t,null,'Daily incident',d.getTime()))return false;
 seen40=slot;
 try{localStorage.setItem(key40,slot)}catch{}
 return true
}
function closed40(r){return jobs40.some(j=>j.a===r||j.b===r)}
function derail40(t,b,why,now=Date.now()){
 if(closed40(t.rail)||(b&&closed40(b))||t.lost40)return false;
 const at=railAt(t.rail,t.along);
 const p=b?t.rail.points[t.dir>0?t.rail.points.length-1:0]:trainPoint(t,0);
 jobs40.push({a:t.rail,b,x:p.x,y:p.y,angle:at.angle,why,until:now+45000});
 t.lost40=true;t.v=0;
 status(why+' · Track closed. Recovery crew dispatched.');repaint();return true
}
function clean40(now){
 for(let i=jobs40.length-1;i>=0;i--){
 const j=jobs40[i];
 if(now>=j.until||!state.rails.includes(j.a)||j.b&&!state.rails.includes(j.b)){
 jobs40.splice(i,1);status('Railway cleared. Trains can run again.');repaint()
 }}
}
function phase40(j){const left=Math.max(0,Math.ceil((j.until-Date.now())/1000));return (left>34?'Crew en route':left>14?'Rerailing':'Inspecting')+' · '+left+'s'}
function crossing40(t,next,end,now){
 const a=t.rail,b=next.rail,g=t.wheels40||a.gauge;
 if(closed40(b)){t.v=0;return false}
 if(accepts40(b,g)){t.wheels40=g;return true}
 const mode=gear40(a,end)||gear40(b,next.end);
 if(mode==='bogie'||mode==='change'){
 t.wheels40=b.gauge;t.wait40=now+(mode==='bogie'?8500:3000);t.v=0;
 status(types40[mode]+' · '+mm40(g)+' → '+mm40(b.gauge)+' mm');return true
 }
 derail40(t,b,'Gauge mismatch '+mm40(g)+' → '+mm40(b.gauge)+' mm');return false
}
function pairs40(){
 const out=[];
 for(let i=0;i<state.rails.length;i++){
 const a=state.rails[i];
 for(const e of [0,1])for(const n of connections(a,e)){
 const j=state.rails.indexOf(n.rail);
 if(j<=i||a.gauge===n.rail.gauge)continue;
 const b=n.rail,p=e?a.points.at(-1):a.points[0];
 out.push({a,b,e,f:n.end,p,title:'L'+(i+1)+' ↔ L'+(j+1)+' · '+mm40(a.gauge)+' / '+mm40(b.gauge)+' mm'})
 }}
 return out
}
function safe40(j){
 const {a,b,e,f}=j;
 return gear40(a,e)||gear40(b,f)||(accepts40(a,b.gauge)&&accepts40(b,a.gauge)?'dual':'')
}
function refresh40(force=false){
 const sel=$('junction40');
 const sig=state.rails.map(r=>[r.gauge,r.points[0].x,r.points[0].y,r.points.at(-1).x,r.points.at(-1).y].join(',')).join('|');
 if(force||lastPanel40!==sig||!sel.options.length){
 lastPanel40=sig;lineList40();const old=sel.value;junctions40=pairs40();
 sel.replaceChildren(...junctions40.map((j,i)=>new Option(j.title,i)));
 if(!junctions40.length)sel.add(new Option('No mixed-gauge junctions',''));
 if([...sel.options].some(o=>o.value===old))sel.value=old;
 }
 const j=junctions40[Number(sel.value)],m=$('gear40').value;
 $('apply40').disabled=!j||!m;
 const gap=j?Math.abs(mm40(j.a.gauge)-mm40(j.b.gauge)):0;
 const safety=j&&safe40(j);
 const msg=!j?'Step 1 · Build two lines with different gauges. Snap their ends together.':(safety?'Connected · '+(types40[safety]||types40[j.a.layout40]+' / '+types40[j.b.layout40]):'Unsafe · '+gap+' mm difference. Choose equipment, then install it.')+' '+(m==='three'&&gap<125?'Too close for this game’s shared rail. Try four rails.':'');
 if($('result40').textContent!==msg)$('result40').textContent=msg;
 $('result40').style.color=safety?'#116148':'#93410e';
 const pending=jobs40.map(j=>j.why+' · '+phase40(j)).join(' | ');
 if($('crew40').textContent!==pending)$('crew40').textContent=pending;
 if($('notice40').textContent!==pending)$('notice40').textContent=pending;
 $('notice40').hidden=!pending;
}
function install40(j,m){
 if(!j||!Object.hasOwn(types40,m))return false;
 const {a,b,e,f}=j;
 if(m==='three'||m==='four'){
 if(m==='three'&&Math.abs(mm40(a.gauge)-mm40(b.gauge))<125)return false;
 if(a.extra40&&a.extra40!==b.gauge||b.extra40&&b.extra40!==a.gauge){
 status('A line already carries another gauge. Use an exchange or changer here.');return false
 }
 a.extra40=b.gauge;b.extra40=a.gauge;a.layout40=b.layout40=m;
 for(const [r,i] of [[a,e],[b,f]])if(r.gear40)r.gear40[i]=''
 }else{
 for(const [r,i] of [[a,e],[b,f]]){r.gear40??=['',''];r.gear40[i]=m}
 }
 repaint();return true
}
function plan40(){
 const old=state.rails[Number($('line40').value)];
 if(!old)return null;
 const gauge=$('to40').value,side=Number($('side40').value),parallel=side!==0;
 const tracks=parallel?Number($('rail-tracks').value):old.tracks;
 const gap=Number($('gap40').value);
 const pts=parallel?offsetScreen(old.points,gap*side):old.points;
 const r=parallel?{controls:pts.slice(),points:pts,sampled40:true,tracks,gauge}:{...old,gauge,extra40:undefined,layout40:undefined};
 const cost=railCost(r)-(parallel?0:railCost(old));
 const error=closed40(old)?'Wait for cleanup.':!parallel&&old.gauge===gauge?'Choose another gauge.':
 pts.some(p=>p.x<0||p.x>W||p.y<0||p.y>H)?'Outside map. Try another side or gap.':
 parallel&&state.rails.some(x=>distance(x.points[0],pts[0])<2&&distance(x.points.at(-1),pts.at(-1))<2)?'Track already here. Increase the gap.':'';
 return {r,old,cost,error,parallel}
}
function preview40(){
 const p=plan40();
 $('commit40').disabled=!p||!!p.error;
 $('commit40').textContent=Number($('side40').value)?'Build parallel':'Convert track';
 $('gap40').disabled=!Number($('side40').value);
 $('cost40').textContent=!p?'Build a line first.':p.error||Math.round(railData(p.r).len)+' px · Budget change '+dollars(p.cost)+(p.parallel?' · New independent line':' · Replaces the old rail layout');
 repaint()
}
function commit40(){
 const p=plan40();if(!p||p.error||!budgetAllows(spending()+p.cost))return;
 const i=state.rails.indexOf(p.old);
 if(p.parallel){state.rails.push(p.r);record('rails',state.rails.length-1)}
 else{
 railTrains=railTrains.filter(t=>t.rail!==p.old&&!t.trail.some(x=>x.rail===p.old));
 state.rails[i]=p.r;record('rails',i,p.old)
 }
 crossSig='';refresh40(true);preview40();status('Track updated. Check nearby junctions before running trains.')
}
function lineList40(){
 const sel=$('line40'),i=sel.value;
 sel.replaceChildren(...state.rails.map((r,k)=>new Option('L'+(k+1)+' · '+r.gauge+' · '+Math.round(railData(r).len)+' px',k)));
 if(i&&state.rails[+i])sel.value=i;
 preview40()
}
function wireLine40(){
 $('to40').replaceChildren(...Object.keys(GAUGES).map(g=>new Option(g,g)));
 for(const id of ['to40','line40','side40','gap40','rail-tracks'])$(id).addEventListener('change',preview40);
 $('commit40').onclick=commit40;
 $('edit40').ontoggle=preview40
}
const hulls40=['Kayak','Canoe','Rowboat','Dinghy','Jet ski','Inflatable','Runabout','Speedboat','Fishing skiff','Bass boat','Cabin cruiser','Sailboat','Catamaran','Ferry','Tugboat','Pilot boat','Rescue boat','Patrol boat','Yacht','Trawler','River barge','Container ship','Tanker','Cruise ship','Ocean liner'];
const wet40=p=>p.x>=0&&p.y>=0&&p.x<W&&p.y<H&&[0,9].includes(terrainAt(state.map,p));
const pigment40=h=>'hsl('+Math.round(h*1.8)+' 66% 53%)';
function waterSpot40(center){
 if(wet40(center))return center;
 let near,dist=Infinity;
 for(let j=0;j<ROWS;j++)for(let i=0;i<COLS;i++){
 const p={x:(i+.5)*CELL,y:(j+.5)*CELL},k=(p.x-center.x)**2+(p.y-center.y)**2;
 if(k<dist&&wet40(p)){near=p;dist=k}
 }
 for(const stream of state.map?.rivers||[])for(const p of stream.points)if(wet40(p)&&distance(p,center)**2<dist){near=p;dist=distance(p,center)**2}
 return near
}
function vessel40(id,p,a){
 const size=7+id*.52;
 return {id,rounds40:[14,20,20],free:{point:{...p},angle:a},size,speed:0,max:[45,52,48,87,245,120,190,295,100,165,153,92,118,115,72,146,215,223,175,86,62,92,75,104,125,195,172,155,148,122,96][id],hp:100,paint:pigment40(id*7),trim:'#fff5da'}
}
function exit40(msg){
 if(!V3.ride40)return;
 const r=V3.ride40;V3.ride40=null;$('deck40').hidden=true;
 $('ride40').hidden=true;document.body.classList.remove('riding40');window.focus39?.(false);$('focusGame').hidden=true;
 window.cedarView?.reset();Object.assign(view,{zoom:r.view.zoom,x:r.view.x,y:r.view.y});boundView();
 if(msg)status(msg);repaint()
}
function enter40(r){
 stopDrive();V3.stopFlight();document.querySelectorAll('details.tool-menu[open]').forEach(e=>e.open=false);
 if(document.body.classList.contains('wide39'))$('expand39').click();
 for(const b of $('deck40').querySelectorAll('[data-gun]'))b.setAttribute('aria-pressed','false');
 r.view={zoom:view.zoom,x:view.x,y:view.y};r.power=0;r.brake=0;r.turn=0;r.route=0;r.last=performance.now();r.npcs??=[];
 V3.ride40=r;$('ride40').hidden=false;document.body.classList.add('riding40');
 for(const el of $('ride40').querySelectorAll('[data-sea]'))el.hidden=!!r.train;
 for(const el of $('ride40').querySelectorAll('[data-rail]'))el.hidden=!r.train;
 window.focus39?.(true);view.zoom=24;canvas.focus({preventScroll:true});tickRide40()
}
function board40(){
 const rail=state.rails[+$('line40').value];
 if(!rail||railData(rail).len<1200||closed40(rail)||$('rail-traffic').value==='Off'){
 $('cost40').textContent='Choose an open line at least 1,200 px long and enable trains.';return
 }
 let train=railTrains.find(t=>t.rail===rail&&!t.lost40);
 if(!train&&spawnTrain(rail))train=railTrains.at(-1);
 if(!train){$('cost40').textContent='No train fits. Try a longer line.';return}
 enter40({train,free:{point:trainPoint(train,0),angle:0},speed:train.v})
}
function launch40(){
 const p=waterSpot40(world({x:view.w/2,y:view.h/2}));
 if(!p){$('harborMsg40').textContent='Paint water or open Cedar Crossing first.';return}
 let a=0,best=-1;
 for(let k=0;k<16;k++){
 let s=0;while(s<1200&&wet40(advance40(p,k*Math.PI/8,s)))s+=20;
 if(s>best){best=s;a=k*Math.PI/8}
 }
 const r=vessel40(+$('ship40').value,p,a);r.paint=pigment40(+$('paint40').value);r.trim=pigment40(+$('trim40').value);r.home={...p};r.npcs=[];
 for(let k=0;k<16;k++){
 const pos=advance40(p,a+(k%2?.07:-.07),210+k*175);
 if(wet40(pos)){const n=vessel40((k*5+3)%25,pos,a+(k%2?Math.PI:0));n.speed=20+3*k;r.npcs.push(n)}
 }
 enter40(r)
}
function advance40(p,a,d){return {x:p.x+Math.cos(a)*d,y:p.y+Math.sin(a)*d}}
function pursuit40(r){
 if(r.guard)return;
 const p=r.free.point;
 let q=r.home;
 for(let j=0;j<12;j++){const v=advance40(p,r.free.angle+Math.PI+j*.52,410);if(wet40(v)){q=v;break}}
 r.guard=vessel40(17,q,0);r.guard.paint='#fafafa';r.guard.trim='#ef542a';r.guard.guard=true;r.npcs.push(r.guard)
}
function damage40(r,amount,msg,now){
 if(r.split||now<r.grace)return;
 r.hp=Math.max(0,r.hp-amount);r.speed=0;r.grace=now+1700;r.msg=msg;r.msgAt=now+3500;
 if(!r.hp){r.split=true;r.flood=0;r.power=0}
}
function survival40(r,dt,now){
 if(r.dead)return true;
 if(r.split&&!r.swim){
 r.flood=Math.min(100,(r.flood||0)+dt*12.5);
 if(r.flood>=100){
 r.swim=true;r.wreck={...r.free.point};r.timeLeft=60;r.speed=0;r.power=4;r.turn=0;r.shark=advance40(r.free.point,r.free.angle+Math.PI,320);
 if(!wet40(r.shark))r.shark={...r.home};
 if(distance(r.shark,r.free.point)<120){
 r.shark=null;for(let i=0;i<16;i++){const p=advance40(r.free.point,i*Math.PI/8,270);if(wet40(p)){r.shark=p;break}}
 }
 r.npcs=r.npcs.filter(n=>!n.guard);r.guard=null
 }
 return true
 }
 if(!r.swim)return false;
 r.timeLeft-=dt;
 const f=r.free;f.angle+=r.turn*dt*2.4;r.speed=r.power*2.75;
 const to=advance40(f.point,f.angle,r.speed*dt);
 const rescued=!wet40(to)||r.sos&&r.timeLeft<=r.sos-15||r.npcs.some(n=>distance(n.free.point,to)<19);
 if(rescued){
 r.swim=false;r.split=false;r.flood=0;r.hp=100;r.sos=null;r.shark=null;r.speed=0;r.power=0;r.turn=0;
 r.free.point={...r.home};r.msg='Rescued · Back at launch';r.msgAt=now+5000;r.grace=now+5000;return true
 }
 f.point=to;
 if(r.shark){
 const angle=Math.atan2(to.y-r.shark.y,to.x-r.shark.x),p=advance40(r.shark,angle,dt*10);
 if(wet40(p))r.shark=p
 }
 if(r.timeLeft<=0||r.shark&&distance(to,r.shark)<8){
 r.dead=r.timeLeft<=0?'No rescue in time':'Caught by a shark';r.speed=0;r.power=0
 }
 return true
}
function rideText40(r){
 if(r.dead)return 'Game over · '+r.dead+' · Exit to restart';
 if(r.swim)return 'Swim to shore · '+Math.ceil(r.timeLeft)+'s'+(r.shark?' · Shark '+Math.round(distance(r.shark,r.free.point)*METERS_PER_MAP_PIXEL)+' m':'')+(r.sos?' · Rescue '+Math.ceil(15-r.sos+r.timeLeft)+'s':' · SOS for help');
 if(r.split)return 'Hull split · Flooding '+Math.round(r.flood||0)+'% · Prepare to swim';
 return ''
}
function craft40(k,n){
 const [kind,op]=k.split('.');let r=V3.ride40;
 if(op==='launch'){
 $('ship40').value=String(n-1);launch40();
 if(!V3.ride40||V3.ride40.train)throw Error('Choose a map with water.');return
 }
 if(op==='board'){
 refresh40(true);$('line40').value=String(n-1);
 if(!$('line40').value)throw Error('Choose an existing railway line.');
 board40();if(!V3.ride40?.train)throw Error($('cost40').textContent);return
 }
 if(!r||!!r.train!==(kind==='train'))throw Error('Start the matching ride first.');
 if(op==='power'){r.power=n;r.brake=0}
 else if(op==='turn'){r.free.angle+=n*Math.PI/180;r.turn=0}
 else if(op==='route')r.route=n-1;
 else if(op==='sos')command40('sos');
 else if(op==='exit')exit40();
 else if(op==='paint')r.paint=pigment40(n);
 else if(op==='trim')r.trim=pigment40(n);
 else command40(({horn:'h',brake:'b',emergency:' ',reverse:'r'})[op])
}
V3.craft40=craft40;
function ocean40(r,dt,now){
 if(survival40(r,dt,now))return;
 const f=r.free,p=f.point;
 f.angle+=r.turn*dt*(1.32-r.id*.032)*(.4+Math.abs(r.speed)/r.max);
 const target=r.brake?0:r.power*r.max/8;
 r.speed+=(target-r.speed)*Math.min(1,dt*(r.brake?2:.88-r.id*.021));
 const q=advance40(p,f.angle,r.speed*dt);
 if(!wet40(q)){
 const hit=Math.abs(r.speed);r.power=0;r.speed=0;
 damage40(r,Math.max(8,Math.round(hit*.52)),'Aground · Turn or reverse',now)
 }else f.point=q;
 if(r.speed>222)pursuit40(r);
 for(const n of r.npcs){
 const u=n.free;
 if(n.disabled40)continue;if(n.guard){u.angle=Math.atan2(q.y-u.point.y,q.x-u.point.x);n.speed=246}
 const v=advance40(u.point,u.angle,n.speed*dt);
 if(wet40(v))u.point=v;else u.angle+=Math.PI*.82;
 if(distance(u.point,f.point)<(n.size+r.size)*2.1&&!(now<r.grace)){
 if(n.guard){r.power=0;r.speed=0;r.msg='Coast Guard · Stopped for inspection';r.msgAt=now+5000;r.grace=now+5000;r.guard=null;r.npcs=r.npcs.filter(x=>x!==n);break}
 const impact=Math.abs(r.speed)+n.speed;
 damage40(r,Math.round(22+impact*.47),'Boat collision',now);n.free.angle+=Math.PI;r.power=0;pursuit40(r);break
 }}
 for(const t of railTrains){
 if(t.lost40||closed40(t.rail))continue;
 if((t.segs||trainSegments(t)).some(([a,b])=>project(f.point,a,b).distance<r.size+9)){
 damage40(r,100,'Train collision',now);derail40(t,null,'Harbor collision');break
 }}
}
function tickRide40(){
 const r=V3.ride40;if(!r||V3.paused)return;
 const now=performance.now(),dt=clamp((now-r.last)/1000,0,.08);r.last=now;
 let msg='';
 if(r.train){
 const t=r.train;if(!railTrains.includes(t)||t.lost40){exit40(t.lost40?'Derailed · recovery crew dispatched':'Train no longer in service');return}
 const h=trainHeading(t);r.free.point=h.head;r.free.angle=Math.atan2(h.hy,h.hx);r.speed=t.v;
 const routes=connections(t.rail,t.dir>0?1:0),next=routes[r.route%routes.length],remaining=t.dir>0?railData(t.rail).len-t.along:t.along;
 msg='L'+(state.rails.indexOf(t.rail)+1)+' · '+mm40(t.wheels40||t.rail.gauge)+' mm · '+Math.round(remaining*METERS_PER_MAP_PIXEL)+' m to '+(next?'L'+(state.rails.indexOf(next.rail)+1)+(accepts40(next.rail,t.wheels40||t.rail.gauge)||gear40(t.rail,t.dir>0?1:0)||gear40(next.rail,next.end)?'':' ⚠ gauge'):'terminal')+' · Stop in '+Math.ceil(t.v*t.v/(2*BRAKE)*METERS_PER_MAP_PIXEL)+' m';
 if(t.wait40>now)msg='Gauge change · '+Math.ceil((t.wait40-now)/1000)+'s';
 if(closed40(t.rail))msg='Line closed for recovery'
 }else{
 ocean40(r,dt,now);stepDeck40(r,dt,now);
 msg=rideText40(r)||'Hull '+r.hp+'%'+(r.guard?' · Coast Guard pursuing':'')+(now<r.msgAt?' · '+r.msg:'')
 }
 const p=r.free.point;view.x=view.w/2-p.x*scale();view.y=view.h/2-p.y*scale();
 $('rideMsg40').textContent=Math.round(r.speed*METERS_PER_MAP_PIXEL*3.6)+' km/h · '+(r.brake?'Brake '+r.brake:'Power '+r.power)+' · '+msg;
 repaint()
}
function command40(key){
 const r=V3.ride40;if(!r)return;
 if(key==='exit'||key==='escape'){exit40();return}
 if(r.dead)return;
 if(key==='sos'&&r.swim&&!r.sos){r.sos=r.timeLeft;return}
 if(key==='w'||key==='s'){r.brake=0;r.power=clamp(r.power+(key==='w'?1:-1),r.train?0:-3,8)}
 if(key===' '||key==='b'){r.power=0;r.brake=key===' '?2:1}
 if(key==='a'||key==='d')r.turn=key==='a'?-1:1;
 if(r.train){
 if(key==='j')r.route++;
 if(key==='r'&&r.train.v<.5&&!closed40(r.train.rail)&&!(r.train.wait40>performance.now())){reverseTrain(r.train,performance.now());r.power=0;r.route=0}
 if(key==='h'){r.train.hornAt=-Infinity;trainHorn(r.train,performance.now(),'urgent')}
 }
}
const fleet40=['Patrol cutter','Corvette','Frigate','Destroyer','Cruiser','Battleship'];
hulls40.push(...fleet40);
const deck40=['Bow cannon','Port turret','Starboard turret'];
function deckShot40(r,owner,index,now){
 if(!r||r.dead||r.split||!Number.isInteger(index)||index<0||index>2||owner.id===undefined||peaceful()||now<(owner.cold40||0))return false;
 if((owner===r?r.id:owner.ship40)<25)return false;
 owner.rounds40??=[14,20,20];
 if(owner.rounds40[index]<=0)return false;
 owner.rounds40[index]--;owner.cold40=now+(index?650:1400);
 const a=owner.free.angle+[0,-Math.PI/2,Math.PI/2][index];
 r.shells40??=[];r.shells40.push({p:{...owner.free.point},a,left:index?690:1100,heavy:index===0});
 pursuit40(r);return true
}
function stepDeck40(r,dt,now){
 for(const s of r.shells40||[]){
 const q=advance40(s.p,s.a,dt*780);
 s.left-=dt*780;
 const target=r.npcs.find(n=>!n.guard&&!n.disabled40&&project(n.free.point,s.p,q).distance<2*n.size+6);
 if(target){
 target.hp-=s.heavy?65:32;s.left=0;
 if(target.hp<=0){target.disabled40=now+12000;target.split=true;target.speed=0}
 }
 s.p=q;if(!wet40(q))s.left=0
 }
 r.shells40=(r.shells40||[]).filter(s=>s.left>0);
 r.npcs=r.npcs.filter(n=>!n.disabled40||n.disabled40>now);
 const armed=r.id>=25&&!r.split;
 $('deck40').hidden=!armed;
 if(armed){
 const i=r.selected40;
 $('fire40').disabled=i==null||peaceful()||!r.rounds40[i]||now<r.cold40;
 $('fire40').textContent=peaceful()?'Peaceful mode':i==null?'Select a gun':('Fire · '+r.rounds40[i])
 }
}
function guestBoat40(g,r){
 for(const key of g.keys){
 if(typeof key!=='string')continue;
 if(/^boat\d{1,2}$/.test(key))g.ship40=clamp(+key.slice(4),0,hulls40.length-1)
 }
 if(g.ship40==null)g.ship40=7;
 const ar=[...g.keys].find(k=>typeof k==='string'&&/^deck[0-2]$/.test(k));
 if(ar&&g.keys.has('trigger')&&!g.fired40)deckShot40(r,g,+ar.slice(4),performance.now());
 g.fired40=g.keys.has('trigger')
}
V3.guestBoat40=guestBoat40;
function wireDeck40(){
 for(const b of $('deck40').querySelectorAll('[data-gun]'))b.onclick=()=>{
 const r=V3.ride40;if(!r||r.train||r.id<25)return;
 r.selected40=+b.dataset.gun;
 for(const o of $('deck40').querySelectorAll('[data-gun]'))o.setAttribute('aria-pressed',String(o===b));
 canvas.focus({preventScroll:true})
 };
 $('fire40').onclick=()=>{const r=V3.ride40;if(r)deckShot40(r,r,r.selected40,performance.now())}
}
function wireRide40(){wireDeck40();
 $('ship40').replaceChildren(...hulls40.map((h,i)=>new Option(h,i)));
 $('ship40').value='7';$('sail40').onclick=launch40;$('board40').onclick=board40;
 for(const b of $('ride40').querySelectorAll('[data-action]')){
 const key=b.dataset.action;
 if(['a','d'].includes(key)){
 b.onpointerdown=e=>{b.setPointerCapture(e.pointerId);command40(key)};
 b.onlostpointercapture=()=>{if(V3.ride40)V3.ride40.turn=0}
 }else b.onclick=()=>command40(key)
 }
 window.addEventListener('keydown',e=>{if(V3.ride40&&!V3.ride40.train&&e.key.toLowerCase()==='f'&&!e.repeat&&!['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)){$('fire40').click();return}
 if(!V3.ride40||e.ctrlKey||e.metaKey||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
 const k=e.key.toLowerCase();if(!['w','s','a','d','b',' ','h','r','j','escape'].includes(k))return;e.preventDefault();e.stopImmediatePropagation();if(!e.repeat)command40(k)
 },true);
 window.addEventListener('keyup',e=>{if(V3.ride40&&['a','d'].includes(e.key.toLowerCase()))V3.ride40.turn=0},true);
 window.addEventListener('blur',()=>{if(V3.ride40)V3.ride40.turn=0});
 setInterval(tickRide40,33)
}
V3.segments40=()=>railTrains.filter(t=>!t.lost40).map(t=>[t,t.segs||trainSegments(t)]);
state.markers40=[];
const marks40={
 Water:['Red nun buoy','Green can buoy','Red stick','Green stick','Channel post','Dayboard','Mooring buoy','Safe water','Isolated danger','North cardinal','East cardinal','South cardinal','West cardinal','Special mark','No wake','Swim area','Keep out','Rock','Shoal','Anchorage','Marina','Dock','Depth','Channel','Speed buoy','Light beacon'],
 Road:['STOP','Yield','Speed limit','Route','Milepost','One way','No entry','Rail crossing','School','Road works','Sharp curve','Exit','Bridge','Detour','Hospital','Parking','Fuel','Weight limit','Height limit','Merge','Slippery','Dead end','Pedestrian','Keep right','Keep left','Custom'],
 Rail:['Signal stop','Signal clear','Caution','Whistle','Slow','Line speed','Station','Platform','Distance','Switch','Gauge change','Crossing','End of track','Tunnel','Bridge board']
};
let placing40='';
function markKind40(){
 const k=$('group40').value;
 $('kind40').replaceChildren(...marks40[k].map(x=>new Option(x,x)))
}
function marker40(m,p,z){
 const n=m.kind,water=m.group==='Water',c=/Green|clear|Marina|Exit/.test(n)?'#087853':/Red|STOP|stop|No entry|Yield|Keep out/.test(n)?'#c6362b':/cardinal|Special|Slow|Caution|curve|Rock|Shoal/.test(n)?'#ecaa25':water?'#137da0':m.group==='Rail'?'#374451':'#20578a';
 ctx.save();ctx.translate(p.x,p.y);ctx.scale(z,z);ctx.strokeStyle='#fff';ctx.lineWidth=1.3;ctx.fillStyle=c;
 ctx.fillRect(-1.3,-12,2.6,14);
 if(water){ctx.fillRect(-8,-2,16,3);ctx.fillStyle=c}
 ctx.beginPath();
 if(/stick|post/.test(n))ctx.rect(-3,-26,6,24);
 else if(/nun|Yield/.test(n)){ctx.moveTo(0,-29);ctx.lineTo(11,-6);ctx.lineTo(-11,-6);ctx.closePath()}
 else if(/can buoy|Dayboard|Route|Station|Channel/.test(n))ctx.rect(-10,-25,20,20);
 else if(n==='STOP'){for(let i=0;i<8;i++){const a=Math.PI*(i+.5)/4;ctx.lineTo(12*Math.cos(a),-16+12*Math.sin(a))}ctx.closePath()}
 else ctx.arc(0,-15,10,0,Math.PI*2);
 ctx.fill();ctx.stroke();ctx.font='bold 10px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='white';
 ctx.fillText(m.num,0,-13,17);ctx.font='bold 11px system-ui';
 const label=n+(m.label?' · '+m.label:'');
 ctx.fillStyle='#092434e8';ctx.fillRect(-Math.min(82,ctx.measureText(label).width/2+4),-45,Math.min(164,ctx.measureText(label).width+8),15);ctx.fillStyle='#fff';ctx.fillText(label,0,-37,157);ctx.restore()
}
function wireMarks40(){
 for(const pop of document.querySelectorAll('.tool-popup.port40,.rail-popup')){
 const menu=pop.closest('details');
 const align=()=>{if(!menu.open)return;const b=menu.querySelector('summary').getBoundingClientRect();
 pop.style.setProperty('--portX',Math.max(5,Math.min(b.x,innerWidth-359))+'px');
 pop.style.setProperty('--portY',Math.max(5,Math.min(b.bottom+4,innerHeight*.33))+'px')};
 menu.addEventListener('toggle',align);window.addEventListener('resize',align)
 }
 for(const k of Object.keys(marks40))$('group40').add(new Option(k,k));
 $('group40').onchange=markKind40;markKind40();
 for(const key of ['Place','Remove'])$('mark'+key).onclick=()=>{
 placing40=key;$('group40').closest('details').open=false;status(key+' a marker on the map. Esc cancels.')
 };
 canvas.addEventListener('pointerdown',e=>{
 if(V3.ride40){e.preventDefault();e.stopImmediatePropagation();return}
 if(!placing40)return;
 e.preventDefault();e.stopImmediatePropagation();
 const p=pointer(e);if(!inside(p))return;
 const at=world(p);
 if(placing40==='Remove'){
 const i=state.markers40.findIndex(m=>distance(screen(m),p)<30);
 if(i<0){status('Click closer to the sign post.');return}
 const previous=state.markers40.splice(i,1)[0];state.history.push({collection:'markers40',index:i,removed:true,previous});repaint()
 }else{
 const group=$('group40').value,kind=$('kind40').value;
 if(group==='Water'&&!wet40(at)){status('Choose water for this marker. Esc cancels.');return}
 const num=String(clamp(Math.trunc(Number($('num40').value)||0),0,9999));
 state.markers40.push({...at,group,kind,num,label:$('name40').value.trim().slice(0,24)});record('markers40',state.markers40.length-1);
 if($('auto40').checked)$('num40').value=Math.min(9999,+num+1)
 }
 status('Marker updated.');placing40=''
 },true);
 window.addEventListener('keydown',e=>{if(e.key==='Escape')placing40=''},true)
}
V3.wet40=wet40;V3.marker40=marker40;V3.exit40=exit40;
function wire40(){wireLine40();wireRide40();wireMarks40();
 const sel=$('junction40');
 sel.onchange=()=>{refresh40();repaint()};
 $('gear40').onchange=()=>refresh40();
 $('apply40').onclick=()=>{
 const j=junctions40[Number(sel.value)],m=$('gear40').value;
 if(!j||!state.rails.includes(j.a)||!state.rails.includes(j.b)){refresh40(true);return}
 if(install40(j,m)){
 $('lesson40').textContent=types40[m]+' installed. Check the green junction marker. A train keeps its wheel gauge on dual track. Check the next exit too.';
 status('Installed '+types40[m]+' at '+j.title)
 }else $('lesson40').textContent='That layout does not fit. Try four rails for a close pair, or a bogie exchange if either line already carries a different second gauge.';
 refresh40(true)
 };
 $('rail40').closest('.tool-menu').addEventListener('toggle',()=>{refresh40(true);repaint()});
 refresh40(true)
}
function draw40(){
 for(const m of state.markers40)marker40(m,screen(m),.85);
 if($('edit40').open&&$('rail40').closest('.tool-menu').open){
 const p=plan40();if(p){stroke(p.old.points.map(screen),'#0e687ca0',7);stroke(p.r.points.map(screen),p.error?'#ee5945':'#ecaa32',4,[8,5])}}
 const r=V3.ride40;
 if(r&&!r.train)for(const s of r.shells40||[])circle(screen(s.p),4,'#ff8a12','#fff');
 if(r&&!r.train)for(const n of [r,...r.npcs]){
 if(n.swim){circle(screen(n.free.point),5,'#f88132','#fff');if(n.shark)circle(screen(n.shark),6,'#293847','#f14d31');continue}
 const p=screen(n.free.point);ctx.save();ctx.translate(p.x,p.y);ctx.rotate(n.free.angle);ctx.fillStyle=n.paint;ctx.fillRect(-12,-5,21,10);ctx.fillStyle=n.trim;ctx.fillRect(4,-4,8,8);ctx.restore()
 }
 ctx.save();
 for(const j of junctions40){
 if(!state.rails.includes(j.a)||!state.rails.includes(j.b))continue;
 const p=screen(j.p),mode=safe40(j),color=mode?'#147355':'#b23b23';
 circle(p,6,color,'#fff');
 if($('rail40').closest('details').open||distance(state.hover||{x:-999,y:-999},p)<45)mapLabel(j.title+' · '+(types40[mode]||(mode?'Dual':'Unsafe')),{x:p.x,y:p.y-16},color)
 }
 for(const j of jobs40){
 const p=screen(j);
 ctx.save();ctx.translate(p.x,p.y);ctx.rotate(j.angle);
 for(const k of [-1,0,1]){ctx.save();ctx.translate(k*16,k===0?6:0);ctx.rotate(k===0?-.7:.25);ctx.fillStyle='#742f26';ctx.fillRect(-8,-5,16,10);ctx.fillStyle='#f5833c';ctx.fillRect(-6,-3,12,6);ctx.restore()}
 const x=18+Math.max(0,(j.until-Date.now()-34000)/11000)*95;
 ctx.fillStyle='#ffbf38';ctx.fillRect(x,-16,18,10);ctx.fillStyle='#264b62';ctx.fillRect(x+2,-14,5,6);ctx.restore();
 mapLabel(phase40(j),{x:p.x,y:p.y-27},'#a12d14')
 }
 ctx.restore()
}
V3.jobs40=jobs40;
setInterval(()=>{
 const now=Date.now();clean40(now);
 if(!V3.paused&&now>=next40&&$('rail-traffic').value!=='Off'){
 next40=now+1000;
 daily40(new Date(now),railTrains.find(t=>!t.lost40&&t.state==='run'&&t.v>1))
 }
 refresh40()
},1000);
function wireRailControls(){
  if(!$('rail-build')||$('rail-build').dataset.wired)return;
  $('rail-build').dataset.wired='1';wire40();
  $('rail-gauge').replaceChildren(...Object.keys(GAUGES).map(name=>new Option(name,name)));
  $('end40').replaceChildren(new Option('Same throughout',''),...Object.keys(GAUGES).map(g=>new Option(g,g)));
  $('cut40').oninput=layout40;$('end40').onchange=layout40;$('rail-gauge').onchange=layout40;
  $('rail-build').onclick=()=>{railBuild.controls=[];$('rail-finish').disabled=true;setMode('rail');};
  $('rail-finish').onclick=finishRail;
  $('rail-eu').onclick=()=>setTrainStyle('European');
  $('rail-us').onclick=()=>setTrainStyle('American');
  $('rail-eu-help').onclick=()=>showRailHelp('European');
  $('rail-us-help').onclick=()=>showRailHelp('American');
  $('rail-traffic').onchange=()=>{if($('rail-traffic').value==='Off')railTrains=[];status(`Trains: ${$('rail-traffic').value}.`);};
}
window.addEventListener('DOMContentLoaded',wireRailControls);
if(document.readyState!=='loading')wireRailControls();
window.addEventListener('keydown',e=>{
  if(state.mode!=='rail'||['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName))return;
  if(e.key==='Enter'){e.preventDefault();e.stopImmediatePropagation();finishRail();}
  else if(e.key==='Escape'&&railBuild.controls.length){e.preventDefault();e.stopImmediatePropagation();railBuild.controls=[];$('rail-finish').disabled=true;status('Railway cancelled.');repaint();}
},true);
V3.resetRail=function(){exit40();state.markers40=[];jobs40.length=0;junctions40=[];lastPanel40='';railTrains=[];railCross=[];crossByLine=new Map();crossSig='';railBuild.controls=[];V3.responders=[];};
/* ---------- Save and load for railways and lots ---------- */
const baseSave=V3.saveState,baseLoad=V3.loadState;
V3.saveState=function(){
  const data=baseSave();
  data.markers40=state.markers40;data.rails=state.rails.map(r=>({controls:r.controls,gauge:r.gauge,tracks:r.tracks,extra40:r.extra40,layout40:r.layout40,gear40:r.gear40,sampled40:!!r.sampled40}));
  data.lots=state.lots.map(({type,x,y,nx,ny,half,count})=>({type,x,y,nx,ny,half,count:count||0}));
  data.lotOptOut={...state.lotOptOut};data.trainStyle=trainStyle;data.trainTraffic=$('rail-traffic')?.value;
  return data;
};
V3.loadState=function(data){
  baseLoad(data);
  V3.resetRail();
  const ok=p=>p&&Number.isFinite(p.x)&&Number.isFinite(p.y)&&p.x>=0&&p.x<=W&&p.y>=0&&p.y<=H;
  state.markers40=(Array.isArray(data?.markers40)?data.markers40:[]).filter(m=>m&&ok(m)&&Object.hasOwn(marks40,m.group)&&marks40[m.group].includes(m.kind)).map(m=>({x:m.x,y:m.y,kind:m.kind,group:m.group,num:String(m.num).slice(0,4),label:String(m.label||'').slice(0,24)}));
 state.rails=(Array.isArray(data?.rails)?data.rails:[]).filter(r=>Array.isArray(r?.controls)&&r.controls.length>=2&&r.controls.every(ok)&&GAUGES[r.gauge]&&[1,2,3,4].includes(r.tracks))
    .map(r=>({controls:r.controls.map(p=>({x:p.x,y:p.y})),sampled40:!!r.sampled40,points:r.sampled40?r.controls.map(p=>({x:p.x,y:p.y})):curve(r.controls.map(p=>({x:p.x,y:p.y}))),gauge:r.gauge,tracks:r.tracks,gear40:[0,1].map(i=>['bogie','change'].includes(r.gear40?.[i])?r.gear40[i]:''),
      ...((Object.hasOwn(GAUGES,r.extra40)&&r.extra40!==r.gauge&&(r.layout40==='four'||r.layout40==='three'&&Math.abs(mm40(r.extra40)-mm40(r.gauge))>=125))?{extra40:r.extra40,layout40:r.layout40}:{})}));refresh40(true);
  state.lots=(Array.isArray(data?.lots)?data.lots:[]).filter(l=>l&&LOT_TYPES[l.type]&&ok(l)&&Number.isFinite(l.nx)&&Number.isFinite(l.ny)&&Number.isFinite(l.half))
    .map(l=>({type:l.type,x:l.x,y:l.y,nx:l.nx,ny:l.ny,half:clamp(l.half,0,8),count:clamp(Math.floor(Number(l.count)||0),0,1e6)}));
  const opt=data?.lotOptOut||{};state.lotOptOut={};
  for(const type of Object.keys(LOT_TYPES))if(Number.isInteger(opt[type])&&opt[type]>0)state.lotOptOut[type]=Math.min(opt[type],10);
  if(['European','American'].includes(data?.trainStyle))setTrainStyle(data.trainStyle);
  if(['Off','Light','Normal','Busy'].includes(data?.trainTraffic)&&$('rail-traffic'))$('rail-traffic').value=data.trainTraffic;
};
V3.railDebug=()=>({trains:railTrains.map(t=>({name:t.name,cars:t.cars.length,v:Math.round(t.v),along:Math.round(t.along),dir:t.dir,state:t.state,rail:state.rails.indexOf(t.rail)})),cross:railCross.map(c=>({active:c.active,gate:+c.gate.toFixed(2),along:Math.round(c.railAlong)}))});
/* ---------- Generate map: terrain, cities, roads, bridges and railways in one go ---------- */
const GEN_NAMES=['Ashford','Briar Glen','Calder','Dunmore','Elmstead','Fairhaven','Glenrock','Harlow','Ironbridge','Juniper','Kingsport','Larkspur','Millbrook','Northgate','Oakridge','Pinecrest','Queensbury','Redwater','Stonehill','Thornbury','Upton','Valewood','Westfield','Yarrow','Alder Bay','Brookside','Copperton','Driftwood'];
const genKind=(category,name,want=2)=>{
  const list=TYPES[category].filter(t=>t[0]===name),[n,lanes,rate,color]=list.find(t=>t[1]===want)||list[0]||TYPES[category].find(t=>t[0]!=='Tunnel');
  return {category,name:n,lanes,rate,color,laneScale:1,label:lanes?`${n} · ${lanes} ${lanes===1?'lane':'lanes'}`:n};
};
function genPath(a,b,bend){
  const mid={x:(a.x+b.x)/2,y:(a.y+b.y)/2},len=distance(a,b),nx=-(b.y-a.y)/(len||1),ny=(b.x-a.x)/(len||1),off=(Math.random()-.5)*len*bend;
  return curve([a,worldPoint(mid.x+nx*off,mid.y+ny*off),b]);
}
// Split a road path into land roads and bridges over water.
// Split a road path into land roads, bridges over water and (on detailed maps) tunnels through mountains.
function genRoad(points,kind,lines,tunnels=false){
  const what=p=>wet(p)?'water':tunnels&&[7,8].includes(terrainAt(state.map,p))?'rock':'land';
  const runs=[];let cur=[points[0]],type=what(points[0]);
  for(let i=1;i<points.length;i++){
    const t=what(points[i]);
    if(t!==type){cur.push(points[i]);runs.push({type,pts:cur});cur=[points[i-1],points[i]];type=t;}
    else cur.push(points[i]);
  }
  runs.push({type,pts:cur});
  for(const run of runs){
    const pts=run.pts;
    if(pts.length<2||polyLength(pts)<2)continue;
    if(run.type==='water'){
      const a=pts[0],b=pts.at(-1);
      if(distance(a,b)>2600)return false;
      lines.push({kind:genKind('Bridges','Beam',kind.lanes>=4?4:2),controls:[a,b],points:[a,b]});
    }else{
      const k=run.type==='rock'&&polyLength(pts)>250?genKind(kind.category,'Tunnel',kind.lanes>=4?4:2):kind;
      lines.push({kind:k,controls:pts.filter((p,i)=>i===0||i===pts.length-1||i%10===0),points:pts.slice()});
    }
  }
  return true;
}
const NAME_A=['Ash','Bel','Cedar','Dun','East','Fair','Glen','High','Iron','King','Lake','Mill','North','Oak','Pine','Red','Stone','West','Wood','Elm','Fox','Gold','Silver','River','Brook','Clay','Deer','Frost','Hazel','Maple','Raven','South','Thorn','Willow'];
const NAME_B=['ford','ton','field','bury','dale','wick','haven','port','ville','mouth','ridge','brook','stead','gate','moor','hill','worth','by','crest','fall'];
function townName(used){
  for(let i=0;i<200;i++){const n=pick(NAME_A)+pick(NAME_B);if(!used.has(n)){used.add(n);return n;}}
  return 'Town '+(used.size+1);
}
// Map detail 1 (basic, easy) to 10 (super super complex).
const DETAIL={
  towns:[2,4,7,10,15,22,32,46,70,110],
  gap:[5400,4600,3900,3300,2800,2400,2100,1850,1650,1450],
  extra:[0,0,.3,.5,.7,1,1.4,2,2.6,3],
  arms:[0,1,1,2,2,3,3,4,4,5],
  grid:[0,0,0,0,0,1,1,2,2,3],
  ring:[0,0,0,0,0,0,1,1,2,2],
  back:[0,0,0,0,.2,.35,.5,.6,.7,.8],
  lanes:[2,2,4,4,4,4,6,6,8,8],
  railLines:[0,0,1,1,2,2,3,4,5,6],
  stops:[0,0,2,3,3,4,5,6,7,8],
  country:[0,0,0,0,0,0,6000,4200,3000,1900]
};
function generateWorld(){
  if(!newMap(true))return;
  const detail=clamp(Math.round(Number($('gen-detail')?.value)||5),1,10),L=k=>DETAIL[k][detail-1];
  const want=L('towns')+Math.floor(Math.random()*2),gap=L('gap'),used=new Set(),cities=[];
  for(let tries=0;tries<30000&&cities.length<want;tries++){
    const p={x:1200+Math.random()*(W-2400),y:1200+Math.random()*(H-2400)};
    if(wet(p)||[7,8].includes(terrainAt(state.map,p)))continue;
    if(cities.some(c=>distance(c,p)<gap))continue;
    const n=cities.length,radius=n<Math.max(1,Math.round(want*.12))?18:n<Math.round(want*.4)?9:6;
    cities.push({x:Math.round(p.x),y:Math.round(p.y),radius,name:townName(used)});
  }
  if(cities.length<2){status('This terrain has too little dry land. Press Generate map again.');return;}
  const lines=[],tunnels=detail>=4,edgeKey=(a,b)=>[cities.indexOf(a),cities.indexOf(b)].sort((x,y)=>x-y).join('-'),edges=new Map();
  // spanning tree so every town is reachable
  const linked=[cities[0]];
  while(linked.length<cities.length){
    let best=null;
    for(const a of linked)for(const b of cities)if(!linked.includes(b)){const d=distance(a,b);if(!best||d<best.d)best={a,b,d};}
    linked.push(best.b);edges.set(edgeKey(best.a,best.b),best);
  }
  // extra links: on complex maps every town joins several neighbours
  for(const a of cities){
    const near=cities.filter(b=>b!==a).sort((p,q)=>distance(a,p)-distance(a,q));
    let extra=L('extra');
    for(let i=1;i<near.length&&extra>0;i++,extra--){
      if(extra<1&&Math.random()>extra)break;
      const k=edgeKey(a,near[i]);
      if(!edges.has(k)&&distance(a,near[i])<gap*2.6)edges.set(k,{a,b:near[i],d:distance(a,near[i])});
    }
  }
  for(const e of edges.values()){
    const big=e.a.radius>=9&&e.b.radius>=9,major=e.a.radius>=18||e.b.radius>=18;
    const kind=detail<=2?genKind('Secondary','Road'):major&&big?genKind('Primary','Highway',L('lanes')):big?genKind('Primary','Highway',4):genKind('Secondary','Road');
    genRoad(genPath(e.a,e.b,detail>=7?.3:.22),kind,lines,tunnels);
  }
  for(const c of cities){
    // streets radiating from each town
    const arms=Math.min(8,L('arms')+(c.radius>=18?1:0)),spin=Math.random()*Math.PI;
    for(let i=0;i<arms;i++){
      const ang=spin+i*Math.PI*2/arms,end=worldPoint(c.x+Math.cos(ang)*c.radius*55,c.y+Math.sin(ang)*c.radius*55);
      if(!wet(end))genRoad(genPath(c,end,.15),genKind('Tertiary','Paved road',2),lines,tunnels);
    }
    // street grid
    const g=c.radius>=9?L('grid'):Math.max(0,L('grid')-2);
    if(c.radius<9&&arms>3&&detail>=9&&Math.random()<.5)continue;
    if(g){
      const r=c.radius*48;
      for(let i=1;i<=g;i++)for(const k of [-1,1]){
        const off=k*r*i/(g+1);
        for(const [a,b] of [[{x:c.x-r,y:c.y+off},{x:c.x+r,y:c.y+off}],[{x:c.x+off,y:c.y-r},{x:c.x+off,y:c.y+r}]]){
          const pa=worldPoint(a.x,a.y),pb=worldPoint(b.x,b.y);
          if(!wet(pa)&&!wet(pb))genRoad(curve([pa,pb]),genKind('Tertiary','Paved road',2),lines,tunnels);
        }
      }
    }
    // ring road round the bigger towns
    if(L('ring')&&c.radius>=(L('ring')>1?9:18)){
      const r=c.radius*62,pts=[];
      for(let i=0;i<=24;i++){const a=i/24*Math.PI*2;pts.push(worldPoint(c.x+Math.cos(a)*r,c.y+Math.sin(a)*r));}
      genRoad(pts,genKind('Secondary','Highway',2),lines,tunnels);
    }
  }
  // on the fullest maps, country roads cross the whole map in both directions
  const step=L('country');
  if(step){
    for(const horizontal of [true,false]){
      const span=horizontal?H:W,length=horizontal?W:H;
      for(let at=step*.6;at<span-step*.4;at+=step){
        const controls=[];
        for(let t=300;t<=length-300;t+=2600){
          const along=Math.min(t,length-300),wobble=(Math.random()-.5)*step*.35;
          controls.push(horizontal?worldPoint(along,at+wobble):worldPoint(at+wobble,along));
        }
        if(controls.length>=2)genRoad(curve(controls),genKind('Tertiary','Paved road',2),lines,tunnels);
      }
    }
  }
  // gravel back roads between neighbouring towns
  if(L('back'))for(const a of cities){
    const near=cities.filter(o=>o!==a).sort((p,q)=>distance(a,p)-distance(a,q));
    let n=L('back');
    for(let i=0;i<near.length&&n>0;i++,n--){
      if(n<1&&Math.random()>n)break;
      genRoad(genPath(a,near[i],.5),genKind('Tertiary','Gravel road',1),lines,tunnels);
    }
  }
  // railway lines between the larger towns, each with stations
  const rails=[],facilities=[],gauge=$('rail-gauge')?.value||'Standard (1435 mm)',servedByRail=new Set();
  for(let n=0;n<L('railLines');n++){
    let chain=[];
    for(let attempt=0;attempt<6&&chain.length<2;attempt++){
      const pool=cities.filter(c=>c.radius>=9&&!servedByRail.has(c));
      const start=pool.length?pick(pool):pick(cities),left=cities.filter(c=>c!==start&&(c.radius>=9||detail>=8||attempt>2));
      chain=[start];
      while(left.length&&chain.length<L('stops')){
        const last=chain.at(-1);left.sort((p,q)=>distance(last,p)-distance(last,q));
        const next=left.shift();if(distance(last,next)>gap*5)break;chain.push(next);
      }
    }
    if(chain.length<2)continue;
    const stations=chain.map(c=>{servedByRail.add(c);const ang=Math.random()*Math.PI*2;return worldPoint(c.x+Math.cos(ang)*700,c.y+Math.sin(ang)*700);});
    for(let i=0;i<stations.length-1;i++){
      const a=stations[i],b=stations[i+1],m={x:(a.x+b.x)/2,y:(a.y+b.y)/2},l=distance(a,b)||1,o=(Math.random()-.5)*l*.2;
      const controls=[a,worldPoint(m.x-(b.y-a.y)/l*o,m.y+(b.x-a.x)/l*o),b];
      const tracks=n===0?(detail>=9?4:detail>=7?3:2):Math.random()<.5?2:1;
      rails.push({controls,points:curve(controls),gauge,tracks});
    }
    for(const st of stations)if(!wet(st)&&!facilities.some(f=>distance(f,st)<300))facilities.push({x:st.x,y:st.y,name:'Train station',color:'#875329'});
  }
  for(const c of cities.filter(c=>c.radius>=18))facilities.push({x:c.x+250,y:c.y+250,name:'Repair shop',color:'#57645f'});
  state.cities=cities;state.lines=lines;state.rails=rails;state.facilities=facilities;state.lots=[];state.lotOptOut={};
  $('map-name').textContent=`Generated map · ${citySeed}`;
  lotCheckAt=0;updateTotals();fit();repaint();
  const tun=lines.filter(l=>l.kind.name==='Tunnel').length,br=lines.filter(l=>l.kind.category==='Bridges').length;
  status(`Detail ${detail}/10 · ${cities.length} towns, ${lines.length-tun-br} roads, ${br} bridges, ${tun} tunnels and ${rails.length} railway sections.${detail>=8?' Heads up: a map this big, especially with heavy traffic or busy trains, might slow down or heat up your computer.':''}`);
}
function wireGenerator(){
  const b=$('generate-world');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';b.onclick=generateWorld;
  const slider=$('gen-detail'),out=$('gen-detail-out'),names=['','Basic (easy)','Simple','Light','Moderate','Medium','Fair amount','Complex','More complex','Even more complex','Super super complex'];
  const show=()=>{out.textContent=`${slider.value} · ${names[slider.value]}`;};
  try{const saved=localStorage.getItem('cedarmille-detail');if(saved)slider.value=saved;}catch{}
  slider.oninput=()=>{show();try{localStorage.setItem('cedarmille-detail',slider.value);}catch{}};show();
}
window.addEventListener('DOMContentLoaded',wireGenerator);
if(document.readyState!=='loading')wireGenerator();
/* ---------- Sound: engine, sirens, crossing bells, train rumble, horns and crashes ---------- */
V3.soundOn=(()=>{try{return localStorage.getItem('cedarmille-sound')!=='0';}catch{return true;}})();
const snd={ctx:null,master:null};
function audio(){
  if(!V3.soundOn)return null;
  try{
    const c=snd.ctx||(snd.ctx=V3.ac||(V3.ac=new (window.AudioContext||window.webkitAudioContext)()));
    if(c.state==='suspended')c.resume();
    if(!snd.master){
      snd.master=c.createGain();snd.master.gain.value=.9;snd.master.connect(c.destination);
      const noise=c.createBuffer(1,c.sampleRate*2,c.sampleRate),d=noise.getChannelData(0);
      for(let i=0;i<d.length;i++)d[i]=Math.random()*2-1;
      snd.noise=noise;
      const eng=c.createOscillator(),engF=c.createBiquadFilter(),engG=c.createGain();
      eng.type='sawtooth';eng.frequency.value=45;engF.type='lowpass';engF.frequency.value=380;engG.gain.value=0;
      eng.connect(engF);engF.connect(engG);engG.connect(snd.master);eng.start();
      const rum=c.createBufferSource(),rumF=c.createBiquadFilter(),rumG=c.createGain();
      rum.buffer=noise;rum.loop=true;rumF.type='lowpass';rumF.frequency.value=160;rumG.gain.value=0;
      rum.connect(rumF);rumF.connect(rumG);rumG.connect(snd.master);rum.start();
      const sir=c.createOscillator(),lfo=c.createOscillator(),lfoG=c.createGain(),sirG=c.createGain();
      sir.type='triangle';sir.frequency.value=900;lfo.frequency.value=.35;lfoG.gain.value=320;sirG.gain.value=0;
      lfo.connect(lfoG);lfoG.connect(sir.frequency);sir.connect(sirG);sirG.connect(snd.master);sir.start();lfo.start();
      Object.assign(snd,{eng,engG,rumG,rumF,sirG});
    }
    return c;
  }catch(e){return null;}
}
function blip(freq,len,type='sine',vol=.08){
  const c=audio();if(!c)return;
  const t=c.currentTime,o=c.createOscillator(),g=c.createGain();
  o.type=type;o.frequency.value=freq;g.gain.setValueAtTime(vol,t);g.gain.exponentialRampToValueAtTime(.0005,t+len);
  o.connect(g);g.connect(snd.master);o.start(t);o.stop(t+len);
}
function crashSound(){
  const c=audio();if(!c)return;
  const t=c.currentTime,s=c.createBufferSource(),f=c.createBiquadFilter(),g=c.createGain();
  s.buffer=snd.noise;f.type='lowpass';f.frequency.value=900;g.gain.setValueAtTime(.35,t);g.gain.exponentialRampToValueAtTime(.001,t+.7);
  s.connect(f);f.connect(g);g.connect(snd.master);s.start(t);s.stop(t+.8);
}
const onScreen=(p,m=40)=>p.x>-m&&p.y>-m&&p.x<view.w+m&&p.y<view.h+m;
let lastWrecks=0,bellAt=0;
setInterval(()=>{
  if(!snd.master)return;
  const c=snd.ctx,t=c.currentTime,set=(node,v)=>node.gain.setTargetAtTime(V3.soundOn&&!V3.paused?v:0,t,.12);
  const drive=state.drive,speed=Math.abs(drive?.speed||0);
  set(snd.engG,drive&&!V3.f?.05+Math.min(.07,speed/3000):0);
  snd.eng.frequency.setTargetAtTime(38+Math.min(150,speed*.22),t,.15);
  const center={x:view.w/2,y:view.h/2};let rumble=0;
  for(const tr of railTrains){
    const p=screen(trainPoint(tr,tr.length/2)),d=distance(p,center);
    if(d<view.w)rumble=Math.max(rumble,(1-d/view.w)*Math.min(1,tr.v/200));
  }
  set(snd.rumG,rumble*.22);
  const siren=V3.responders.some(r=>['drive','haul'].includes(r.phase)&&onScreen(screen(r)));
  set(snd.sirG,siren?.035:0);
  const now=performance.now();
  if(V3.soundOn&&!V3.paused&&now>=bellAt&&railCross.some(k=>k.active&&onScreen(screen(k.point)))){
    bellAt=now+(trainStyle==='American'?480:700);
    trainStyle==='American'?blip(1480,.25,'sine',.06):blip(880,.4,'triangle',.05);
  }
  if(state.wrecks.length>lastWrecks)crashSound();
  lastWrecks=state.wrecks.length;
},100);
function setSound(on){
  V3.soundOn=on;
  try{localStorage.setItem('cedarmille-sound',on?'1':'0');}catch{}
  const b=$('sound-toggle');
  if(b){b.textContent=on?'🔊 Sound on':'🔇 Sound off';b.setAttribute('aria-pressed',on);}
  if(on){audio();blip(660,.15);}
  else if(snd.ctx)snd.ctx.suspend?.();
  status(on?'Sound on: engine, sirens, crossing bells, trains, horns and crashes.':'Sound off.');
}
function wireSound(){
  const b=$('sound-toggle');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';
  b.textContent=V3.soundOn?'🔊 Sound on':'🔇 Sound off';b.setAttribute('aria-pressed',V3.soundOn);
  b.onclick=()=>setSound(!V3.soundOn);
  // browsers only start audio after a click or key press
  const wake=()=>{if(V3.soundOn){audio();if(snd.ctx?.state==='suspended')snd.ctx.resume();}};
  window.addEventListener('pointerdown',wake);window.addEventListener('keydown',wake);
}
window.addEventListener('DOMContentLoaded',wireSound);
if(document.readyState!=='loading')wireSound();
/* ---------- Pause button, idle pause and background pause ---------- */
let lastInput=performance.now();
const veil=document.createElement('div');
veil.id='pause-veil';veil.hidden=true;veil.setAttribute('role','status');
veil.style.cssText='position:fixed;left:50%;top:55%;transform:translate(-50%,-50%);z-index:60;background:#14302cee;color:#fff;padding:18px 26px;border-radius:14px;font:600 18px system-ui,sans-serif;text-align:center;box-shadow:0 10px 30px #0006;max-width:90vw';
document.body.append(veil);
V3.pauseReason=null;
V3.setPause=function(on,reason='button'){
  setPaused(on);
  V3.pauseReason=on?reason:null;
  const b=$('pause-toggle');
  if(b){b.textContent=on?'▶ Resume':'⏸ Pause';b.setAttribute('aria-pressed',on);}
  const why={button:'Paused',idle:'Paused after no activity',hidden:'Paused while the window was in the background'}[reason]||'Paused';
  veil.innerHTML='';
  if(on){
    const title=document.createElement('div');title.textContent=why;
    const hint=document.createElement('div');hint.style.cssText='font-weight:400;font-size:14px;margin:6px 0 12px;opacity:.85';
    hint.textContent=reason==='button'?'Everything is stopped: traffic, trains, crews and your vehicle. Press P or Resume.':'Click anywhere or press any key to carry on.';
    const go=document.createElement('button');go.textContent='▶ Resume';go.onclick=()=>V3.setPause(false);
    veil.append(title,hint,go);
  }
  veil.hidden=!on;
  if(!on)lastInput=performance.now();
  repaint();
};
function wirePause(){
  const b=$('pause-toggle');
  if(!b||b.dataset.wired)return;
  b.dataset.wired='1';
  b.onclick=()=>V3.setPause(!V3.paused,'button');
  const idle=$('idle-pause');
  try{const saved=localStorage.getItem('cedarmille-idle');if(saved!==null)idle.value=saved;}catch{}
  idle.onchange=()=>{try{localStorage.setItem('cedarmille-idle',idle.value);}catch{}status(idle.value==='0'?'Idle pause off.':`The game pauses itself after ${idle.value} minutes without input.`);};
}
window.addEventListener('DOMContentLoaded',wirePause);
if(document.readyState!=='loading')wirePause();
const noteInput=e=>{
  lastInput=performance.now();
  if(V3.paused&&(V3.pauseReason==='idle'||V3.pauseReason==='hidden')&&e.type!=='pointermove')V3.setPause(false);
};
for(const type of ['pointerdown','pointermove','keydown','wheel'])window.addEventListener(type,noteInput,true);
window.addEventListener('keydown',e=>{
  if(['INPUT','SELECT','TEXTAREA'].includes(e.target.tagName)||e.ctrlKey||e.metaKey||e.altKey||e.repeat)return;
  if(e.key==='p'||e.key==='P'||e.key==='Pause'){e.preventDefault();V3.setPause(!V3.paused,'button');}
});
document.addEventListener('visibilitychange',()=>{
  if(document.hidden&&!V3.paused)V3.setPause(true,'hidden');
  else if(!document.hidden&&V3.pauseReason==='hidden')V3.setPause(false);
});
setInterval(()=>{
  const mins=Number($('idle-pause')?.value||0);
  if(!V3.paused&&mins>0&&performance.now()-lastInput>mins*60000)V3.setPause(true,'idle');
},5000);
// Heavy settings are allowed, with a heads-up about the computer.
function heavyWarning(){
  const traffic=$('traffic-density')?.value,trains=$('rail-traffic')?.value,big=state.lines.length>600;
  if(['Very heavy','Extreme'].includes(traffic)||(big&&traffic==='Heavy')||(big&&trains==='Busy'))
    status(`Heads up: ${traffic} traffic${trains==='Busy'?' with busy trains':''}${big?' on a map this big':''} might slow down or heat up your computer. Pause or turn it down if that happens.`);
}
function wireHeavy(){
  for(const id of ['traffic-density','rail-traffic']){const el=$(id);if(el&&!el.dataset.heavy){el.dataset.heavy='1';el.addEventListener('change',()=>setTimeout(heavyWarning,0));}}
}
window.addEventListener('DOMContentLoaded',wireHeavy);
if(document.readyState!=='loading')wireHeavy();
})();
</script>
<script>
(()=>{
function encode(m,ids,learn=-1,rate=0){
 const {E,Q,K,V,A,B}=m,x=[0,...ids].map(i=>E[i]),dot=(a,b)=>a.reduce((s,v,j)=>s+v*b[j],0),
 mul=(a,W)=>W[0].map((_,j)=>a.reduce((s,v,i)=>s+v*W[i][j],0)),
 soft=z=>{const max=Math.max(...z),e=z.map(v=>Math.exp(v-max)),s=e.reduce((a,b)=>a+b);return e.map(v=>v/s)},
 q=mul(x[0],Q),k=x.map(t=>mul(t,K)),v=x.map(t=>mul(t,V)),scale=Math.sqrt(q.length),
 alpha=soft(k.map(t=>dot(t,q)/scale)),h=mul(alpha,v).map((t,i)=>t+x[0][i]),
 r=mul(h,A).map(Math.tanh),z=r.map((t,i)=>t+h[i]),p=soft(mul(z,B));
 if(learn<0)return p;
 const back=(u,W,g)=>W.map((row,i)=>{const d=dot(row,g);row.forEach((w,j)=>row[j]-=rate*u[i]*g[j]);return d});
 const dz=back(z,B,p.map((t,i)=>t-(i===learn))),dh=back(h,A,r.map((t,i)=>dz[i]*(1-t*t))).map((t,i)=>t+dz[i]);
 const da=v.map(t=>dot(dh,t)),avg=dot(da,alpha),dq=q.map(()=>0);
 const dx=x.map((t,i)=>{
 const ds=alpha[i]*(da[i]-avg)/scale;
 dq.forEach((_,j)=>dq[j]+=ds*k[i][j]);
 return back(t,K,q.map(a=>a*ds)).map((a,j)=>a+(i===0?dh[j]:0))});
 x.forEach((t,i)=>{const dv=back(t,V,dh.map(a=>a*alpha[i]));dv.forEach((a,j)=>dx[i][j]+=a)});
 back(x[0],Q,dq).forEach((a,j)=>dx[0][j]+=a);
 x.forEach((t,i)=>t.forEach((a,j)=>t[j]-=rate*dx[i][j]));
}
const fleetModel={"labels":["follow","stop","patrol","explore","fast","slow","resume"],"vocab":{"follow":1,"me":2,"stay":3,"behind":4,"stick":5,"with":6,"come":7,"here":8,"back":9,"catch":10,"up":11,"form":12,"regroup":13,"return":14,"to":15,"join":16,"drive":17,"tail":18,"keep":19,"escort":20,"gather":21,"around":22,"in":23,"formation":24,"close":25,"cruise":26,"my":27,"car":28,"stop":29,"moving":30,"halt":31,"wait":32,"hold":33,"position":34,"park":35,"brake":36,"now":37,"freeze":38,"still":39,"stand":40,"by":41,"put":42,"pull":43,"over":44,"driving":45,"take":46,"a":47,"break":48,"do":49,"not":50,"move":51,"there":52,"pause":53,"for":54,"patrol":55,"circle":56,"orbit":57,"go":58,"circles":59,"guard":60,"protect":61,"surround":62,"make":63,"ring":64,"the":65,"area":66,"watch":67,"defend":68,"rotate":69,"explore":70,"roam":71,"freely":72,"wander":73,"anywhere":74,"exploring":75,"spread":76,"out":77,"scatter":78,"split":79,"look":80,"fan":81,"find":82,"your":83,"own":84,"way":85,"on":86,"randomly":87,"map":88,"away":89,"scout":90,"ahead":91,"somewhere":92,"else":93,"faster":94,"speed":95,"fast":96,"hurry":97,"accelerate":98,"full":99,"boost":100,"maximum":101,"increase":102,"pick":103,"pace":104,"floor":105,"it":106,"race":107,"slower":108,"slow":109,"down":110,"reduce":111,"easy":112,"slowly":113,"decrease":114,"carefully":115,"ease":116,"off":117,"less":118,"gently":119,"time":120,"resume":121,"continue":122,"start":123,"going":124,"again":125,"carry":126,"unpause":127,"normal":128},"E":[[0.646046,0.16136,-1.433798,-0.320227,0.416128,0.256964,0.550008,-0.887752,-0.212444,-0.078307,-0.108413,0.113726,-0.381486,0.404514,0.527444,-0.124519],[-0.032534,-0.219289,-0.169684,0.432221,-0.434333,-0.185654,0.066274,0.020328,0.022448,-0.158149,-0.474727,0.073862,0.25228,0.256124,0.197454,0.11673],[0.479977,-0.745537,-0.041834,-0.319707,-0.08702,0.297066,-0.37608,-0.009273,-0.555854,-0.170693,-0.553466,-0.493408,-0.164737,0.174976,0.137897,0.577248],[0.259757,0.214208,0.131023,0.395731,-0.111023,0.092424,-0.283356,0.034969,-0.008072,0.233448,-0.273616,-0.239167,-0.173538,0.506522,-0.001519,0.36791],[-0.069792,-0.361121,-0.120796,0.118862,-0.104948,0.057943,0.070797,0.128886,0.39855,0.082889,-0.362343,-0.013557,0.014323,0.088445,0.265632,0.139759],[-0.077988,-0.222359,-0.003084,-0.072529,0.100569,0.246689,-0.168465,-0.161668,-0.122732,0.155143,-0.062402,-0.100978,-0.195928,0.223136,-0.012765,-0.073271],[-0.248705,-0.495648,0.131357,0.489403,-0.14198,-0.078047,0.152011,0.272253,-0.05632,-0.069891,-0.513578,-0.333989,0.098887,-0.059372,0.213408,-0.098159],[0.194764,-0.5431,0.193266,0.23718,-0.338076,0.194654,0.079165,-0.116493,0.23546,-0.304551,-0.483026,-0.363629,0.331874,0.168267,0.282841,0.383],[0.068201,-0.145053,-0.002764,0.052082,-0.210186,-0.17311,-0.270859,0.131573,0.131274,0.091265,-0.166919,-0.438599,0.096313,0.073153,-0.152995,-0.019919],[-0.028646,-0.190392,-0.217662,0.03551,-0.273128,-0.135008,0.089098,0.122709,-0.081508,0.102048,-0.456538,0.407033,0.280799,0.043816,0.158938,-0.143829],[-0.131714,-0.150333,0.097315,-0.055307,-0.395979,0.241565,-0.11267,0.236438,-0.020495,-0.306836,-0.647569,-0.266848,0.294909,0.12899,-0.091005,0.4311],[-0.212756,0.279805,-0.100782,-0.036075,-0.184307,-0.159269,-0.174071,-0.647566,0.190889,0.136216,-0.222978,0.134431,-0.109777,0.067948,-0.007583,0.360207],[-0.148325,-0.451898,-0.023308,0.245326,-0.136529,-0.151423,-0.200328,-0.023699,-0.175162,-0.329443,-0.579795,-0.418299,0.045932,0.150294,0.042699,0.408999],[0.096176,-0.498335,0.079017,0.31869,-0.307628,-0.100825,-0.192703,-0.140733,-0.016436,-0.150291,-0.479953,-0.273763,0.05048,0.18232,0.116048,0.086542],[-0.246679,-0.368208,0.146139,0.019373,0.076708,0.187836,-0.013426,-0.197474,0.142304,-0.082542,-0.418227,0.196347,-0.089661,-0.007104,-0.062522,0.224686],[0.02471,-0.13608,-0.174999,-0.053012,0.116844,0.244987,0.063311,0.05177,0.233992,-0.289261,-0.234784,0.491357,0.25136,0.160643,0.311578,-0.105727],[0.081963,-0.233648,-0.012541,0.402111,-0.069222,-0.23046,0.215618,-0.096329,0.018726,0.096859,-0.435601,-0.076639,0.123742,0.207768,0.17107,0.053718],[-0.111438,0.166724,-0.22944,-0.353204,0.359882,-0.007759,0.261751,0.00083,-0.070137,-0.286888,-0.163572,0.06058,-0.133361,0.160282,0.190542,-0.297968],[0.154499,-0.222731,-0.245484,0.289167,-0.2585,-0.23011,0.16465,-0.152703,0.227966,0.158873,-0.209049,0.148343,0.309237,-0.149376,-0.080246,0.007597],[0.420077,-0.331283,-0.179317,-0.230634,0.182934,0.122,0.131057,0.015081,-0.200971,-0.116217,-0.02718,-0.083478,-0.056141,-0.041651,0.05901,0.044412],[0.164182,-0.199917,0.160874,0.414869,-0.368825,0.194416,0.22918,-0.006382,0.037488,-0.166277,-0.063595,0.023506,0.186384,0.088112,0.069746,0.172392],[-0.023352,-0.334665,0.131504,0.493182,0.022582,0.120126,-0.086954,0.232456,0.450577,-0.257953,-0.378566,0.065564,0.301333,0.28058,-0.015885,0.208232],[0.185488,-0.114489,0.201776,-0.377659,0.364196,-0.009221,0.230891,0.217538,-0.395341,-0.139561,0.258177,-0.192221,0.091418,-0.093399,-0.100763,-0.027214],[0.423759,-0.663258,0.197401,-0.182486,-0.122395,-0.09045,-0.084309,0.025229,-0.438435,-0.043389,-0.048642,-0.145061,0.248859,-0.121477,-0.227359,0.231578],[-0.038177,-0.283735,0.186758,0.012224,-0.218408,0.153704,-0.158928,0.140228,0.316727,-0.07582,-0.150039,0.115353,0.167612,0.176196,0.177328,0.172623],[0.095093,-0.323006,0.239449,0.158183,-0.264757,-0.061373,0.017233,0.085623,0.104381,-0.306162,-0.294056,-0.349936,0.150421,0.26643,0.35018,0.053818],[0.07868,-0.32308,0.000298,0.225191,0.059841,-0.192172,-0.012718,-0.047027,0.254754,0.138401,-0.115957,-0.006032,-0.200905,0.114026,0.283111,-0.026477],[-0.006113,-0.071363,0.07112,-0.144648,-0.200711,0.258923,-0.102795,-0.091018,-0.100436,-0.073185,-0.203407,0.009085,0.211403,-0.008504,-0.123531,0.250478],[0.317946,-0.477712,0.18157,-0.166352,-0.28535,-0.181231,-0.11173,0.004708,-0.334953,-0.099053,-0.055643,-0.273638,0.309049,-0.022559,-0.091708,0.02852],[0.291684,0.205477,0.154147,-0.093553,-0.025849,-0.271585,-0.189072,-0.315266,0.277936,0.292941,0.03185,-0.412311,-0.148961,0.180282,-0.650176,0.090521],[0.06231,-0.224843,0.131068,0.111886,0.255653,0.201872,-0.036162,-0.208348,0.111648,-0.02723,-0.000399,0.103522,-0.109358,0.182314,0.233537,-0.133595],[0.179089,0.331577,-0.074328,0.089556,-0.195466,0.084439,-0.074077,0.142573,-0.143917,0.029486,0.247933,-0.218914,0.029976,0.386405,-0.488491,0.191289],[0.116507,0.387114,0.285657,-0.112845,0.192005,-0.219672,0.064864,-0.218326,0.344989,0.317235,0.170033,-0.471588,-0.225545,-0.101461,-0.412535,-0.184215],[0.235501,0.008706,0.135001,-0.193723,-0.249391,-0.0702,-0.060106,0.050158,0.282136,0.261427,-0.067599,-0.120998,-0.304295,0.30188,-0.316963,0.138307],[0.220154,0.281272,0.103834,-0.169077,0.173094,-0.26693,0.137968,-0.017761,-0.197069,0.272492,0.166192,-0.219098,-0.036742,0.05197,-0.267765,0.125602],[-0.04264,0.047866,0.308165,0.142685,-0.043665,-0.20677,-0.042292,-0.293225,0.130791,0.29863,0.006857,-0.43098,0.116454,-0.038625,-0.214243,0.122262],[-0.042787,-0.000997,0.189513,0.056344,0.168195,-0.121545,-0.123107,-0.004688,0.079114,0.227801,0.072644,-0.121706,0.02731,0.051273,-0.264304,-0.072263],[0.079082,-0.134514,0.173407,0.16192,0.107633,0.075494,-0.331038,-0.116919,0.062414,0.143808,0.023429,-0.347987,-0.264562,-0.122179,-0.317623,-0.083079],[-0.100318,0.24688,0.069503,0.219174,-0.209577,0.174105,-0.306377,-0.064756,-0.194924,0.292341,0.154887,-0.183799,-0.079675,0.146563,-0.185295,0.276504],[-0.18686,0.312205,0.062041,-0.147153,0.053084,-0.045813,-0.312458,0.07832,-0.033116,0.129219,0.177202,-0.20215,-0.001998,-0.114097,-0.373305,0.050941],[-0.041069,0.269845,0.286546,-0.055726,-0.079642,-0.090879,-0.237723,-0.007883,-0.1711,0.111379,-0.124161,-0.134149,-0.229623,-0.065757,-0.258923,-0.051902],[0.022698,-0.108121,-0.026968,-0.02059,0.135644,0.01418,-0.200148,-0.2666,0.140172,0.121577,-0.021362,-0.271146,0.002198,0.120257,-0.277615,-0.136734],[-0.104112,0.368309,-0.157036,-0.193316,0.242483,0.071369,-0.171446,-0.196992,0.173084,0.013776,0.098172,-0.31442,0.056479,0.136562,-0.250661,0.00336],[0.133312,-0.035798,0.106865,-0.124819,-0.110497,0.033887,-0.27387,-0.266157,0.245659,0.306133,0.139594,-0.137436,-0.030039,0.029261,-0.198145,-0.075956],[0.200765,0.310715,-0.129293,0.028953,0.134858,0.112423,-0.198824,-0.115534,0.149369,-0.070228,-0.052519,-0.364992,-0.190246,0.197263,-0.122412,0.180862],[0.072666,0.038656,-0.03491,-0.184729,-0.02777,0.316711,0.068865,-0.247387,-0.012668,-0.04239,-0.077705,-0.050444,0.187437,-0.076548,0.283898,-0.224605],[-0.457668,0.439695,0.047245,0.289608,-0.050537,0.028375,0.399948,0.218382,-0.084314,0.05872,0.113054,0.420682,0.005842,-0.241299,0.093519,-0.27988],[0.305541,-0.213152,0.423853,-0.302482,-0.05782,0.094731,-0.594818,-0.183415,-0.311895,0.312571,0.09673,-0.608596,-0.071873,-0.188921,-0.268418,0.081884],[0.286327,0.242286,-0.061367,-0.018771,0.167735,-0.227685,-0.305876,-0.136285,-0.134284,-0.053413,0.068336,-0.435552,-0.062643,0.064666,-0.106404,-0.084847],[0.103099,0.070424,0.101371,0.200873,-0.175749,-0.226862,-0.318197,0.036764,-0.093804,-0.053134,-0.061522,-0.196331,-0.213703,0.310342,-0.270156,-0.064936],[0.004692,0.121552,0.110214,0.012367,-0.264486,-0.186033,0.077963,-0.179151,-0.216315,0.348447,-0.114304,-0.159414,-0.084665,0.119437,-0.494213,0.266415],[-0.149258,0.169107,-0.156076,-0.113754,0.020061,0.143715,0.159081,-0.174314,-0.265174,0.041887,0.235116,0.070926,-0.004164,-0.229317,0.306569,0.088239],[-0.134998,0.147681,0.230651,0.072732,0.212263,-0.086751,0.147089,-0.046469,-0.131228,0.241892,0.175233,-0.343302,-0.242615,0.147675,-0.282824,-0.199969],[0.280191,0.074104,0.034366,0.176659,-0.210365,-0.080271,0.105241,-0.261079,0.198978,0.280681,-0.046468,-0.387949,-0.02135,0.236109,-0.453169,0.07886],[-0.253478,0.561013,-0.13524,0.317779,0.086254,-0.013698,-0.070667,-0.238815,0.097437,0.102803,0.371781,-0.051007,-0.036708,-0.005949,0.119625,0.086987],[0.361627,-0.419968,0.492893,-0.405242,-0.020022,0.215855,-0.376865,0.187698,-0.366307,-0.305135,0.160564,-0.287022,-0.036104,-0.008805,-0.106965,0.551815],[0.052525,-0.313437,0.347778,-0.582842,0.324962,0.105012,-0.304683,0.022144,-0.616198,-0.107792,0.260493,0.137267,-0.23753,-0.075956,-0.036505,0.175899],[0.130805,-0.313162,0.428245,-0.23156,-0.179987,0.136009,-0.359095,-0.172384,-0.611383,0.122462,-0.055458,-0.252101,0.272775,-0.134137,-0.228819,0.122781],[0.187214,-0.060573,-0.41352,-0.40419,0.174006,0.03965,0.221674,0.01084,-0.079266,-0.418028,0.141163,0.237291,0.307713,0.024768,0.211107,0.043051],[0.206607,-0.256066,0.106433,-0.375528,0.025933,0.299119,-0.145287,-0.207807,-0.264773,-0.124777,-0.140798,-0.302302,-0.234795,0.047914,-0.361915,-0.085157],[0.301446,-0.026549,0.11938,-0.253834,0.219068,-0.204224,0.073444,0.110719,-0.074827,0.170715,0.482072,0.059683,0.06321,-0.197308,0.024824,0.209542],[0.347237,0.066089,-0.022511,-0.201013,0.17542,-0.012424,0.07069,-0.2326,-0.39554,-0.091669,0.243556,0.23086,-0.096727,-0.156247,-0.061236,-0.012383],[0.258386,0.271719,-0.105727,-0.425209,0.341821,0.266598,0.114147,0.103277,-0.364418,0.191727,0.034877,-0.203308,0.005248,-0.217974,-0.229213,0.013609],[0.30985,-0.3391,0.029765,-0.143371,-0.030711,0.289862,-0.305572,0.05932,-0.099955,0.044099,-0.049951,-0.18105,0.236574,0.042873,0.107317,0.093092],[0.138956,-0.446176,0.226715,-0.103582,0.090294,0.05548,-0.376702,0.135291,-0.263078,-0.112942,0.076723,0.131296,-0.155397,-0.218255,-0.059647,0.152107],[-0.015499,0.198259,-0.174562,-0.00389,-0.075254,-0.09511,-0.026115,-0.095963,-0.183168,0.061453,0.00726,0.243917,-0.007051,0.119825,-0.066226,0.128946],[0.010205,-0.165568,0.248128,-0.315804,-0.015319,-0.083097,-0.233769,0.000096,-0.159686,-0.0583,0.106393,0.01262,0.193471,0.201382,0.149403,0.414677],[0.448511,-0.373266,0.266308,-0.410595,-0.077782,0.186888,-0.226159,0.138342,-0.192077,0.029627,-0.186584,-0.17828,0.200643,-0.270866,-0.323767,0.40495],[0.079039,0.145652,0.208882,-0.471299,0.358437,0.110255,-0.13659,-0.258376,-0.125977,-0.206109,0.250143,0.055567,0.099908,0.142963,-0.31073,-0.055403],[0.160002,0.0052,-0.074969,-0.278569,0.148869,-0.005634,-0.210642,-0.228272,-0.081223,-0.078637,0.230818,-0.098903,-0.135806,0.074288,0.094026,-0.208712],[0.020529,-0.068996,-0.270794,0.069419,0.052385,0.190891,-0.038733,0.164235,0.322908,0.106497,-0.290925,-0.13894,-0.126631,-0.120367,-0.175544,-0.352159],[-0.02839,-0.05045,-0.208674,0.25339,0.162338,0.182159,0.291361,0.302643,0.232619,-0.144782,-0.27635,-0.016067,0.039371,0.212805,-0.200138,-0.280808],[-0.0771,-0.193617,0.038297,-0.089333,-0.221938,0.112877,0.018758,0.167833,0.076591,-0.030224,0.185514,-0.086254,-0.126522,0.024849,-0.180415,-0.230104],[-0.187067,0.050219,-0.262052,0.113808,-0.211266,0.053055,0.117396,0.329908,0.176719,0.102515,-0.258247,-0.019684,0.013143,0.211828,-0.179407,-0.189911],[0.178856,0.077753,-0.288641,0.196224,-0.144327,0.012236,0.22622,-0.06041,0.186081,-0.000974,-0.072008,-0.238093,0.0223,0.25149,-0.193819,0.053124],[-0.143293,0.156025,-0.094287,0.051702,0.016336,-0.081107,0.064696,0.208119,-0.042328,-0.157982,-0.292049,-0.041549,-0.130756,0.243506,-0.315654,0.046382],[-0.059581,0.173985,-0.234403,0.083025,-0.067523,-0.153635,0.334374,0.320109,0.021037,0.0906,0.151235,-0.217663,0.105512,0.125073,-0.009335,-0.163785],[-0.295692,0.003592,-0.003849,-0.141626,0.166816,0.164728,0.290031,0.083316,0.216476,0.021807,-0.328777,-0.182271,-0.059537,0.160481,-0.091844,0.102782],[-0.15928,0.199888,0.060981,-0.057965,0.05791,-0.042285,0.020931,0.153634,0.316913,-0.176476,-0.213951,-0.247973,0.165163,-0.009066,0.071325,-0.144301],[-0.20633,-0.132317,-0.044084,-0.013151,0.090005,-0.143365,0.425575,0.319481,0.302643,-0.193289,0.000872,-0.155866,0.240439,0.054871,-0.054699,0.014006],[-0.01475,-0.111431,-0.294837,0.021232,0.046194,-0.016102,0.319372,0.066969,0.421939,-0.093498,0.099318,-0.196602,0.22318,-0.081398,-0.152893,-0.244195],[-0.232938,-0.222939,-0.243644,0.259864,0.044749,-0.118924,0.252125,0.24969,-0.119633,0.192945,-0.08927,-0.024371,-0.160288,-0.0851,-0.063853,-0.058212],[0.170591,-0.206923,-0.289714,-0.118756,-0.200357,-0.040378,0.035723,-0.119868,0.143752,-0.108709,-0.139224,0.217752,-0.159593,-0.129795,-0.246755,0.182031],[-0.361168,0.010447,-0.060176,0.284496,-0.121768,-0.029189,0.439397,0.311501,0.323273,-0.058511,0.124471,0.115734,0.128362,-0.059361,0.02875,-0.33775],[0.140292,-0.089626,0.144492,0.186544,0.098837,0.05029,-0.042285,0.012565,0.279669,0.275321,-0.078072,-0.290473,0.111633,0.306263,-0.355271,-0.229061],[-0.081944,-0.157895,-0.001857,-0.204241,-0.126646,-0.110946,-0.082913,-0.068019,0.16729,0.10247,-0.102849,0.170235,0.238086,0.057446,0.157273,-0.023992],[0.139823,-0.224756,-0.291277,0.082237,-0.142466,0.12016,-0.136384,-0.122268,0.008785,-0.165741,0.001349,-0.197868,0.177788,-0.128254,0.346196,-0.179741],[0.034484,-0.07946,0.041454,-0.144436,0.004471,-0.209209,0.241675,0.225879,0.163995,-0.121519,-0.162769,-0.319621,-0.210694,0.248045,0.103831,0.019391],[-0.24802,-0.141857,0.117745,-0.107961,0.013566,0.080423,0.011089,-0.113369,0.079058,-0.065858,-0.176498,-0.147641,-0.071127,-0.168752,-0.072463,-0.232016],[0.047136,0.13348,-0.219817,-0.106897,-0.012172,-0.019095,0.202477,0.119065,0.024004,0.058599,0.021129,-0.510928,0.170004,0.092224,-0.131437,-0.0386],[0.020786,-0.313543,-0.160795,-0.019297,-0.301208,0.158761,0.290613,0.102979,0.087378,-0.001798,-0.174997,0.031413,0.260686,-0.085378,-0.265305,0.097083],[-0.256558,0.19507,0.106072,0.09736,0.102777,0.030831,0.168705,-0.050514,0.099069,-0.061317,0.057649,0.121716,-0.215694,-0.103635,-0.249046,-0.069011],[0.066776,-0.074423,0.026304,0.046873,0.150975,0.176024,0.050643,0.27353,-0.074337,0.173544,0.02578,-0.278483,-0.070604,0.073988,-0.172021,-0.1786],[0.018868,0.059596,-0.162156,0.013519,-0.150782,-0.284235,0.034854,0.310082,-0.096967,-0.127262,-0.005456,0.024534,0.099527,0.04107,-0.01193,-0.080612],[-0.06512,0.743488,0.178138,-0.160432,0.14812,0.174344,-0.129466,-0.384612,-0.024857,0.096175,0.437405,0.220356,-0.416056,-0.015308,-0.142589,-0.094871],[0.104255,0.405301,-0.050136,-0.140407,-0.041693,-0.185878,0.249318,-0.381726,0.002178,0.25632,0.355503,0.650839,-0.512435,-0.219797,0.412979,-0.143604],[-0.279809,0.400038,0.188709,0.086689,0.187681,-0.218319,-0.197095,-0.370297,-0.122794,0.159306,0.353943,0.208245,-0.338155,-0.18694,-0.225756,0.106315],[-0.131197,0.465827,-0.029796,-0.209485,0.162647,0.189852,0.109939,-0.284655,-0.019529,0.058064,0.27587,0.261028,-0.321146,-0.157652,-0.101883,-0.277444],[-0.039785,0.162076,0.02017,-0.095387,0.129569,0.027712,-0.126362,-0.22595,0.257128,0.262393,0.408322,0.075778,-0.328958,0.115532,0.105793,-0.344844],[0.089165,0.255751,0.268637,-0.110113,0.032926,-0.258546,0.037557,-0.122384,-0.046,0.180878,0.292739,0.11086,-0.063566,-0.069744,-0.1916,0.075354],[-0.237007,0.128886,0.227226,-0.307909,0.068064,-0.241393,-0.25423,-0.202735,0.142613,-0.020927,0.092604,0.467529,-0.398845,0.076505,-0.157432,-0.224116],[-0.183653,0.286114,0.199763,-0.208005,0.106725,0.058082,-0.301906,0.049007,0.217219,0.091442,0.072132,0.189637,-0.22274,0.127175,-0.139653,-0.103506],[-0.043999,0.01738,0.139448,-0.216793,-0.057526,0.131223,-0.005432,-0.098927,-0.129519,0.313089,0.122948,0.116182,-0.015017,0.214275,-0.21564,-0.234702],[-0.208431,0.057294,0.070113,-0.078769,-0.021095,0.084666,-0.20886,0.067294,0.078348,0.225825,0.404731,0.331412,-0.022236,-0.071137,0.020069,-0.16541],[-0.291297,0.409885,0.201507,0.121387,0.313994,0.150598,-0.061508,0.090019,0.145729,0.225588,0.271164,0.427099,-0.297346,-0.143816,-0.204499,0.10983],[-0.129556,0.34375,-0.082465,-0.210924,0.049864,0.125083,-0.03238,0.051987,0.093078,0.377477,0.424727,0.129168,-0.11647,0.112832,-0.067954,0.166667],[-0.11643,0.364675,-0.15602,-0.017042,0.250209,0.065578,-0.11368,-0.305465,0.221165,0.182283,0.193605,0.239599,-0.057074,-0.092933,0.249706,0.023319],[-0.002814,0.293064,-0.104925,-0.04045,-0.134769,-0.235652,0.087891,-0.260435,0.127933,0.294631,0.347334,0.254015,-0.514432,-0.109217,-0.044503,-0.02381],[-0.299018,0.437695,0.158207,-0.005693,0.341043,-0.014863,0.41876,0.218859,0.248503,-0.067692,0.2562,0.494724,0.129886,-0.563416,0.283529,-0.052922],[-0.272999,0.432591,-0.184543,0.119551,0.101296,-0.29577,0.13088,0.344816,0.315611,0.005572,0.201825,0.502875,0.095977,-0.553149,0.51959,-0.336208],[-0.104506,0.12896,-0.153128,0.151504,-0.130309,-0.302016,0.209677,-0.150533,0.148087,-0.069865,-0.065059,0.364146,-0.152392,-0.216137,0.154442,0.002825],[-0.123513,0.013453,0.01083,-0.031671,0.128296,-0.189696,0.070971,0.116036,0.045977,-0.141044,0.019688,0.202512,0.032129,-0.321536,0.469861,-0.306888],[0.034135,-0.050615,-0.198229,0.195274,-0.117097,0.0759,0.231397,-0.033887,-0.159059,-0.148926,0.112113,0.247406,0.071903,-0.353754,0.402949,-0.045981],[-0.243566,0.109024,-0.085956,0.135809,0.266163,-0.012346,0.078711,-0.013452,0.181903,0.116967,0.034767,0.489486,-0.175441,-0.400702,0.430946,-0.311819],[-0.37776,-0.057262,-0.208643,-0.04429,0.209106,-0.176622,0.212526,0.022199,-0.110123,-0.102327,-0.08477,0.209665,0.041446,-0.179453,0.390403,-0.285396],[-0.218933,0.322359,-0.045494,0.154127,0.075998,-0.122915,0.253938,0.174368,0.24836,0.145204,0.320276,0.425988,0.135605,-0.124608,0.423807,-0.215894],[-0.209994,0.057793,0.049248,0.207686,0.098861,-0.165212,0.299722,0.013324,0.216428,-0.139116,-0.01397,0.466313,0.015517,-0.272046,0.139648,-0.343229],[-0.120885,0.003374,-0.318587,0.181972,0.332287,0.138176,0.062935,0.128642,0.292405,-0.075087,0.125566,0.323867,-0.171645,-0.122216,-0.026192,-0.297771],[-0.272545,0.046049,-0.373631,0.121367,0.093559,-0.090331,-0.020641,0.041485,0.069365,0.063163,-0.173682,0.081151,0.256669,0.028296,0.476918,-0.277967],[-0.475434,0.254165,-0.110799,0.266326,-0.141845,-0.299172,-0.069336,-0.159583,0.042855,-0.013642,0.033855,0.550445,0.006876,-0.402467,0.253854,-0.35129],[0.057411,0.259326,-0.059583,-0.039955,0.105603,0.100411,0.106184,-0.171623,-0.193902,-0.260381,0.187325,0.245327,0.179582,-0.195011,0.168875,-0.379052],[0.254484,-0.118584,-0.083714,-0.047982,0.050584,0.39452,0.041917,0.005292,0.004019,-0.176678,-0.078219,0.272565,0.057744,-0.15585,0.476759,0.022601],[0.098832,-0.130107,-0.234027,0.294246,-0.149416,0.385118,0.283192,0.127962,0.031622,-0.266046,0.191076,0.209121,0.151227,0.050906,0.485274,0.197623],[0.176411,-0.300325,-0.273014,0.31363,0.282839,0.201082,0.015392,0.288851,-0.141218,-0.190611,-0.170351,0.514256,0.261236,-0.242364,0.479185,0.15031],[-0.022402,-0.173751,-0.08568,-0.019644,0.028917,0.105149,0.095723,0.029617,-0.250695,0.102412,0.181712,0.504684,0.320502,-0.355107,0.417503,0.155422],[0.378063,-0.281407,-0.305177,0.316881,-0.182697,0.347937,-0.063446,0.075976,0.039309,-0.022492,-0.214477,0.422188,0.233134,0.075858,0.61054,0.036136],[0.071812,-0.183162,-0.090365,-0.009236,0.11155,-0.014031,0.253263,-0.076343,-0.09695,-0.319127,0.090913,0.486493,0.106693,-0.283886,0.421798,0.155553],[0.197697,-0.309473,-0.224256,0.14285,-0.140218,-0.081089,0.031558,0.315724,-0.005623,-0.261826,-0.202226,0.586751,0.15758,0.127846,0.269412,-0.267211],[-0.020941,-0.523742,0.009611,-0.1138,-0.176016,0.520678,0.06779,0.43019,-0.141668,-0.334189,-0.110239,0.37797,0.258814,-0.308425,0.302494,-0.092817]],"Q":[[0.021825,0.194322,0.066744,-0.161033,-0.190795,-0.168374,0.376161,-0.180594,0.346323,0.037765,0.147897,-0.228486,-0.278813,0.253557,0.032626,-0.183847],[0.20703,0.060346,-0.250872,-0.075695,0.061842,0.207969,-0.069439,0.113518,-0.156172,-0.251277,0.115169,0.142037,0.151402,0.068058,0.157167,-0.08589],[0.316451,0.033914,0.261264,0.323527,0.405998,-0.128113,-0.676747,0.177335,-0.407715,0.06713,-0.163487,0.250251,0.542123,-0.284547,-0.17973,0.122975],[-0.135633,0.136701,0.054847,-0.124745,0.204909,-0.220003,0.119759,-0.093766,-0.230263,0.101924,-0.06761,-0.148661,-0.017459,-0.173778,0.07777,0.036586],[-0.024895,0.169324,0.088598,0.196585,0.03487,0.197943,-0.015233,0.176578,0.226282,0.096238,0.065209,0.051018,-0.178339,-0.170181,0.140292,-0.1998],[0.150989,-0.040995,-0.007525,0.065809,0.121943,-0.199936,0.057696,-0.141832,-0.083544,0.03925,-0.141491,-0.100644,-0.089686,0.262642,0.10412,-0.01761],[0.213233,0.148673,-0.236782,-0.022396,-0.079574,-0.097208,0.377401,-0.076468,0.128665,-0.004905,0.029964,0.017394,-0.235531,0.017459,0.109073,-0.219811],[0.132123,0.013729,0.222283,0.119698,0.212534,-0.278489,-0.494866,0.116205,-0.32721,0.290494,-0.077826,0.051904,0.43464,-0.092182,-0.046718,0.391313],[0.267211,0.209735,0.195253,0.215361,0.120162,-0.017299,-0.102416,-0.006182,-0.259481,0.1406,-0.103741,0.263327,-0.169888,0.048213,-0.173247,-0.057156],[0.035421,0.038273,0.223467,-0.156876,0.173551,0.231127,-0.133089,0.069138,0.047202,0.200543,0.142593,0.198971,0.115254,-0.118575,-0.157979,-0.096936],[-0.197908,-0.221449,-0.173249,-0.070423,0.223407,-0.202859,-0.226585,0.078656,-0.184848,-0.193074,0.130809,0.101721,-0.269442,-0.186223,-0.191845,-0.017226],[-0.076743,-0.06365,-0.218004,-0.077119,-0.20231,-0.13076,-0.032324,0.24583,0.209827,-0.074073,0.145519,-0.238056,-0.00735,-0.231074,-0.164416,0.147275],[0.203311,0.009259,-0.215418,-0.113452,0.028081,-0.25863,-0.212552,-0.195288,-0.309946,-0.050282,-0.071556,0.085634,0.029322,-0.108776,-0.029766,0.16433],[0.08705,-0.197424,0.017379,-0.201393,-0.264844,-0.181046,0.033598,-0.09359,-0.174427,-0.178724,-0.062366,-0.165642,-0.309168,0.159868,-0.068738,-0.213661],[0.050178,0.207548,0.063674,0.079728,-0.250358,-0.140939,0.148008,0.079873,0.149283,0.203582,-0.165784,-0.034925,-0.01233,-0.111391,0.158746,-0.157347],[-0.023384,-0.052704,0.248312,0.099277,0.267101,-0.147747,0.064539,0.239223,-0.256005,-0.151972,-0.224813,0.206869,0.138096,-0.114188,0.042637,-0.001859]],"K":[[-0.194315,-0.109303,-0.040888,-0.071614,0.103883,0.071646,0.020496,-0.133079,-0.295564,-0.012235,0.039029,-0.027957,0.200866,-0.165445,0.017992,0.269855],[-0.16342,-0.150163,0.207326,-0.204775,0.228668,-0.209681,0.145422,0.261755,0.09341,0.242275,-0.272595,-0.018227,0.171559,0.164847,-0.018516,0.201383],[-0.241393,-0.157197,-0.250026,-0.358895,-0.419562,0.197139,0.64047,-0.192675,0.238225,-0.227127,-0.065876,-0.272849,-0.406185,0.227836,0.113348,-0.266287],[-0.075426,0.236663,0.0761,-0.171326,-0.195576,0.206644,0.174263,-0.18173,0.058648,-0.224591,0.251216,-0.237616,-0.10773,0.21593,0.111849,0.0128],[0.1993,-0.164929,-0.112646,0.153686,0.240959,0.122789,0.106216,0.134495,-0.301435,-0.107381,-0.211099,0.073238,0.289941,-0.042452,-0.271121,0.213295],[0.187173,-0.058857,-0.038346,-0.006604,0.185949,-0.185299,-0.021499,-0.075017,-0.054615,0.241537,-0.186053,0.060069,-0.174768,0.001638,-0.145814,-0.235337],[0.242339,0.106283,-0.055857,-0.015733,0.121027,-0.133608,-0.374336,-0.200501,-0.257813,0.2499,-0.170732,0.231069,0.190684,0.175748,0.044047,0.179502],[0.163974,0.099318,-0.022921,0.075851,-0.218179,-0.051553,0.507625,0.048952,0.460054,0.201202,0.045149,-0.274666,-0.367431,0.122624,0.084932,-0.104913],[0.097975,-0.06708,-0.184558,-0.063379,-0.066577,-0.18688,0.337628,0.08597,0.202022,-0.133369,-0.105792,0.071174,-0.350045,0.026168,-0.143115,-0.050314],[-0.125311,-0.080724,-0.088764,0.006646,0.204118,-0.096835,0.095632,0.017169,0.064329,-0.126636,-0.106301,-0.12108,-0.160523,0.085243,-0.094362,0.193094],[0.066956,-0.230059,0.099298,-0.028357,-0.202019,0.106107,0.059738,-0.02502,-0.24272,-0.225622,0.028819,-0.103137,0.253629,0.029824,0.210794,-0.028056],[-0.213135,-0.06933,-0.066517,0.052427,0.126781,0.179439,-0.069756,0.065746,-0.124058,0.227727,0.124084,-0.04681,-0.162203,0.083251,0.02816,-0.095513],[0.014149,-0.141048,-0.133793,0.0175,0.097877,0.011918,0.126794,-0.090499,-0.040727,-0.205345,-0.010551,-0.097948,-0.246336,0.270442,0.113666,-0.153997],[0.224888,-0.229683,0.163163,-0.048362,-0.021026,-0.184917,-0.226259,0.217512,-0.202496,-0.212687,-0.08934,-0.109487,0.35049,-0.016567,0.100046,0.267351],[0.213134,0.038665,-0.170471,0.083347,0.16561,-0.225907,-0.347527,0.137331,-0.097135,-0.145249,-0.144579,-0.116505,-0.00482,-0.105853,-0.084435,0.31403],[0.198754,-0.165626,0.022307,0.131076,-0.154029,-0.134685,-0.190616,0.022215,0.128539,-0.035199,-0.019183,0.225756,-0.219936,-0.003561,0.040911,-0.028811]],"V":[[-0.415732,-0.252388,0.267277,0.071843,0.016215,-0.566856,0.142049,0.001495,0.457548,0.438544,-0.281617,-0.020113,-1.063096,0.268944,0.271914,0.461005],[0.343682,0.41555,-0.843523,-0.392935,-0.010868,0.317681,-0.21228,-0.456408,0.894711,0.323847,0.293163,-0.783389,1.522247,-0.210654,-0.650381,-0.452624],[-0.459509,-0.777275,-0.198083,0.167242,0.191213,-0.278294,0.10731,0.297042,0.481001,0.353866,0.10963,-0.347761,-0.137766,0.018969,0.180091,-0.544895],[0.418478,0.066466,0.069647,-0.286653,0.332499,-0.401759,-0.560144,-0.640252,-0.692309,-0.587625,0.122645,0.597889,0.653282,0.246497,-0.033298,-0.017961],[0.00139,0.396939,-0.04068,-0.446321,-0.474998,0.452863,0.384245,-0.234104,0.424346,0.101605,-0.085418,-0.498364,0.090484,-0.170871,-0.399658,0.148565],[-0.230726,0.346819,0.007703,-0.218453,-0.053356,-0.195987,0.002925,0.209447,0.061939,-0.040837,-0.329148,0.426984,-0.693803,-0.139168,0.246528,0.424147],[0.418597,0.628786,-0.168384,-0.134091,-0.460468,0.69838,0.115027,-0.496172,-0.69488,-0.56621,0.154974,0.348525,0.293882,-0.155275,-0.351932,0.153829],[0.31014,-0.007431,0.060901,-0.035423,-0.247417,0.42494,0.273553,-0.333059,-0.93106,-0.178764,0.169789,0.083056,-0.428298,0.146496,-0.094661,0.356507],[0.751332,0.378255,-0.25243,0.300588,0.3619,0.01072,-0.331795,-0.637088,-0.512308,-0.361344,0.332714,0.291107,0.928376,-0.114799,0.105913,-0.358528],[0.044401,-0.185974,-0.396055,0.187028,0.18874,-0.289462,-0.357348,-0.266856,0.592095,0.440299,0.206201,-0.535261,0.620208,-0.177477,-0.075126,-0.115258],[-0.205771,0.401681,-0.371088,-0.649796,-0.426304,0.595285,0.040088,-0.100517,1.158825,0.559906,0.129144,-0.785716,0.3883,-0.497466,-0.423954,0.044589],[-0.037362,1.109487,0.892748,-0.867147,-0.590093,0.922893,-0.061359,0.20431,0.395116,-0.362262,-0.089952,0.75775,0.971295,-0.305583,-0.367613,0.250717],[0.228998,-0.029765,0.385647,-0.076342,-0.20924,-0.050459,0.350566,-0.17257,-0.938775,-0.053261,0.141656,0.484899,-0.673956,0.336453,0.233106,0.178878],[0.178113,-0.058037,-0.572054,0.561368,0.654812,-0.769505,-0.210712,0.01061,-0.164606,-0.097919,-0.215487,-0.017058,-0.154966,0.006925,0.206259,0.178046],[-0.292433,0.740439,1.25511,-0.693427,-0.491775,0.506124,-0.084048,-0.035197,-0.652631,-0.411408,0.241311,1.158551,0.035796,-0.210737,0.045879,0.109952],[-0.509041,-0.622509,0.190713,0.311622,0.374199,-0.640807,-0.12261,0.42934,0.120768,0.254928,0.07863,0.260179,-0.68577,0.044225,0.495591,-0.103697]],"A":[[0.23352,0.305235,-0.348146,-0.097632,0.197148,0.409531,-0.388957,-0.275579,-0.548753,-0.29401,0.116133,0.087048,0.081415,-0.081716,-0.055161,-0.278046],[0.40617,0.756011,0.149621,-0.518395,-0.204703,0.495582,0.309734,0.398509,-0.321011,-0.406213,0.043277,0.193834,0.236712,0.079228,0.094777,-0.08243],[-0.188579,-0.087562,0.711173,0.099073,-0.331267,0.279677,0.433042,0.230625,-0.403836,-0.002382,0.098676,0.488795,-0.237066,0.009041,0.298145,0.042923],[-0.102148,-0.307177,-0.635559,0.287621,0.432663,-0.19469,-0.364023,-0.427361,-0.138741,-0.03551,-0.097547,-0.334783,-0.318715,0.227765,0.228073,0.137363],[0.049125,-0.385118,-0.290612,0.096029,0.291795,-0.395958,-0.170018,-0.366962,-0.022675,0.24409,0.219866,0.09758,-0.165073,0.248984,0.168266,-0.132602],[0.34417,0.589863,0.483435,-0.114357,-0.267473,0.693996,0.338863,0.306889,0.101488,-0.169186,-0.014434,-0.139113,0.355778,-0.299232,-0.262966,-0.025483],[0.169142,0.027196,-0.216771,0.253421,-0.069682,0.237661,-0.014541,0.02446,0.271689,0.097834,-0.330573,-0.251039,-0.200456,0.146151,-0.175763,0.259244],[-0.141771,-0.496346,-0.009996,0.210673,0.175833,-0.193806,0.307481,0.144859,0.35287,0.089872,-0.190176,0.152428,-0.038459,0.104012,0.286249,0.061457],[-0.240724,0.09801,-0.285979,-0.181711,0.347588,-0.102729,-0.120891,0.2326,1.179698,0.257839,-0.395869,-0.243212,0.351072,-0.311282,-0.426589,-0.421665],[-0.272862,-0.331292,-0.190184,0.05603,-0.044605,-0.240931,0.091131,0.177815,0.726067,0.139425,-0.227634,-0.227446,-0.162637,-0.213414,-0.252703,-0.249834],[0.002286,0.152288,-0.187915,-0.086302,0.023755,-0.144979,-0.072501,-0.003922,-0.183435,-0.194567,-0.21574,0.026749,0.255157,-0.008125,-0.184831,-0.029528],[-0.16827,0.19101,0.738085,0.204448,-0.198608,0.140257,0.344158,-0.051653,-0.670628,-0.541343,0.386964,0.663091,-0.295885,0.353459,0.449063,0.375739],[0.319855,0.636503,-0.112425,-0.451952,0.309085,0.182918,-0.843469,0.129895,0.028422,-0.236025,0.460126,0.073594,0.872722,-0.207718,-0.492057,-0.829187],[-0.210209,-0.243935,0.022483,0.177238,-0.177299,-0.132868,0.0655,-0.311775,-0.092927,0.021872,-0.147966,0.200688,-0.181434,-0.045767,0.104041,-0.076873],[-0.146762,-0.181177,-0.219671,0.358161,0.050352,-0.175401,0.12154,0.158312,0.16354,-0.069354,0.179335,0.283769,-0.46231,-0.068703,0.271702,0.229968],[-0.103026,0.297249,0.193273,-0.059891,-0.304069,0.084808,0.139926,-0.01353,0.053471,-0.088557,0.101151,0.230441,-0.078791,-0.146054,0.007055,0.390933]],"B":[[-0.308091,0.039636,-0.758056,0.834403,0.220323,0.506838,0.163107],[-1.075354,-0.672551,-1.121538,0.431278,0.906151,0.591375,1.148328],[0.502999,-0.993651,0.206174,-1.134925,-0.608691,0.946164,1.148481],[0.927691,0.135968,0.728454,0.210047,-0.494988,-0.775224,-0.493674],[0.440197,0.615125,-0.236914,-0.063203,0.472695,-0.853555,-0.697424],[-1.116426,-1.191713,-0.641394,0.312641,0.202985,1.107126,0.409138],[-0.123289,-0.907044,0.77754,-0.099244,-0.581585,0.19005,0.883156],[0.028461,-0.642619,0.758519,-0.773432,0.362775,0.278752,0.093238],[-1.387098,0.730917,1.056334,-0.996529,1.347446,-0.488805,-0.345353],[-0.331081,0.688777,0.608485,-0.325955,-0.164483,-0.628456,-0.488293],[0.394503,-0.10763,-0.643586,-0.09378,0.033463,0.603911,-0.011331],[0.648776,-0.861986,-0.695154,-0.534055,-0.398422,0.072733,0.817531],[-0.93469,-0.006565,-1.65939,0.079879,1.533355,1.564043,-0.188254],[0.614933,-0.050651,0.064337,0.328438,-0.344854,-0.323407,0.164673],[0.995339,-0.192304,0.342004,-0.070014,-0.557287,-0.901588,0.294993],[0.037484,-0.337004,0.386979,0.525153,-0.711049,-0.515395,0.929497]]};
function cedarWorker(){
 const head=[0.00994377, 0.00208707, -0.01808386, -0.00607516, 0.00790033, -0.00309181, 0.00916677, -0.00666207, 0.00137909, 0.00449459, -0.00400122, -0.00199327, -0.0015578, 0.0065375, -0.00377461, -7.366e-05, -0.01527798, -0.00303258, 0.00816696, 0.00568945, 0.00472178, -0.00094756, -0.00188163, -0.00128126, -0.00121666, 0.00011744, 0.00431483, -0.00443078, 0.00590417, -0.00530969, -0.00156981, -0.0030568, -0.01027161, 0.01091043, 0.00063835, -0.00134472, -0.00563831, 0.00958989, 0.00352537, -0.0023343, -0.00357342, -0.00068058, 0.00142287, -0.0007584, 0.00273825, -0.00648643, -0.00480345, 0.00337454, -0.00102522, 0.00676807, 0.00702615, -0.00199988, -0.00810899, 0.00475371, -0.0037708, -0.00856114, -0.00774794, -0.00484266, 0.00226503, 0.00138474, 0.00173988, -0.00431093, 0.01124481, 0.00414929, -0.00384556, -0.00211496, 0.00510854, -0.0018515, -0.00026763, -0.00236462, -0.00272175, -0.00357227, 0.00825089, 0.00267507, 0.00197568, -0.00113265, -0.00750252, 0.01154224, -0.00266985, -0.012099, 0.0005938, 0.00035888, 0.00232722, -0.00103042, 0.00093213, -0.01175096, 0.00703906, -0.01034783, 0.01391181, 0.00077875, -0.00475947, 9.604e-05, -0.00503059, 0.00240202, -0.00075431, 0.00015734, 0.00067944, -0.0021817, -0.0083195, -0.0055155, 0.00283059, 0.00785133, -0.00466492, -0.00578116, 0.01486873, -0.00056153, 0.0026088, -0.00020422, -0.00409548, -0.00760699, 0.00493764, 0.00502395, 0.01566687, 0.00022757, -0.01384791, 2.894e-05, -0.00116909, 0.00405535, -0.00748331, 0.00757236, -0.00280003, -0.01219448, 0.00481328, -0.00520754, -0.0031691, 0.01168959, 0.01657791, -0.00986504, -0.00169628, -0.01244456, 0.00138384, 0.00046659, -0.00114852, -0.00017313, 0.00179547, -0.0073297, -0.0012335, 0.01215265, -0.00417434, 0.00122423, -0.00154372, 0.00076125, -0.00081738, 0.00676119, 0.00404647, -0.01000192, 0.00382837, -0.00334836, 0.00846076, -0.00536683, -0.001785, 0.00898821, -0.00550295, -0.00374952, 0.0054189, -0.00588073, 0.00938653, -0.00142467, -0.00429873, -0.0037345, -0.00339706, 0.00170594, 0.00846734, -0.01411619, -0.00278373, 0.00210303, 0.00502492, -0.0025838, 0.00266412, 0.00093251, -0.00755859, 0.00558153, -0.00404178, 0.00531797, -0.0081777, -0.00520165, -0.00012329, -6.472e-05, 0.00786595, -0.00553842, -0.00935157, 0.01360799, -0.00762021, 0.00496477, 0.00627396, 0.00412443, 0.00436512, -0.00727385, -0.00570451, -0.0084451, 0.0029097, 0.00490932, -0.00718608, 0.01319657, -0.00589727, -0.00273059, -0.00227866, 0.00252279, 0.00849274, 0.0013051, 0.00181004, -0.0038391, -0.00801958, 0.00380508, -0.00256998, 0.01327165, -0.00986503, -0.00475881, -0.00195686, -0.00271041, 0.00421991, -0.0005903, -0.00151967, 0.01151339, -0.00860742, -0.01401506, 0.00981922, -0.00339173, 0.00661539, -0.00230028, 0.00912845, -0.00017464, -0.00980724, -0.00350659, 0.00659898, 0.0059597, -0.004584, -0.0063259, -0.00178678, -0.01143106, 0.01238255, 0.00027018, -0.00069708, 0.00130378, -0.00574557, 0.00517216, 0.00784052, -0.01386608, -0.00640099, 0.00913206, -0.00185708, 0.00189096, 0.00265883, 0.00024573, -0.00454768, -0.01013556, 0.00058179, 0.01552534, 0.0049786, -0.00343918, 0.00346825, -0.01128966, 0.00109463, 0.0065108, 0.0027024, 0.00660166, 0.00071366, -0.01270988, -0.00208832, -0.01053837, -0.00116, 0.00744151, -0.00711726, 0.00203622, 0.00356385, 0.00937854, -0.00106555, -0.00301255, 0.01109616, -0.00282264, -0.00433511, -0.00032609, -0.00251658, -0.00314105, -0.00042837, 0.00514192, 0.00312305, -0.00835982, 0.00194042, 0.00038483, 0.00084365, -0.00651001, 0.00628319, -0.00447181, -0.00032677, 0.01014791, -0.00824871, -0.00862701, 0.00544377, -0.0019239, 0.01166021, -0.00404753, 0.00560795, -0.0092377, 0.00160138, -0.00241075, -0.00564941, -0.00207083, 0.00356077, 0.00648942, -0.00171842, 0.00018754, -0.00371973, -0.00120023, -0.00155437, 0.00121221, 0.00328132, 0.00170521, 0.0142123, 0.00352267, -0.00227689, -0.00381468, 0.00023603, -0.00692253, -0.00756927, -0.00124147, -0.0027992, -0.00376315, 0.01211457, -0.0087954, 0.00013781, 0.00651161, 0.00605561, 0.01256149, -0.00684656, -0.00043864, -0.0058804, -0.0030015, -0.00179801, -0.00203125, -0.00220126, 0.00382713, -0.00338608, 0.00291532, -0.00041845, 0.00375754, 0.01219112, 0.00553078, -0.01118319, -0.00353472, -0.00350606, 0.00257036, -0.00060078, -0.01149146, 0.00316418, 0.0025263, -0.00553709, 0.00434045, 0.00141952, 0.00178249, 5.493e-05, 0.00630599, 0.00080273, 0.00188533, -0.00269625, -0.00076324, -0.01044164, 0.0005322, -0.00027754, -0.00348571, 0.00041406, 0.00196645, 0.00250854, -0.00173767, 0.00099443, 0.00081323, 0.00060082, -0.0086902, 0.00711638, -0.00541598, -0.00026175, -0.00977857, -0.00478721, 0.00781902, 0.00062986, 0.00350153, 0.00028756, 0.00169808, 0.00042733, 0.00384731, -0.00203458, -0.01151143, -0.00607144, -0.00064117, 0.01317302, 0.00625538, 0.00761875, -0.00653915, 0.00881883, -0.00809087, -0.00829885, 1.591e-05, -0.00457132, 0.00980776, -0.00294922, -0.00090034, 0.00982588, -0.00768246, -0.00711666, -0.00475755, 0.00450097, 0.00396158, -0.00680849, -0.00259762, 0.00618158, -0.00264516, 0.00144417, 0.00578539, -0.00356109, 0.00620466, 0.00013081, -0.01097845, -0.00137443, -2.45e-05, 0.00433009, 0.00088036, -0.00809036, 0.00443823, -0.00177905, 0.00261945, -0.00054771, 0.00228805, -0.00264003, 0.0049047, 0.00133153, -0.00342573, -0.00631528, -0.00595049, -0.00515742, 0.00450127, -0.00094496, -0.001746, 0.00538515, 0.00402724, -0.01099957, 0.0048548, 0.01088514, -0.01234792, -0.00014625, -0.00303772, 0.01196823, -0.00274317, -0.00513466, 3.238e-05, 0.00373169, -0.00760078, 0.00927859, -0.00100908, -0.00158346, 0.0054516, -0.00386551, -0.00194973, -0.00142417, 0.0100412, -0.00618314, -0.01086094, -0.00296886, 0.0083885, 0.00779533, -0.00459492, -0.0007016, 0.00334547, -0.00892875, 0.0064535, 0.00297307, -0.00199657, -0.00111696, 0.00033688, 0.00178213, -0.00118184, -0.00372786, 1.936e-05, 0.00390011, -0.00628142, 0.00289986, 0.00337525, 0.00017487, -0.00255014, -0.00050815, 0.00167022, 0.01099663, -0.00586628, -0.00601902, 0.00397303, -0.011597, -0.0076222, 0.00927674, 0.00626355, 0.00139235, -0.00314021, 0.01034629, 0.00307642, -0.01638393, -0.00921434, 0.00267382, 0.00158136, 0.01259281, -0.00135165, -0.00274976, 0.00506118, -0.00679505, 0.00196061, 0.00355843, -0.00551075, -0.00038364, -0.00682815, -0.00538389, 0.0029833, 0.00146399, 0.00322782, 0.00093166, -0.00196706, 0.00488717, 0.00059383, -0.00420962, 0.00823405, -0.00140687, -0.00908379, -0.00503792, -0.00711229, 0.00521411, -0.00195512, 0.00420521, 0.00202849, 0.00169427, -0.01292281, 0.00167148, -6.679e-05, -0.00325014, 0.01125372, 0.00453351, -0.00371299, -0.0061047, 0.00670445, 0.00231898, -0.00028144, 0.01820451, -0.01216086, -0.01395592, -0.00207195, -0.00562899, 0.00455551, 0.00090788, -0.01212103, 0.01450469, -0.00337749, 0.00955386, -0.00471986, -0.00061183, -0.01436338, -0.00069351, 0.00981734, -0.00191676, -0.00371265, -0.00294421, 0.00468531, -0.00325031, 0.00940352, -0.00222012, -0.00126561, -0.00181479, -0.00424882, 0.01294669, 0.00923388, -0.0060018, -0.00540116, -0.0035292, -0.00744294, -0.00540948, 0.00500304, -0.00874732, 0.02300406, -0.00326067, -0.00016923, -0.00104267, -0.00841266, 0.01892256, -0.01760792, -0.00016013, 0.0083119, -0.00256135, 0.00052773, -0.00192632, -0.00075809, 0.00526767, 0.00137489, 0.01168383, -0.01583268, 0.00212309, 0.006464, 0.00309999, -0.00459909, -0.00055303, -0.00530113, 0.00029333, -0.00795751, -0.00343491, 0.00611248, 0.00952176, -0.00092762, 0.00058439, -0.00349823, 0.00263025, -0.00572975, -0.00499654, -0.00367416, -0.00922175, 0.01769825, 0.00177344, -0.00730916, -0.00039879, 0.00863269, 0.00635321, 0.00405582, 0.0020821, -0.01875502, 0.00343698, 0.00633755, 0.00033787, -0.00355663, -0.00964755, 0.00037875, 0.00060613, 0.00439398, -0.00181446, -0.00507262, 0.00582893, -0.0105237, -0.00348868, 0.00770912, 0.01126517, 0.00308571, -0.00249483, -0.00337692, -0.0088503, -0.00084288, -0.00025491, -0.00854378, -0.00531389, 0.0023489, 0.00347069, -0.0014064, -2.044e-05, 0.00434087, -0.00956725, 0.01569701, -0.00992565, 0.00490837, 0.00372324, 0.00016219, -0.01058057, 0.00563971, 0.00403825, 0.0027577, -0.01292303, 0.00542402, 0.00763083, -0.02202106, -0.00227628, -0.00045694, 0.00899323, -0.00624186, -0.00426645, -0.00253383, 0.01202527, 0.01074883, -0.00875222, -0.00392014, -0.00881862, 0.00411099, 0.00379246, 0.00033743, 0.00811422, 0.00353383, -0.00990942, 0.0016476, 0.00799571, -0.01000791, -0.00480367, 0.00016636, 0.00431562, -0.0022169, -0.01021869, 0.00898068, -0.00539904, 0.00819775, -0.0026899, -0.00309524, -0.0040668, -0.00370128, 0.01080973, 0.00076407, -0.00206332, -0.00375746, 0.00418832, 0.00718035, -0.0029914, -0.0064846, -0.00374957, 0.0035032, 0.00185124, 0.00937868, -0.00439965, -0.00186136, 0.00187917, 0.00419599, -0.01688265, 0.0014486, -0.00327168, 0.00555787, 0.00640547, 0.00108893, 0.00104806, -0.01427126, 0.00811584, -0.00141155, -0.00399041, -0.00573237, 0.00464653, -0.00035454, -0.00521914, -0.00414799, -8.229e-05, 0.00526116, -0.00197635, -0.00904589, 0.00817346, -0.00227373, 0.00800827, -0.00901695, 0.00875105, -0.00150363, -0.00018313, 0.01013514, -0.02276142, 0.00060949, -0.00259983, 0.00240802, 0.00437218, -0.00445187, -0.00189941, -0.00088853, 0.00781178, -0.00413382, -0.0045497, -0.00066434, -0.00116938, -0.00237182, 0.00158865, 0.00750299, -0.01070682, 0.00178056, 0.00684111, -0.00807048, -0.00086543, -0.00028862, -0.00548022, 0.00637697, 0.0004383, 0.00133404, 0.00154718, 0.00220928, -0.00770182, -0.00403601, -0.0084247, 0.00424924, 0.00022153, 0.00891963, -0.00857893, 0.00448414, -0.00230606, 0.00984666, -0.00134402, 0.00403862, -0.0029794, -0.00131545, -0.01064223, -0.00593186, -0.00497705, 0.00114201, -0.00407415, 0.00550945, 0.00264835, 0.00492783, 0.01383285, -0.00353762, -0.00357062, 0.01018973, -0.00538421, -0.00612682, -0.0053824, -0.0135889, -3.76e-05, 0.0083454, -0.00270595, -0.00447285, 0.01179863, -0.00375856, 0.00826701, 0.00064348, 0.00058444, -0.00836636, 0.0048552, -0.00635754, -0.00167544, 0.00842936, -0.01640029, -0.00276701, 0.01485202, -0.00157717, -0.00049812, -0.00113348, 0.00994252, -0.00964209, -0.007354, 0.00388735, -0.00647132, 0.00489232, 0.00074671, 0.0084113, -0.0005705, -0.0044248, -0.00726428, 0.00747025, -0.00381588, 0.00134621, 0.00381415, 0.00381407, 0.00255189, -0.00702131, -0.00046752, -0.003852, -0.00131709, 0.01037682, -0.01345368, 0.00563431, -0.00641794, -0.00453563, 0.00515578, -0.0024436, 0.00633007, -0.00898159, -0.00588374, -0.00620615, 0.00532533, 0.00450656, 0.0045641, 0.01597816, 0.0050175, -0.0054281, 0.00342391, -0.00676846, -0.00422526, -0.00559583, 0.00462052, -0.00529586, 0.00383426, -0.00619387, -0.00078731, 0.00568581, -0.00131663, 0.00580522, 0.00518794, -0.00842166, -0.01084345, -0.00417769, 0.00990917, -0.00098154, 0.0008817, 0.00300466, -0.00784961, -0.00386137, 0.00096642, 0.00303725, 0.00164254, -1.504e-05, 0.01151107, -0.00996478, 0.00658597, 0.00093016, -0.00451853, -0.00747841, -0.00418628, -0.00115061, 0.00695976, 0.00257859, 0.00584142, 0.00202052, -0.01286399, -0.01105833, -0.00506558, 0.00528402, 0.00171707, 0.00401146, -0.00304189, 0.00649131, -0.01293791, -0.00892267, -0.00068917, 0.00497844, 0.01956258, -0.00050606, -0.00257238, -0.00055027, -0.00621071, -0.00196548, 0.0047599, -0.00249819, -0.00130594, 0.00351272, 0.00393477, -0.00781339, 3.839e-05, -0.0013243, 0.00814599, -0.00450513, -0.00019502, 0.00971848, 0.00088275, 0.00108356, 0.00174856, -0.00066974, -0.00728269, -0.00804304, -0.00640469, 0.00433866, 0.00726047, 0.00713864, -0.00802259, 0.00373247, -0.00722586, -0.00631376, 0.00143768, 0.00434867, 0.00150811, 0.00540037, -0.00345689, -0.0019061, -0.01402809, -0.00101435, 0.00920251, -0.0026633, 0.00292446, 0.00118951, 0.00317917, 0.00657874, 0.00663549, -0.00782226, -0.00683783, -0.00845238, 0.00556104, 0.00278797, 0.00485034, -0.00057292, 0.00553767, 0.00363777, -0.00628599, -0.00345614, -0.0050499, 0.00598782, 0.00559472, 0.00663364, -0.01037452, -0.00374396, -0.00633215, 0.00068535, 0.00535436, 0.00159032, -0.00465163, -0.0013101, 0.00033455, 0.00023346, -0.00289247, -0.00295453, -0.00733615, 0.00217045, 0.00991679, -0.01079466, 0.002323, 0.00164219, 0.00133535, -0.0067063, 0.00159106, 0.00679538, 0.0054508, -0.0031392, -0.00328191, 0.00149129, 0.00044511, -0.00467202, -0.00058239, -0.01016548, 0.00196771, 0.01360194, -0.00901604, 0.00592144, 0.0120106, -0.00360609, -0.00516492, 0.00027997, -0.00533763, -0.01088439, 0.00707496, 0.00580448, -0.00426648, 0.01080352, -0.00877787, -0.00153546, 0.00932746, -0.00497048, -0.00311303, -0.01237158, 0.00881236, 0.00627927, -0.00558288, 0.00441633, -0.00272788, 0.00323591, -0.0036731, 0.00197075, -0.00595267, 0.0013595, 0.00308745, 0.00178196, -0.00617455, 0.00270859, 0.00170548, 0.00028224, -0.00339792, -0.01120829, -0.00026668, 0.00386715, 0.00183219, 0.00640206, -0.00680691, 0.00501043, 0.00047932, 0.00109966, -0.00519186, 0.00584305, 0.00080274, -0.00311722, 0.00441997, -0.00438102, -0.00328764, 0.00338589, 0.00034314, 3.186e-05, 0.00460641, 0.00198967, -0.00024712, -0.0006339, -0.00215979, -0.00386489, 0.00633557, 0.0090208, -0.0083726, -0.00440114, 0.00044251, 0.00278601, 0.01049626, -0.00129172, -0.00295787, -0.00694806, 0.01303121, -0.01106372, -0.01148264, 0.01508124, -0.00421221, -0.00669643, 0.0055208, 0.00529778, -0.00839005, -0.00559765, 0.00524399, -0.00648525, 0.006952, 0.00422155, -0.00228963, -0.00069613, 0.00512799, -0.0221272, -0.00456883, 0.00750067, 0.01375106, -0.00474496, -0.00057082, 0.00188435, -0.00038921, -0.00245922, 0.00623575, -0.00156832, -0.00480543, -0.00485151, -0.00245162, 0.00710868, 0.00184668, 0.00265174, -0.00149824, 0.01425573, 0.0003562, -0.01589456, 0.00608252, -0.00170534, -0.0003997, -0.00135458, 0.00286488, 0.00392619, 0.00453824, -0.00763679, 0.00073014, -0.0037429, -0.00280797, -0.00511827, -0.00788213, 0.00492904, -0.0045607, -0.00208189, -0.00119489, 0.01247477, -0.00794262, 0.00961976, -0.00262929, -0.00725201, 0.0058155, -0.00944412, 0.00996418, -0.0019813, 0.00427884, 0.00630125, -0.00536181, -0.00503482, 0.00415365, -0.00716194, -0.01217702, -0.00958934, 0.0131636, 0.00016511, 0.0102322, -0.0138392, 0.01167289, -0.00088207, 0.00789176, 0.00106064, -0.00094326, 0.00202709, -0.00207306, -0.00812355, -0.01430561, 0.00467196, 0.00702388, 0.0044157, 0.00183928, -0.00448114, -0.00247509, 0.00506786, -0.00443927, -0.00836558, -0.00366908, 0.00478409, 0.00063779, 0.00104799, -0.00814784, -0.00975111, 0.01346613, -0.02312891, 0.01693105, -0.00094316, 0.0092508, 0.01063034, -0.00650953, -0.00840536, -0.00508278, 0.00199584, -0.00134114, 0.00368039, -0.00327807, 0.00102227, 0.00163565, -0.00413095, -0.00566145, 0.00666001, -0.00035616, -5.319e-05, 0.00048869, -0.00322548, 0.00822777, -0.00263426, -0.00212957, -0.00347669, 0.00076515, -0.00124508, -0.00276425, -0.00736267, 0.0079453, 0.00906489, -0.00788297, 0.00405492, -0.00516258, -0.0019734, -0.0012055, 0.00418729, 0.00352668, -0.0067479, 0.00579243, -0.0014255, 0.00019629, -0.0021295, -0.00319787, 0.00677138, -0.00993348, 0.00142902, -0.00254681, 0.00043879, 0.00386741, -0.01588915, 0.00352498, 0.01042774, 0.00192547, 0.00143441, 0.0060372, -0.01015013, 0.01075524, -0.00396997, -0.0045951, 0.00028513, -0.00066804, 0.00630028, -0.01031041, 0.00267159, 0.00162396, -0.00515571, 0.01003137, 0.00473971, 0.00302696, -0.0012112, -0.01119973, -0.0074572, -0.00081119, 0.00416108, 2.43e-05, -0.00801932, -0.00755926, 0.00485575, -0.00407824, 0.01224813, 0.00305182, -0.00108478, -0.00169454, 0.00159851, 0.00686192, -0.01133942, -0.00086331, -0.01412018, 0.00821494, 0.0023701, -0.00285013, -0.00167113, 0.00296829, 0.00402715, -0.0094842, 0.00221676, 0.00109641, 0.00640342, 0.00025196, -0.0037611, 0.00188147, 0.00130621, 0.00093411, -0.01096808, -0.00631048, 0.01296491, 0.00098687, -0.00357392, -0.00551198, 0.00743522, 0.00500035, 0.0046194, -0.00179633, -0.00683304, -0.00172722, -0.0099368, -0.01233672, -0.00083651, 0.00676889, 0.01220283, -0.00342884, 0.00934218, 0.00493703, -0.00375096, -0.00074501, 0.0029354, -0.00825956, -0.00568567, 0.00859268, 0.00139262, 0.00386136, 0.00142832, 0.00229451, -0.01241489, 0.00532796, -0.00170059, -0.0105947, 0.00465673, -0.00036601, 0.00197422, 0.00786209, -0.00280124, -0.00066558, -0.01033561, -0.00346626, 0.00915663, 0.00412909, 0.00296889, 0.00447707, -0.00769209, 0.01360198, -0.00395674, -0.01447154, 0.0011786, 0.01310901, -0.00614465, -0.00389358, -0.00538134, 0.00954149, 0.00454892, 0.00061613, 0.00626124, -0.00175014, -0.01464755, -8.957e-05, 0.00309292, -0.00814502, 0.00589307, 0.00213523, 0.00313675, -0.00589884, 0.00828367, 0.00646676, -0.00407778, -0.0072847, -0.0077942, 0.0036854, 0.00078239, -0.00463552, 0.00193221, -0.00099495, 0.00285727, 0.00489285, -0.00775064, 0.00081821, -0.00034551, -0.00542069, 0.00945327, -0.00995219, -0.00214973, 0.00262756, 0.00733073, -0.00719811, -6.756e-05, 0.00450714, 0.00308978, -0.00015738, -0.00241506, 0.00325772, -0.01498702, 0.0087978, 0.0076833, -0.00299144, 0.00156312, -0.00110984, 0.00157208, -0.00193759, 0.00098597, 0.00308203, 0.00303834, -0.00539718, -0.00095138, 0.00010822, 0.00982709, -0.0018875, -0.00806346, -0.00217518, 0.0004358, -0.0108837, 0.01456123, -0.00092319, -0.00560339, 0.00191845, 0.0021478, -0.00167456, -0.00021061, 0.001816, -0.00472681, 0.00791473, 0.00280515, 0.00137563, -0.00334142, -0.00062053, -0.00735839, 0.00232992, 0.00786074, -0.0052305, -0.00386244, -0.00195642, -0.00432553, 0.00436651, -0.00313637, -0.00614738, 0.00534453, -0.00192583, -0.00903435, 0.00830566, 0.0046996, -0.01065183, 0.00791699, 0.00305099, -0.00137743, 0.00570222, 0.00811475, -0.01770434, -0.00122619, -0.00611083, 0.00627101, 0.00422971, -0.00013478, 0.00098686, -0.00581939, 0.00258222, 0.00953241, -0.00589589, 0.00457038, 0.00046398, -0.00951713, 0.00385137, 0.00265693, 0.00034852, 0.00257623, -0.00920274, 0.00209522, -0.00029999, 0.00519321, 0.00556429, 0.01113719, -0.01612561, 0.01301297, 0.00256476, -0.01179099, -0.00317379, 0.00776032, -0.01130313, -0.00185394, -0.00301117, 0.00257944, 0.00025156, 0.00697527, 0.00078359, -0.00251982, 0.00044848, 0.00303689, -0.00449879, 0.00015512, 0.00188051, 0.00195261, 0.00013348, 5.048e-05, 0.00485604, -0.0040764, -0.00937886, 0.00800283, 0.00360484, 0.00281388, -0.00492476, 0.00664419, -0.00791783, -0.00307316, 0.00191855, 0.00238929, -0.00134341, -0.00053864, 0.00424518, 0.00758483, -0.00540947, -0.00943186, 0.01018191, -0.00738367, -0.00970799, 0.00732506, 0.00068875, -0.00160766, -0.00103864, -0.00421131, -0.00141713, 0.00241176, -0.0057355, 0.00761226, 0.00107296, -0.00305137, -0.00525015, -0.00150052, -0.00583128, -0.00194477, 0.00763068, 0.00077998, 0.00582369, -0.00010682, -0.00359608, 0.00211241, 0.00826192, -0.0056062, 0.00239651, -0.00384976, 0.00717175, -0.00483311, -0.00293675, 0.00786906, -0.00878424, -0.00402053, 0.00346965, 0.00830286, 0.00205662, -0.01027788, 0.01037997, 0.00060032, -0.00722638, -0.00238278, 0.00736115, -0.0020578, 0.00180446, 0.00048185, -0.00122224, 0.00344515, -0.01079535, -0.00385178, 0.0026828, 0.00290768, -0.00586376, -0.00144018, 0.00283192, -0.00138782, -0.01248406, 0.00052696, 0.0104791, 0.00041263, 0.0073093, -0.0011007, -0.00902988, 0.00271983, -0.00663153, 0.01373215, 5.47e-06, -0.00366002, -1.073e-05, -0.00954714, -0.0034369, 0.00200897, 0.00441384, -0.00145817, 0.00051025, -0.00302627, 0.00101065, -0.00082406, -0.00118116, 0.00440416, 0.00147646, -0.01304116, 0.00550424, 0.00512167, 0.00524963, -0.00921183, 0.00689618, 0.00957338, -0.0018654, -0.01085102, 0.00138029, 0.0005473, -0.00106663, 0.00305316, 0.00117688, -0.00409978, -0.00107966, 0.00286341, -0.00570699, 0.00174191, 0.00596157, 0.00154257, 0.0091756, -0.01766227, 0.00688043, -0.00947423, -0.00248174, 0.0061765, 0.00187128, 0.00492602, 0.00349137, -0.00530496, 0.0003089, -0.01259255, 0.00155047, 0.00991187, 0.00925259, -0.01440677, 0.01176139, -0.00240092, 0.0047272, 0.01020282, -0.00858623, -0.00721912, -0.00708809, 0.01162994, -0.01275879, -0.01127104, 0.00062555, 0.00547742, 0.01467746, 0.00232149, -0.00137751, 0.00304985, -0.00417857, 0.00034563, -0.00515846, 0.00763334, -0.00394109, 0.00150651, 0.01159838, -0.01088161, -0.00493578, 0.00195051, 0.01023092, -0.0073221, 0.00157042, -0.00636604, 0.001716, -0.00215214, 0.0075908, 0.01017786, 0.00210434, -0.01745207, -0.00371135, -0.00944293, 0.01012547, 0.00300746, 0.00234029, -0.00269486, -4.049e-05, -0.00277133, -0.00085282, 0.0015321, 0.00399327, -3.39e-06, 0.00136448, -0.00291264, -0.00627727, 0.00174781, 0.0068163, -0.00262205, 0.00879503, -0.0129336, 0.00262351, 0.00270893, 0.00280506, -0.00454389, 0.01356664, -0.00966935, -0.0072785, -0.00238888, -0.00624293, 0.00120198, 0.00275482, -0.00431489, 0.00371668, 0.00061312, 0.00689778, -0.0055559, 0.00025777, -0.00060485, 0.00297285, -0.00168927, -0.00566978, 0.00932628, 0.00630121, -0.00713406, 0.00089026, -0.00718087, 0.00313557, 0.00353649, -0.00483498, -0.00590068, -0.00034517, 0.00083255, -0.00089694, -0.00235883, 0.00821364, -0.00387342, -0.00944067, -0.00294814, 0.00737631, -0.0054226, 0.00023052, 0.00324841, 0.00657721, -0.0057373, 0.00937599, -0.00686283, -5.826e-05, 0.01224614, -0.00752204, -0.00536287, -0.00369316, 0.00351017, 9.468e-05, 0.00857596, 5.122e-05, -0.00198084, -0.00738187, 0.0076889, -0.00734119, -0.00267843, -0.00249027, -0.00111148, -0.00445352, 0.00794773, 0.00340793, 0.00583252, -0.00242985, -0.00058039, 2.565e-05, -0.00013648, -0.00976902, -0.00490402, -0.00707135, 0.00532782, 0.00244492, -0.00186064, -0.00789834, 0.01572839, -0.00470097, -0.00909197, 0.00476509, -0.00412667, 0.00091701, 0.00602524, 0.00213199, 0.00047495, 0.0051344, 0.00753617, 0.0001211, -0.01572992, 0.0045518, -0.00286618, -0.00737776, 0.00697619, 0.00140275, 0.0064765, 0.01087088, -0.01249871, -0.00514393, -0.00662348, 0.00099412, 0.00264365, 0.00038514, 0.00877595, 0.00275665, -0.01236353, 0.00672492, -0.00878665, 0.00131875, 0.00057242, 0.00042232, -0.0005078, -0.00420925, 0.00769203, 0.0050913, -0.01463614, 0.00821, 0.00729656, -0.01307726, 0.00120348, 0.01107117, 0.01046375, -0.01010393, -0.014214, 0.00296893, 0.00446498, -0.00506689, -0.00752146, 0.00787082, 0.00435773, -0.00981886, -0.00233735, 0.00495855, 0.0003024, -0.00918125, -0.00080917, 0.00225416, 0.00599984, -0.00794582, 0.00064564, 0.00654795, 0.0073518, 0.00436516, -0.00978097, -0.00303972, -0.00603728, -0.00314816, 0.01045004, 0.00813297, -0.00338563, -0.00466001, 0.00131766, -0.00011398, -0.00317728, 0.00083759, -2.852e-05, -0.00720139, 0.00690618, 0.00221915, 0.00751229, -0.00751567, -0.00391806, 0.00402342, -0.00074335, -0.00487345, -0.00199958, 0.00104773, 0.0018465, -0.00116364, -0.00272015, 0.00178757, -0.0011769, 0.00141673, 0.00109459, -0.00432503, 0.00417778, 0.00511978, -0.00099969, -0.00429201, -0.00250771, 0.00967586, -0.01172057, 0.00564435, 5.046e-05, -0.00268238, -0.00264709, 0.00612618, 4.339e-05, -0.00239814, -0.00193785, -0.00670375, -0.00018333, 0.00506996, -0.00361498, -0.00178076, 0.00339242, 0.00124924, 0.00070989, -0.01131753, 0.00602594, -0.00062824, -0.0042824, 0.00615461, 0.00630667, 0.00115085, -0.00792854, -0.00455202, 0.00706925, -0.00080587, 0.00151547, 0.00398347, -0.00268685, -0.00777539, 0.01308114, -0.00293131, 0.00295458, -0.00638497, 0.00040632, 0.00865058, 0.00066758, -0.00282749, 0.00460088, -0.01201046, 0.00320256, -0.0073572, 0.00464715, -0.00117078, 0.00686035, -0.00929112, -0.00274266, 0.00414279, -0.00129056, 0.0039349, 0.00905193, 0.00021156, -0.00595105, -0.00169001, -0.00543727, 0.00138395, -0.00236769, -0.00832385, 0.00725032, -0.00842928, 0.00549142, 0.00427333, 0.00061587, -0.0046869, -0.00223525, 0.00696568, 0.00150042, -0.00287312, -0.00182648, 0.00357069, -0.00524706, 0.00843225, -0.00522234, -0.00305554, 0.00450483, 0.00279334, -0.00708174, 0.0004213, -0.00310549, 0.00078591, 0.00385267, 0.00604238, -0.00395358, -0.00419159, 0.00801589, 0.00521817, 0.00099616, -0.01575412, -0.00259971, 0.00192664, -0.00184424, 0.00046059, 0.01385769, 0.00165398, -0.0081068, -0.00392355, -0.00993135, 0.00407208, -0.00525547, -0.00505155, 0.00286091, 0.00115279, 0.002553, -0.00068611, 0.00147766, -0.0094714, 0.00495208, -0.00395268, 0.00174291, -0.00338877, 0.00995518, -0.00128638, -0.00345988, -0.00796639, 0.0020721, 0.00012814, -0.00034559, -0.00199726, 0.00797785, -0.00645808, -0.00077597, 0.00517523, 0.00642494, 0.00295878, -0.00785594, -0.00332794, 0.00226658, 0.00187932, -0.00644981, -0.00553389, -0.0041238, 0.00633918, 0.00404782, 0.01048112, 0.00072103, -0.00087113, -0.00281627, -0.00510431, 0.00423089, -0.00599689, -0.00183098, 0.00533062, -0.00016494, -0.00056376, -0.00209333, -0.00080384, -0.00282786, -0.02100863, 0.00471777, 0.00906116, 0.01512403, 0.00062946, -0.00396187, -0.00828569, 0.00449573, -0.00414001, -0.00121078, -0.00094343, -0.00496221, -0.0035268, 0.01199026, -0.00508962, 0.00427973, -7.185e-05, -0.00242935, -0.00439558, 0.01040457, -0.0066424, -0.01442657, 0.0017708, 0.01447641, -0.00043117, 0.00159116, 0.00193001, -0.0085976, -0.00385749, 0.0066317, 0.00293388, -0.00686903, 0.0035684, -0.00123443, -0.00772449, 0.00152822, 0.00744942, 0.00276951, 0.00352054, -0.00066322, -0.01444722, -0.0075743, -0.02333822, 0.01172696, 0.01197295, -0.00469749, 0.00663693, 0.00426998, -0.01004844, 0.00314071, 0.0126643, -0.00083994, -0.00601272, -0.00147805, -0.0038292, -0.00700626, 0.00225913, -0.0042931, 0.00286579, 0.00027774, 0.00291039, 0.00896873, -0.01670137, 0.00386356, 0.01328322, -0.01145847, 0.00367562, -0.01075299, -0.00048661, 0.00224775, 0.00877946, -0.00861726, -0.00506202, -0.0006619, 0.00236196, -0.00029739, 0.00118401, 0.00629452, -0.00172757, -0.00674509, -0.00448581, 0.00638456, -0.00122413, 0.00068111, 0.00403205, -0.00663379, -0.00611573, 6.086e-05, 0.00358031, 0.00278715, -0.00090029, -0.00245287, 0.00062468, -0.00118795, -0.00159985, -0.00503948, 0.00417015, 0.0028631, 0.00048361, 0.00320184, 0.00030858, 0.00612562, -0.01677887, 0.00046663, 0.01064151, -0.00896216, 0.00202411, 0.00017235, 0.00466466, 0.0031901, 0.00317503, -0.00405852, -0.01035399, -0.0119303, 0.00769436, -0.00295713, -0.00668458, 0.01198871, 0.00840245, 0.00329936, 0.00336424, -0.00168305, -0.00710136, -0.00939075, -0.00229897, 0.01374671, -0.00529958, -0.01228182, 0.00835597, -0.00414365, 0.008816, -0.00265184, 0.00478185, 0.00860138, -0.00054762, -0.00248332, 0.00096353, -0.0016294, -0.00164, -0.00704482, 0.00160213, -0.01651248, 0.00168273, 0.00848319, -0.00145295, 0.00787522, 0.00057198, -0.0050762, -0.00559584, 0.0047203, 0.00129276, -0.0011931, -0.00248363, 0.00510861, 0.0080637, 0.00163742, -0.0048186, 0.00399584, -0.01338428, -0.00027942, 0.00429051, 0.01108059, -0.00598347, -0.00604537, -0.00521763, 0.00343763, 0.00068001, 0.00115526, -0.00736422, 0.00631591, -0.00061729, -0.00687555, 0.00790773, -0.00674513, 0.00688867, 0.00705091, -0.00195418, -0.0057816, -0.00584276, -0.00438738, 0.01111508, -0.00504322, 0.00310413, -0.00017244, 0.00013786, -0.00026974, 0.00715994, -0.00455847, -0.01085391, 0.00758638, -0.00062553, -0.00616835, 0.00713793, 0.00371921, -0.00318868, -0.0108001, -0.0144508, -0.00323491, 0.01745342, 0.00713232, 0.00137727, -0.00063758, -0.00708889, 0.00423104, 0.00317765, 0.00443385, 0.00410647, 0.00174035, -0.00294236, -0.01784679, -0.00898634, -0.00307291, 0.01561322, -0.0147106, 0.00047729, 0.00548598, -0.00136632, 0.00442971, -0.0075404, 0.00278093, 0.01282359, -0.01048485, -0.00096491, -0.00183916, 0.00264979, -0.00226723, 0.00322308, -0.00560267, 0.00086605, 0.00093685, -0.00321358, -0.00181799, 0.00528278, -0.00305352, 0.00171224, 0.00690234, -0.01876364, 0.0118216, -0.00191749, -0.01030469, 0.0076129, -0.00727933, -0.00075573, 0.00673799, 0.00551504, 0.00274855, -0.00232936, -0.00269219, -0.00884, 0.00503017, 0.00267996, 0.00475662, -0.01941959, 0.00102856, 0.00941422, 0.00084954, 0.00875119, 0.00062366, -0.00364103, -0.01513273, -0.00502003, 0.00641965, 0.00107631, 0.01803825, -0.00434851, -0.00419316, 0.00367652, -0.00930159, -0.00108416, 0.00435092, 6.599e-05, 0.00608967, -0.01135857, -0.00557897, 0.00651417, 0.00102299, -0.00462858, 0.01124749, -0.00114642, -0.01090204, -0.00503359, 0.00265521, -0.002432, -0.00048845, 0.01098592, -0.00730797, 0.00349965, 0.00014077, 0.00207084, -0.01002859, -0.00682921, 0.0001834, 0.00643392, 0.00635396, 0.00890592, -0.00089837, -0.00025809, -0.00477021, 0.00103092, -0.00507192, 0.00148834, 0.00551316, 0.0044202, -0.00226947, -0.00703779, -0.0006453, 0.00421337, -0.01091157, 0.00732201, -0.01196192, 0.00362555, -0.0082361, 0.00363295, -0.00128864, 0.0033342, 0.00870627, -0.00011029, -0.01192428, 0.0074373, -0.00406097, 0.00203906, -0.0055656, -0.01127504, 0.00880906, 0.00436892, 0.00145651, -0.00652787, -0.00894995, 0.01333119, 0.00564207, -0.00704083, -0.00511499, -0.00228484, 0.0004362, -0.00340499, 0.01009079, 0.01048043, -0.00624707, -0.01778965, 0.00909705, -0.00725877, 0.00344389, 0.00855204, 0.00288411, -0.00692643, 0.00167001, -0.00626144, -0.00209087, 0.00453735, 0.00602907, -0.00790806, 0.00912433, -0.00271966, 0.00402143, -0.00460305, 0.00419064, -0.00629992, -0.00057112, -0.00260189, -0.00372842, 0.00185661, 0.00373811, -0.0055557, 0.00096096, -0.00017438, 3.429e-05, 0.00577918, -0.00690248, 0.00771509, -0.00642253, -0.0015418, 0.00149489, -0.00429369, -0.00815886, 0.00263661, -0.00142385, -0.00013524, 0.01018113, 0.00907203, 0.00087861, -0.00928558, 0.0067921, 0.01517627, -0.00481517, -0.02313663, -0.00134236, 0.00478762, -0.00080562, 0.00128557, -0.00757384, 0.00099974, 0.00084324, 0.00997826, -0.00671688, -0.00280243, -0.00761339, 0.00083484, 0.00132434, 0.00381172, -0.00148499, 0.00873579, -0.00067882, 0.01143623, -0.00341705, -7.927e-05, -0.02088655, -0.00408004, -0.01007844, 0.00734795, 0.00893188, -0.00272392, -0.00196802, 0.0016982, 0.00130052, 0.00961711, -0.00260743, -0.00876822, -0.00531435, -0.00102725, 0.0049189, 0.00056113, -0.00614425, -0.00372875, 0.00814058, -0.00695657, 0.00489293, 0.00277433, -0.00798903, 0.00224165, 0.00572967, -0.00177643, 5.819e-05, 0.00039927, 0.00510719, 0.00282392, 0.00153517, -0.00381353, -0.00413465, 0.00303086, -0.0033179, 0.00124871, 0.02191691, -0.00278499, -0.01260241, -0.00929626, -0.00523001, 0.00166583, 0.00345992, 0.011527, -0.00019719, 0.00042809, -0.00158393, -0.01030331, 0.00490099, -0.00802081, -0.0076843, -0.00148728, 0.000917, 0.00738167, -0.00376689, -0.00370059, 0.00198043, 0.01286459, -0.0014997, -0.00851489, -0.0082269, -0.00117812, 0.00415948, 0.0017118, 0.01257486, -0.00240071, -0.00136417, -0.0153489, -0.00217123, 0.01365009, -0.00510305, -0.00139869, 0.01451437, -0.01352518, -0.00168867, -0.00209064, -0.0013928, 0.00256827, -0.00713802, 0.0104163, -0.00236159, -0.00415016, 0.01178024, -0.00724228, -0.0026361, -0.00310285, -0.00504219, -0.00148789, 0.00556241, 0.00267076, 0.00417852, -0.0066291, -0.00525703, 0.00461786, 0.00782942, -0.00688867, -0.00184208, -0.00287523, 0.00887676, -0.00250705, 0.00473835, 0.00012511, -0.00425556, -0.00529868, 0.01496226, -0.01050498, 6.777e-05, 0.0079435, -0.00429023, 0.00274592, -0.00733459, -0.00076269, 0.00300439, -0.00505366, 0.00551518, 0.00436141, -0.00314624, 0.00191742, -0.00042945, -0.00521539, -0.00133049, 0.0059946, 0.00435156, -0.00148346, -0.00323098, -0.00465993, -0.0034267, 0.00810366, -0.00234159, -0.0017924, 0.00586773, -0.00254959, 0.00307046, -0.01279585, -0.00416691, -0.00295189, 0.01134153, -0.00128559, 0.00469668, -0.01101747, 0.00223711, -0.00448435, -0.00446264, 0.01165241, -0.00124175, 0.00084784, 0.00619048, -0.00816638, -0.01096034, 0.00098214, 0.00374658, -0.0083362, 0.00344498, -0.0003973, 0.01338331, -0.0104084, -0.00196148, 0.00750801, -0.00589349, -0.00010021, 0.00759185, 0.00362529, 0.01343289, 0.00242844, -0.00776045, 0.01325764, -0.01085897, -0.00093264, -0.01112457, 0.00508787, 0.00584154, -0.00672056, -0.00128833, -0.00223982, -0.00038787, -0.00288945, 0.00828734, -9.426e-05, -0.01544758, -0.00337173, 0.0090948, -0.00391214, 0.00380438, 0.00905087, -0.0077977, -0.00915737, -0.00453107, 0.01321372, 0.00230406, -0.00978453, 0.0002718, -0.00252861, 0.00428545, -0.00460434, 0.00479649, -0.00569117, 0.00148819, 0.00157236, -0.00315229, -0.00850728, -0.0010267, -0.00099247, 0.00102931, 0.01015231, -0.00960018, 0.00420741, -0.00046401, -0.00139136, 0.01002135, -0.00489471, 0.00226269, -0.00321367, 0.00563007, -0.00231471, -0.00621951, 0.00216966, 0.00135648, 0.00220314, 0.00511012, 0.00379525, -0.00590667, -1.588e-05, -0.00155567, -0.00783488, 0.0023613, 0.00503543, 0.00484972, 0.00766204, -0.0138103, -0.00824226, -0.00802881, 0.0101169, 0.0025411, -0.00129874, 0.00479015, 0.00130439, 0.00409472, 0.00126159, -0.01259068, -0.00498362, 0.01832481, -0.00296218, -0.01330942, -0.00012036, 0.00115042, -0.00115282, -0.01569378, -0.0003915, 0.00260881, 0.00508963, -0.00429359, 0.00525685, 0.0043069, 0.00107307, 0.00624924, 0.00331761, -0.01276452, -0.00466397, -0.01134435, 0.01922352, -0.01283413, -0.0002875, 0.00301001, 0.0104363, 0.00900125, -0.00097284, -0.00898325, -0.00072082, 0.00602145, 0.00471878, -0.00824349, 0.00022716, 0.00458262, -0.01225133, -0.01250274, -0.00110342, 0.00192557, 0.00599116, -8.072e-05, -0.01289852, 0.01728456, -0.00830425, 0.00459501, 0.00523994, 0.00473844, 0.00634131, -0.01201423, -0.00225662, -0.00458207, -0.00585144, -0.00314047, 0.01472567, -0.01198979, 0.00597245, 0.00979879, 0.01861775, 0.0072743, -0.01001667, 0.00521904, -0.01084462, -0.00404017, -0.00902505, -0.012849, 0.014981, -0.00058997, -0.00264233, -0.00118929, -0.00207203, 0.00729656, -0.00701996, 0.00539964, 0.00645222, -0.0060548, 0.00850692, -0.01007489, 0.00374437, 0.00136284, 0.00056425, -0.00677148, 0.01094984, -0.00257585, -0.00181039, -0.00180674, -0.00914254, 0.00889789, 0.00884942, -0.0063508, -0.0003208, 0.00081102, -3.7e-07, -0.00403604, 0.00601289, -0.00333074, 0.0065496, -0.00019292, -0.00246965, -0.00516112, -0.00316443, 0.00105181, -0.00907265, 0.01077597, -0.00489241, -0.00132959, 0.00683892, 0.01031407, -0.0159052, 0.00437818, -0.00506682, -0.00567825, 0.00092134, 0.01379353, 0.00624534, 0.00181114, -0.01101951, 0.00586753, -0.00087094, -0.0034749, 0.00056227, -0.002148, -0.00357425, -0.0016764, -0.00114372, 0.01612294, -0.00754346, 0.00328264, -0.00057119, -0.01004151, 0.00595234, -0.00555004, 0.00522371, 0.00189197, -0.00193693, -0.00146265, -0.01197837, 0.00438322, 0.01320506, -0.00466149, -0.00843488, 0.00907398, 0.00848065, -0.00518733, -0.00513708, 0.00364952, 0.0061299, -0.01360387, 0.00321698, 0.01141374, 0.00490017, -0.01162654, 0.00246445, -0.01015483, -0.00900689, 0.01212571, 0.00342488, -0.00274388, -0.00862181, 0.00364929, -0.00492505, 0.01072914, -0.00310035, -0.00049067, -0.00475108, 0.00041872, 0.00523664, -0.00093317, 0.00318842, -0.00299218, 0.0025022, 0.00043676, -0.00725869, 0.00203927, -0.0069026, -0.00021533, 0.01058377, -0.00382567, 0.00405447, 0.00383732, 0.00682273, 0.00736943, -0.02310518, 0.00343701, -0.00991478, 0.0041638, 0.0006374, -0.00710966, 0.00076327, 0.00610129, 0.0042259, -0.00525792, -0.00437109, -0.0005725, -0.00163825, 0.00542443, 0.00268626, 0.00190664, -0.00946505, 0.00013354, -0.00444551, 0.01630699, 0.00315893, -0.00874777, 0.00506506, 0.00499295, 0.00231886, -0.00563212, -0.00725834, -0.00836553, 0.0043256, 0.00756074, 0.00410204, -0.00402842, -0.00061083, -0.00241529, 0.00100874, 8.54e-05, 0.00154301, 0.02317359, -0.00594791, -0.01313813, 0.00462109, -0.0024394, 0.00065449, -0.01006062, -0.00685492, -0.00429304, 0.0029907, -0.00278024, -0.00188807, 0.00631624, 0.00662861, 0.00941864, 0.00041886, -0.00238257, -0.00188568, 0.0014177, -0.00747395, 0.00263893, -0.00354989, -0.00641908, 0.00381586, -0.00153884, -0.00194768, 0.00564265, 0.00213069, 0.00224441, 0.00052782, 0.00127455, -0.01242929, 0.00952741, -0.009151, 0.00977594, 0.00217668, -0.00289296, -0.00595749, 0.00206562, -0.00082111, -0.00386708, 0.00910088, -0.01108107, -0.00692905, 0.01365104, -0.00024819, 0.00191524, 0.00776671, -0.00790973, -0.00691415, -0.00025165, -0.00397703, 0.00254242, 0.00676981, -0.0062842, 0.00987624, 0.00854182, 0.0011837, -0.0058052, 0.01228788, -0.00413971, 0.00272898, -0.01833312, -0.00856543, -0.00392362, 0.01077091, -0.0065297, 0.00418411, -0.00348063, 0.00953047, 0.00761185, -0.00295882, -0.00549595, -0.0048805, -0.00177756, 0.00931885, -0.00498822, 0.00423565, 0.00035915, 0.00445916, 0.00446617, -0.00742561, 0.00167315, -0.01127846, -0.00581679, -0.00846267, 0.00763749, 0.00585115, 0.01135245, -0.00512452, -0.00805431, -0.00612052, 0.00574787, -0.00113742, 0.00638686, 0.01083609, -0.00699585, -0.01030347, 0.00779652, 0.00047177, 0.00717179, -0.01035973, -0.00536584, -0.01171356, 0.00943105, -0.00915908, 0.00299198, 0.00890242, -0.00837714, -0.00920578, 0.00697835, 0.00613007, 0.01384026, 1.383e-05, -0.0061876, 0.00472647, -0.00548418, -0.00854955, 0.00228067, -0.01590338, -0.01467424, 0.01246361, 0.00567457, 0.00768211, 0.00305826, -0.00153984, 0.01233957, -0.00494976, 0.00448466, -0.00606683, -0.01063934, 0.01212584, -0.0117888, -0.00995704, -0.00036225, -0.00064058, -0.00249375, 0.01287998, -0.00665074, 0.00632674, 0.00365341, 0.00929777, -0.00892097, -0.00555821, 0.005361, 0.00112167, -0.00836752, -0.0011945, -0.01083214, 0.0022173, -0.00659481, 0.00507082, 0.01479376, -0.00543454, 0.00024049, -0.00181224, 0.00594904, -0.01243353, 0.00301782, 0.00203562, 5.524e-05, -0.00767919, 0.00155627, 0.01162226, -0.0006602, -0.00888209, 0.00107111, 0.00198766, 0.00228006, 0.00776471, -0.00820903, 0.00352644, -0.00807878, -0.00121732, 0.00535725, 0.00301409, -0.00074039, 0.00215727, 3.254e-05, -0.00020315, -0.00639527, 0.00600236, -0.00287157, 0.00379739, -0.00309595, 0.00203404, 0.0068527, -0.00629017, -0.00286421, -0.00360339, -0.00393811, 0.00341608, -0.00590505, 0.01329356, -0.00751657, 0.0049644, -0.00581609, -0.00680341, 0.00177657, -0.01327733, -0.00404928, 0.01122895, 0.01730087, -0.00497325, 0.00646964, 0.00132837, 0.00159619, 0.01583534, -0.0056521, -0.01703117, 0.00654742, -0.00064572, -0.00833509, -0.00385632, -0.00012762, -0.00213233, 0.00803421, -0.00151565, -0.00248721, -0.0057162, -0.00317877, 0.00681214, 0.00032543, 0.00146602, 0.01100308, 0.00103273, -0.00211712, -0.01062925, 0.00249075, -0.00151208, -0.00330435, 0.0049165, -0.0055386, -0.00323827, 0.0141563, 0.00235981, -0.00255655, -0.00972361, 0.00150329, 0.00572099, 0.00203267, -0.00135106, -0.00243438, 0.00516936, -0.01556633, -0.00468186, -0.00152148, 0.00384441, -0.00278123, -0.0002779, 0.01115878, -0.01257905, 0.01099087, 0.00203838, -0.00808198, 0.00467233, -0.01554408, 0.00175885, 0.00373021, 0.01125268, -0.00512242, -0.00332981, -0.00729215, 0.00893019, -0.00155036, -0.00662111, 0.00960518, -0.00097878, 0.00151407, -0.01053282, -0.00627918, -0.00088672, 0.00872118, 0.00179101, -0.00147694, -0.00033632, -0.0116347, 0.01414061, 0.0014462, -0.00466638, 0.00394927, 0.00144719, 0.00432709, -0.00582046, -0.00741041, 0.00993048, -0.0083187, -0.00076659, 0.00248003, -0.00268313, 0.00059639, 0.00131139, -0.00519957, 0.00197276, 0.00562967, -0.00786689, 0.00117507, -0.00771789, 0.00098175, 0.00175673, 0.00569014, -0.00444738, -0.0005981, -0.00909769, 0.0010105, 0.00151037, 0.00811692, 0.00427222, -0.00226206, -0.00170738, 0.00551931, 0.00424171, 4.908e-05, -0.01092673, 0.00528331, 0.00092403, 0.00560516, 0.00430032, -0.012363, -0.00540807, -0.00126081, 0.00561476, -0.00266568, -0.00031233, 0.00594872, -0.0023011, 0.00213805, -0.00534117, -0.00169035, 0.0120432, -0.00990567, -0.00518162, 0.00867738, -0.01063754, -0.0008933, 0.00737765, 0.00135698, -0.01264535, -0.00456679, -0.00738543, 0.00836498, 0.00417501, 0.00883986, -0.0082837, 0.00358875, 0.00518875, -0.00901723, 0.0097161, 0.00059205, -0.00612841, 0.00232576, -0.00514403, -0.01062105, 0.00326688, 0.0041295, -0.00233427, 0.00612801, -0.00521238, 0.00750004, 0.0015413, -0.00434987, -0.00583463, -0.00169781, 0.00638163, -0.00599082, -0.0018732, 0.00266528, 0.00200352, -0.00051416, -0.0017604, 0.00279987, -0.00483245, 0.00944515, 0.00775049, -0.00022485, -0.00743183, -0.00710251, 0.00369855, -0.00116874, -0.01173656, -0.00059746, 0.01328933, 0.00641466, 0.00092913, -0.0071376, 0.00847132, -0.00699902, -0.00508374, -0.01405706, 0.00363675, 0.01089751, 0.00056208, -0.01082085, -0.00207894, 0.00583678, 0.00144275, -0.00653997, 0.00525589, 0.00394326, -0.00638191, 0.00215747, 0.00827626, -0.00805123, -0.00173997, -0.00540273, 0.00763894, 0.00884974, -0.00763219, 0.0001529, -0.00305302, -0.00188768, 0.00676666, -0.00689301, -0.00365535, 0.00180932, 0.00233212, 0.00123123, 0.01213996, -0.01429626, 0.0005307, 0.00235317, -0.00044579, -0.00511555, 0.00346461, -0.00346358, -0.00558969, 0.01150276, -0.0084032, -0.00278195, 0.00215664, -0.00415729, -0.00086656, 0.00509498, 0.00779612, 0.00066485, -3.882e-05, -0.00084348, 0.00359893, 0.01065681, -0.00374114, -0.01152272, 0.00493076, -0.00280877, -0.00480073, 0.00441829, -0.00711717, -0.00226362, 0.00610497, 0.0008986, 0.00403265, 0.00459459, -0.00644128, -0.00252356, 0.01015943, -0.01324898, -0.00048678, 0.01359476, 0.0006663, -0.01265987, -0.00252388, -0.00446646, 0.00493959, -0.00087961, -0.00557423, -0.00655512, 0.00669119, -0.00048309, -0.00339611, 0.00978881, 0.00854691, 0.00533424, -0.00468977, -0.00066645, 0.00270161, -0.01226949, 0.00092978, 0.012541, -0.01003826, -0.0063513, 0.00557997, -0.01541696, 0.00661554, 0.00367489, -0.02267391, 0.00500761, -0.0033516, 0.01635346, 0.00611685, -0.0015708, 0.00214567, 0.00026422, -0.00188646, -0.00171336, -9.926e-05, 0.00107444, 0.00069919, -0.00080902, -0.00668755, -0.0026748, 0.00484425, -0.00590287, 0.00546597, -0.0059872, 0.01409586, -0.00805489, 0.0042016, 0.00824073, -0.00223101, 0.00454128, -0.01167327, 0.0038579, -0.00064228, -0.00091771, -0.00156078, -0.0061698, 0.00346648, 0.00309452, 0.00435794, 0.00681694, 0.00142727, -0.00221154, -0.00066752, 0.00219867, -0.00389193, -0.00137726, -0.00770643, -0.00573704, -0.00218048, 0.0046215, 0.00691868, -3.9e-06, 0.00135921, 0.00816584, -0.00896324, -0.00740944, 0.00950443, -0.00011396, 0.00280874, -0.00627965, -0.01330054, -7.965e-05, 0.00346661, 0.00146147, 0.00906988, 0.00337286, -0.00589168, -0.01293959, 0.00310417, 0.00837889, -0.00163414, -0.00568391, 0.01073559, -0.0055225, 0.00370849, -0.00111889, -0.00499105, 0.00479769, 0.00150637, 0.00153767, -0.00351845, -0.00010926, -0.00417169, 0.00835308, -0.0007184, -0.00423149, 0.00445188, -0.00794315, 0.00117445, -0.00459723, 0.00307128, 0.00822777, -0.00254871, -0.0010326, -0.00208762, 0.00264564, 0.00030506, 0.00852746, 0.00523473, -0.00546765, -0.00390112, -0.00661376, -0.00168765, 0.00508287, -0.00227761, -0.00450673, 0.00543124, -0.00477827, 0.00013849, -0.00493456, 0.00759198, 0.00239453, -0.00663161, -0.01035011, 0.00838443, -2.003e-05, -0.00014302, 0.01099157, -0.0006587, 0.00246173, -0.01379214, -0.00330023, -0.00190441, -0.00883288, 0.00877216, 0.00865703, -0.00693364, -0.01357676, 0.00019939, 0.00998601, -0.00532425, 0.00339698, -0.00522142, 0.0044831, -0.00113571, 0.00411656, -0.00414094, 0.00466565, -0.00236754, -0.00483363, 0.0050413, 0.00231339, 0.00519397, -0.01133909, 0.00341085, -0.00441022, -0.00752145, 0.00671982, -0.00314355, 0.0035626, 0.00200811, 0.01556402, -0.00188107, -0.00419922, -0.00734345, -0.00280242, -0.00377103, 0.00174644, -0.00017371, -0.00325118, 0.00181912, -0.00563842, 0.00040987, 0.00051061, 0.00850303, -0.00156729, -0.00523987, 0.00517415, -0.00714344, -0.00080598, 0.00205087, 0.01061665, -0.00297685, -0.01485741, 0.00800931, 0.00198625, -0.00146021, 0.0091052, -0.00170246, -1.436e-05, -0.00046638, 0.00192711, 0.00028723, 0.00546922, -0.00245374, -0.01049344, 0.01117935, 0.00144767, -0.00750232, 0.00828946, -0.01074985, 0.00294252, -0.01096514, 0.00115544, 0.00137143, 0.00123604, 0.00799893, -0.00440892, -0.00559875, -0.00581606, 0.01801879, -0.00973227, -0.00308036, -0.00043168, -0.00366056, -0.00259711, -0.00283612, -0.00706868, 0.0018168, 0.00485144, -0.0031745, 0.00123182, 0.0023474, 0.00110725, 0.00392947, -0.00252484, -0.0078762, -0.00050922, -0.00096676, 0.00368928, 0.00495932, 0.00103001, -0.00417345, -0.003518, -0.01183357, 0.00420672, 0.01192137, 0.00230127, 0.00105393, -0.00191265, -0.00371019, 0.01172537, -0.0200668, 0.00977934, 0.00124212, -0.00713183, 0.00059752, 0.00469517, 0.00791087, -0.00151622, -0.00519558, 0.0008855, 0.00553585, -0.00774575, 0.00026661, 0.0078526, -0.00450304, -0.00371192, 0.00120514, 0.01089534, 7.537e-05, -0.00235115, -0.00273277, -0.00426927, -0.00231874, -0.00040089, 0.01084653, 0.00252951, -0.01206508, 0.01638651, -0.00919982, -0.00556075, -0.0050025, 0.00288068, -0.003562, 0.00056174, -0.0033356, -0.00032199, 0.00080268, 0.00445662, -0.00135202, 0.01023795, -0.00368279, 0.00483696, -0.00568886, -0.00217022, 0.00121317, -0.00098571, -0.00561215, 0.00023765, 0.00481439, -0.00229462, -0.00259945, 0.00808454, -0.0036988, 0.00160396, 0.00202762, 0.00225085, 0.00492848, -0.00813266, 0.00265163, 0.00511625, -0.00097717, -0.00495908, 0.00134378, 0.00643111, -0.00441018, -0.00370675, 0.00150244, -0.00785302, -0.0017187, 0.00076134, -0.00441699, 0.00190588, 0.00980468, 0.00277929, 0.00060554, -0.00288282, 0.00045765, -0.00476157, -0.00417058, 0.00891595, 0.00138067, 0.0011613, 0.00434593, -0.00488004, 0.00080994, 0.00188929, -0.00470667, -0.00533018, 0.0019642, -6.756e-05, -0.00055288, -0.00263712, 0.01004601, -0.00549241, -0.01470583, -0.00185923, 0.00774492, -0.00114069, -0.00418107, 0.01549923, -0.00629547, -0.00263942, -0.00936581, 0.00256249, 0.00372448, -0.00543776, 0.00197622, 0.00650048, -0.00053349, -4.178e-05, -0.00190854, 0.00959873, -0.0047191, -0.00890404, 0.01014578, -0.00355961, -0.00600085, 0.00304455, 0.00615078, -0.00110522, 0.00196454, -0.00375829, 0.01014358, 0.00519487, -0.01178476, 0.01145099, -0.00547214, -0.00417148, -0.0083994, -0.0029671, 0.01144709, 0.00620136, -0.00833365, -0.00105339, 0.00410549, -0.01309856, 0.00734979, -0.00614135, -9.079e-05, 0.00220588, -0.00717407, -0.00179382, 0.00342528, -0.00316905, -0.00029783, 0.00120266, 0.00907936, 0.00824497, -0.00924826, -0.00847953, 0.00795859, 0.00441871, 0.00281929, -0.00909124, 0.00010788, -0.0081897, -0.00063023, 0.00076558, 0.00156711, -0.00017473, -0.00190084, 0.00411999, -0.01570976, 0.02000317, -0.00201771, 0.00828545, 0.00480231, -0.01210545, 0.00327227, 0.00138927, -0.00091882, 0.00529467, -0.00314319, -0.00575669, -0.0037487, 0.003798, 0.00556958, -0.00479773, -0.00447299, 0.00417583, 0.01048775, -0.00936413, -0.00320291, 0.00714055, -0.00456792, -0.00073679, 0.00403198, -0.00185206, -0.0013423, -0.00057628, -0.00390199, 0.00355913, 0.00214777, -0.00813383, -0.0071505, 0.00076345, 0.01342807, -0.00363613, -0.00195546, -0.00741058, -0.00682756, 0.00575705, 0.00597396, 0.00246339, 3.2e-06, -0.00431731, 0.00707617, -0.00500058, 0.00209162, -0.00017095, 0.00121957, -0.00239308, -0.00675595, 0.00895349, -0.00498771, -0.00552104, 0.00432851, 0.00595912, -0.00863304, -0.00407869, -0.00494014, 0.00107621, 0.00159559, 0.00085521, 0.00171735, 0.002439, -0.00932875, -0.00872568, -0.00767161, 0.00214762, 0.00853825, -0.00424299, 0.00488196, 0.00671823, -7.857e-05, 0.00837082, 0.00161679, -0.00222742, 0.00233695, -0.0025234, -0.0112311, -0.00337658, 0.00456707, -0.00103303, -0.0135077, 0.00532868, 0.00243732, 0.00234841, 0.00459034, -0.00234891, -0.00751055, -0.00699332, -0.00858612, 0.00779023, 0.01240449, -0.01339283, 0.00455283, -0.00103858, 0.00368132, 0.00031176, 0.00122198, 0.00099753, 0.00264532, -0.00488765, -0.00166779, 0.00954019, -0.01032174, 0.00198577, 0.00367104, 0.00413584, -0.00619261, 0.00519761, -0.00763269, 0.00073761, -0.00416206, 0.00560811, 0.0001801, -0.00056335, 0.00175195, -0.00744659, 0.00177484, 0.00372412, -0.00338895, 0.0068982, 0.00104802, -0.00076474, 0.00364489, -0.01261758, -0.00585568, 0.01042391, -0.00903598, 0.00320257, 0.0128467, -0.01021272, -0.00366486, 0.00097926, 0.0048005, -0.00109139, -0.00916316, 0.00616688, -0.00440315, 0.00752871, 0.00154646, 0.00031506, 0.01472665, -0.00041299, -0.01133165, 0.00196547, -0.00321899, -0.01021992, 0.00987363, 0.00999769, 0.00336822, -0.00141068, -0.00828219, -0.02409534, 0.01244046, 0.00809837, -0.00951214, 0.00081485, 0.00675851, -0.00218447, 0.00019658, 0.00245971, 0.00245566, -0.00305494, 0.00272177, -0.00031364, 0.00981218, -0.00297457, -0.00311798, -0.00491203, 0.00487646, 0.00649865, 0.00432461, -0.00237307, -0.01026093, -0.00493505, 0.00293961, 0.00152006, -0.00400964, -0.00144497, 0.00682954, 0.00168447, -0.01069453, 0.00504051, -0.00939354, -0.00049636, 0.00605806, -0.00587455, 0.00706878, 0.00246537, -0.00090582, -0.00578364, 0.00095437, -0.00499484, 0.00841751, 0.01126729, -0.00713801, -0.00415117, -0.0033979, 0.002972, 0.00411415, -0.00726041, 0.00599051, -0.00673498, 0.00599066, 0.00203607, 0.00561881, -0.00477014, -0.00097281, -0.00112808, 0.00111, -0.00312758, -0.01902894, -0.00870246, 0.01124354, -0.00252464, 0.01013496, -0.00064596, 0.011688, 0.00253927, 0.0017031, -0.00939575, 0.00270134, -0.00566944, 0.00562711, 0.00516275, -0.00303335, -0.00429288, 0.01317848, -0.00592015, -0.00749778, 0.0024544, 0.00531256, -0.00158233, -0.00732277, 0.01407903, -0.00922792, 0.00831466, -0.0094259, 0.001399, 0.0045355, -0.00029118, -0.00711011, -0.00177145, 0.0053473, 0.00852689, -0.01012598, -0.0005164, -0.00606511, -0.00270107, 0.0074119, -0.00447629, 0.00205558, 0.00182149, -0.00301347, -0.00508562, -0.01068078, 0.01224971, 0.00779677, -0.00743782, 0.01077592, -0.00851999, -0.00658823, 0.00657397, 0.00051871, -0.00250118, 0.00526652, 0.00540691, -0.002095, 0.00715276, 0.0013771, -0.0120121, 0.01106477, -0.01003259, 0.00376743, -0.00031144, 0.00765665, -0.0112334, -0.00699984, 0.00359138, 0.01230789, -0.00770031, -0.00233436, 0.00983521, 0.00195908, -0.01395375, -0.00169066, -0.00143037, 0.01345063, 0.00988749, 0.00140672, -0.00845382, -0.00325417, -0.00363057, 0.00067794, 0.00261424, -0.00329396, 0.00171776, -0.00415066, 0.00413466, 0.00396846, -0.00617828, 0.00150682, 0.01408769, 0.00516719, -0.00956137, -0.00350864, -0.00380049, -0.0008276, -0.00205961, -0.0021519, 0.00385976, -0.00568722, 0.00900982, 0.0033031, -0.00622084, -0.00343794, -0.00834856, -0.00796018, 0.00553025, 0.00308807, 0.00310951, 0.00062203, 0.00848896, -0.00956177, 0.00214622, 0.0006489, 0.00055761, 0.00288591, 0.00282759, -0.00307933, 0.0042015, 0.00876112, -0.00164363, -0.00491788, -0.0110553, 0.0060733, -0.00013813, 0.00472816, 0.0003361, -0.00546477, -0.00356416, -0.00625128, -0.00069115, 0.01358502, -0.00024016, -0.00149247, -0.00546776, 0.00287459, 0.0004209, 0.00088213, 0.00347851, -0.00754035, 0.00020425, 0.01086046, 0.00078743, 0.01203281, -0.01674823, 0.00049124, 0.00345348, -0.00293565, -0.00425018, -0.00414637, 0.00102536, -0.00344564, 0.00992821, 0.00789491, -0.00412245, -0.01371112, -0.00579146, 0.01642152, -0.00897939, 0.00670067, 0.00154566, -0.00343933, 0.0015862, -0.00991661, 0.009049, -0.00219724, 0.00225478, -0.00367564, 0.00647003, -0.00311767, -0.00052073, 0.00858231, -0.00355603, -0.00769612, -0.00825643, 0.00589971, -0.00075017, -0.00284445, 0.00410562, 0.00269724, -0.00253851, -0.00375879, 0.00057562, 0.00409176, 0.00148993, 0.00641493, -0.00335282, -0.00213056, -0.00038992, -0.00511993, -0.00056048, 0.00572702, -0.00215074, -5.736e-05, -0.00115975, -0.00691001, -0.00979453, 0.00756815, 0.00977393, -0.00954557, -0.00088143, 0.00666013, 0.00289274, 0.0009878, 0.00375892, -0.01220668, 0.00476465, 0.00101891, 0.00027983, -0.0086719, 0.01132501, 0.0013893, 0.00434443, -0.00464927, -0.00425227, 0.0002407, 0.00720194, 0.00451225, -0.00534181, -0.00254097, -0.00671483, 0.01539609, -0.01462327, 0.00158724, 0.00480094, -0.00561915, 0.00136369, 0.00503476, 0.00484143, -0.01586638, -0.00454622, -0.00329148, 0.00024192, 0.0058899, -0.00069008, 0.00528146, -0.00165178, 0.00944078, -0.01038076, -0.00690458, -0.00473234, 0.00303474, 0.00316989, 0.00550382, -0.00091557, 0.01018857, -0.00106692, -0.00394834, -0.0005307, -0.00943191, 0.00568515, 0.003225, 0.00013031, 0.00470741, -0.00071289, 0.00094348, -0.00610457, -0.0057682, -0.01056153, -0.00239771, 0.00703473, -0.00175442, 0.00177262, 0.00801533, -0.00758273, -0.0060212, -0.00321919, 0.00809344, -0.00350721, 0.00385398, -0.00098072, -0.00313287, -0.00367704, 0.00473011, 0.00591853, 0.00096087, -0.00427641, 0.00128751, -0.00654531, 0.00282891, -0.00500197, 0.00192191, -0.00375829, 0.00131712, -0.00507932, 0.00590129, 0.00443379, -0.00308717, -0.00173782, -0.00230202, -0.00371407, -0.00171919, 0.00722755, 0.01466553, 0.00615449, -0.01415708, 0.00422537, -0.00586667, -0.00143358, -0.00525962, -0.0022875, 0.0051413, -0.00112762, -0.00398915, -0.00012444, 0.00246356, -0.00080511, 0.00815343, 0.00435793, -0.00221602, -0.00529056, -0.00869652, 0.0007137, 0.00089292, -0.00322798, -0.0052239, -0.0050254, 0.01341418, 0.00342496, -0.00513063, -0.00253141, 0.00666827, 0.01236132, -0.00526454, 0.00029965, -0.007506, -0.00281122, -0.00445878, 8.838e-05, -0.00084716, -0.00775871, -0.00304731, 0.00101842, 0.00730188, -0.00171373, -0.00125041, -0.01464761, 0.00225193, -0.00219795, 0.00834248, -0.00236572, 0.01262801, 0.00449027, 0.00713399, -0.00311293, -0.00306845, -0.00524199, 0.00694618, -0.00870028, -0.00255217, 0.00034378, -0.00540168, 0.01520121, -0.00044984, -0.00259438, -0.00684325, 0.00929185, -0.01183642, -0.00425899, 0.00373487, -0.01009942, 0.0073027, 0.00653375, -0.00028418, 0.00760169, -0.01630308, 0.01032615, -0.00318673, -0.00676699, 0.00879871, -0.00385538, -0.0066287, 0.00644975, -0.00405225, -0.00095446, 0.00344919, 0.00330653, -0.01694103, -0.00659286, 0.01329783, 0.00644486, 0.00529198, -0.00097841, -0.00262226, -0.0013645, 0.00021376, -0.00497194, 0.0111508, 0.00925856, -0.01247375, -0.00221414, -0.00177875, -0.0036315, 0.00274758, 0.00692466, 0.00310268, -0.00145993, -0.00834023, -0.00542942, -0.00520311, 0.00902825, -0.00481857, 0.00125255, 0.00419412, 7.646e-05, 0.00430814, -0.00460884, 0.00070891, -0.00431371, -0.00181946, 0.00675479, -0.00394123, 0.00231942, 0.00943982, -0.00840163, -7.69e-05, -0.0074949, -0.00198648, 0.00558522, -0.00259815, 0.00230154, 0.00751356, -0.00034803, 0.00282946, -0.00658496, -0.00578008, 5.239e-05, 0.00617851, -0.00309385, 0.00779205, -0.0027527, 0.00064542, -0.00604271, -0.00579095, 0.00569315, -0.00239001, 0.00507435, -0.00498913, 0.004692, -0.00489583, 0.00452224, -0.00877781, 0.00249358, 0.01020272, 0.00197309, -0.00370236, -0.00377174, 0.01033661, -0.00638826, -0.00649243, 0.01416041, -0.00909443, -0.01272905, 0.01365692, 0.00340195, 0.00314178, -0.00271468, -0.00109956, -0.00161686, -0.00133824, -0.00149591, 0.00553805, 0.00513652, -0.00641607, -0.00618122, 0.00504028, 0.00503998, -0.01805558, 0.00198442, -0.00593072, 0.00433443, -0.00273768, -0.00091993, -0.00121292, 0.00403731, 0.00250909, 0.00382057, -0.00430309, -0.0062805, 0.00559458, 0.00228999, -0.00617813, -0.00597184, -0.00367831, 0.0091541, -0.00113871, -0.00468758, -0.00027872, 0.0081548, -0.0025895, 0.00258295, 0.00248779, -0.00390088, 0.00654848, -0.00539778, -9.964e-05, 0.01215972, -0.00896944, -0.01496613, 0.00778839, 0.00366916, -0.00395551, -0.00208344, -0.00528777, -0.00422232, 0.00256656, 0.01184288, 0.00061646, 0.00113429, -0.00696295, 0.00125481, 0.00406762, 0.00338421, -0.00115205, -0.00574695, -0.00307053, 0.00087466, 0.0155397, -0.0085946, -0.00964704, 0.00032462, -0.00160436, 0.00021772, 0.00479133, -8.061e-05, 0.01134532, -0.004193, 0.00385683, -0.01131751, -0.00117115, 0.00207306, -0.00666316, -0.00363714, 0.01010185, 0.0058994, -0.01609162, 0.00029252, 0.01106061, 0.00574638, -0.00882059, -0.00413994, 0.00868195, -0.00204175, 0.0048029, -0.00522739, 9.219e-05, 0.00357021, -0.00631437, 0.00773152, 0.00290737, -0.00640832, -0.00050618, -0.0033151, -0.00954647, -0.00630322, 0.0081018, 0.00347623, 0.00835337, -0.00303592, 0.00040512, 0.00078141, 0.01204127, 0.00303696, -0.0165978, -0.00165101, 0.00130402, -0.00258119, -0.00171781, 0.00241323, -0.00087423, -0.00017758, 0.0003223, 0.00253916, 0.00381924, 0.00439913, -0.00926005, 0.00458958, 0.00349916, -0.00538993, -0.00433508, -0.00383088, 0.00354715, 0.00114351, 0.00251816, -0.00052003, -0.00697379, 0.00438965, -0.00071777, -0.00469568, 0.00915861, 0.00127071, 0.00833661, -0.01139897, -0.00372911, -0.0046484, 0.00430095, -0.00150407, -0.00595718, 0.00568311, 0.00394877, -0.00026343, 0.00149793, -0.01172557, 0.00413063, -0.00489786, 0.00187175, 0.00250891, 0.00467451, -0.00266048, -0.01165198, 0.00542788, 0.00406343, -0.00270879, 0.00675058, 0.00112683, -0.01266184, -0.00022027, -0.00089732, 0.00500345, 0.01061969, -0.00169406, -0.00112447, 0.00852947, -0.00103112, -0.01005519, 0.00524565, -0.00034146, 0.00030498, -0.00121136, 0.00074098, -0.01069943, -0.00601253, 0.00699208, 0.00466587, 0.00789364, 2.42e-05, 0.00387157, -0.00218765, -0.01769476, 0.0092267, 0.00316651, 0.00684938, -0.00494578, -0.00229817, -0.00801684, 0.0042458, -0.00474115, 0.01105429, 0.00219591, -0.00320699, 0.01306779, -0.00545778, -0.00096854, 0.0069684, -0.00699309, -0.00654469, -0.00153877, -0.00841245, -0.00138132, 0.00166012, 0.01379191, -0.00344721, 0.0057991, -0.00721018, 0.00113685, -0.01369221, 0.00194606, -0.00532795, -0.00463472, 0.0096763, 0.01047883, 0.00215468, -0.00205245, -0.00556974, 0.00294277, -0.01287299, 0.0040818, 0.01108985, 0.00286973, -0.0060503, 0.00405978, -0.00824738, 0.00179984, 0.00313859, 0.0002687, -0.00252428, 0.0099198, -0.01214187, 0.00675417, -0.00276722, -0.00010433, 0.00150418, 0.00647702, 0.00040316, 0.00252977, -0.01018519, 0.00047554, 0.00025751, -0.00172543, 0.01413531, -0.00870732, -0.01308015, -0.0032842, 0.01107456, -0.00543109, 0.00350462, -0.00558708, -0.00010561, 0.00730361, 0.0010902, 0.0030279, 0.0008801, -0.00794479, -0.00939047, 0.00152928, 0.00331095, 0.00456216, 0.00051057, -0.00814298, 0.0076093, -0.01277629, -0.01700177, 0.0099171, 0.00373026, 0.00450214, 0.00691162, 0.00677466, 0.0024546, 0.00890522, -0.0027085, -0.01344849, -0.00062642, -0.00335543, 0.00351076, -0.00216308, 0.00081998, -0.00557816, -0.00046811, 0.00078178, -0.00132793, 0.00533426, 0.00089431, 0.00278719, -0.00246495, 0.01138095, -0.004372, 0.00735779, -0.0114203, -0.00314216, -0.00414797, -0.00263164, 0.00653587, 0.00043088, 0.00400158, -0.00290709, -0.01150646, -0.00132556, 0.00997452, -0.0039555, 0.00458334, -0.00165582, 0.00331447, -0.00962905, 0.01206413, 0.00591631, -0.00880768, -0.00252992, -0.00237846, -0.00050841, 0.00860826, -0.0045953, -0.01112396, 0.00946005, 0.00434961, -0.01218678, 0.00410018, 0.00127891, 0.00127134, -0.00667969, -0.00054629, -0.00651862, 0.00236178, 0.00640917, 0.00367713, 0.00115602, -0.00044753, 0.008399, -0.00229566, -0.00705849, 0.00031177, 0.00674311, -0.00351241, 0.00784396, -0.0172986, 0.00163991, 0.00476001, -8.212e-05, 0.00193855, -0.00703029, 0.00227337, 0.00614944, -0.00879191, 0.00764985, -0.00419794, -0.01857115, 0.01251095, -0.00125031, 0.00179849, 0.00502946, -0.00489299, 0.00750707, -0.00617288, -0.00079923, 0.00414428, 0.01109785, 0.00776982, -0.0102139, -0.0082382, -0.01009591, 0.00977603, 0.00160418, 0.00369453, 0.00414455, 0.0018563, -0.01278822, -0.00582394, -0.00167856, -0.00825307, 0.00192195, 0.01461277, -0.00470818, -0.00024677, -0.00153187, -0.00500606, 0.00350955, -0.00137654, 0.00126881, -0.00266581, 0.0048636, -0.00578669, 0.00105284, 0.00214428, -0.00040319, 0.00424456, 0.00333927, -0.00974372, -0.0065758, -0.00749016, 0.00770598, 0.00052867, 0.00913537, -0.00888514, 0.00931442, 0.00206792, -0.00623849, -0.00528039, 0.00310792, 0.00667029, -0.00341886, 0.0022498, 0.00437065, -0.00396636, -1.449e-05, -0.00928334, 0.0022462, 0.0092719, -0.00114558, 0.009506, -0.00670523, -0.00470825, -0.00811348, 0.0018208, 0.00746968, -0.00434299, 0.00065995, 0.00470629, 0.00183952, -0.00264945, -0.00212744, -0.00067849, -0.00354176, -0.01206742, -0.00163572, 0.00345009, -0.00045035, 0.0025104, 0.00389276, 0.00541682, -0.00317397, 0.00804761, -0.00672993, -0.00210903, 0.00188011, 0.00569716, -0.00824843, 0.01073143, 0.00203846, -0.01534609, 0.00417947, -0.00200397, 0.00160324, -0.00250527, -0.00680297, 0.00272466, 0.007912, -0.00410923, -0.00381556, -0.00712294, 0.01082197, -0.00369929, -0.00548702, 0.00585004, -0.00371518, 0.00519547, -0.00536545, 0.00307145, -0.01405943, 0.02055155, 0.00678577, -0.00081079, -0.00358144, -0.00348951, -0.00525216, -0.00069731, -0.00121347, 0.00636725, -0.01180787, 0.00355628, -0.00170133, 0.00803663, 0.00718125, 0.01007915, -0.0006675, -0.00557004, 0.00055354, -0.00391341, -0.01110744, -0.00524862, 0.0033079, 0.00962418, -0.0160285, -0.00426268, -0.00075618, 0.01554348, -0.00526475, -0.00778405, 0.00448309, -0.00039305, -0.01363649, 0.0097753, 0.01332247, -0.00433567, -0.01051067, 0.00064287, 0.0006629, -0.00421296, 0.01652669, -0.00486447, 0.00676665, 0.0009466, -0.00263928, 0.00387986, 0.00047292, -0.00395909, -0.00413946, -0.00087346, 0.00097751, 0.00372618, 0.00352198, -0.00202964, -0.00373635, -0.0030418, -0.00260982, -0.00539182, 0.00041359, 0.01485734, -0.00221821, -0.00807134, 0.00681205, 0.00363349, -0.00014741, -0.00073534, 0.00121208, -0.01144235, 0.00516816, 0.00319351, 0.00398888, -0.01373279, 0.00802711, -0.01113603, 0.00058883, 0.00711927, 0.00142467, 0.0027292, -0.00705618, 0.00046169, 0.00027165, -0.00043978, 0.0029779, 0.0045217, 0.00157248, 0.00557033, -0.00086757, -0.0077094, 0.00292134, 0.00376259, -0.00596886, -0.00589083, 0.01139166, -0.00383873, 5.909e-05, 0.00283768, -0.00167031, -0.00434833, -7.086e-05, 0.00161125, 0.0036513, 0.0041902, -0.00838021, 0.00065059, -0.00271569, 0.01272785, -0.00230448, -0.00146809, -0.00031383, -0.00365914, -0.00206071, -0.00425476, -0.0053118, -0.00831973, 0.00660643, 0.00144967, -0.01170618, 0.00993401, 0.00485966, 0.00160728, -0.0045188, -0.00901085, 0.00955191, -0.00430197, -0.00043963, 0.00801014, 0.00766158, -0.00078602, -0.00026559, -0.00236562, -0.00072686, -0.00022686, -0.00353925, 0.00118709, -0.00307734, 0.00803035, 0.00306089, -0.00759442, 0.00173692, -0.00187308, 0.00216243, -0.0005851, 0.00059317, 0.00604582, -0.01056756, -0.00094531, -0.0008625, 0.00180483, -0.00561557, -0.00548979, -0.00093581, 0.00854761, -0.00714665, 0.0122256, -0.00734342, -0.0073678, 0.00932326, 0.01077847, 0.00172927, 0.00107907, -0.01099895, 0.01817824, 0.00585372, -0.01423631, -0.01611708, -0.00165476, 0.00341029, 0.00462273, 0.00566036, 0.00196223, -0.00200754, -0.00473231, 0.00982845, -0.00431328, -0.00538487, -0.00222609, 0.00132317, 0.00221611, 0.00711644, 0.00660867, -0.00772179, -0.0085671, -0.00171673, -0.00478515, -0.00843544, 0.00212672, 0.01051226, 0.00018979, -0.00110087, 0.00396295, 0.00559261, -0.00600442, -0.00240217, 0.00255505, -0.0015753, -0.00594642, -0.00974762, -0.00182886, 0.01288712, -0.00672043, -0.00500483, 0.00956247, 0.00024711, 0.00209583, -0.00467008, -0.00764238, 0.0171619, 0.00190479, -0.0058131, -0.0040348, -0.00158417, 0.00491353, -0.0064745, -0.00411071, 0.00956568, -0.00404331, -0.00096873, -0.00301653, 0.00436939, -0.00195168, 0.00475591, -0.01044598, 0.00939147, -0.0057588, -0.00873838, -0.00257172, -0.00130475, 0.01077345, -0.00429553, -0.00632008, 0.01232304, 0.01220128, -0.00350118, -0.00615347, -0.00211848, 0.00021088, -0.00045118, -0.00107919, -0.00337137, -0.00063058, -0.00193508, 0.00116682, 0.00139136, -0.00289388, 0.00331483, -0.0011504, -0.01325202, 0.00459439, 0.01136258, -0.00112341, 0.00380057, -0.00410902, -0.00711648, -0.00197806, 0.00357237, -0.00203827, -0.01085334, 0.00814677, 0.01164414, 0.00335061, -0.00153945, 0.00343976, -0.00840183, 0.00169383, 0.00463058, -0.00639164, -0.01396266, 0.00775161, 0.00938855, 0.00199142, -0.00606545, 0.00631162, -0.01032164, -0.00753165, 0.00853403, 0.00324492, -0.00324256, 0.0009239, -0.00557199, 0.00975339, -0.00974042, 0.01656393, 0.00735644, 0.00217935, -0.00576761, -0.01079329, -0.00279731, 0.00303012, 0.00019685, 0.00190491, -0.00640288, -0.00132217, -0.00347881, 0.00962163, -0.00501284, -0.00068155, 0.00251593, -0.00331943, -0.01001544, 0.0034944, 0.01149409, -0.0044702, 0.00253914, 0.0031152, -0.01197954, -0.00133351, 0.00734709, 0.00520552, -0.00873306, -0.00646696, 0.00858547, -0.00746565, 0.00599931, 0.00549455, 0.0029023, 0.00977077, 0.00364365, -0.00671173, 0.01256009, -0.01792287, -0.0021213, 0.00014239, -0.00572194, 0.00407024, 0.00602109, -0.00713037, -0.00187547, -0.00057348, 0.00339733, -0.00072233, 0.00216652, -0.00475822, -0.00270267, 0.01440704, -0.00895336, -0.00147947, 0.01203895, 0.00524417, -0.00381281, -0.00613918, 0.00012461, -0.00770071, -0.00478998, -0.00880302, 0.00047566, 0.00921107, -0.00057834, -0.00892363, -0.00109696, 0.010355, 0.00048837, 0.00273357, 0.00386284, -0.0158045, -0.00360849, 0.01020371, 0.00055968, 0.00807946, -0.00625624, -0.00790184, -0.00376012, -0.0009707, 0.00155888, 0.00778942, -0.00157795, 0.00071313, 0.005321, -0.01645094, -0.00876924, 0.01620044, 0.00118161, 0.00551463, 0.00119143, -0.00764944, -0.01016716, 0.00274342, -0.00103074, 0.00803465, 0.01011166, -0.00254147, -0.00426434, 0.00038996, 0.00370872, 0.00104839, -0.0083053, 0.00285802, -0.00581255, -0.01085425, 0.00881605, 0.00214007, -0.00428651, 0.00622239, -0.00548897, -0.00674988, 0.00860884, -0.00440249, 0.00331439, 0.00544474, -0.00020902, -0.00455336, -0.00873855, 0.00349305, -0.00213263, 0.01059007, 0.0004907, -0.00114145, -0.01074865, 0.00625437, -0.0001685, 0.00468704, -0.00699734, 0.00538175, 0.00116864, -0.00157777, -0.00807312, 0.00191247, 0.00340174, -0.00048387, -0.00276615, 0.00705254, -0.00445154, 0.00101705, -0.00182717, 0.00526355, -0.00088453, 0.00221354, -0.00411967, -0.00131771, 0.00536335, 0.00853619, -0.01461978, 0.00936866, -0.00709482, -0.00238227, 0.00112828, 0.00538568, -0.00050135, -0.00782791, -0.00056879, 0.00807091, -0.0083674, -0.00691122, -0.00497091, 0.006693, 0.0047584, -0.00657854, 0.00586549, -0.00121277, -0.0123509, 0.0031684, 0.0051535, 0.00121854, 0.0075793, -0.00143919, -0.0044652, 0.00946728, 0.00279248, -0.0123764, -0.00099361, 0.0004386, 0.00349749, -0.0059298, 0.00083861, 0.00179443, -0.00234051, 0.00494737, -0.00219645, -0.00478851, 0.00441206, 0.01136227, -0.00480188, -0.00970249, -0.00045067, 0.00443588, -0.00408435, 0.00199511, 0.00279909, -0.01112937, -0.00048588, -0.00463194, -0.00495651, 0.00545028, 0.01134389, -0.01251348, 0.00642131, 0.00345133, -0.00029761, 0.00875693, -0.00050124, -0.00377624, -0.00623041, 0.00100593, 0.00769837, 0.00683982, -0.00115097, -0.00441758, -0.00336847, 0.01373364, -0.00587856, -0.00872551, -0.00465061, -0.00203935, 0.00104051, 0.0073873, 0.00402991, -0.00097427, -0.00673411, 0.00463285, 0.00669876, -0.00222362, -0.0068504, 0.00649414, -0.00924082, -0.00160311, 0.00555323, -0.00517558, 0.00411377, -0.00129948, -0.00766269, 0.00774457, 0.0057951, -0.00578828, -0.00865609, -0.0035081, 0.01387761, 0.0013483, -0.00289896, 0.00088606, -0.00153472, -0.00945164, 0.01009676, 0.00069136, -0.00191711, -0.00019818, -0.00332783, -0.00104926, 0.00024618, 0.00393896, -0.00055978, -0.00441943, -0.00474229, -0.00098193, 0.00795145, 0.00440535, -0.00373481, 0.00288957, 0.00318314, -0.00305283, 0.0063949, -0.00574723, -0.00010497, 0.00658256, -0.00927338, 0.00344214, -0.00205334, 0.00206371, 0.00779683, -0.00442417, -0.00144336, -0.00553181, 0.0067787, 0.00656489, 0.00574934, -0.0129672, 0.00544844, -0.00780677, -0.00714974, 0.00566462, -0.00096429, -0.00514321, -0.00610807, 0.00280618, -0.00340056, 0.00265198, 0.01565408, -0.00892121, -0.00888478, 0.00610233, -0.00801455, 0.00820051, -0.00284648, -0.0078194, 0.00232303, 0.00136944, -0.00235226, 0.00014663, -0.0018061, 0.00494566, -0.00079396, 0.00525403, -0.00324823, 0.00267716, 0.00128887, -0.00596532, -0.00206577, 0.00471005, 0.00663515, -0.00680988, -0.00800187, -0.00229379, 0.00570622, -0.00488406, 0.00345276, -0.00295222, 0.01119401, 0.00839728, -0.01643963, 0.00338435, -0.01217684, 0.00483688, 0.00127669, -0.00297313, -0.00561734, 0.00059411, 0.00756176, -0.00588933, 0.00348552, -0.01025271, -0.0002044, -0.00434546, 0.00216026, 0.01113601, -0.00473771, -0.00802613, -0.00329425, -0.00632864, 0.01358205, 0.00241523, -0.00289564, 0.00283931, 0.00258482, 0.00572448, 0.00687143, -0.00363157, -0.00282269, 0.0055079, -0.01487609, 0.0133043, -0.00915123, -0.00535527, -0.00076194, -0.00207451, 0.00936976, -0.00578827, 0.00449021, -0.0017028, -0.00920115, -0.00475611, 9.842e-05, 0.00334278, 0.00630891, 0.00373777, 0.00549796, -0.00154032, 0.0053504, -0.00246652, -0.00180711, -0.0101157, 0.02344496, -0.01067316, -0.00568367, -0.00037224, -0.00023839, -0.00591928, -0.0023407, 0.00153522, -0.00285701, -0.00257392, 0.00476169, -0.01075475, 0.0035428, 0.00578741, -0.00458508, 0.00181467, 0.00475005, 0.00093425, 0.00088503, -0.0015382, -0.00624914, -0.00028585, 0.00643565, -4.413e-05, 0.00096234, 0.00011844, -0.00156469, -0.0071407, 0.00766114, 0.00035536, 0.00295775, -0.00911873, -0.00654078, -0.00453798, 0.01060757, -0.01045918, -0.00656608, -0.00179222, 0.00990099, 0.00243142, 0.00376533, 0.000133, -0.00302233, -0.01001886, 0.00429044, -0.00416723, -0.00097998, 0.00421009, 0.00772449, 0.0141739, -0.00137954, -0.01139979, -0.00015384, 0.00440307, -0.00638949, -0.00419832, -0.00468184, -0.01602232, 0.00187542, 0.00880542, 0.0017748, -0.00185331, 0.00880342, -0.00966968, 0.01035235, -0.00262511, -0.0046183, -0.00275095, 0.00988836, -0.00042577, 0.01277832, -0.00074805, -0.01240581, -0.00497399, 0.00149918, -0.00082441, 0.00303499, 0.00855426, -0.00178669, -0.00767926, 0.0051181, -0.00318299, -0.00300373, 0.00248794, -0.00167283, 0.00538339, 0.00510638, 0.00301348, -0.00593541, -0.00362071, -0.00405351, 0.00274598, 0.0031562, -0.00145046, -0.0033283, -0.00160142, -0.00267866, 0.00362287, -0.0118926, 0.00024369, 0.00977338, 0.00365388, -0.00078102, -0.00385715, 0.00185953, -0.00103389, 0.00034118, 0.00145404, 0.00609687, -0.0030908, 0.00146105, -0.00795296, 0.00958479, -0.00137648, -0.01772232, -0.00254628, 0.00650198, 0.00844177, -0.00669811, -0.00760724, 0.00807524, 0.00277966, -0.00385092, 0.00445055, -0.01146224, 0.00695133, 0.00064016, 0.0033467, 0.00073499, -0.0010208, -0.00344901, 0.00167263, -0.00471601, 0.00148372, -0.00198697, 0.00356998, -0.0032639, -0.00837262, -0.0009153, 0.00676512, -0.00031125, -0.01304182, 0.00736158, 0.00499617, 0.0047409, -0.01068444, 0.00506032, -0.00330236, -0.00523219, -0.0024384, 0.00825712, 0.00263171, -0.00460913, 0.0071642, 0.01093604, -0.00784019, -0.00306982, 0.00220944, 0.00014413, -0.00282346, -0.00301545, 0.0018493, 0.00588846, 0.00781185, -0.0069093, -0.00955774, -0.00289234, -0.00182791, 0.00110164, 0.00091388, -0.00991723, 0.00694536, -0.00134218, 0.00059009, 0.00155515, -0.00468349, 0.00159935, -4.692e-05, 0.00372018, 0.01363498, 0.00021307, -0.01628695, -0.00649732, -0.00138791, 0.00403465, 0.00940584, -0.0086606, -0.00061678, 0.00215702, -0.00186092, 0.02131425, -0.01206195, -0.00118271, -0.00624431, 0.00573935, -0.00752418, 0.00705971, 0.00225887, -0.00215021, 0.00227756, -0.00337881, -0.01316595, 0.01096096, -0.00574003, 0.00465892, -0.00062142, 0.00747983, 0.00439693, -0.00608603, -0.00261952, 0.00345004, 0.00119337, -0.00443958, 0.01178306, -0.01249369, -0.00136195, 0.00485992, -0.01320638, -0.00037657, 0.00089246, 0.00194185, 0.00320137, 0.00311358, 0.00410973, -0.01497941, -0.00728365, 0.00836092, -0.00187921, 0.00932267, 0.00717092, -0.00365278, 0.00399966, 0.00767562, -0.00932192, 0.00862141, -0.00664812, -0.00436469, -0.00154655, -0.00329226, 0.00607682, -0.00173923, -0.0060353, -0.00278074, 0.0040906, 0.0009867, 0.00033973, 0.00243148, -0.00110741, -0.00666413, 0.00209003, 0.00321502, -0.00014383, 0.00231401, -0.010264, -0.00131278, 0.00441501, -0.00031679, 0.00412359, 0.00132888, -0.00394622, -0.00308047, 0.00138382, 0.00900364, 0.00448939, -0.0003542, -0.00915036, 0.00698695, 0.00935572, 0.00339203, 0.00145036, -0.00490828, -0.00769652, -0.00577883, 0.00781126, -0.00965055, -0.00442865, -0.00011073, -0.00276109, 0.013833, -0.00905347, 0.0066186, -0.01230425, 0.00711028, -0.00834119, 0.00081065, 0.00789722, -0.00642023, 0.00484725, -0.00047083, -0.00553004, 0.00245507, -0.00171927, -0.00128143, 8.108e-05, -0.00985331, -0.0113735, 0.01028682, 0.00625362, 0.01087702, -0.00916278, 0.00309135, 0.0030555, 0.00412408, -0.00559311, -0.01298817, 0.00124883, 0.00767653, -0.00049703, -0.00473853, 0.00757653, -0.00403923, 0.00100097, -0.0050859, 0.00739454, -0.00387994, 0.00506118, -0.00531144, -0.0012673, -0.0007185, -0.00552589, 0.00336176, 0.00039068, 0.00047717, 0.00016412, 0.00475364, 0.00125105, -0.00433851, 0.00388289, -0.00634614, -0.0030879, -0.00441215, 0.00186075, -0.00041001, 0.00045336, -0.00053558, 0.00639764, -0.01056108, 0.0127944, 0.00561643, -0.00959847, -0.00691064, -0.0009287, 0.00786539, -0.00201786, 0.00156982, -0.00490108, -0.00031312, -0.01813638, 0.01740687, 0.00524648, -0.00111304, 0.00025471, 0.00408392, -0.01073734, 0.01094217, 0.00444282, -0.01282455, 0.00099494, 0.00988334, 0.0078968, 0.00357335, -0.01058575, 0.00132653, -0.01669623, 0.00018316, 0.00479005, 0.00080924, -0.00951594, -0.00611579, 0.00770319, -0.0010817, -0.00338368, 0.00101285, 0.00287353, 0.0007591, 0.00202316, 0.00667049, -0.01445978, -0.00408001, 0.0031777, 0.00466471, 0.00543041, 0.0008486, 0.00077535, -0.00844027, -0.00024454, -1.681e-05, 0.00222517, -0.00243838, -0.00507562, 0.00541879, -0.00284774, 0.00364493, 0.00077787, -0.00117989, 0.0035275, 0.00044303, -0.00979064, 0.00381307, -0.00976202, 0.00141009, 0.0065025, -0.00935548, -0.0023151, 0.0078935, 0.01045982, 0.00549642, 0.00012441, -0.01083127, 0.00903225, -0.00560578, -0.00037001, 0.00057947, -0.0144945, 0.00516106, 0.00153644, 0.00539938, -0.00197852, 0.00093655, 0.00152168, 0.01056964, -0.00611607, 0.00046158, 0.00780486, -0.00760068, -0.0122, 0.00557668, 0.00277229, -0.00662147, 0.00120665, -0.0040324, 0.00116198, 0.00613555, -0.0026652, -0.00558837, -0.00261035, 0.00778402, 0.00387126, 0.00599436, -0.00280719, -0.00927606, -0.00778311, -6.023e-05, 0.00158589, -0.00230209, 0.00690948, -0.00574838, 0.00778217, 0.00694978, 0.00201179, -0.00308425, -0.00150378, -0.01340565, 0.01056739, -0.00425366, -0.00976566, 0.00116373, 0.00839638, 0.00174026, 0.00347368, -0.00037258, -0.01216344, 0.00105736, -0.01294984, 0.01020463, -0.00291042, 0.00187862, 0.00343348, -0.00486366, 0.01353609, 0.00596884, -0.01768575, -0.00318011, 0.00375959, -0.00902303, 0.00628063, -0.00166454, 0.00300166, 0.00239022, 0.00316544, 0.00115533, -0.00560527, -0.00367343, 0.00432367, 0.00507065, -0.00055119, -0.00338286, -0.0038899, 0.00389648, -0.01043548, -0.00888698, 0.00153987, 0.00366899, 0.00251338, -0.00641582, -0.00347144, 0.01239645, 0.00264965, -0.00924332, -0.0127637, 0.0011668, 0.00312143, 0.01053788, 0.00379358, 0.00198242, -0.0113908, 0.00525703, -0.00685479, 0.00037687, 0.00831325, -0.00392108, 0.00420801, 0.00276694, -0.0043999, 0.00503974, 0.01554257, -0.00459381, -0.02600029, 0.0054792, 0.00270799, -0.00261659, -0.01349242, 0.00899659, -0.002395, 0.00113636, -0.00068112, -0.00727147, 0.00539669, -0.00312409, -0.00767805, 0.01154988, 0.00056337, 0.00405528, -0.00089504, 0.00070009, -0.01060138, 0.00423325, 0.00544397, -0.00977354, -0.00044794, 0.00057691, 0.00711766, 0.0002912, 0.00914775, -0.00784678, -0.01186611, -0.01279105, -0.00196869, 0.0100072, -0.00721549, 0.00594609, 0.00674331, -0.00076532, -0.00262207, 0.00048523, 0.00891302, 0.00947344, -0.01209405, -0.00300174, -0.00400559, -0.00315458, -0.00012269, -0.00317673, 0.01271483, -0.00453373, -0.00530826, 0.00800937, 0.00406523, 0.00137073, 0.00201682, -0.01089262, -0.0032981, 0.0008837, 0.00389115, -0.00165962, 0.00217921, 0.00158427, 0.00260214, 0.00060547, -0.01135696, 0.00563098, 0.00731967, -0.01172529, -0.00705384, 0.00070436, 0.00340403, -0.0013556, 0.01363743, 0.00029011, -0.00858337, 0.00521215, -0.00152892, 0.00224229, 0.00708987, -0.00740939, 0.00532371, -0.01662154, 0.00603847, 0.00067999, -0.0046309, 0.00243159, 0.01215633, 0.00352254, -0.00814962, 0.00168778, 0.00602845, -0.00226002, -0.00436943, 0.00552047, -0.00183311, -0.00781779, 0.00662048, -0.0021213, 0.00897999, -0.00552731, 0.00075858, 0.00184236, 0.00163622, -0.00088216, 0.00446375, -0.00681297, -0.00180493, 0.00039768, -0.00387095, -0.00028051, -0.0032102, 0.00911611, -0.00469261, 0.00117276, 0.00447949, 0.00603211, 0.01077769, -0.00259479, -0.00432841, -0.00693912, 0.00376418, -0.00880708, 0.00210237, 0.02062801, -0.00443136, -0.00110527, -0.01469917, 0.00135518, -0.00983169, 0.00062783, -0.0062065, 0.00587788, -0.00010812, -0.00107714, 0.00183122, -0.0026039, -0.00628477, 0.00305853, -0.00084566, 0.01479603, 0.00190009, -0.00782154, -0.00711172, 0.00307851, 0.00447555, 0.0066695, -0.00557301, -0.00981557, 0.00065028, -0.0029548, -0.00494394, 0.00282947, 0.00396817, -0.00773239, 0.00075385, 0.00749375, -0.00531985, 0.00178998, -0.00022923, -0.00115369, 0.00487104, 0.0016684, -0.00395329, -0.00333577, -0.00231102, -0.00035527, -0.00510468, 0.00748279, 0.00064277, -0.00086386, 0.00140452, -0.00544844, 0.00052763, 0.00871174, -0.00498796, 0.00324253, -0.0053787, 0.00302886, 0.00536668, -0.0186774, 0.00389507, -0.01161352, 0.00874124, -0.00012075, 0.01390141, 0.01018865, 0.00736165, -0.01843655, 0.00358332, -0.00164525, 0.00102345, -0.00274482, 0.00137771, -0.00564155, 0.00189649, 0.00823874, -0.00083243, -0.00276753, -0.00408418, 0.00402445, -0.00822052, -0.00302156, 0.00517724, 0.00089634, -0.00168176, 0.00739426, -0.0047221, -0.00136524, 0.0085193, -0.0060593, -0.00844914, -0.00059849, 0.01138166, -0.01125985, 0.0075094, 8.532e-05, 0.0006525, -0.00335687, 0.00359406, 0.00338102, 0.00280965, 0.00184958, -0.0104001, 0.0112532, 0.00209348, -0.00471357, -0.00125039, 0.01028068, -0.0034082, -0.00375009, -0.00055116, -0.01256709, 0.00641218, 0.00353126, -0.00434318, -0.00287095, 0.0022223, 0.00039212, -0.00034514, 0.00181608, 0.00479107, 0.01106979, 0.00174566, -0.01171093, -0.00125515, 0.00351428, 0.00132285, -0.00816835, 0.00066014, 0.00135409, -0.0009399, -0.00834102, 0.00852495, -0.00986182, 0.0080506, -0.01198951, 0.00309558, 0.00417522, 0.00443926, -0.01133275, 0.00874449, 0.00620186, -9.669e-05, -0.00978864, 0.00364607, 0.00094074, 0.00745476, -0.00879057, 0.00847112, 0.0119592, -0.00174527, -0.01705417, 0.00683631, -0.00210009, -0.01120734, 0.0135793, -0.00020241, 0.00038249, 0.00217407, 0.00072247, -0.00178517, -0.00055562, -0.00167339, -0.01021876, 0.00027252, 0.00569932, -0.00083915, -0.00066589, -0.00818083, 0.01572329, 0.00157265, -0.00387181, -0.00022399, -0.00044868, -0.005186, 0.00191421, 0.00555266, -0.00130651, 0.00256005, 0.01084705, -0.00823235, -0.01365388, 0.0101234, -0.00159558, -0.00200107, -0.00181521, -0.00541566, -0.00514005, 0.00983136, -0.00271337, 0.00569387, 0.00718209, 0.0064241, -0.01146673, 0.0021196, -0.00066708, 0.00048667, -0.00341033, 0.00172562, 0.01546352, -0.00235239, 0.00836933, -0.02065289, 0.00842705, -0.01144284, 0.00863339, -0.00993228, -0.00453023, -0.00908112, 0.00173585, 0.00850246, 0.00173614, -0.00484223, -0.00782134, 0.00528871, -0.00079812, -0.00451768, 0.00814555, 0.00127383, -0.01041499, 0.00105084, 0.007733, -0.00047574, -0.00610026, -0.00254414, 0.01356025, 0.00590061, 0.00012946, 0.00011501, 0.00166626, -0.00029603, -0.01109556, 0.00445715, 0.0041936, 0.00261142, 0.00493917, -0.00434656, 0.00086695, -0.0052039, -0.00566668, 0.01174059, 0.00051229, -0.01000932, -0.00683969, 0.00403431, -0.00026904, 0.00130279, -0.00718802, 0.00332364, -9.962e-05, -0.00198757, -0.00291658, 0.00199376, 0.00858725, -0.00100262, -0.00119465, -0.0069028, -0.00300501, 0.00486734, 0.00487788, 0.00213015, -0.00257066, 0.00116259, 0.00167866, -0.00421502, -0.00270121, -0.00170881, 0.00550076, 0.00287892, -0.00704523, -0.00787219, -0.0028765, -0.0003442, 0.00338602, 0.0148322, -0.00421574, -0.01102194, 0.00385173, 0.00709719, 0.00117987, 0.00365838, -0.00378829, 0.00067677, -0.00492101, -4.414e-05, -0.00236025, -0.00406398, 0.01159099, -0.00095193, 0.00206948, -0.00138777, -0.00015843, -0.00012366, -0.00149957, 0.00470885, -0.00741604, 0.00566061, 0.00285408, -0.01661883, 0.01355265, -0.00169884, -0.0023769, -0.00362198, -0.00161811, 0.00475205, -0.01098751, -0.0053568, 0.00105506, -0.00185757, 0.01294153, 0.0046803, 0.00970735, -0.0042717, -0.0010354, 0.00498651, -0.0119572, -0.00284371, 0.0095107, 0.00740689, -0.01469226, -0.0046531, 0.01215449, -0.00818739, -0.00288467, -0.00993694, 0.00692941, 0.00216909, -0.0024601, 0.01130849, -0.00165529, -0.0087489, -0.00372185, 0.00487911, -0.00456233, -0.00033488, 0.00432031, -0.00206255, 0.00423252, -0.00214746, -0.00198005, 0.00283323, 0.00428906, -0.0057321, -0.01411067, 0.01846095, -0.00169318, 0.00699512, 0.00939663, 0.00149099, -0.00888962, -0.00549529, -0.00046451, 0.0010775, -0.00377301, -0.00318796, 0.00390723, -0.00161379, 0.00353052, 0.00057843, -0.0006972, 0.00204808, -0.00310794, -0.00200312, 0.00083047, -0.00226458, 0.00216672, -0.00339301, -0.00458726, 7.146e-05, -0.01096351, 0.00252107, 0.0019011, 0.01839057, 0.00627623, -0.01113783, -0.00403548, 0.00696508, -0.01302155, 0.00405466, 0.00999116, 0.01256367, -0.00762061, -0.01581139, 0.01334281, -0.0151207, 0.00494227, 0.00640171, -0.00018358, -0.00088794, -0.00597139, 0.00139289, 0.00313378, -0.00013007, -0.00061665, 0.00514382, 0.01197348, -0.00627374, -0.00084729, 0.00238652, -0.00609795, -0.00857537, 0.00723506, -2.668e-05, 0.00409971, -0.00125951, -0.0071641, 0.00215643, -0.00584563, 0.01140035, -0.00212051, -0.01218929, -0.00023574, -0.01087374, 0.00538249, 0.00858787, 0.00794023, 0.00429624, -0.00392053, -0.00367106, -0.00125061, -0.0075776, 0.00191883, -0.00679169, 0.00199943, 0.0059637, -0.00793596, -0.0049808, -0.0028163, 0.01683198, 0.00256377, 0.01101406, -0.01144817, -0.00658323, -0.00545688, 0.01614846, -0.00308632, -0.00563293, 0.00892714, -0.00069652, -0.006849, -0.00928215, 0.00159931, 0.01269862, -0.00496923, 0.006734, -0.00323155, 0.00731027, 0.00505244, -0.00693996, -0.00412704, -0.00602932, 0.00343934, -0.00027076, 0.00010232, -0.00547743, 0.00230385, 0.00653214, 0.0078647, -0.00240975, -0.00800718, 0.00949708, -0.00842654, 0.00467392, -0.00397761, -0.01737529, 0.00476503, 0.0135707, -0.00443307, -0.01146698, 0.00238228, 0.01447647, 0.01108421, 0.00063876, -0.00902089, 0.00433549, -0.00348013, -0.00727664, 0.00492403, 0.00406728, 0.00701587, -0.00072846, -0.01170692, 0.00616246, -0.00472772, -0.00334702, 0.00538738, -0.00112246, 0.00347748, 0.00124869, 0.00454519, -0.00061152, -0.01566257, -0.00173606, 0.00679656, -0.00189166, -0.00702322, -0.00172294, 0.00180892, 0.00306557, 0.00230472, 0.00020312, 0.00528551, -0.0055257, 0.00673018, -0.01063732, 0.00233091, 0.00823101, 0.00203592, -0.00570785, 0.00180676, -0.00527682, -0.00019554, -0.0047743, 0.00486815, 0.00797262, -0.00589557, -0.01003248, -0.0091505, 0.00684177, 0.00515189, 0.00101028, 0.00811304, -0.00706803, -0.00192116, 0.00093522, 0.0027951, -0.00900741, 0.00097062, -0.00619769, 0.01003841, -0.00741966, -0.0029546, -0.00230845, 0.00428214, 9.68e-06, -0.00691732, -0.00393531, 0.01042843, 0.00441315, -0.00407937, 0.00073798, -0.01078641, 0.00462285, 0.00423831, 0.00752966, -0.00157668, 0.01044451, -0.01610648, 0.00227453, -0.00565863, -0.00817314, 0.01288001, 0.0067619, -0.00435828, -0.00372532, -0.00215886, 0.0008133, 0.00139962, 0.00390055, 0.00085548, -0.00712229, -0.0018755, -0.01388542, -0.00120029, 0.01733262, -0.00080708, 0.0108357, -0.00972337, -0.002821, 0.00596656, -0.01006696, -0.0025464, 0.00248452, 0.00250058, -0.00079952, -0.00114706, -0.00658257, 0.00967999, -0.00425019, 0.00271205, -0.00523462, 0.0052827, -0.00811695, 0.00365862, 0.00058961, 0.00197112, -0.00666649, -0.00805642, 0.00857538, -0.0032732, -0.00696498, -0.00818465, 0.00154224, 0.01238501, -0.01654184, 0.0026691, 0.01397949, -0.00322908, 0.00496873, -0.01022594, 0.00350655, -0.00963634, 0.00907697, 0.00397367, 0.00675232, 0.0134827, -0.0068373, 0.00503722, -0.00241029, -0.00910367, -0.00768373, -0.00439714, -0.00415372, 0.00926435, -0.00643048, 0.00117088, 0.00997996, -0.01196186, -0.00039341, 0.00327025, 0.00313782, -0.00052669, -0.00508366, 0.00173374, -0.00541854, -0.00092411, -0.00760672, 0.00015966, 0.00300296, 0.00443107, -0.00290802, 0.00165568, -0.00827216, -0.00064149, 0.00226849, -0.00511272, 0.00707314, 0.00964429, -0.00928396, -0.00285497, 0.00342299, 0.00171489, -0.00799941, -0.00285225, 0.00757928, -0.00224407, 0.00449708, -0.00062307, 0.00273612, 0.00812876, -0.01671559, 0.00284621, -0.00614659, -0.00798964, 0.00063516, 0.00167152, 0.00315059, -0.001281, 0.00890131, -0.00723129, 0.00575566, 0.00524315, -0.01224198, 0.00741223, 0.00453973, -0.00896904, -0.00339381, 0.00066619, -0.00678734, -0.000696, -0.00456493, -0.00425199, 0.0121608, 0.0022243, -0.0011022, 0.00491055, -0.00157246, -0.00456132, 0.00963145, -0.00732792, -0.00527633, -0.00179105, 0.00408716, -0.01042648, 0.01603158, 0.00310135, -0.00318238, -0.0108411, -0.00365555, 0.00624829, 0.00516488, -0.00473944, -0.0084704, 0.00221371, 0.0039786, 0.0018583, -0.00306016, -0.00525569, 0.00040735, -0.00392365, -0.00475151, 0.01016817, 0.00796913, 0.00520816, -0.00935592, 0.00106179, 0.00853073, -0.01050146, 0.00027911, -0.00214509, 0.00525465, -0.00560547, -0.00421736, -0.00049171, 0.00316378, 0.00066313, 0.00168376, -0.00468877, -0.00104534, -0.00282697, 0.00136511, -0.0068633, 0.01402674, 0.01599575, -0.0012725, -0.01173447, -0.00158709, -0.00285552, 0.00250396, 0.00078214, 0.00990979, -0.00017961, -0.00485152, 0.00315458, -0.00697577, 0.00722621, -0.01097339, -0.00971649, -0.01533084, 2.73e-05, 0.01014862, 0.01165692, -0.00172774, 0.00547334, 0.00200054, -0.00487844, -0.00525726, 0.01603271, 0.00069549, -0.01459517, 0.00539873, -0.0006652, 0.00588824, -0.01355367, 0.01460059, -0.00480348, -0.00595557, 0.00313525, 0.00724424, 0.00111043, -0.01112549, -0.00099512, 0.00130128, -0.00018474, 0.00080798, -0.00244789, 0.00562326, -0.00117183, 0.00040218, 0.00299202, 0.00137861, -0.00539859, -0.00067993, 0.00032725, 0.0001941, -0.00086089, 0.0056344, 0.00299875, -0.00868917, 0.00504481, -0.00452243, -0.0019969, -0.00436659, 0.00054082, -0.00439316, 0.00818496, 0.00179418, -0.00583505, -0.00928592, 0.00764307, -0.00199804, 0.00917415, -0.00457378, 0.00832471, -0.00434904, 0.00037972, -0.00887667, -0.00128331, 0.00165485, 0.00742649, -0.00194806, 0.00814817, -0.00301438, 0.00430943, -0.00190474, -0.0057289, -0.0028207, -0.00554935, -0.00195533, -0.00298302, -0.00016307, 0.00761793, -0.00439412, 0.00865858, 0.01157876, -0.00821, -0.00368571, 0.00559372, -0.00425588, -0.00352295, 0.00230729, 0.00712623, 0.00479879, -0.00170175, -0.0057819, -0.00722038, -0.00155054, 0.00052185, -0.00474856, -0.00113171, 0.00079218, 0.00294638, -0.00824271, 0.0032095, 0.00814628, -0.00153449, -0.00200283, -0.00677745, 0.00221621, 0.00420122, 0.0045858, -0.0045448, 0.00106146, 0.0061675, -0.00086375, 0.00552112, -0.0040074, -0.00921631, 0.00199304, -0.00714083, -0.00482904, 0.0036328, 0.00389299, -0.00389458, -0.00225228, 0.00953839];
 const table=[];let cursor=0,slot=0;
 function weight(n,d){
 const start=cursor;cursor+=n*d;
 if(table[slot])return table[slot++];
 const w=new Int8Array(n*d);
 for(let i=0;i<w.length;i++){
 let h=start+1+i;h=Math.imul(h^(h>>>16),0x7feb352d);h=Math.imul(h^(h>>>15),0x846ca68b);h^=h>>>16;
 w[i]=(h>>>24)-128;
 }
 table[slot++]=w;return w;
 }
 function mul(rows,d){
 const n=rows[0].length,w=weight(n,d),s=1/(74*Math.sqrt(n));
 return rows.map(row=>{
 const out=new Float32Array(d);
 for(let i=0;i<n;i++){
 const t=row[i]*s,k=i*d;
 if(t)for(let j=0;j<d;j++)out[j]+=t*w[k+j];
 }return out});
 }
 function norm(row){
 let sq=0;for(let j=0;j<row.length;j++)sq+=row[j]*row[j];
 const inv=1/Math.sqrt(sq/row.length+1e-6);
 return row.map(t=>t*inv);
 }
 function predict(ids){
 cursor=slot=0;
 const E=weight(256,1000),P=weight(24,1000);
 const x=ids.map((id,i)=>Float32Array.from({length:1000},(_,j)=>E[id*1000+j]/74+.4*P[i*1000+j]/(74*Math.sqrt(24))));
 const add=rows=>rows.forEach((r,i)=>{for(let j=0;j<1000;j++)x[i][j]+=.2*r[j]});
 for(let layer=0;layer<16;layer++){
 cursor+=2000; // two RMSNorm gain vectors initialized to ones
 const z=x.map(norm),q=mul(z,1000),k=mul(z,1000),v=mul(z,1000);
 const att=q.map(row=>{
 const out=new Float32Array(1000);
 for(let b=0;b<1000;b+=100){
 const scores=k.map(key=>{let t=0;for(let j=b;j<b+100;j++)t+=key[j]*row[j];return t*.1});
 const max=Math.max(...scores),a=scores.map(t=>Math.exp(t-max)),sum=a.reduce((s,t)=>s+t);
 v.forEach((r,i)=>{for(let j=b;j<b+100;j++)out[j]+=r[j]*a[i]/sum});
 }return out});
 add(mul(att,1000));
 const mid=mul(x.map(norm),4240);for(const row of mid)for(let j=0;j<4240;j++)if(row[j]<0)row[j]=0;
 add(mul(mid,1000));
 }
 const f=norm(x.map(norm).reduce((a,b)=>a.map((t,j)=>t+b[j])));
 cursor+=1000+head.length;
 if(cursor!==200000000)throw Error('Parameter mismatch');
 const scores=Array(7).fill(0);
 for(let j=0;j<1000;j++)for(let i=0;i<7;i++)scores[i]+=f[j]*head[j*7+i];
 return scores.indexOf(Math.max(...scores));
 }
 self.onmessage=e=>self.postMessage(e.data.map(predict));
}
let cedarThread,cedarReject;
function askLarge(ids){
 if(cedarThread){cedarThread.terminate();cedarReject()}
 return new Promise((resolve,reject)=>{
 const url=URL.createObjectURL(new Blob(['('+cedarWorker.toString()+')()'],{type:'text/javascript'}));
 try{cedarThread=new Worker(url)}finally{URL.revokeObjectURL(url)}
 const worker=cedarThread;
 const timer=setTimeout(()=>{worker.terminate();if(cedarThread===worker)cedarThread=null;reject()},25000);
 cedarReject=()=>{clearTimeout(timer);reject()};
 worker.onmessage=e=>{clearTimeout(timer);resolve(e.data.map(i=>fleetModel.labels[i]));setTimeout(()=>{if(cedarThread===worker){worker.terminate();cedarThread=null}},30000)};
 worker.onerror=cedarReject;worker.postMessage(ids)
 });
}
const cedarAI=(()=>{
const panel=$('cedar'),box=$('caText'),log=$('caLog'),cars=[];
let queue=[],delay=0,clock=0,runId=0;
const tell=t=>log.textContent=t;
$('caOnline').onclick=async()=>{
 try{if((await roomPost('online-game','')).opened)return}catch{}
 tell('Open https://cedarmille-ai.coolsmile256.chatgpt.site/ to play online.');
};
const guideText="CEDAR\nCommand manual for Cedarmille 3.10.0 and CedarAI\n================================================\n\nQUICK INDEX\n  1\u20133     Getting started, syntax and building\n  4\u20136     Driving, firing and weather\n  7\u20139     Bots, coordinates and English commands\n  10\u201313   Troubleshooting, loops and decisions\n  14\u201315   3D driving and turret bearings\n  16\u201318   Named numbers, event waits and checking code\n\n1. Your first drive\n\nOpen CedarAI in the lower-right corner. Select Code, click Clear box,\ntype one instruction on each line, and press Run or Ctrl+Enter.\n\n.unlock()\n.drive()\n.bots(12)\n.follow()\nbots.bot1-3.patrol()\n\nClick dry land on the map to start driving. Use W, A, S and D to drive.\nThe first three bots circle you. The rest follow your car. B1 means bot 1.\nClose the panel by clicking its heading. Reopen it to change the orders.\nCommands run only when you click Run. Clear box only erases the text.\nStop all cancels delayed orders and parks the bots. Use .resume() to\ncontinue their routes. Use .brake() for your own vehicle.\n\n2. How to write Cedar\n\n.shortcut()                   Do one thing.\n.shortcut(number)             Give the command a number.\nbots.bot3.action()            Tell bot 3 what to do.\nbots.bot1-8.action()          Tell bots 1 through 8, including both ends.\nfunction.subfunction.option() Use the longer form with a fixed option.\n\nThe dot separates words. Use parentheses at the end. The target-first\nform also accepts bots.bot3.stop without parentheses. You can use\nupper or lower case. Use whole numbers without spaces inside a command.\nWrite # before a comment. Use up to 80 instructions and 1,800 characters.\nRun replaces pending waits. Already executed changes remain in the game.\n\n3. Maps and building\n\n.map(5)       Generate a new world at detail 5. Run this alone.\nmap.generatemap.l10()         Same as .map(10). The l is a lowercase L.\n\nDetail ranges from 1 to 10. Higher levels add more towns, roads and\nrailways. Level 10 may run slowly. Save your build before replacing it.\nIf the game asks for confirmation, Cancel keeps your existing map.\n\n.save()       Export the map as a JSON file. Use Load map to restore it.\n              Bot orders are separate. Save your code as text to reuse it.\n.cities()     Add settlements where space and terrain allow.\n.finish()     Finish a road or roundabout after placing waypoints.\n.undo()       Undo the most recent supported build change.\n.pan()        Switch to moving the map.\n.zoomin()     Zoom closer.\n.zoomout()    Zoom farther away.\n.fit()        Fit the map to the screen.\n.drive()      Choose Drive mode. Click the map to place your vehicle.\n.lock()       Turn Road lock on. Choose a road when you start driving.\n.unlock()     Turn Road lock off to start on open land.\n\n4. Your vehicle\n\nThese actions work during a drive. Each pedal lasts one second by\ndefault. Give it a whole number from 1 to 10 for a longer press.\nFor example, .forward(3) holds the accelerator for three seconds.\n\n.forward()    Accelerate. Also .go()\n.reverse()    Back up. Also .back() and .revernd()\n.left()       Steer left while moving.\n.right()      Steer right while moving.\n.brake()      Hold the brake.\n.boost()      Accelerate faster.\n.laneleft()   Move left on a road with lanes.\n.laneright()  Move right on a road with lanes.\n\n.turnaround() Reverse direction. Also .turn() and .uturn()\n.tow()        Ask the current vehicle to attach or release a tow.\n.drop()       Request a trailer drop. You need a trailer attached.\n\nCommands on consecutive lines begin together unless you use a wait.\nFor a short drive, start the vehicle first, then run this example.\n\n.forward(3)\n.wait(1)\n.left()\n.wait(2)\n.brake()\n\n5. Turrets and game controls\n\nSelect a military vehicle such as Recon buggy and start driving.\nThe game blocks firing in peaceful mode and during reload.\n\n.fire()             Fire once, like F. Also .f() and .shoot()\n.turretrotate()     Turn your aim 45 degrees clockwise.\n.turretrotate(90)   Rotate right by 90 degrees.\n.turretrotate(-90)  Rotate left by 90 degrees.\n.aimreset()         Return control of aiming to the mouse.\n\nChoose any angle from -360 to 360. The player turret takes\ntime to turn. Wait before firing. Heavy vehicles rotate more slowly.\n\n.turretrotate(45)\n.wait(2)\n.fire()\n.aimreset()\n\n.pause()      Pause the simulation. Press P or Resume to return.\n.play()       Resume the simulation.\n.help()       Display the quick reference.\n.status()     Report the number of bots and how many are stopped.\n\n6. Weather and traffic\n\nFor weather use .clear(), .cloudy(), .rain(), .snow() or .auto().\nAuto lets the game change weather. Rain and snow reduce road grip.\nFor traffic use .quiet() for none, .light(), .medium() or .heavy().\nTraffic vehicles are separate from CedarAI bots.\n\n7. Your fleet\n\n.bots(50) or bots.create.n50() sets the total to 50. You can also use\n.spawn(50). The number is a total, not an amount to add. Choose 0 to 50.\nReducing the count removes the highest numbers. .bots(0) clears the fleet.\n\nUse these actions for all bots or add a target in front.\n\n.follow()     Form a convoy behind you.\n.patrol()     Circle your vehicle.\n.explore()    Roam independently.\n.stop()       Park and remember the current route.\n.blank()      Clear the route, park, and reset the speed limit to 240.\n.resume()     Resume at the default limit of 240. After blank, follow.\n.slow()       Limit speed to 90 map units per second.\n.fast()       Raise the limit to 450. A stopped bot still needs resume.\n\nTwo ways to target a group and one way to target everyone\n\nbots.bot2-6.follow()\nbots.follow.b2to6()\nbots.follow.all()      This one includes everyone, even outside 2-6.\n\nFor one bot use bots.bot2.follow() or bots.follow.b2().\nReplace follow with patrol, explore, stop, blank, resume, slow or fast.\nThe first and last numbers must both exist. Use ascending order.\n\nAdditional target-first actions\n\nbots.bot1.forward()       Move 250 map units ahead.\nbots.bot2.reverse()       Turn and go 250 units behind the starting point.\nbots.bot3.left()          Head 250 units to the left.\nbots.bot4.right()         Head 250 units to the right.\nbots.bot5.turnaround()    Take the same route as reverse.\nbots.bot1-5.turretrotate() Rotate each bot turret 45 degrees clockwise.\nbots.bot1-5.aimreset()    Point the turrets straight ahead.\nbots.bot1-5.fire()        Fire once from each ready bot.\n\nBot turrets use the Recon buggy. Start driving before firing. Peaceful\nmode and reload times apply. Bots use simple steering and avoid water.\nThey can get stuck near shorelines. Following bots regroup if very far\naway. These are computer drivers, not new people joining a network room.\n\n8. Destinations, speed and time\n\nbots.goto.x10000y15000()   Send all bots toward the middle of the map.\nbots.speed.v160()          Set the fleet speed limit to 160 map units/s.\ntime.wait.s5()             Wait five driving seconds. Same as .wait(5).\n\nX runs from 0 to 20000 to the right. Y runs from 0 to 30000 downward.\nSpeed accepts 10 to 500. Wait accepts 0 to 60 seconds. The wait clock\nadvances only while driving and unpaused. Speed is a limit, not a promise.\nA new Run cancels leftover steps. Use short programs to try things out.\n\n.bots(50)\n.follow()\nbots.bot1-6.patrol()\nbots.bot7-10.explore()\n.wait(5)\nbots.bot1-10.stop()\n.wait(3)\nbots.bot1-10.resume()\n\n9. English mode\n\nSwitch Code to English for short driving requests. Use one action per\nline. Skip dots and parentheses. For example, try these three lines.\n\nbots 12\nall follow me\nbots 1-3 circle me\n\nThe classifier recognizes follow, stop, patrol, explore, fast, slow and\nresume. It can misunderstand unfamiliar wording. Check the response\nafter Run. Use Code for exact commands, map tools, turrets and firing.\nCedarAI runs locally. Its 200M transformer has fixed seeded layers and\na classifier trained on 111 command examples. A smaller model handles\nfallback or batches over eight interpreted requests. It is not a chatbot.\n\n10. Troubleshooting\n\nNo bots visible? Create bots, select Drive and click dry land. Turn off\nRoad lock if there is no road. Zoom out or use .follow() to regroup.\nUnknown command? Check the dots, final parentheses and Code mode.\nNo movement? Check pause, speed, water and whether you are in Drive.\nA program stopped? Read the message under Run. Fix the reported line.\nNeed a clean start? Click Stop all, clear the box, then run .bots(0).\n11. Loops\n\nUse for when you know how many times to repeat something. This example\ntells the first three bots to patrol, then follow you, three times.\n\n.bots(12)\nfor 3\n  bots.bot1-3.patrol()\n  .wait(4)\n  bots.bot1-3.follow()\n  .wait(4)\nend\n\nUse while when you want to keep going as long as something is true.\nStart driving before you run this example.\n\nwhile driving\n  .turretrotate(45)\n  .wait(2)\nend\n\nUse while moving for a moving vehicle or while stopped for a stationary\none. Each condition is checked at the start of a pass. If it is false,\nthe program skips to the line after end. Stop all cancels the program.\n\nChoose a repeat count from 1 to 50. Use up to four nested blocks, with end\non its own line. Multiple loops can follow each other. Indentation is\noptional. There is a short pause between passes. Create your bots\nbefore a loop. Put map generation, saving, pausing and mode changes\noutside loops. Leaving Drive cancels unfinished loops.\n\n12. Bridge Run and quick controls\n\nChoose Start guided drive to take six cars from West Market across\nCedar Bridge. Hold W or the Forward button. Road lock steers for you.\nPass the three yellow markers in order. Timing starts when you move.\nYour best time stays on this device. Exit hides the challenge. Show tools returns to the builder layout.\n\nOpen CedarAI and choose Follow, Patrol, Explore or Resume for the\nwhole fleet. These buttons start six bots if you have none. Save code\nstores one program in this browser. Load code puts it back in the box.\nRun starts it. Bridge run loads the starter map. Save your map first.\n\n13. More ways to repeat and decide\n\nCount up, down or skip numbers. The last number is included if the\nstep reaches it. $i inserts the current number. Use it for a bot number,\na wait time or a turn angle. Choose one letter per range.\n\n.bots(8)\nfor i from 1 to 8 step 2\n  bots.bot$i.patrol()\nend\n\nfor i from 8 to 2 step -2\n  bots.bot$i.follow()\nend\n\nTo visit every bot, use for each bot. This uses $i automatically.\nRepeat is another name for a counted loop. Nest up to four blocks.\nCreate bots before the loop. Use different letters for nested ranges.\n\n.bots(6)\nrepeat 2\n  for each bot\n    bots.bot$i.stop()\n  end\n  .wait(1)\n  .resume()\nend\n\nUse if and else to make a decision once. While repeats while a test\nis true. Until repeats while the test is false and may run zero times.\nBreak exits the nearest loop. Continue skips to its next pass.\n\n.bots(6)\nwhile driving\n  if time >= 30\n    break\n  end\n  if speed > 30\n    .fast()\n  else\n    .slow()\n  end\n  .wait(1)\nend\n\nConditions include driving, moving, stopped, raining and snowing.\nCompare speed (mph), time (driving seconds since Run), bots (fleet size)\nor a loop letter such as i with a whole number. Use <, >, <=, >=, == or !=.\nFor example, if i == 3 followed by continue and end skips bot 3.\nUse $i in commands but just i in tests. Each range allows up to 50\npasses. Programs have an 80-instruction limit before range expansion\nand a 1,500-step limit after it. Stop all ends a running program.\n\n14. Driving in 3D\n\nBuild roads and place objects on the 2D map as usual. Choose Drive\nand click a road. Your vehicle now has a 3D chase camera. In reverse,\nthe camera looks behind you. The inset map on wide screens stays north\nup. Use 2D view to see your route from above and 3D view to return.\nShow tools restores the toolbar. Exit Drive to build again in 2D.\n\nThe road geometry and vehicles come from your current map. Buildings\nand scenery are representative. The overhead map shows additional\ndetails such as service activity and hazards. Use that view for a\nprecise overview or to locate another player. Aircraft use a 3D chase view. Press H for flight controls. The camera does not change vehicle physics.\n\n15. Set a turret angle\n\nThe turret points along the vehicle at 0 degrees. Think of a clock\nface with the front of the vehicle at 12. Angles are in degrees.\n\n             0 or 360  front\n                      |\n     -90 or 270  -----+-----  90  right\n                      |\n               180  behind\n\nPositive angles go clockwise. Negative angles go counterclockwise.\nUse values from -360 through 360. Decimals such as 22.5 are valid.\nLeave off the degree symbol. The angle readout wraps at 360 degrees.\n\n.turretset(90)       Aim right relative to the vehicle.\n.turretset(90)       Still right. Setting the same angle twice is safe.\n.turretrotate(-30)   Subtract 30 from the target. Now aim at 60.\n.turretrotate()      Add the default 45 degrees. Now aim at 105.\n.turretset(0)        Point straight ahead and keep that bearing.\n.aimreset()          Release the locked bearing and return to mouse aim.\n\nSelect a military vehicle and start a drive before aiming your turret.\nA set angle stays relative to your vehicle as it turns. The player\nturret moves toward the target at its mechanical rate. Use wait until\naimed to wait for it to settle. A 360-degree target equals zero. An\nangle command sets a destination and does not force a complete spin.\n\n.turretset(45)\nwait until aimed\n.wait(1)\n.turretset(-45)\nwait until aimed\n.aimreset()\n\nUse the same numbers for individual bots, groups, or everyone.\n\n.bots(8)\nbots.bot1.turretset(0)\nbots.bot2-4.turretset(90)\nbots.bot5-8.turretset(-90)\nbots.all.turretrotate(22.5)\n\nA bot changes to the Recon buggy when given a turret command.\nIts turret turns immediately. You can give these orders before a drive.\nbots.bot1-8.aimreset() returns the selected turrets to the front.\nOnly the player turret uses wait until aimed. Wait for reload before\nusing fire again. Peaceful mode continues to block firing.\n\n16. Reuse numbers with let\n\nChoose a short name starting with a letter. Letters, numbers and\nunderscores are allowed. Define it once at the start, before using it.\nA $ before a name inserts its value in the command. You can use a\ndifferent name in each program. Names are not shared between runs.\n\nlet count = 6\nlet angle = 22.5\n.bots($count)\nfor i from 1 to $count\n  bots.bot$i.turretset($angle)\nend\n\nEdit count to change the fleet. Edit angle to change all bearings.\nThe rules for the command still apply after substitution. For example,\na bot count must be a whole number within your current limit. Let binds\na number, not an arbitrary expression. Use a different loop letter from\nany name you have already declared.\n\n17. Wait for an event\n\n.wait(3) always waits three driving seconds. Wait until checks the game\nrepeatedly and continues only after the test becomes true. It does not\nneed end. Unlike until, it has no body. Do not put an action needed to\nmake the condition true after the wait.\n\n.bots(6)\n.follow()\nwait until speed >= 15\n.fast()\nwait until stopped\n.stop()\n\nStart driving and accelerate to 15 mph. The bots speed up. Brake to\na stop and the bots park. If you never stop, the last step waits.\nUse Stop all to cancel. The same tests work with if and while.\nSupported events include driving, moving, stopped, raining, snowing,\naimed, and comparisons on speed, bots, or time.\n\n18. Check code and learn from mistakes\n\nClick Check code before Run. The checker reads your code without\nstarting a drive, replacing the map, issuing orders or saving anything.\nIt catches misspelled commands, unknown names, bad ranges, and missing\nend lines. It cannot predict traffic, timeouts, a vehicle change or\nwhether a wait will ever finish. Check code applies to Code mode.\n\nTry fixing each example before pressing Run.\n\n.bots(0) followed by .follow()     Create at least one bot first.\nbots.bot7-2.stop()                 Use bots.bot2-7.stop().\n.turretset()                       Supply an angle, even for zero.\n.turretrotate(400)                 Use an angle from -360 to 360.\n.wait($delay)                      Write let delay = 2 above it.\nfor 3 followed by .slow()          Add end on the next line.\n\nFor a fresh start, press Stop all. Clear box only clears your editor.\nChoose an example in the dropdown to load it without running it. Save\ncode stores one program on this device. Save your game map separately.\nThe Download manual link saves this guide as a plain UTF-8 text file.\n\n19. Views and equipment\nChoose First person or Cockpit, then Chase view to return. Low use reduces distance and detail.\nF and .fire() use the current ground mount and round. The numbers show loaded rounds / reserve.\nTriple shots cost three. Select a single shot to use leftovers. Empty magazines reload automatically.\nStop for eight seconds after pressing Resupply. Moving cancels it. Bots carry 60 rounds each.\nAircraft keep their own stores and rearm at airports. Press H for flight controls.\n\n20. Railways and gauge changes\nOpen Railways and turn Trains off while you learn. Build at least two long\nlines. Snap the end of the second line to the first. A crossing in the middle\ndoes not connect the lines. Try Standard to Irish, then Russian to Imperial.\nSelect your junction. A red marker means trains can derail. Install a layout\nyourself and look for green before turning Trains back to Normal.\n\nThree running rails share a rail. The game requires a difference of at least\n125 mm. This is a game rule. A powered third rail does not change gauge.\nFour rails give each gauge a pair. Use them for close sizes such as 1520 and\n1524 mm. Both layouts equip both connected lines with a second running gauge.\nA train keeps its wheels. Check that the next line also accepts them.\nBogie exchange changes the wheel assemblies after an 8.5 second stop.\nA gauge changer adjusts the wheels in 3 seconds. The game assumes compatible\nequipment. Both station options work at either end of a junction in either\ndirection. Use a station where a third gauge enters an existing dual line.\n\nOne daily incident can occur in each local half-day, midnight to noon and\nnoon to midnight, with active trains. Incompatible transitions cause additional\nderailments. A recovery crew closes the affected lines for 45 seconds, rerails\nthe cars and checks the track. Cleanup does not install missing equipment.\nFor a single route with two gauges, set Gauge and End gauge before building.\nChoose where the first ends with the Change at slider (5 to 95 percent).\nThe length follows your curve. The red marker is the junction. Finish the\nroute, open Railways and install equipment. Undo removes both sections.\nFor more changes, snap additional sections to the ends.\n21. Conductor, Harbor and rescue\nIn Railways choose the numbered line. Convert changes its gauge and replaces\nits extra rails. Parallel builds a separate line on the selected side. Set\nTrack for the new track count. Check the preview and both ends. Undo works\non either change. Enable trains and choose an open line at least 1200 px long.\nDrive train takes control. W and S change power. B brakes. Space is emergency.\nJ cycles routes. H sounds the horn if sound is on. R reverses at a stop.\n\nTry in Cedar code mode on Cedar Crossing\ntrain.board(1)\ntrain.power(4)\n.wait(3)\ntrain.brake()\n\ntrain.power(0) coasts. Power goes to 8. train.route(1) takes the first branch,\ntrain.route(2) the second and so on. Other commands are train.horn(),\ntrain.emergency(), train.reverse() and train.exit().\n\nUse Harbor to launch in water near the center of the map. W and S adjust\npower from -3 (reverse) to 8. A and D steer. B stops. Cedar examples follow.\nboat.launch(8)\nboat.paint(100)\nboat.trim(31)\nboat.power(3)\n.wait(2)\nboat.turn(-15)\nboat.brake()\n\nBoat IDs 1 to 31 follow the Harbor menu from top to bottom. Color values\nrange from 0 to 199. Turns use signed degrees between -360 and 360.\nboat.exit() ends the ride. Try conditions such as hull < 50, flood > 10,\npower == 4, pursuit, aboard, sinking and swimming in if or wait until.\nAfter a hull split, swim with W S A D. Reach shore or another boat, or use\nSOS for rescue in 15 seconds. Avoid sharks. After 60 seconds without rescue\nthe game ends. Exit and launch again. To request rescue automatically use\nwait until swimming\nboat.sos()\n\nSigns adds numbered visual labels. Select Road, Rail or Water and a type.\nChoose a number and optional name, press Place on map and click. Water\nmarkers require water. Advance number increments after each placement.\nIn multiplayer, guests see the shared canvas. WASD moves their own vehicle,\nSpace brakes. Hosting, construction and the conductor remain host controls.\n22. Warships\nHarbor numbers 26 through 31 are the patrol cutter, corvette, frigate,\ndestroyer, cruiser and battleship. Turn off peaceful mode for naval combat.\nSelect Bow cannon, Port or Starboard, then press Fire or F. Each mount has\na separate reserve and a cooldown. Shots can hit NPC boats and trigger\nCoast Guard pursuit. Guests choose Harbor in the Player menu while the\nhost sails. Select a mount and use Fire. Host permissions remain separate.\n\n";
$('caDownload').href=URL.createObjectURL(new Blob([guideText],{type:'text/plain;charset=utf-8'}));
$('caOpen').onclick=async()=>{
 if(location.hostname==='127.0.0.1'&&location.pathname.length>10){
 try{if((await roomPost('cedar-manual','')).opened)return}catch{}
 }
 const sheet=$('caManual');sheet.textContent=guideText;sheet.hidden=!sheet.hidden;
 $('caOpen').textContent=sheet.hidden?'Open file':'Close file';
 if(!sheet.hidden){sheet.focus();sheet.scrollTop=0}
};
const sample='bots.create.n50()\nbots.follow.all()\nbots.patrol.b1to8()\nbots.explore.b9()\nbots.speed.v140()\ntime.wait.s5()\nbots.stop.all()\ntime.wait.s2()\nbots.resume.all()';
const botOps=['forward','reverse','left','right','turnaround','turretrotate','turretset','aimreset','fire'];
const actions={blank:'Clear orders and park',follow:'Form a convoy behind you',stop:'Brake and hold position',patrol:'Circle your vehicle',explore:'Roam independently',fast:'Set speed limit to 450',slow:'Set speed limit to 90',resume:'Continue route at default limit 240'};
for(const [name,desc] of Object.entries(actions)){
 const row=document.createElement('p');row.textContent='bots.'+name+'.all() — '+desc;$('caActions').append(row)
}
$('caHelp').onclick=()=>{const g=$('caGuide');g.hidden=!g.hidden;$('caHelp').setAttribute('aria-expanded',String(!g.hidden));if(!g.hidden)g.scrollIntoView({block:'nearest'})};
let codeDraft=box.value,chatDraft='bots 12\nall follow me\nbots 1-3 circle me';
$('caMode').onchange=()=>{if($('caMode').value==='code'){chatDraft=box.value;box.value=codeDraft}else{codeDraft=box.value;box.value=chatDraft}};
const shortcuts={
 forward:'Accelerate',reverse:'Back up',left:'Steer left',right:'Steer right',brake:'Brake',boost:'Accelerate faster',laneleft:'Move one lane left',laneright:'Move one lane right',
 turnaround:'Make a U-turn',tow:'Attach or release a tow',drop:'Drop your trailer',
 fire:'Fire once (F)',turretrotate:'Turn 45° clockwise',aimreset:'Return to mouse aim',
 zoomin:'Zoom in',zoomout:'Zoom out',fit:'Fit the map',save:'Save map to file',undo:'Undo last build',drive:'Open Drive mode',pan:'Open Pan mode',finish:'Finish the path',cities:'Generate cities',lock:'Enable Road lock',unlock:'Disable Road lock',
 clear:'Clear sky',cloudy:'Cloudy sky',rain:'Rain',snow:'Snow',auto:'Automatic weather',
 quiet:'No traffic',light:'Light traffic',medium:'Medium traffic',heavy:'Heavy traffic',
 pause:'Pause game',play:'Resume game',help:'Show Help',status:'Show fleet counts'
};
const pedals={forward:'forward',reverse:'reverse',left:'left',right:'right',brake:'brake',boost:'boost',laneleft:'lane-left',laneright:'lane-right'};
const held=new Map();
const release=()=>{for(const [key,id] of held){clearTimeout(id);state.driveKeys.delete(key)}held.clear()};
function short(line,fail){
 const m=line.match(/^(?:player\.control|game\.control|map\.control)?\.([a-z]+)\((-?\d+)?\)$/);
 if(!m)return null;
 const key=({revernd:'reverse',back:'reverse',f:'fire',turn:'turnaround',go:'forward',shoot:'fire',uturn:'turnaround',spawn:'bots'})[m[1]]??m[1];
 const arg=m[2]===undefined?null:Number(m[2]);
 if(key==='bots'&&arg!==null&&arg>=0)return 'bots '+arg;
 if(key==='wait'&&arg!==null&&arg>=0)return 'wait '+arg;
 if(key==='map'&&arg>=1&&arg<=10)return 'map '+arg;
 if(Object.hasOwn(actions,key)&&arg===null)return 'all '+key;
 if(!Object.hasOwn(shortcuts,key))fail('Unknown shortcut. Click Help.');
 if(key==='turretrotate'){if(Math.abs(arg)>360)fail('Choose −360 to 360 degrees.')}
 else if(Object.hasOwn(pedals,key)){if(arg!==null&&(arg<1||arg>10))fail('Use 1–10 seconds.')}
 else if(arg!==null)fail('Use empty parentheses.');
 return '@'+key+' '+(arg??(key==='turretrotate'?45:1));
}
function playerControl(k,n){
 if(k.startsWith('boat.')||k.startsWith('train.')){V3.craft40(k,n);return}
 const d=state.drive;
 if(Object.hasOwn(pedals,k)||['turnaround','tow','drop','fire','turretrotate','turretset','aimreset'].includes(k)){
 if(!d?.free)throw Error('Choose Drive and click the map first.');
 if(Object.hasOwn(pedals,k)){
 const key=pedals[k];clearTimeout(held.get(key));state.driveKeys.add(key);
 held.set(key,setTimeout(()=>{state.driveKeys.delete(key);held.delete(key)},n*1000));return}
 if(k==='turnaround')return turnAround();
 if(k==='tow'||k==='drop')return $(k==='tow'?'tow-action':'drop-tow').click();
 if(k==='aimreset'){delete d.cedarAim;delete d.cedarBearing;return}
 if(!militaryVehicles[$('vehicle').value])throw Error('Choose a military vehicle first.');
 if(k==='fire'){
 if(peaceful())throw Error('Firing is disabled in peaceful mode.');
 if(performance.now()<(d.fireAt??0))throw Error('Reloading. Try again in a moment.');
 if(!fireMilitary(d,performance.now()))throw Error('Check ammunition or wait for reload. Stop to resupply.');return}
 const base=k==='turretset'?0:(d.cedarBearing??((d.turret??d.free.angle)-d.free.angle));
 d.cedarBearing=(base+n*Math.PI/180)%(Math.PI*2);
 d.cedarAim=d.free.angle+d.cedarBearing;return
 }
 if(k==='help'){$('caGuide').hidden=false;$('caHelp').setAttribute('aria-expanded','true');return}
 if(k==='status'){return}
 if(k==='pause'||k==='play'){V3.setPause(k==='pause');return}
 if(k==='zoomin'||k==='zoomout')return zoom(k==='zoomin'?1.25:.8);
 if(k==='fit')return fit();
 if(k==='undo')return undo();
 if(k==='save')return saveMap();
 if(k==='finish')return finish();
 if(k==='drive'||k==='pan'){if(state.mode!==k)$(k).click();return}
 if(k==='cities')return $('generate-cities').click();
 if(k==='lock'||k==='unlock'){if($('road-lock').checked!==(k==='lock'))$('road-lock').click();return}
 const traffic=['quiet','light','medium','heavy'].includes(k),sel=$(traffic?'traffic-density':'weather');
 sel.value=k==='quiet'?'None':k[0].toUpperCase()+k.slice(1);sel.dispatchEvent(new Event('change'));repaint();
}
function insertCode(line){
 if($('caMode').value!=='code'){$('caMode').value='code';$('caMode').onchange()}
 box.value=(box.value.trim()?box.value.trim()+'\n':'')+line;box.focus();box.scrollTop=box.scrollHeight;
}
for(const [k,desc] of Object.entries(shortcuts)){
 const b=document.createElement('button');b.type='button';b.textContent='.'+k+'()';b.style.margin='3px';b.onclick=()=>insertCode(b.textContent);
 const row=document.createElement('div');row.append(b,' '+desc);$('caQuick').append(row)
}
$('caClear').onclick=()=>{box.value='';box.focus()};
function botControl(c,s){
 if(s.action==='turretrotate'||s.action==='turretset'){c.swivel=((s.action==='turretset'?0:c.swivel||0)+(s.value??45)*Math.PI/180)%(Math.PI*2);c.model='Recon buggy';return}
 if(s.action==='aimreset'){c.swivel=0;return}
 if(s.action==='fire'){
 if(!c.free||peaceful()||performance.now()<(c.fireAt||0))return;
 c.model='Recon buggy';const w=militaryVehicles[c.model],angle=c.free.angle+(c.swivel||0);
 c.stock39??=60;if(!c.stock39)return;c.stock39--;c.fireAt=performance.now()+w.reload;
 const p=c.free.point;shots.push({point:worldPoint(p.x+18*Math.cos(angle),p.y+18*Math.sin(angle)),angle,remaining:w.range,speed:w.velocity,radius:w.radius,power:w.power});return
 }
 c.stopped=false;c.next=0;c.mode='move';c.goal=null;
 c.direction=({forward:0,reverse:Math.PI,left:-Math.PI/2,right:Math.PI/2,turnaround:Math.PI})[s.action];
}
function program(source){
 const lines=[];
 source.toLowerCase().split('\n').forEach((s,i)=>s.split('#')[0].split(';').forEach(part=>{const text=part.trim();if(text)lines.push({text,no:i+1})}));
 if(!lines.length||lines.length>80)throw Error('Use 1–80 instructions.');
 const fail=(line,msg)=>{throw Error('Line '+line.no+' · '+msg)};
 let n=cars.length,j=0,budget=0;
 function condition(expr,line,vars){
 if(['sinking','swimming','aboard','pursuit'].includes(expr))return ()=>{const r=V3.ride40;return !!r&&!r.dead&&(expr==='aboard'||(expr==='sinking'?r.split&&!r.swim:expr==='swimming'?r.swim:!!r.guard))};
 if(expr==='aimed')return ()=>{const d=state.drive;if(!d?.free||d.cedarBearing==null)return false;const delta=d.free.angle+d.cedarBearing-V3.updateTurret(d,performance.now());return Math.abs(Math.atan2(Math.sin(delta),Math.cos(delta)))<.009};
 const m=expr.match(/^(speed|hull|flood|power|bots|time|[a-z])\s*(<=|>=|==|!=|<|>)\s*(\d+)$/);
 if(['driving','moving','stopped','raining','snowing'].includes(expr))return ()=>{
 const d=state.drive||V3.ride40;if(expr==='raining'||expr==='snowing')return weather===(expr==='raining'?'Rain':'Snow');
 return !!d&&(expr==='driving'||(expr==='moving')===(Math.abs(d.speed||0)>1))};
 if(!m||m[1].length===1&&!Object.hasOwn(vars,m[1]))fail(line,'Try moving, driving, speed > 20 or bots >= 3.');
 const [,key,op,value]=m;
 return ()=>{
 const a=key==='hull'?(V3.ride40?.hp??0):key==='flood'?(V3.ride40?.flood??0):key==='power'?(V3.ride40?.power??0):key==='speed'?Math.abs((state.drive||V3.ride40)?.speed||0)*METERS_PER_MAP_PIXEL*3.6/1.609344:key==='bots'?cars.length:key==='time'?clock-runStart:vars[key],b=+value;
 return {'<':a<b,'>':a>b,'==':a===b,'!=':a!==b,'>=':a>=b,'<=':a<=b}[op]
 }
 }
 function block(depth,vars,inLoop){
 if(depth>4)fail(lines[j-1],'Use at most four levels.');
 const steps=[];
 while(j<lines.length){
 const line=lines[j];
 const s=line.text.replace(/\$([a-z][a-z0-9_]*)\b/g,(_,name)=>{if(!Object.hasOwn(vars,name))fail(line,'Define $'+name+' before using it.');return String(vars[name])});
 if(s==='end'||s==='else')break;
 j++;if(++budget>1500)fail(line,'This range expands to too many steps. Shorten it.');
 const named=s.match(/^let\s+([a-z][a-z0-9_]{0,23})\s*=\s*(-?\d+(?:\.\d+)?)$/);
 if(named){
 if(depth||Object.hasOwn(vars,named[1])||['time','bots','speed','constructor','prototype'].includes(named[1]))fail(line,'Use a new name outside loops.');
 if(Math.abs(+named[2])>1000000)fail(line,'Use a smaller number.');
 vars[named[1]]=Number(named[2]);continue
 }
 if(s.startsWith('wait until ')){steps.push({action:'await',test:condition(s.slice(11).trim(),line,vars)});continue}
 if(s==='break'||s==='continue'){
 if(!inLoop)fail(line,'Use '+s+' inside a loop.');
 steps.push({action:s});continue
 }
 const head=s.match(/^(if|while|until|repeat|for)\s+(.+)$/);
 if(head){
 const [,kind,expr]=head;
 let op={action:kind==='if'?'branch':'loop',kind,condition:expr};
 const range=expr.match(/^([a-z])\s+(?:from\s+|=\s*)?(\d+)\s+to\s+(\d+)(?:\s+step\s+(-?\d+))?$/);
 if(kind==='for'&&(range||expr==='each bot')){
 const name=range?range[1]:'i',a=range?+range[2]:1,b=range?+range[3]:n,delta=range?.[4]?+range[4]:a>b?-1:1;
 if(Object.hasOwn(vars,name))fail(line,'Choose a different loop letter.');
 if(!n&&!range)fail(line,'Create bots first.');
 if(!delta||(b-a)*delta<0||Math.max(a,b)>10000||Math.abs((b-a)/delta)>=50)fail(line,'Use 1–50 passes and a step toward the end.');
 const begin=j;op.variants=[];
 for(let v=a;delta>0?v<=b:v>=b;v+=delta){
 j=begin;op.variants.push(block(depth+1,{...vars,[name]:v},true))
 }
 op.count=op.variants.length;op.body=op.variants[0];
 }else{
 if(kind==='for'||kind==='repeat'){
 if(!/^(?:[1-9]|[1-4]\d|50)$/.test(expr))fail(line,'Use for 3 or for i from 1 to 6.');
 op.count=+expr
 }else op.test=condition(expr,line,vars);
 op.body=block(depth+1,vars,inLoop||kind!=='if');
 }
 if(!op.body.length)fail(line,'Add commands inside the block.');
 if(kind==='if'&&lines[j]?.text==='else'){j++;op.alt=block(depth+1,vars,inLoop);if(!op.alt.length)fail(line,'Empty else block.')}
 if(lines[j]?.text!=='end')fail(line,'Missing end.');
 j++;steps.push(op);continue
 }
 const expanded=s.replace(/\$([a-z])\b/g,(_,name)=>{if(!Object.hasOwn(vars,name))fail(line,'Unknown loop letter $'+name);return vars[name]});
 try{
 const translated=parseCode(expanded);
 if(translated.startsWith('map '))fail(line,'Run map generation alone.');
 if(depth&&/^(bots |@(save|pause|play|drive|pan|cities|undo|finish) )/.test(translated))fail(line,'Put setup commands outside blocks.');
 const action=compile(translated,n)[0];
 if(action.action==='bots')n=action.value;
 steps.push(action)
 }catch(e){if(e.message.startsWith('Line '))throw e;fail(line,e.message.replace(/^Instruction 1: /,''))}
 }
 return steps
 }
 const result=block(0,{},false);
 if(!result.length)throw Error('Add an action after the definitions.');
 if(j!==lines.length)fail(lines[j],'Unexpected '+lines[j].text+'.');
 return result
}
let runStart=0;
function stepBlock(s){
 if(s.action==='branch'){queue.unshift(...(s.test()?s.body:s.alt||[]));return true}
 if(s.action==='break'||s.action==='continue'){
 const at=queue.findIndex(x=>x.action==='next');
 if(at<0)throw Error('Missing loop.');
 queue.splice(0,at+Number(s.action==='break'));return true
 }
 if(s.action==='loop'){
 const pass=s.pass||0;
 if(s.count!=null?pass<s.count:s.kind==='until'?!s.test():s.test()){
 queue.unshift(...(s.variants?.[pass]||s.body),{action:'next',loop:{...s,pass:pass+1}})
 }
 return true
 }
 if(s.action==='next'){
 if(s.loop.count==null||s.loop.pass<s.loop.count){queue.unshift(s.loop);delay=.25}
 return true
 }
 return false
}
function parseCode(src){
 const lines=src.toLowerCase().replace(/#.*$/gm,'').split(/[;\n]/).map(x=>x.trim()).filter(Boolean);
 return lines.map((line,i)=>{
 const craft=line.match(/^(boat|train)\.([a-z]+)\((-?\d+)?\)$/);
 if(craft){
 const [,kind,op,arg]=craft;
 const limits=kind==='boat'?{launch:[1,31],turn:[-360,360],power:[-3,8],paint:[0,199],trim:[0,199],brake:[],sos:[],exit:[]}:{board:[1,9999],route:[1,99],power:[0,8],horn:[],brake:[],emergency:[],reverse:[],exit:[]};
 if(!Object.hasOwn(limits,op))fail('Unknown '+kind+' command.');
 const range=limits[op];
 if(range.length?(arg==null||+arg<range[0]||+arg>range[1]):arg!=null)fail(range.length?'Use '+range.join(' to '):'Use empty parentheses.');
 return '@'+kind+'.'+op+' '+(arg||0)
 }
 const bearing=line.match(/^(?:(?:bots\.(all|bot\d+(?:-\d+)?)|player\.control))?\.(turretrotate|turretset)\((-?\d+(?:\.\d+)?)?\)$/);
 if(bearing){
 const [,target,cmd,num]=bearing;
 if(!num&&cmd==='turretset')fail('Give a bearing, for example .turretset(90).');
 const deg=num==null?45:Number(num);
 if(!Number.isFinite(deg)||Math.abs(deg)>360)fail('Use an angle from -360 to 360.');
 return target?(target==='all'?'all':target.slice(3))+' '+cmd+' '+deg:'@'+cmd+' '+deg
 }
 const direct=line.match(/^bots\.bot(\d+)(?:-(\d+))?\.([a-z]+)(?:\(\))?$/);
 if(/^(for|while|end)\b/.test(line))fail('Try for 3 or while driving, then end.');
 const quick=short(line,fail);
 if(quick){if(quick.startsWith('map ')&&lines.length!==1)fail('Run map generation alone.');return quick}
 if(direct?.[3]==='turretset')fail('Give a bearing.');
 if(direct&&(Object.hasOwn(actions,direct[3])||botOps.includes(direct[3])))return direct[1]+(direct[2]?'-'+direct[2]:'')+' '+direct[3];
 const m=line.match(/^([a-z]+)\.([a-z]+)\.([a-z0-9]+)\(\)$/);
 function fail(t){throw Error('Instruction '+(i+1)+': '+t)};
 if(!m)fail('Use function.subfunction.option()');
 const [,group,action,key]=m;
 if(group==='map'&&action==='generatemap'&&/^l([1-9]|10)$/.test(key)){
 if(lines.length!==1)fail('Run map generation by itself.');return 'map '+key.slice(1)}
 if(group==='time'&&action==='wait'&&/^s\d+$/.test(key))return 'wait '+key.slice(1);
 if(group==='bots'){
 if(action==='create'&&/^n\d+$/.test(key))return 'bots '+key.slice(1);
 if(action==='speed'&&/^v\d+$/.test(key))return 'all speed '+key.slice(1);
 if(action==='goto'&&/^x\d+y\d+$/.test(key))return 'all goto '+key.slice(1).replace('y',' ');
 if(Object.hasOwn(actions,action)&&(key==='all'||/^b\d+(to\d+)?$/.test(key)))return (key==='all'?key:key.slice(1).replace('to','-'))+' '+action;
 }
 fail('Unknown function or option. Check Help.');
 }).join('\n')
}
function infer(text){
 const words=text.match(/[a-z]+/g)||[];
 if(/\b(not|never|dont|avoid|except|then|and|or)\b/.test(text)||/[^a-z !?.]/.test(text))throw Error('Use one positive instruction per line.');
 const ids=words.map(w=>fleetModel.vocab[w]).filter(Boolean);
 if(!ids.length||ids.length>23||!words.some(w=>fleetModel.vocab[w]&&!/^(me|my|the|your|a|to|up|it|here|now|in|on|for|at|with|away|car)$/.test(w)))throw Error('Unknown command. Open Study the language.');
 const p=encode(fleetModel,ids),score=Math.max(...p);
 if(score<.62)throw Error('Unclear command. Try follow, patrol, explore or stop.');
 return {action:fleetModel.labels[p.indexOf(score)],ids};
}
function compile(src,n=cars.length){
 const steps=[];
 for(let line of src.toLowerCase().replace(/#.*$/gm,'').split(/[;\n]/)){
 line=line.trim().replace(/[–—]/g,'-');if(!line)continue;
 let m=line.match(/^(bots|wait) (\d+)$/);
 if(m){let value=+m[2];if(value>(m[1]==='bots'?50:60))throw Error('Maximum 50 bots or 60 seconds per wait.');
 if(m[1]==='bots')n=value;steps.push({action:m[1],value});continue}
 if(line.startsWith('@')){const [key,t]=line.slice(1).split(' ');steps.push({action:'control',key,value:+t});continue}
 if(!n)throw Error('Start with bots 12 or another count from 1 to 50.');
 m=line.match(/^(?:(?:bots?\s+)?(\d+)(?:\s*-\s*(\d+))?|all(?: bots)?|everyone)\s+(.+)$/);
 const lo=m?.[1]?+m[1]:1,hi=m?.[2]?+m[2]:m?.[1]?lo:n,cmd=m?m[3]:line;
 if(lo<1||hi<lo||hi>n)throw Error('Choose bots 1 to '+n+'.');
 let op={lo,hi,action:cmd};
 const bearing=cmd.match(/^(turretset|turretrotate) (-?\d+(?:\.\d+)?)$/);
 if(bearing){if(Math.abs(+bearing[2])>360)throw Error('Angle out of range.');steps.push({lo,hi,action:bearing[1],value:+bearing[2]});continue}
 if(/^speed \d+$/.test(cmd)){op.action='speed';op.value=+cmd.slice(6);if(op.value<10||op.value>500)throw Error('Speed must be 10–500.')}
 else if(/^goto \d+ \d+$/.test(cmd)){const [,x,y]=cmd.split(' ').map(Number);if(x>W||y>H)throw Error('Map bounds are 20000 × 30000.');op.action='goto';op.goal={x,y}}
 else if(!botOps.includes(cmd)&&cmd!=='blank'&&!fleetModel.labels.includes(cmd))Object.assign(op,infer(cmd));
 steps.push(op);
 }
 if(!steps.length||src.split(/[;\n]/).length>80)throw Error('Enter 1–80 instructions.');
 return steps;
}
function start(c,p){
 const a=c.id*2.4,r=38*Math.sqrt(c.id);
 c.free={point:worldPoint(p.x+r*Math.cos(a),p.y+r*Math.sin(a)),angle:a};c.speed=0;c.next=0;
 if(wet(c.free.point))c.free.point={...p};
}
const focusButton=$('focusGame');
function focusDrive(on){
 document.body.classList.toggle('drivingFocus',on);
 focusButton.textContent=on?'Show tools':'Focus view';
 focusButton.setAttribute('aria-pressed',String(on));
 resize();repaint();
}
window.focus39=on=>{focusButton.hidden=false;focusDrive(on)};focusButton.onclick=()=>{focusDrive(!document.body.classList.contains('drivingFocus'));canvas.focus()};
const recipes=[
 '.bots(8)\nfor i from 1 to 8 step 2\n  bots.bot$i.patrol()\nend',
 '.bots(6)\nfor each bot\n  bots.bot$i.stop()\nend\n.wait(1)\n.resume()',
 '.bots(6)\nwhile driving\n  if time >= 30\n    break\n  end\n  if speed > 30\n    .fast()\n  else\n    .slow()\n  end\n  .wait(1)\nend',
 '.bots(6)\nrepeat 2\n  for i from 6 to 1\n    bots.bot$i.patrol()\n  end\n  .wait(2)\n  .follow()\n  .wait(2)\nend'
];
recipes.push('let angle = 30\n.bots(6)\nbots.bot1-3.turretset($angle)\nbots.bot4-6.turretset(-30)', '.bots(6)\n.follow()\nwait until speed >= 15\n.fast()\nwait until stopped\n.stop()');
$('caRecipes').onchange=e=>{
 const k=e.target.selectedIndex-1;if(k<0)return;
 $('caMode').value='code';box.value=recipes[k];e.target.selectedIndex=0;box.focus();tell('Example loaded. Run it or change the numbers.')
};
let dashAt=0;
function dashUpdate(){
 if(clock<dashAt)return;dashAt=clock+.15;
 const mph=Math.round(Math.abs(state.drive.speed||0)*METERS_PER_MAP_PIXEL*3.6/1.609344);
 $('dashSpeed').textContent=mph;$('dashMeter').value=mph;
 $('dashMeta').textContent=weather+' · '+cars.length+' bots'
}
const tripBar=$('tripBar'),route=[9200,10000,11300];
let trip=null,trail=[],savedBest=0;
try{savedBest=Number(localStorage.getItem('cedar.bridge.best'))||0}catch{}
function beginTrip(){
 if($('use-notice').open)$('use-notice').close();
 const mapBefore=state.map;
 openStarterMap();
 if(state.map===mapBefore)return;
 if(window.V3?.paused)V3.setPause(false);
 $('vehicle').value='Hatchback';$('vehicle').dispatchEvent(new Event('change'));
 if(!$('road-lock').checked)$('road-lock').click();
 setMode('drive');
 selectDriveRoad(screen({x:8720,y:14500}));
 if(!state.drive?.free){tell('Click Market Road to start driving.');return}
 focusDrive(true);if(view.zoom<23)zoom(23/view.zoom);
 trip={elapsed:0,index:0,started:false};tripBar.hidden=false;$('tripAgain').hidden=true;
 $('tripText').textContent='Hold W or Forward to start · Road lock steers for you';
 panel.open=false;quickOrder('bots 6\nall follow\nall speed 500');
 const lead=state.drive.free;
 cars.forEach((car,i)=>{car.free={point:behind(lead.point,lead.angle,55+Math.floor(i/3)*40,(i%3-1)*22),angle:lead.angle};car.next=0;car.speed=0;car.blocked=0});
 canvas.focus({preventScroll:true});
}
function tripStep(dt,p){
 if(!trip||trip.finished)return;
 if(!trip.started&&Math.abs(state.drive.speed)<1)return;
 trip.started=true;trip.elapsed+=dt;
 if(p.x>=route[trip.index]-24&&Math.abs(p.y-14500)<145)trip.index++;
 const t=trip.elapsed.toFixed(1)+'s';
 if(trip.index===route.length){
 trip.finished=true;
 if(!savedBest||trip.elapsed<savedBest){savedBest=trip.elapsed;try{localStorage.setItem('cedar.bridge.best',String(savedBest))}catch{}}
 $('tripText').textContent='Finished · '+t+' · Best '+savedBest.toFixed(1)+'s';
 $('tripAgain').hidden=false;return
 }
 $('tripText').textContent=(trip.index+1)+'/3 · '+['Market Road','Cedar Bridge','Cedar Mill'][trip.index]+' · '+Math.round(distance(p,{x:route[trip.index],y:14500})*.1)+' m · '+t;
}
function tripDraw(){
 if(!trip||trip.finished)return;
 const pos=screen({x:route[trip.index],y:14500});
 ctx.save();ctx.translate(pos.x,pos.y);
 const glow=ctx.createRadialGradient(0,0,19,0,0,39);glow.addColorStop(0,'#ffcd5d9e');glow.addColorStop(1,'#ffce5500');ctx.fillStyle=glow;ctx.fillRect(-40,-40,80,80);
 ctx.strokeStyle='#163e37';ctx.lineWidth=5;
 ctx.beginPath();ctx.arc(0,0,21,0,Math.PI*2);ctx.stroke();ctx.strokeStyle='#ffd05a';ctx.lineWidth=3;ctx.stroke();
 ctx.fillStyle='#163e37';ctx.fillRect(-12,-48,24,22);ctx.fillStyle='#ffd05a';ctx.font='bold 15px system-ui';ctx.textAlign='center';ctx.fillText(String(trip.index+1),0,-32);ctx.restore();
}
$('quickTrip').onclick=beginTrip;
$('quickRoom').onclick=()=>{$('use-notice').close();$('host-room').click()};
$('tripExit').onclick=()=>{focusDrive(false);trip=null;tripBar.hidden=true;canvas.focus()};
$('tripAgain').onclick=beginTrip;
$('caTrip').onclick=beginTrip;
const orders=$('caOrders');
for(const [action,label] of [['follow','Follow'],['patrol','Patrol'],['explore','Explore'],['resume','Resume']]){
 const b=document.createElement('button');b.textContent=label;b.type='button';b.onclick=()=>{
 quickOrder((cars.length?'':'bots 6\n')+'all '+action);
 for(const el of orders.children)el.setAttribute('aria-pressed',String(el===b))
 };orders.append(b)
}
$('caSave').onclick=()=>{try{localStorage.setItem('cedar.saved',JSON.stringify({mode:$('caMode').value,text:box.value}));tell('Program saved on this device.')}catch{tell('Device storage is unavailable.')}};
$('caLoad').onclick=()=>{try{const item=JSON.parse(localStorage.getItem('cedar.saved'));if(!item)return tell('Save a program first.');$('caMode').value=item.mode;box.value=item.text;box.focus();tell('Loaded. Press Run to start.')}catch{tell('Could not load your program.')}};
function recordTrail(p,a){
 if(!trail.length||distance(p,trail[0])>900)trail=[{...p,a}];
 if(distance(p,trail[0])>9){trail.unshift({...p,a});if(trail.length>90)trail.pop()}
}
function behind(p,a,back,side){
 let last={...p,a};
 for(const v of trail){
 const gap=distance(last,v);
 if(gap>0&&gap>=back){const angle=Math.atan2(last.y-v.y,last.x-v.x);return worldPoint(last.x-back*Math.cos(angle)-side*Math.sin(angle),last.y-back*Math.sin(angle)+side*Math.cos(angle))}
 back-=gap;last=v
 }
 return worldPoint(last.x-back*Math.cos(last.a)-side*Math.sin(last.a),last.y-back*Math.sin(last.a)+side*Math.cos(last.a))
}
let bridges=[],bridgeTime=-1;
function water(p){
 if(![0,9].includes(terrainAt(state.map,p)))return false;
 if(clock>bridgeTime){bridges=state.lines.filter(l=>l.kind.category==='Bridges'||l.kind.name==='Tunnel');bridgeTime=clock+.8}
 return !bridges.some(l=>l.points.some((end,j)=>j&&project(p,l.points[j-1],end).distance<Math.max(52,l.kind.lanes*laneWidth(l.kind)/(2*scale())+24)));
}
const wet=water;
function quickOrder(src){return run(src,true)}
setInterval(()=>{if(!V3.ride40||V3.paused)return;clock+=.05;delay-=.05;try{advance()}catch(e){queue=[];tell(e.message)}},50);
function advance(){
 while(queue.length&&delay<=0){
 const s=queue.shift();
 if(s.action==='await'){if(!s.test()){queue.unshift(s);delay=.08}continue}
 if(stepBlock(s))continue;
 if(s.action==='control'){playerControl(s.key,s.value);continue}
 if(s.action==='wait'){delay=s.value;continue}
 if(s.action==='bots'){
 cars.length=Math.min(cars.length,s.value);
 while(cars.length<s.value)cars.push({fleet:true,id:cars.length+1,model:'Off-road 4×4',mode:'follow',limit:240,speed:0,damage:0,water:0});
 $('caCount').textContent=cars.length+' bots';continue}
 for(const c of cars.slice(s.lo-1,s.hi)){
 if(botOps.includes(s.action)){if(s.action==='fire'&&(!c.free||peaceful()))throw Error('Start driving and turn off peaceful mode to fire.');botControl(c,s)}
 else if(s.action==='blank'){c.stopped=true;c.speed=0;c.goal=null;c.mode='follow';c.limit=240;c.next=0}
 else if(s.action==='stop'){c.stopped=true;c.speed=0}
 else if(s.action==='resume'){c.stopped=false;c.limit=240}
 else if(['fast','slow','speed'].includes(s.action))c.limit=s.value??(s.action==='fast'?450:90);
 else {c.stopped=false;c.mode=s.action;c.goal=s.goal;c.next=0}
 }
 }
}
async function run(src,quick=false){
 const ticket=++runId;
 try{
 for(const el of orders.children)el.setAttribute('aria-pressed','false');
 const isCode=!quick&&$('caMode').value==='code';
 const mapOnly=isCode&&/^\s*(?:\.map\(|map\.generatemap\.)/i.test(src);
 const input=mapOnly?parseCode(src):src;
 if(mapOnly&&input.startsWith('map ')){
 const slider=$('gen-detail');slider.value=input.slice(4);slider.dispatchEvent(new Event('input'));const prev=state.map;
 $('generate-world').click();if(prev!==state.map){queue=[];tell($('status').textContent)}else tell('Map unchanged.');return}
 const steps=isCode?program(src):compile(input);let engine='Cedar';
 const ai=steps.filter(s=>s.ids);
 if(ai.length){
 engine='Offline transformer';
 if(ai.length<=8){
 tell('Reading command with CedarAI 200M…');
 try{
 const result=await askLarge(ai.map(s=>s.ids));
 result.forEach((a,i)=>{ai[i].action=a});
 engine='CedarAI 200M';
 }catch{}
 }}
 if(ticket!==runId)return;
 const summary=steps.map(s=>s.action==='loop'?s.kind+' '+s.condition:(s.lo?s.lo+(s.lo===s.hi?'':'-'+s.hi)+' ':'')+(s.key?s.key==='status'?cars.length+' bots, '+cars.filter(c=>c.stopped).length+' stopped':s.key:s.action+(s.value!=null?' '+s.value:''))).join(' · ');
 queue=steps;delay=0;runStart=clock;advance();tell(engine+'\n'+summary+(state.drive||V3.ride40?'':'\nReady when you start driving.'));
 canvas.focus({preventScroll:true});
 }catch(e){if(ticket===runId){queue=[];tell(e.message)}}
}
function tick(dt){
 clock+=dt;delay-=dt;try{advance()}catch(e){queue=[];tell(e.message)}
 const {point:p,angle:a}=state.drive.free;
 tripStep(dt,p);recordTrail(p,a);dashUpdate();
 for(const c of cars){
 if(!c.free)start(c,p);
 if(c.stopped)continue;
 const q=c.free.point,i=c.id-1;
 if(clock>=c.next){
 c.next=clock+.10+(i%6)*.009;
 let goal=c.goal;
 if(c.mode==='move'&&!goal){const b=c.free.angle+c.direction;goal=c.goal=worldPoint(q.x+250*Math.cos(b),q.y+250*Math.sin(b))}
 if(c.mode==='follow'){
 const back=55+Math.floor(i/3)*40,side=(i%3-1)*22;
 goal=behind(p,a,back,side);if(wet(goal))goal=behind(p,a,back,0);
 if(distance(q,p)>2400||c.blocked>2.5){c.free={point:wet(goal)?{...p}:goal,angle:a};c.speed=0;c.next=0;c.blocked=0;continue}
 }else if(c.mode==='patrol'){
 const theta=i*2.4+clock*.55,r=130+(i%4)*46;
 goal=worldPoint(p.x+r*Math.cos(theta),p.y+r*Math.sin(theta));
 }else if(c.mode==='explore'&&(!goal||distance(q,goal)<55||clock>c.until)){
 const b=Math.random()*6.28;c.until=clock+7;c.goal=goal=worldPoint(q.x+640*Math.cos(b),q.y+640*Math.sin(b));
 }
 let x=goal.x-q.x,y=goal.y-q.y,d=Math.hypot(x,y);
 x/=d||1;y/=d||1;
 for(const other of cars){
 if(!other.free||c===other)continue;
 const u=other.free.point,dx=q.x-u.x,dy=q.y-u.y,l=Math.hypot(dx,dy);
 if(l<21&&l){x+=dx/l*(21-l)/12;y+=dy/l*(21-l)/12}
 }
 let heading=Math.atan2(y,x);
 const clear=b=>!wet(worldPoint(q.x+45*Math.cos(b),q.y+45*Math.sin(b)));
 for(const delta of [0,.65,-.65,1.4,-1.4,2.3,-2.3,Math.PI])if(clear(heading+delta)){heading+=delta;break}
 c.heading=heading;c.target=d<7?0:Math.min(c.limit,d*2.2);
 }
 const diff=Math.atan2(Math.sin(c.heading-c.free.angle),Math.cos(c.heading-c.free.angle));
 c.free.angle+=clamp(diff,-dt*3.8,dt*3.8);
 c.speed+=clamp(c.target*Math.max(0,Math.cos(diff))-c.speed,-dt*720,dt*300);
 const b=c.free.angle,t=worldPoint(q.x+c.speed*dt*Math.cos(b),q.y+c.speed*dt*Math.sin(b));
 if(!wet(t)){c.free.point=t;if(distance(q,t)>.1)c.blocked=0}else{c.speed=0;c.next=0;c.blocked=(c.blocked||0)+dt}
 }
}
function draw(){
 tripDraw();
 for(const c of cars)if(c.free){
 const p=screen(c.free.point);if(p.x<0||p.y<0||p.x>view.w||p.y>view.h)continue;
 drawCar(c);if(!trip&&(view.zoom>=24||cars.length<=5)){ctx.save();ctx.fillStyle=c.stopped?'#943c26':'#164453';ctx.fillRect(p.x-11,p.y-25,22,13);ctx.fillStyle='#fff';ctx.font='bold 10px system-ui';ctx.textAlign='center';ctx.fillText('B'+c.id,p.x,p.y-15);ctx.restore()}
 }}
panel.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Enter'&&e.ctrlKey){e.preventDefault();run(box.value)}});
panel.addEventListener('keyup',e=>e.stopPropagation());
$('caCheck').onclick=()=>{
 try{
 if($('caMode').value!=='code')return tell('Choose Code to check a program.');
 const src=box.value;
 if(/^\s*(?:\.map\(|map\.generatemap\.)/i.test(src))parseCode(src);else program(src);
 tell('Syntax OK. No commands were run.')
 }catch(e){tell(e.message)}
};
$('caRun').onclick=()=>run(box.value);
$('caStop').onclick=()=>{++runId;for(const el of orders.children)el.setAttribute('aria-pressed','false');release();queue=[];delay=0;cars.forEach(c=>{c.stopped=true;c.speed=0});tell('All bots stopped.')};
$('caDemo').onclick=()=>{$('caMode').value='code';box.value=sample;box.focus()};
return {tick,draw,drivers:()=>cars,gate:()=>trip&&!trip.finished?{x:route[trip.index],y:14500,n:trip.index+1}:null,reset(){if(document.body.classList.contains('drivingFocus'))focusDrive(false);focusButton.hidden=true;trip=null;tripBar.hidden=true;trail=[];bridgeTime=-1;release();if(queue.some(s=>s.action==='next'||s.action==='loop')){queue=[];delay=0}cars.forEach(c=>c.free=null)}};
})();
window.cedarFleet=cedarAI;})();
</script>
<script>
// Cedar Crossing — perspective renderer. Ground coordinates use the editor's
// world space. Each model is made of vertices transformed by its own heading.
$('expand39').onclick=()=>{
 const on=document.body.classList.toggle('wide39');$('expand39').textContent=on?'Show tools':'Wide map';resize();canvas.focus({preventScroll:true})
};
window.addEventListener('keydown',e=>{if(e.key==='Escape'&&document.body.classList.contains('wide39'))$('expand39').click()});
window.CedarKit=(()=>{
const box=$('kit39'),mount=$('mount39'),round=$('ammo'),label=$('stock39'),supply=$('supply39');
const stores=new Map();
const specs={
 mg:['Scout gun',60,12],cannon:['Autocannon',36,6],apc:['Carrier cannon',32,8],tank:['Main cannon',18,3],
 artillery:['Heavy launcher',12,2],rocket:['Rocket rack',16,4],missile:['Missile pod',8,2],pulse:['Pulse emitter',24,6]
};
function options(name){
 const main=V3.kind39(name);
 if(!main)return [];
 return [main,...(/tank|Armored|Military|Anti-aircraft/.test(name)?[main==='mg'?'cannon':'mg']:[]),'pulse']
}
function ammo(k){
 const extra=(id,name,tint,power,radius,velocity,range,reloadMul)=>({id,name,tint,power,radius,velocity,range,reloadMul,caliber:''});
 if(k==='pulse')return [extra('spark','Arc flash','#68eaff',.65,1.25,1,.85,1),extra('nova','Nova pulse','#dd91ff',1.6,1.6,.68,.75,2),extra('tri','Triple pulse','#70ffd0',.65,.8,.9,.95,1.4)];
 return [...V3.types39(k),extra('trail','Gold tracer','#ffc85f',.75,.7,1.35,1.15,.8),extra('split','Triple shot','#ff835a',.86,.72,.93,.8,1.4)].filter(v=>v.id!=='split'||specs[k][2]>=3)
}
function get(name,k){
 const key=name+'|'+k;
 if(!stores.has(key)){const [,total,size]=specs[k];stores.set(key,{size,total,left:total-size,clip:size,ready:0})}
 return stores.get(key)
}
function refill(a,now){
 if(a.ready&&now>=a.ready){
 const n=Math.min(a.size-a.clip,a.left);a.clip+=n;a.left-=n;a.ready=0
 }}
function sync(){
 const d=state.drive,name=$('vehicle').value,opts=options(name);
 box.hidden=!d?.free||!opts.length||!!V3.f;
 if(box.hidden)return;
 if(mount.dataset.name!==name){
 mount.dataset.name=name;mount.replaceChildren(...opts.map(k=>new Option(specs[k][0],k)));round.dataset.kind=''
 }
 const k=mount.value;
 if(round.dataset.kind!==k){
 round.dataset.kind=k;round.replaceChildren(...ammo(k).map(a=>new Option(((a.caliber||'')+' '+a.name).trim(),a.id)))
 }
 const a=get(name,k),now=performance.now();
 refill(a,now);
 if(d.supply39&&Math.abs(d.speed)>.5)d.supply39=0;
 if(d.supply39&&now>=d.supply39){
 for(const key of opts){const b=get(name,key);b.clip=b.size;b.left=b.total-b.size;b.ready=0}
 d.supply39=0
 }
 const wait=d.supply39||a.ready;
 label.textContent=wait?(d.supply39?'Supply ':'Reload ')+Math.ceil((wait-now)/1000)+'s':a.clip+' / '+a.left+(a.left+a.clip===0?' · Empty':'');
 supply.disabled=!!d.supply39||Math.abs(d.speed)>.5;
 return {k,a,d,name}
}
supply.onclick=()=>{const d=state.drive;if(d&&Math.abs(d.speed)<=.5){d.supply39=performance.now()+8000;sync()}canvas.focus({preventScroll:true})};
mount.onchange=round.onchange=()=>{sync();canvas.focus({preventScroll:true});repaint()};
setInterval(sync,160);
function fire(drive,now){
 if(peaceful()||now<(drive.fireAt||0))return false;
 const obj=sync();if(!obj||obj.d!==drive||drive.supply39)return false;
 const {a,k,name}=obj,roundInfo=ammo(k).find(v=>v.id===round.value);
 if(!roundInfo||a.ready||!a.clip)return false;
 const weapon=k===V3.kind39(name)?militaryVehicles[name]:k==='pulse'?{reload:420,range:610,radius:42,velocity:740,power:48}:militaryVehicles[k==='mg'?'Recon buggy':'Armored assault truck'];
 const angle=V3.updateTurret(drive,now),p=drive.free.point;
 const many=['split','tri'].includes(roundInfo.id);
 if(many&&a.clip<3){if(a.left){a.ready=now+2200;sync()}return false}
 const tint=roundInfo.tint||(/ap|hmg/i.test(roundInfo.id)?'#aee3ff':/he/i.test(roundInfo.id)?'#ff8956':'#ffe780');
 drive.fireAt=now+weapon.reload*roundInfo.reloadMul;
 for(const delta of many?[-.1,0,.1]:[0]){
 const dir=angle+delta;
 shots.push({point:{x:p.x+18*Math.cos(dir),y:p.y+18*Math.sin(dir)},angle:dir,remaining:weapon.range*roundInfo.range,speed:weapon.velocity*roundInfo.velocity,radius:weapon.radius*roundInfo.radius,power:weapon.power*roundInfo.power,tint,orb:k==='pulse'});
 a.clip--
 }
 if(!a.clip&&a.left)a.ready=now+2200;
 drive.flash39=now+95;drive.tint39=tint;
 sync();status(roundInfo.name+' fired.');startRoadPursuit(p,1);return true
}
return {sync,fire,options}
})();
window.cedarView=(()=>{
const mini=document.createElement('canvas'),mc=mini.getContext('2d');
const toggle=$('viewMode'),pi=Math.PI,TAU=2*pi,sin=Math.sin,cos=Math.cos;
let active=true,cam=null,first=false,low=false;
const seat=$('seat39'),quality=$('low39'),bar39=$('bar39');
seat.onclick=()=>{first=!first;set(true);canvas.focus({preventScroll:true})};
quality.onclick=()=>{low=!low;document.body.classList.toggle('low39',low);resize();quality.textContent=low?'Low use · On':'Low use';quality.setAttribute('aria-pressed',String(low));repaint();canvas.focus({preventScroll:true})};
const profiles={
'Hatchback':[8,4.2,7,'hatch'],'Sports car':[9.5,4.7,6,'wing'],'Compact sedan':[8.6,4.1,6.6,'sedan'],'Station wagon':[10,4.4,7.2,'rack'],Minivan:[10.7,4.8,8.1,'van'],Crossover:[9.7,4.6,7.6,'hatch'],SUV:[10.5,4.9,8.2,'rack'],'Hybrid sedan':[9.7,4.4,6.9,'electric'],Taxi:[10,4.5,7,'taxi'],Limousine:[15,4.6,7.1,'sedan'],'Camper van':[13,5,10,'camper'],'Muscle car':[10.1,4.9,6.3,'muscle'],'Hot hatch':[8.2,4.4,6.9,'wing'],'Rally car':[8.7,4.6,7.1,'rally'],Supercar:[9.6,5,5.9,'super'],'Electric coupe':[9,4.5,6.5,'electric'],Convertible:[9.3,4.4,6,'open'],Hypercar:[10.4,5.2,5.7,'super'],'Track racer':[10.7,4.8,5.85,'wing'],'Off-road 4×4':[9.3,4.8,8.3,'jeep'],
Pickup:[11,4.8,7.7,'bed'],'Delivery van':[11.8,5,9.3,'van'],'Box truck':[14,5.3,11,'box'],'18-wheeler':[11.5,5.4,10,'semi'],'Tow truck':[12,5,8.7,'tow'],'Flatbed truck':[14.5,5.2,8.6,'flat'],'City bus':[18,5.6,10,'bus'],'Tractor unit':[10.4,5.3,10.6,'semi'],Ambulance:[12.7,5,10,'ems'],'Fire engine':[15.5,5.5,10,'fire'],'Garbage truck':[14.2,5.7,10,'waste'],'Cement mixer':[13.7,5.4,9.6,'mix'],'School bus':[17,5.1,9.8,'bus'],'Police interceptor':[10.2,4.8,6.7,'police'],
Motorcycle:[6,1.3,6,'bike'],Scooter:[4.7,1.4,5.7,'bike'],'Sport bike':[5.8,1.6,5.3,'bike'],'Quad bike':[5.5,3.7,5.8,'bike'],
'Recon buggy':[8,4,6,'scout'],'Military 4×4':[9.5,4.7,7,'scout'],'Armored assault truck':[12.5,5,8,'scout'],'Armored carrier':[11,5.7,8,'apc'],'Light tank':[9,5.4,7,'track'],'Main battle tank':[11,6.3,8,'track'],'Heavy tank':[12.5,7,9,'track'],'Self-propelled artillery':[13,6.2,9,'art'],'Rocket launcher truck':[13.5,5.6,10,'rackgun'],'Missile carrier':[15,6,10,'pod'],'Anti-aircraft gun truck':[12,5.3,9,'twin'],'Mortar carrier':[10.5,5.8,8,'mortar']
};
function set(on){active=on;toggle.textContent=on?'2D view':'3D view';toggle.setAttribute('aria-pressed',String(on));repaint()}
toggle.onclick=()=>{set(!active);canvas.focus({preventScroll:true})};
function reset(){cam=null;first=false;bar39.hidden=true;toggle.hidden=true;set(true)}
function aim(mouse){
 if(!active||!cam)return null;
 const {w,h,f,sky,eye,heading,back}=cam;
 const x=(mouse.x-w/2)/f,y=Math.max(.0001,(mouse.y-sky)/f);
 return heading+Math.atan2(x*eye,eye-back*y)
}
function paint(){
function tube39(t,x,x2,y,z,r,color){
 for(let i=0;i<8;i++){
 const a=i*pi/8,b=(i+1)*pi/8;
 const v=(p,a)=>t(p,y+r*cos(a),z+r*sin(a));
 face([v(x,a),v(x,b),v(x2,b),v(x2,a)],i===4?'#f5fafb':i<2?'#617180':i>5?'#9babb1':color,true)
 }
 for(const end of [x,x2])if(t(end,0)[1]<t((x+x2)/2,0)[1])face(Array.from({length:16},(_,i)=>t(end,y+r*cos(i*pi/8),z+r*sin(i*pi/8))),'#adbcc2',true)
}
function trailers39(){
 const type=$('trailer-type').value;
 let x=P.x-12*unit*cos(hull),y=P.y-12*unit*sin(hull);
 const len=Number($('trailer-length').value)*.65;
 for(let n=0;n<d.trailerCount;n++){
 const angle=d.trailerAngles?.[n]??hull,t=local(x,y,angle,unit);
 box(t,-len,-5,2,len,10,1.5,'#738594','#394353','#253440');
 for(const j of [-4.8,3.5])box(t,-len+1,j,0,6,1.4,2.8,'#232935','#111921','#182529');
 if(type==='Tanker')tube39(t,-len+1,-1,0,7,4,'#c6cfd4');
 if(type==='Lowboy')for(const j of [-4,3])box(t,-len,j,3.5,len,1,1,'#efa537','#b98439','#cd9a5a');
 if(type==='Flatbed')quad(t,-len,-4.9,0,4.9,3.6,'#ac8657');
 if(type==='Dry van'||type==='Refrigerated'){
 const cold=type==='Refrigerated';
 box(t,-len,-5,3.5,len,10,8,cold?'#e1f5fc':'#e8deca',cold?'#78b6c7':'#bca585','#8491a1');
 for(let i=2;i<len;i+=3)quad(t,-i,-5,-i+.16,5,11.55,'#9fadb6');
 if(cold)box(t,-7,-3,11.6,5,6,1,'#ffffff','#7392ad','#657987')
 }
 x-=(len+3)*unit*cos(angle);y-=(len+3)*unit*sin(angle)
 }
}
 const ride=V3.ride40,air=window.V3?.f;if(!state.drive?.free&&!air&&!ride){bar39.hidden=true;toggle.hidden=true;return}
 bar39.hidden=false;toggle.hidden=false;seat.textContent=first&&active?'Chase view':air?'Cockpit':'First person';
 if(!active)first=false;
 if(!active)return;
 const d=ride||state.drive,P=air||d.free.point,hull=air?air.hdg:d.free.angle,w=view.w,h=view.h;
 if(!w||!h)return;
 const now=performance.now(),snow=weather==='Snow',rain=weather==='Rain',dark=rain||weather==='Cloudy';
 const unit=clamp(1/scale(),1.5,5.5),f=Math.min(w*.69,h*.83),sky=h*(first?(air?clamp(.42+air.vs*.000022,.28,.6):.425):air?.25:.295);
 const heading=hull+(!air&&!first&&d.speed< -15?pi:0),cx=cos(heading),cy=sin(heading);
 const length=air?.s.lenU||0,alt=air&&!air.onGround?540*Math.log1p(Math.max(0,air.agl)/540):0;
 const trail=air?0:(d.trailerCount||0)*(Number($('trailer-length').value)*.65+3);
 const back=first?0:air?length*clamp(f/w*3.5,2.35,4.5):unit*(87+trail*1.85),eye=first?alt+(air?length*.21:unit*6.25):alt+back*(h*(air?.615:.755)-sky)/f+length*.13,cut=first?unit*1.6:back*.26,far=low?(air?Math.max(2900,eye*1.8):1650):air?Math.max(5400,eye*2.7):clamp(unit*1450,2400,5400);
 const ox=P.x-back*cx,oy=P.y-back*cy;
 cam={w,h,f,sky,eye,heading,back};
 const mapSize=Math.round(Math.min(166,w*.18,h*.28));
 if(mapSize>65){
 if(mini.width!==mapSize)mini.width=mini.height=mapSize;
 const pp=screen(P),span=Math.min(w,h,Math.max(mapSize,420));
 mc.fillStyle='#c9d6bb';mc.fillRect(0,0,mapSize,mapSize);
 mc.drawImage(canvas,(pp.x-span/2)*view.dpr,(pp.y-span/2)*view.dpr,span*view.dpr,span*view.dpr,0,0,mapSize,mapSize)
 }
 ctx.save();ctx.setTransform(view.dpr,0,0,view.dpr,0,0);
 if(air&&first){
 ctx.save();ctx.fillStyle='#95b5bb';ctx.fillRect(0,0,w,h);
 const bank=-air.bank*pi/180;
 ctx.translate(w/2,h/2);ctx.rotate(bank);ctx.scale(1+Math.abs(sin(bank))*.62,1+Math.abs(sin(bank))*.62);ctx.translate(-w/2,-h/2)
 }
 ctx.lineJoin='round';
 const grad=ctx.createLinearGradient(0,0,0,sky+22);
 grad.addColorStop(0,dark?'#547687':snow?'#88adb9':'#2879b9');grad.addColorStop(.58,dark?'#8aa6af':'#8dcfea');grad.addColorStop(1,dark?'#c1d2cf':'#fff2cf');
 ctx.fillStyle=grad;ctx.fillRect(0,0,w,h);
 function disk(x,y,r,color){ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,TAU);ctx.fill()}
 if(!dark){
 const a=.38-heading,sun=w/2+f*Math.tan(a);
 if(cos(a)>0){
 const halo=ctx.createRadialGradient(sun,sky*.43,0,sun,sky*.43,sky*.83);
 halo.addColorStop(0,'#fffde5');halo.addColorStop(.2,'#ffe9a797');halo.addColorStop(1,'#ffeacd00');
 disk(sun,sky*.43,sky*.83,halo);disk(sun,sky*.43,sky*.087,'#fffef1')
 }}
 for(let i=0;i<(low?8:35);i++){
 const a=i*2.4-heading+now*.000002;
 if(cos(a)<.4)continue;
 const x=w/2+f*Math.tan(a),y=sky*(.34+.21*sin(i*71)),r=sky*(.043+.018*sin(i*31));
 const cloud=ctx.createLinearGradient(0,y-2*r,0,y+r);
 cloud.addColorStop(0,dark?'#d2dde3aa':'#ffffffdf');cloud.addColorStop(1,dark?'#5d839200':'#fff9e500');
 ctx.fillStyle=cloud;ctx.beginPath();ctx.moveTo(x-r*6,y+r);
 ctx.bezierCurveTo(x-r*5,y-r*.7,x-r*3,y-r*.2,x-r*2.6,y-r*.42);
 ctx.bezierCurveTo(x-r*2,y-r*(2+sin(i*4)),x+r*.7,y-r*2.6,x+r*1.4,y-r*.8);
 ctx.bezierCurveTo(x+r*2,y-r*1.2,x+r*3,y-r*.8,x+r*3.5,y);
 ctx.quadraticCurveTo(x+5*r,y-.35*r,x+6*r,y+r)
 ctx.lineTo(x+6*r,y+r);ctx.fill()
 }
 for(let band=0;band<3;band++){
 ctx.fillStyle=['#91b1b5','#699994','#508471'][band];ctx.beginPath();ctx.moveTo(0,sky+4);
 for(let x=0;x<=w+7;x+=6){const a=heading+Math.atan2(x-w/2,f);
 ctx.lineTo(x,sky*(.68+.115*band+.085*sin(a*13+band*3)+.045*cos(a*37)+.019*sin(a*93+band)))}
 ctx.lineTo(w,sky+4);ctx.fill()
 }
 const grass=ctx.createLinearGradient(0,sky,0,h);grass.addColorStop(0,snow?'#eef3f6':'#93b787');grass.addColorStop(1,snow?'#d8e8ea':'#659852');ctx.fillStyle=grass;ctx.fillRect(0,sky,w,h-sky);
 const world3=(x,y,z=0)=>[(y-oy)*cx-(x-ox)*cy,(x-ox)*cx+(y-oy)*cy,z];
 const project3=v=>[w/2+f*v[0]/v[1],sky+f*(eye-v[2])/v[1]];
 function face(verts,color,edge=false){
 let prev=verts[verts.length-1],first=true;
 ctx.beginPath();
 function pt(v){const x=w/2+f*v[0]/v[1],y=sky+f*(eye-v[2])/v[1];if(first)ctx.moveTo(x,y);else ctx.lineTo(x,y);first=false}
 for(const v of verts){
 if((prev[1]<cut)!==(v[1]<cut)){
 const t=(cut-prev[1])/(v[1]-prev[1]);
 pt([prev[0]+t*(v[0]-prev[0]),cut,prev[2]+t*(v[2]-prev[2])])
 }
 if(v[1]>=cut)pt(v);prev=v
 }
 if(first)return;
 ctx.closePath();ctx.fillStyle=color;ctx.fill();
 if(edge){ctx.strokeStyle=color;ctx.lineWidth=.65;ctx.stroke()}
 }
 const visible=(q,r=0)=>q[1]+r>cut&&q[1]-r<far&&Math.abs(q[0])<Math.max(0,q[1])*w/(2*f)+r*2;
 const items=[],roads=[];
 if(air&&!low){
 const patch=460;
 for(let i=Math.floor((P.x-far)/patch);i<(P.x+far)/patch;i++)
 for(let j=Math.floor((P.y-far)/patch);j<(P.y+far)/patch;j++){
 const x=i*patch,y=j*patch;
 if(!visible(world3(x,y),650))continue;
 const t=local(x,y,0),k=Math.abs(Math.imul(i,479)^Math.imul(j,983));
 quad(t,0,0,patch,patch,0,['#456d3c26','#e3cb6b2b','#40806c28','#b9d6762a','#6c8e553b'][k%5]);
 if(k%5===1&&world3(x,y)[1]<3200)for(let a=0;a<patch;a+=38)quad(t,a,0,a+9,patch,0,'#5f77491b')
 }}
 function object(x,y,r,fn){
 const q=world3(x,y);
 if(visible(q,r)&&q[1]>cut)items.push({z:q[1],fn})
 }
 function local(x,y,angle,u=1){
 const A=cos(angle)*u,B=sin(angle)*u;
 return (i,j,z=0)=>world3(x+i*A-j*B,y+i*B+j*A,z*u)
 }
 function quad(t,a,b,c,e,z,color){
 face([t(a,b,z),t(c,b,z),t(c,e,z),t(a,e,z)],color)
 }
 function box(t,x,y,z,l,b,height,top,front,side){
 const base=[t(x,y,z),t(x+l,y,z),t(x+l,y+b,z),t(x,y+b,z)];
 const roof=[t(x,y,z+height),t(x+l,y,z+height),t(x+l,y+b,z+height),t(x,y+b,z+height)];
 for(let i=0;i<4;i++){
 const j=(i+1)%4,A=base[i],B=base[j];
 if(A[0]*B[1]-A[1]*B[0]>0)face([A,B,roof[j],roof[i]],i%2?front:side,true)
 }
 face(eye>roof[0][2]?roof:base,top,true)
 }
 function ribbon(a,b,width,col,offset=0,z=0){
 const dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1;
 const ax=-dy/len,ay=dx/len,lo=offset-width/2,hi=offset+width/2;
 face([world3(a.x+ax*lo,a.y+ay*lo,z),world3(b.x+ax*lo,b.y+ay*lo,z),world3(b.x+ax*hi,b.y+ay*hi,z),world3(a.x+ax*hi,a.y+ay*hi,z)],col)
 }
 const easy=(x,y)=>Math.abs(x-P.x)<far&&Math.abs(y-P.y)<far;
 for(const line of state.lines){
 if(line.kind.category==='Boundaries')continue;
 const pts=line.points,width=line.kind.lanes*laneWidth(line.kind)/scale();
 for(let i=1;i<pts.length;i++){
 const a=pts[i-1],b=pts[i],len=distance(a,b);
 if(!len||Math.min(a.x,b.x)>P.x+far||Math.max(a.x,b.x)<P.x-far||Math.min(a.y,b.y)>P.y+far||Math.max(a.y,b.y)<P.y-far)continue;
 const aa=world3(a.x,a.y),bb=world3(b.x,b.y);
 if(Math.max(aa[1],bb[1])<cut-width||Math.min(aa[1],bb[1])>far)continue;
 roads.push({a,b,len,width,line,near:project(P,a,b).distance});
 }}
 const onRoad=(x,y,gap)=>roads.some(r=>Math.max(r.a.x,r.b.x)+r.width+gap>=x&&Math.min(r.a.x,r.b.x)-r.width-gap<=x&&Math.max(r.a.y,r.b.y)+r.width+gap>=y&&Math.min(r.a.y,r.b.y)-r.width-gap<=y&&project({x,y},r.a,r.b).distance<r.width/2+gap);
 const fields=V3.fields3().map(V3.airGeo);
 const runwayClear=(x,y)=>fields.some(g=>Math.abs((x-g.x)*g.u.x+(y-g.y)*g.u.y)<g.L/2+100&&Math.abs((x-g.x)*g.n.x+(y-g.y)*g.n.y)<g.Wd/2+370);
 const cell=100;
 const palettes=['#399cb0','#aabb94','#88ad62','#d5b565','#518462','#7c995a','#9ba76d','#9d9583','#c4c3ad','#399cb0'];
 const terrain=state.map;
 for(let j=Math.max(0,Math.floor((P.y-far)/cell));j<Math.min(ROWS,Math.ceil((P.y+far)/cell));j++)
 for(let i=Math.max(0,Math.floor((P.x-far)/cell));i<Math.min(COLS,Math.ceil((P.x+far)/cell));i++){
 const x=(i+.5)*cell,y=(j+.5)*cell,q=world3(x,y);
 if(!visible(q,75))continue;
 let seed=Math.imul(j*COLS+i+3,2654435761)>>>0;
 const rand=()=>((seed=Math.imul(seed,1664525)+1013904223>>>0)/4294967296);
 const kind=terrain?.paint?.[j*COLS+i]??terrain?.cells?.[j*COLS+i]??2;
 const water=kind===0||kind===9;
 if(water||kind!==2||rand()<.18){
 const t=local(x,y,0);
 quad(t,-50.5,-50.5,50.5,50.5,0,water?(rand()<.5?'#42a8b6':'#40a4b1'):snow?'#eaf3f364':kind===2?'#bcdb702b':palettes[kind]||'#a5bd7b');
 if(!low&&water&&q[1]<2500)for(let j=0;j<4;j++){
 const a=rand()*70-35,b=rand()*70-35+3*sin(now*.001+j+x);
 quad(t,a-12,b,a+9,b+1.8,0,'#ccfff984')
 }
 }
 if(water||q[1]<back*.91||q[1]>(low?1000:2600)||rand()>(kind===4?.72:.085))continue;
 const tx=x+rand()*70-35,ty=y+rand()*70-35;
 if(runwayClear(tx,ty)||onRoad(tx,ty,36))continue;
 const size=24+rand()*40;
 object(tx,ty,size,()=>{
 const t=local(tx,ty,0,size);
 face([t(.3,-.26),t(-.5,-.18),t(-1.28,.52),t(-.4,.62),t(.27,.24)],'#183c3d48');
 box(t,-.08,-.08,0,.16,.16,.58,'#604936','#725337','#533a30');
 for(let layer=0;layer<2;layer++){
 const z=.3+layer*.42,r=.53-layer*.15,tip=t(0,0,z+.98);
 for(let k=0;k<5;k++){
 const a=k*TAU/5,b=(k+1)*TAU/5;
 face([t(r*cos(a),r*sin(a),z),t(r*cos(b),r*sin(b),z),tip],snow&&layer?'#dbece1':['#25634c','#275d44','#317855','#549362','#458153'][k],true)
 }}
 })
 }
 for(const river of terrain?.rivers||[]){
 for(let i=1;i<river.points.length;i++){
 const a=river.points[i-1],b=river.points[i];
 if(easy(a.x,a.y)||easy(b.x,b.y))ribbon(a,b,river.width,'#3b9eae')
 }}
 roads.sort((a,b)=>b.near-a.near);
 for(const {a,b,width} of roads)ribbon(a,b,width+unit*4,'#bcb7a0');
 for(const {a,b,width,line} of roads)ribbon(a,b,width,line.kind.name.includes('Gravel')?'#a68a69':rain?'#354654':'#46505b');
 for(const {a,b,width,line,len} of roads){
 const lanes=line.kind.lanes,ang=Math.atan2(b.y-a.y,b.x-a.x),t=local(a.x,a.y,ang);
 for(const sign of [-1,1]){
 const off=sign*(width/2-unit*.82);ribbon(a,b,.33*unit,'#f9eed6',off);
 if(line.kind.category==='Bridges'){
 const side=sign*width/2;
 for(let k=0;k<len;k+=unit*10){
 const L=Math.min(unit*10,len-k);
 const pos=interpolate(a,b,k/len);
 object(pos.x,pos.y,width,()=>{
 box(t,k,side-unit*.25,0,unit*.58,unit*.58,unit*3,'#fde6a7','#bc7e37','#d09547');
 box(t,k,side-unit*.23,unit*2.8,L,unit*.45,unit*.44,'#fff0a7','#f9c673','#f5b34e')
 })
 }}
 }
 const center=clamp((P.x-a.x)*cos(ang)+(P.y-a.y)*sin(ang),0,len);
 if(!low&&!air&&width>0&&project(P,a,b).distance<850){
 for(let k=0;k<lanes;k++){
 const lane=width/lanes,o=(k+.5)*lane-width/2;
 for(const side of [-1,1]){
 const c=o+side*lane*.21;
 quad(t,0,c-lane*.058,len,c+lane*.058,.01,rain?'#bdd8ed28':'#13233222')
 }}
 for(let k=Math.max(0,Math.floor((center-700)/13));k*13<Math.min(len,center+700);k++){
 const y=.46*width*sin(k*73.35),x=k*13;
 quad(t,x,y,x+3+2*sin(k),y+.44,.012,'#ced6dc3b')
 }
 }
 for(let k=1;k<lanes;k++){
 const off=(k/lanes-.5)*width;
 for(let v=Math.max(0,Math.floor((center-far)/(unit*10))*unit*10);v<Math.min(len,center+far);v+=unit*10)
 quad(t,v,off-unit*.16,Math.min(len,v+unit*4.6),off+unit*.16,.01,k*2===lanes?'#ffd371':'#f7faf4')
 }
 }
  for(const g of fields){
 const t=local(g.x,g.y,g.theta),l=g.L/2,b=g.Wd/2;
 if(!visible(t(0,0),l+500))continue;
 quad(t,-l-55,-b-46,l+55,b+46,0,'#9aab80');
 quad(t,-l,-b,l,b,0,g.strip?'#998773':'#444e5b');
 for(const side of [-1,1]){
 for(let k=0;k<7;k++){
 const x=side*(l-260-k*32),offset=b*(.16+.025*k);
 quad(t,x,offset,x-side*400,offset+3,0,'#17263426');
 quad(t,x,-offset,x-side*400,-offset-3,0,'#17263426')
 }}
 if(g.taxiW){
 const apron=g.side*(g.taxiOff+220);
 quad(t,-650,g.side*g.taxiOff,650,apron+g.side*120,0,'#929999');
 for(let j=-2;j<=2;j++){
 const x=j*238;
 const q=t(x,apron);
 if(!visible(q,180)||q[1]<cut)continue;
 items.push({z:q[1],fn:()=>{
 if(!j){
 box(t,-35,apron-35,0,70,70,175,'#d7dcd3','#dbcdb5','#aea898');
 box(t,-56,apron-56,175,112,112,44,'#f1ede1','#355976','#294965');
 box(t,-60,apron-60,219,120,120,8,'#fff4d2','#cf633d','#943e31');
 box(t,-2,apron-2,227,4,4,61,'#ffffff','#c74d3a','#faf1dd')
 }else{
 box(t,x-100,apron-88,0,200,176,78,'#e6ebea','#617585','#7c93a1');
 box(t,x-103,apron-91,78,206,182,8,'#cad7dc','#fafaf1','#e8ecef');
 for(let a=-90;a<90;a+=36)quad(t,x+a,apron-91,x+a+3,apron+91,86,'#b0c0c7')
 }
 }})
 }
 const y=g.side*g.taxiOff;
 quad(t,-l+50,y-40,l-50,y+40,0,'#67717a');
 quad(t,-l+50,y-2,l-50,y+2,0,'#efba56');
 for(const x of [-l+110,0,l-110])quad(t,x-40,0,x+40,y,0,'#67717a')
 }
 for(const side of [-1,1]){
 const y=side*(b-7);
 quad(t,-l,y-2,l,y+2,0,'#f4efe2');
 for(let i=0;i<10;i++){
 const v=(i-5)*b*.17;
 quad(t,side*(l-95),v,side*(l-22),v+b*.095,0,'#fff8e6')
 }
 for(let x=-l+20;x<l;x+=105){
 const q=t(x,side*(b+5),3);if(!visible(q))continue;
 const p=project3(q),r=clamp(2*f/q[1],.7,5);
 disk(...p,r*2,'#fff9b74a');disk(...p,r,Math.abs(x)>l-250?'#57ffe3':'#fff8d7')
 }
 for(const y of [-.55,.33])quad(t,side*(l-410),y*b,side*(l-560),(y+.22)*b,0,'#fffdf1')
 }
 for(let x=-l+195;x<l-200;x+=140)quad(t,x,-3,x+70,3,0,'#fcfaf1');
 }
 for(const rail of state.rails||[]){
 for(let i=1;i<rail.points.length;i++){
 const a=rail.points[i-1],b=rail.points[i];if(project(P,a,b).distance>far)continue;
 const g=parseFloat(rail.gauge.match(/(\d+) mm/)[1])/1435*1.3;
 const ex=rail.extra40?Number(rail.extra40.match(/(\d+) mm/)[1])/1435*1.3:0;
 const width=Math.max(g,ex),count=rail.tracks||1;
 for(let track=0;track<count;track++){
 const off=(track-(count-1)/2)*(2*width+2.1);
 ribbon(a,b,unit*(2*width+1.9),'#827464',unit*off);
 if(!low&&project(P,a,b).distance<600){
 const L=distance(a,b),t=local(a.x,a.y,Math.atan2(b.y-a.y,b.x-a.x)),center=clamp(((P.x-a.x)*(b.x-a.x)+(P.y-a.y)*(b.y-a.y))/(L||1),0,L);
 for(let k=Math.max(0,Math.floor((center-600)/(unit*2.5))*unit*2.5);k<Math.min(center+600,L);k+=unit*2.5)quad(t,k,(off-width-.62)*unit,k+unit*.46,(off+width+.62)*unit,0,'#584334')
 }
 for(const v of [-g,g])ribbon(a,b,unit*.21,'#d3dad4',unit*(off+v));
 if(ex)for(const v of rail.layout40==='three'?[ex*2-g]:[-ex-g*.48,ex-g*.48])ribbon(a,b,unit*.19,'#f8bd62',unit*(off+v))
 }
 }}
 for(const j of V3.jobs40||[])object(j.x,j.y,80,()=>{
 const t=local(j.x,j.y,j.angle+.48,unit);
 box(t,-13,-5,0,26,10,7,'#c96442','#6b3530','#953b2a');
 box(t,-4,7,0,12,7,5,'#ffe187','#d9a333','#ac6f28');
 box(t,0,8,5,2,2,11,'#f6ac42','#dc992d','#eed472')
 });
 function building(x,y,angle,size,level,index){
 const q=world3(x,y);
 if(runwayClear(x,y)||q[1]<back*.88||!visible(q,size)||onRoad(x,y,size*.42))return;
 object(x,y,size,()=>{
 const t=local(x,y,angle,size);
 if(!low&&!dark)face([t(-.48,-.36),t(.48,-.36),t(.48,.36),t(.48-level*.64,.36+level*.38),t(-.48-level*.64,.36+level*.38),t(-.48-level*.64,-.36+level*.38)],'#19374744');
 quad(t,-.5,-.4,.52,.41,.01,'#2135373f');
 const color=['#bb6743','#46717a','#997256','#5a7389'][index%4];
 box(t,-.48,-.36,0,.96,.72,level,'#fff3cd','#efd6ac','#c9aa8c');
 for(let floor=0;!low&&floor<level-.2;floor+=.4){
 for(const side of [-1,1]){
 if(t(.48*side,0)[1]<t(0,0)[1])for(let j=-1;j<=1;j++)face([t(.48*side,j*.2-.06,.12+floor),t(.48*side,j*.2+.06,.12+floor),t(.48*side,j*.2+.06,.25+floor),t(.48*side,j*.2-.06,.25+floor)],'#38576a');
 if(t(0,.36*side)[1]<t(0,0)[1])for(let j=-1;j<=1;j++)face([t(j*.26-.08,.36*side,.12+floor),t(j*.26+.08,.36*side,.12+floor),t(j*.26+.08,.36*side,.25+floor),t(j*.26-.08,.36*side,.25+floor)],'#527386')
 }}
 box(t,-.52,-.4,level,1.04,.8,.09,color,'#794d40','#6b5246')
 })
 }
 for(const c of state.cities){
 if(!easy(c.x,c.y))continue;
 for(let i=0;i<12;i++){
 const a=TAU*i/12,r=180+(i%3)*86;
 building(c.x+r*cos(a),c.y+r*sin(a),0,88+(i%3)*12,.52+(i%4)*.3,i)
 }}
 for(const z of state.zones){
 const x0=Math.max(Math.min(z.a.x,z.b.x),P.x-far),y0=Math.max(Math.min(z.a.y,z.b.y),P.y-far);
 for(let x=Math.ceil(x0/160)*160;x<Math.min(Math.max(z.a.x,z.b.x),P.x+far);x+=160)
 for(let y=Math.ceil(y0/160)*160;y<Math.min(Math.max(z.a.y,z.b.y),P.y+far);y+=160)building(x,y,0,98,.65+((x+y)/160%3)*.38,x/160)
 }
 for(const b of [...state.facilities,...state.lots])if(easy(b.x,b.y))building(b.x,b.y,0,105,.64,1);
 function vehicle(p,angle,car,color,name){
 if(!p||!easy(p.x,p.y))return;
 const isSelf=car===d,q=world3(p.x,p.y);
 if(!isSelf&&(!visible(q,unit*16)||q[1]<back*.45))return;
 const tank=!!militaryVehicles[name],big=/bus|truck|van|tractor|wheeler/i.test(name);
 const wide=/motorcycle|bike|scooter/i.test(name)?.45:1;
 const t=local(p.x,p.y,angle,unit),[L,B,high,style]=profiles[name]||[9,4.6,6.8,'sedan'];
 if(isSelf||!car.fleet)color=vehicles[name]?.[4]||color;
 const model=()=>{
 if(!isSelf&&q[1]>unit*(low?70:185)){box(t,-L,-B,0,L*2,B*2,high,color,'#354754','#42546a');return}
 const gloss=ctx.createLinearGradient(0,h*.63,0,h*.86);
 gloss.addColorStop(0,'#b4d6e4');gloss.addColorStop(.41,color);gloss.addColorStop(1,'#172434');
 quad(t,-L-1,-B-.9,L+1,B+1,0,'#24313760');
 for(const side of [-1,1])for(const wheel of [-1,1])box(t,wheel*L*.64-2,side*B-.65,.1,4,1.35,3,'#282f35','#101b24','#192535');
 box(t,-L,-B,1.2,2*L,B*2,3.5,isSelf?gloss:color,color,color);
 box(t,-L-.1,-B,.9,2*L+.2,B*2,.65,'#25333e','#14202b','#233344');
 for(const side of [-1,1]){
 const end=side*L;
 if(t(end,0)[1]<q[1]){
 const tail=side<0;
 for(const y of [-1,1]){
 const a=y*B*.66,b=B*.24;
 face([t(end,a-b,2.6),t(end,a+b,2.6),t(end,a+b,3.64),t(end,a-b,3.64)],tail?(car.braking?'#ff6449':'#bd312c'):'#fffcde')
 }
 face([t(end,-1.2,1.92),t(end,1.2,1.92),t(end,1.2,2.65),t(end,-1.2,2.65)],'#f5f1d5')
 }}
const part=(x,y,z,l,b,r,c=color)=>box(t,x,y,z,l,b,r,c,'#374957','#596b79');
 if(tank){
 const a=isSelf?V3.updateTurret(d,now):angle+(car.swivel||0),u=local(p.x,p.y,a,unit);
 const k=isSelf?$('mount39').value:'';
 if(style==='track'||style==='art')for(const side of [-1,1]){
 const j=side*B-1;
 part(-L,j,.2,2*L,2,4.6,'#343c39');
 if(!low)for(let i=-L;i<L;i+=1.25)quad(t,i,j,i+.34,j+2,4.9,'#85928a')
 }
 if(style==='scout'||style==='rackgun'||style==='pod')part(L*.45,-B,4.7,L*.48,B*2,3.2);
 const r=style==='scout'?2.1:style==='track'?B*.7:3.6;
 box(u,-r,-r,4.7,r*2,r*2,high-4.3,color,'#414d43','#323f35');
 const number=k==='pulse'?2:k==='mg'?1:style==='rackgun'?5:style==='twin'||style==='pod'?2:1;
 const size=k==='pulse'?.59:k==='mg'?.3:style==='pod'?1.35:style==='mortar'?1.4:style==='scout'?.32:.58;
 for(let i=0;i<number;i++){
 const j=(i-(number-1)/2)*(size*2+.62),l=k==='pulse'?9:style==='art'?22:style==='mortar'?5:style==='scout'?10:15;
 box(u,-1,j-size,high-.5,l,size*2,size*2,k==='pulse'?'#53e9eb':'#5c6f62','#1a2826','#354238')
 }
 }else if(style==='bike'){
 part(-4,-B*.7,4.7,5,B*1.4,1,'#202934');part(2,-2.6,5,1,5.2,1.1,'#262c37');
 part(-2,-1,5.5,3,2,2.7,'#353e49');part(-.8,-.95,8.2,2,1.9,1.9)
 }else if(['bus','box','van','camper','ems','fire','bed','tow','flat','semi','mix','waste'].includes(style)){
 const bus=style==='bus',cab=bus?-L:L*.29;
 part(cab,-B,4.7,L-cab,B*2,high-4.7);
 if(!bus&&!['bed','tow','flat','semi','mix'].includes(style))part(-L,-B,4.7,L+cab,B*2,high-4);
 if(bus){
 for(const side of [-1,1])for(let i=-L+1;i<L-3;i+=4)face([t(i,side*B,5),t(i+3.6,side*B,5),t(i+3.6,side*B,8.5),t(i,side*B,8.5)],'#183649');
 face([t(-L,-B+.6,5),t(-L,B-.6,5),t(-L,B-.6,8),t(-L,-B+.6,8)],'#233b51');part(-5,-3,high,8,6,.7,'#d7dde0')
 }
 if(style==='mix'){tube39(t,-L,cab,0,8,4.3,'#faf9e4');tube39(t,-6,-3,0,8,4.45,'#df7231')}
 if(style==='bed'||style==='flat'||style==='semi'){
 quad(t,-L,-B+.4,cab,B-.4,4.72,'#384450');
 if(style==='bed')for(const y of [-B,B-.55])part(-L,y,4.7,L+cab,.55,1.7);
 if(style==='semi')part(-7,-2,4.7,5,4,.6,'#191f25')
 }
 if(style==='tow'){part(0,-3,4.7,2,6,4);part(-L,-.5,8,L+2,1,1,'#efaa2d')}
 if(style==='camper')part(-6,-3,high+.7,6,6,.9,'#ebf0f2');
 if(style==='waste')part(-L-1,-4,4,2,8,4,'#345547');
 if(style==='fire')for(const y of [-2,2])part(-L,y,high+.8,L*1.8,.65,.7,'#ccc');
 if(style==='ems'){quad(t,-7,-1,1,1,high+.75,'#da3940');quad(t,-4,-4,-2,4,high+.76,'#da3940')}
 }else{
  const base=[t(-L*.74,-B*.9,4.7),t(L*.56,-B*.9,4.7),t(L*.56,B*.9,4.7),t(-L*.74,B*.9,4.7)];
 const roof=[t(-L*.54,-B*.76,high),t(L*.25,-B*.76,high),t(L*.25,B*.76,high),t(-L*.54,B*.76,high)];
 for(let i=0;i<4;i++){
 const j=(i+1)%4;
 if(base[i][0]*base[j][1]-base[i][1]*base[j][0]>0)face([base[i],base[j],roof[j],roof[i]],i%2?'#243e50':'#446173',true)
 }
 face(roof,color,true);quad(t,-L*.51,-B*.72,L*.21,-B*.58,high,'#ffffff88');
 if(isSelf){
 const glass=ctx.createLinearGradient(0,h*.68,0,h*.76);glass.addColorStop(0,'#619cb9');glass.addColorStop(.45,'#28425b');glass.addColorStop(1,'#112334');
 face([base[3],base[0],roof[0],roof[3]],glass);
 for(const side of [-1,1]){
 box(t,-2,side*B-.55,4.5,1.2,1.1,.85,color,'#223547','#334458');
 quad(t,-L,-B*.86,-L*.91,B*.86,4.8,'#25313b')
 }
 quad(t,-L*.51,-.65,L*.21,.65,high,'#fff1ca');quad(t,L*.57,-.65,L,.65,4.7,'#fff1ca')}
 if(['wing','super','rally','muscle'].includes(style)){
 for(const y of [-B*.66,B*.66])part(-L+.5,y,4.7,1,.52,high-4.4);
 part(-L,-B,high+.3,1.6,2*B,.36,'#1c2b39')
 }
 if(style==='open'){quad(t,-L*.54,-B*.76,L*.25,B*.76,high+.1,'#222d3b');for(const y of [-2.7,1])part(-3,y,high,1.2,1.65,1.1,'#b98d69')}
 if(style==='rack'||style==='jeep')for(const y of [-B*.7,B*.7])part(-L*.52,y,high,L*.78,.36,.45,'#333d46');
 if(style==='taxi')part(-2,-1.6,high,1.5,3.2,1.15,'#ffda3b');
 if(style==='electric')quad(t,-L*.53,-B*.71,L*.24,B*.71,high+.05,'#233f54')
 }
 if(['ems','police','fire'].includes(style))for(const y of [-3,0])part(style==='police'?-2:L*.55,y,high,1.6,3,1,(now%640<320)===(y===0)?'#f7433f':'#317fff');
 };
 if(isSelf)hero=model;else object(p.x,p.y,unit*16,model)
 }
 let hero;
 const fleet=window.cedarFleet;
 for(const c of fleet?.drivers()||[])if(c.free)vehicle(c.free.point,c.free.angle,c,['#39ac97','#5795d3','#dc774c','#c5a75c'][c.id%4],c.model);
 for(const c of guests.values())if(c.free&&(!ride||ride.train))vehicle(c.free.point,c.free.angle,c,'#b080d2',c.model);
 if(partner?.free)vehicle(partner.free.point,partner.free.angle,partner,'#ed6b51',partner.model);
 for(const car of traffic)if(car.point&&easy(car.point.x,car.point.y)){
 const angle=car.points?.length>1&&car.distances?roadPose(car,car.position).angle:car.angle||0;
 vehicle(car.point,angle,car,'#89a3a8',car.model||'Sedan')
 }
 for(const wr of state.wrecks)vehicle(wr,wr.angle||0,wr,'#91553e','Sedan');
 for(const m of state.markers40){
 object(m.x,m.y,15,()=>{const p=project3(world3(m.x,m.y,unit));V3.marker40(m,{x:p[0],y:p[1]},clamp(f*unit*0.45/world3(m.x,m.y)[1],.42,1.5))})
 }
 function boat40(n){
 const p=n.free.point,t=local(p.x,p.y,n.free.angle,unit),l=n.size,b=l*(n.id<3?.21:.32);
 if(n.swim){
 const q=project3(t(0,0,1));disk(...q,7,'#ffbf77');disk(q[0],q[1]+7,9,'#fa7437');
 if(n.shark){
 const u=local(n.shark.x,n.shark.y,hull,unit);
 face([u(1,-3),u(1,3),u(1,0,5)],'#364e62')
 }
 return
 }
 if(n.split){
 for(const side of [-1,1]){const u=local(p.x+side*l*unit*cx,p.y+side*l*unit*cy,n.free.angle+side*.5,unit);
 box(u,-l*.42,-b,0,l*.84,b*2,Math.max(.1,3-(n.flood||0)*.029),n.paint,'#53392d','#342a28')}
 return
 }
 if(Math.abs(n.speed)>7)for(const side of [-1,1])face([t(-l,0),t(-l,side*b),t(-l*3,side*b*2.2)],'#ecffff90');
 face([t(-l,-b),t(l*.55,-b),t(l,0),t(l*.55,b),t(-l,b)],n.paint);
 box(t,-l,-b,0,l*1.55,b*2,2.6,n.trim,n.paint,n.paint);
 face([t(l*.55,-b,2.6),t(l,0,2.6),t(l*.55,b,2.6)],n.trim);
 if(n.id>=4)box(t,-l*.42,-b*.72,2.6,l*.69,b*1.44,n.id>12?4:2,'#ddeff2','#21536b','#326481');
 if([11,12,18].includes(n.id))face([t(0,0,4),t(0,0,21),t(-l*.6,b,4)],'#fffbde');
 if(n.id>=25){
 for(const [i,x,y] of [[0,l*.38,0],[1,-l*.65,-b*.54],[2,-l*.65,b*.54]]){
 const c=n.selected40===i?'#ffe07e':'#35485c';
 box(t,x-1.6,y-1.6,2.7,3.2,3.2,2,c,c,'#293747');
 if(i===0)box(t,x,y-.33,4.4,8,.66,.68,c,c,c);
 else box(t,x-.33,i===1?y-6:y,4.4,.66,6,.68,c,c,c)
 }
 }
 if(n.id>=20&&n.id<25)for(let i=0;i<3;i++)box(t,-l+i*6,-b*.75,2.6,5,b*1.5,5,['#d56d43','#79969d','#ceab52'][i],'#744531','#733825');
 if(n.guard)box(t,-2,-2,7,2,4,1,now%500<250?'#ff3027':'#229eff','#eee','#fff')
}
for(const [train,segs] of V3.segments40()){
 for(const [a,b,car] of segs){
 const l=distance(a,b),x=(a.x+b.x)/2,y=(a.y+b.y)/2;
 if(!easy(x,y))continue;
 const t=local(x,y,Math.atan2(a.y-b.y,a.x-b.x));
 object(x,y,l,()=>{
 const width=unit*4.2;
 box(t,-l/2,-width,1,l,width*2,unit*7,car.color||'#b27543','#324659',car.color||'#698590');
 box(t,-l*.41,-width*.85,unit*7+1,l*.82,width*1.7,unit*1.3,'#c8d3cc','#223847','#284252')
 })
 }}
if(ride&&!ride.train){
 for(const n of ride.npcs)object(n.free.point.x,n.free.point.y,n.size*unit,()=>boat40(n));
 for(const n of guests.values())object(n.free.point.x,n.free.point.y,40,()=>boat40({...n,id:n.ship40??7,size:7+(n.ship40??7)*.52,paint:'#a959d2',trim:'#fff'}));
 for(const s of ride.shells40||[]){const q=world3(s.p.x,s.p.y,unit*4);if(visible(q)){const p=project3(q);disk(...p,s.heavy?6:4,'#ffbd49');disk(...p,2,'#fff')}}
 hero=()=>boat40(ride)
}
if(ride?.train&&!first)hero=()=>{
 const t=local(P.x,P.y,hull,unit);
 box(t,-25,-5,0,25,10,9,'#e8d2a4','#24485b','#c55730');
 box(t,-10,-4.5,9,8,9,2,'#dbdbd5','#184153','#184153')
};
 if(!ride&&!air)vehicle(P,hull,d,'#ffb331',$('vehicle').value);
 const gate=fleet?.gate();
 if(gate){
 const t=local(gate.x,gate.y,0,unit);
 object(gate.x,gate.y,unit*23,()=>{
 for(const y of [-21,21])box(t,-.6,y-.55,0,1.2,1.1,21,'#ffe483','#ec9135','#ce7031');
 box(t,-.7,-22,20,1.4,44,4,'#ffe697','#173e3c','#173e3c');
 const q=world3(gate.x,gate.y,unit*22);
 if(q[1]>cut){const [x,y]=project3(q);ctx.fillStyle='#ffe59d';ctx.font='bold '+clamp(f*unit*3/q[1],11,28)+'px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText('GATE  '+gate.n,x,y)}
 })
 }
 items.sort((a,b)=>b.z-a.z);
 for(const item of items){ctx.globalAlpha=clamp(1.25-item.z/far,.2,1);item.fn()}
 ctx.globalAlpha=1;
 for(const s of shots){const q=world3(s.point.x,s.point.y,s.air39?alt+length*.135:unit*5.65);if(visible(q)){const a=project3(q),c=s.tint||'#ffb55b',r=s.orb?6:3;
 const v=world3(s.point.x-35*cos(s.angle),s.point.y-35*sin(s.angle),q[2]);
 if(v[1]>cut){ctx.beginPath();ctx.moveTo(...project3(v));ctx.lineTo(...a);ctx.strokeStyle=c;ctx.lineWidth=2;ctx.stroke()}
 disk(...a,r*2,c+'46');disk(...a,r,c);disk(...a,r*.44,'#ffffea')}}
 const mist=ctx.createLinearGradient(0,sky,0,sky+h*.24);
 mist.addColorStop(0,dark?'#b1c5cdd9':'#ffedc999');mist.addColorStop(1,'#cceafe00');ctx.fillStyle=mist;ctx.fillRect(0,sky,w,h*.24);
 if(hero&&!first){hero();if(trail)trailers39()}
 if(air&&!first){ const s=air.s,g=s.geo,roll=air.bank*pi/180,pitch=air.onGround?0:clamp(Math.atan2(air.vs,Math.max(1,air.v)*101),-.34,.34);
 const tr=local(P.x,P.y,hull,length),height=alt/length+.14;
 function t(x,y,z=0){
 const u=y*sin(-roll)+z*cos(roll);
 return tr(x*cos(pitch)-u*sin(pitch),y*cos(roll)+z*sin(roll),height+x*sin(pitch)+u*cos(pitch))
 }
 const planes=[];
 function skin(points,color){
 const vs=points.map(p=>t(...p));planes.push([vs.reduce((a,v)=>a+v[1],0)/vs.length,vs,color])
 }
 const span=g.ws,body=s.body,acc=s.acc,steel='#8195a8';
 if(alt<length*5){
 ctx.globalAlpha=.32*(1-alt/(length*5));
 quad(tr,-.44,-.067,.49,.067,0,'#182133');
 face([tr(g.wr+.12,0),tr(g.wr-g.sw,span),tr(g.wr-g.sw-.09,span),tr(g.wr-.1,0),tr(g.wr-g.sw-.09,-span),tr(g.wr-g.sw,-span)],'#182133');ctx.globalAlpha=1
 }
 function tube(x,y,z,rings,paint){
 for(let j=1;j<rings.length;j++){
 const ring=(k,a)=>[x+rings[k][0],y+rings[k][1]*cos(a),z+rings[k][1]*sin(a)];
 for(let i=0;i<12;i++){
 const a=i*pi/6,b=a+pi/6;
 skin([ring(j-1,a),ring(j-1,b),ring(j,b),ring(j,a)],i<6?[steel,paint,paint,'#fffef3',paint,steel][i]:'#40566c')
 }}
 }
 tube(0,0,0,[[-.51,.007],[-.28,g.fw*.73],[.05,g.fw],[.32,g.fw*.95],[.46,g.fw*.54],[.51,.004]],body);
 for(const side of [-1,1]){
 function wing(x,a,b,w,sweep,z,main=true){
 const tip=x-sweep,y=w*side;
 skin([[x+a/2,0,z],[tip+b/2,y,z+.036],[tip-b/2,y,z+.036],[x-a/2,0,z]],body);
 skin([[x-a/2,0,z],[tip-b/2,y,z+.036],[tip-b/2,y,z+.022],[x-a/2,0,z-.024]],steel);
 skin([[tip+b/2,y,z+.036],[tip-b/2,y,z+.036],[tip-b/2,y,z+.078],[tip+b/4,y,z+.07]],acc);
 if(!main)return;
 for(const k of [.78,.87]){
 const stripe=(u,v)=>[x-sweep*u+v*(a+(b-a)*u),y*u,z+.036*u+.002];
 skin([stripe(k,-.5),stripe(k,.5),stripe(k+.048,.5),stripe(k+.048,-.5)],acc)
 }
 const p=project3(t(tip,y,z+.076));disk(...p,3,side>0?'#45ffb5':'#ff574b')
 }
 wing(g.wr,g.wc,g.wt,span,g.sw,0);
 if(g.bi)wing(g.wr,g.wc,g.wt,span,g.sw,.145);
 if(!g.noTail)wing(g.tx,g.tc,g.tt,g.ts,g.tsw,.04,false);
 if(air.gearPos>.04){
 const y=side*.113,z=-.11*air.gearPos;
 skin([[0,y,0],[0,y,z],[-.018,y,z],[-.018,y,0]],steel);
 const a=project3(t(0,y,z));disk(...a,Math.max(2,.023*f*length/back),'#172636')
 }
 for(const e of g.eng||[]){
 const y=e.y*side,x=e.x??g.wr-g.sw*e.y/span;
 tube(x,y,-e.r,[[0,e.r*.66],[.025,e.r],[e.len,e.r]],body);
 const p=project3(t(x,y,-e.r));disk(...p,e.r*.65*f*length/back,air.ab?'#ffaf58':'#263846')
 }
 if(!g.noTail&&(g.twinTail||side===1)){
 const y=g.twinTail?side*g.ts*.66:0;
 skin([[-.49,y,.01],[-.48,y,.217],[-.42,y,.203],[-.26,y,.02]],acc);
 skin([[-.49,y-.012,.015],[-.48,y-.006,.217],[-.48,y+.006,.217],[-.49,y+.012,.015]],steel)
 }
 }
 planes.sort((a,b)=>b[0]-a[0]);for(const [,vs,c] of planes)face(vs,c,true);
 if(g.canopy){
 const {x,l,w:r}=g.canopy;
 face([t(x-l/2,-r,g.fw),t(x+l/2,0,g.fw),t(x-l/2,r,g.fw),t(x-l*.62,0,g.fw*1.24)],'#28455c',true)
 }
 if(s.prop&&air.v>4){
 const center=project3(t(.51,0,0));
 disk(...center,f*length*.13/(back+length*.51),'#c9e4ec31')
 }
 if(air.crashed)for(let i=0;i<12;i++){
 const a=project3(t(.02,.09*sin(i*11),.06+(i+now*.004)%12*.045));
 disk(...a,14+i*2,i<4?'#ff923696':'#29344089')
 }
 }
 if(rain||snow){
 ctx.strokeStyle='#ffffff80';ctx.lineWidth=snow?2:1;ctx.beginPath();
 for(let i=0;i<100;i++){const x=(i*167+now*.02)%w,y=(i*73+now*(rain?.45:.07))%h;ctx.moveTo(x,y);ctx.lineTo(x+(snow?1:-3),y+(snow?2:10))}ctx.stroke()
 }
 function interior(){
 ctx.save();ctx.translate(w/2,h-(air?34:53));const u=Math.min(w/760,h/510);ctx.scale(u,u);
 const X=w/(2*u),Y=h/u,model=ride?(ride.train?'Locomotive':'Helm'):$('vehicle').value,moto=/bike|scooter|motorcycle/i.test(model);
 function poly(c,...v){ctx.fillStyle=c;ctx.beginPath();for(const [x,y] of v)ctx.lineTo(x,y);ctx.closePath();ctx.fill()}
 function bar(x,y,b,l,r,c){ctx.fillStyle=c;ctx.beginPath();ctx.roundRect(x,y,b,l,r);ctx.fill()}
 function line(c,l,...v){ctx.strokeStyle=c;ctx.lineWidth=l;ctx.beginPath();for(const [x,y] of v)ctx.lineTo(x,y);ctx.stroke()}
 function txt(str,x,y,size,c='#e8f8fb'){ctx.fillStyle=c;ctx.font='600 '+size+'px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(str,x,y)}
 const glass=ctx.createLinearGradient(0,-Y,0,0);glass.addColorStop(0,'#0c273794');glass.addColorStop(.37,'#bfe6ff08');glass.addColorStop(.8,'#ffefce13');glass.addColorStop(1,'#082d4499');
 ctx.fillStyle=glass;ctx.fillRect(-X,-Y,2*X,Y);
 if(!moto){
 for(const side of [-1,1]){
 const a=side*X;
 poly('#111d28',[a,-Y],[a*.78,-Y],[a*.97,-112],[a,-86]);
 line('#445563',5,[a*.78,-Y],[a*.97,-112]);
 poly('#ffffff14',[a*.63,-Y],[a*.72,-Y],[a*.85,-180],[a*.81,-240])
 }
 poly('#141f2a',[-X,-Y],[X,-Y],[X,-Y+27],[0,-Y+10],[-X,-Y+27])
 }
 const trim=air?air.s.acc:vehicles[model]?.[4]||'#cd8532';
 if(!air&&!moto&&!ride){
 poly(trim,[-X*.63,-131],[-X*.36,-168],[X*.36,-168],[X*.63,-131]);
 poly('#ffffff40',[-X*.36,-168],[X*.36,-168],[X*.48,-151],[-X*.29,-160])
 }
 const panel=ctx.createLinearGradient(0,-155,0,0);
 panel.addColorStop(0,'#526270');panel.addColorStop(.13,'#1b2832');panel.addColorStop(.64,'#0a1118');panel.addColorStop(1,'#25303a');
 if(!moto)poly(panel,[-X,120],[-X,-118],[-235,-150],[235,-150],[X,-118],[X,120]);
 bar(-219,-145,438,170,34,'#34434d');bar(-214,-140,428,159,31,'#101921');
 line(trim,3,[-196,-119],[-179,-130],[179,-130],[196,-119]);
 function dial(x,n,max,label){
 disk(x,-74,48,'#637278');disk(x,-74,45,'#101d25');
 for(let i=0;i<=20;i++){const a=pi*(.75+i*.075),r=i%5?36:31;line(i>16?'#ff8859':'#c0ebec',i%5?1:3,[x+r*cos(a),-74+r*sin(a)],[x+40*cos(a),-74+40*sin(a)])}
 const a=pi*(.75+1.5*clamp(n/max,0,1));line('#ff724d',3,[x,-74],[x+33*cos(a),-74+33*sin(a)]);disk(x,-74,4,'#adbdc3');txt(label,x,-54,10)
 }
 if(air){
 dial(-145,air.v,air.s.vne,'KT');dial(145,air.alt,air.s.ceil,'ALT');
 ctx.save();ctx.beginPath();ctx.arc(0,-76,48,0,TAU);ctx.clip();ctx.translate(0,-76);ctx.rotate(-air.bank*pi/180);
 const shift=clamp(air.vs/110,-28,28);ctx.fillStyle='#4588b3';ctx.fillRect(-60,-90,120,120);ctx.fillStyle='#956747';ctx.fillRect(-60,shift,120,100);line('#fff',2,[-60,shift],[60,shift]);ctx.restore();
 line('#ffda6c',3,[-33,-76],[-9,-76],[0,-70],[9,-76],[33,-76]);
 txt(Math.round(air.v)+' KT    '+Math.round(air.alt)+' FT',0,-15,12);
 for(const side of [-1,1]){bar(side*270-32,-103,64,65,6,'#061319');txt(side<0?'THR':'FUEL',side*270,-86,10);txt(Math.round(100*(side<0?air.thr:air.fuel))+'%',side*270,-61,15,'#7ef2c2')}
 }else{
 const mph=Math.abs(d.speed)*METERS_PER_MAP_PIXEL*3600/1609.344;
 dial(-138,mph,180,'MPH');dial(138,Math.min(8,1+mph%34/5),8,'RPM ×1k');
 txt(Math.round(mph)+' MPH',0,-78,17);txt(d.speed<0?'R':d.speed>.1?'D':'N',0,-56,14,'#70f3bf');txt(model.toUpperCase(),0,-37,10,trim);
 if(ride?.train){txt('RAIL',0,-17,10)}else if(!moto){
 ctx.save();ctx.translate(0,-9);ctx.rotate((state.driveKeys.has('a')?-.35:state.driveKeys.has('d')?.35:0));
 ctx.strokeStyle='#0a1017';ctx.lineWidth=19;ctx.beginPath();ctx.arc(0,73,194,0,TAU);ctx.stroke();
 ctx.strokeStyle='#62717b';ctx.lineWidth=2;ctx.stroke();line('#19232b',23,[-176,-7],[-61,5],[61,5],[176,-7]);bar(-57,-23,114,54,20,'#253640');txt('CEDAR',0,-9,10);ctx.restore()
 }else for(const side of [-1,1])line('#23313a',26,[side*210,-78],[side*309,-101],[side*425,-94])
 }
 ctx.restore()
}
if(air&&first)ctx.restore();if(first)interior();
 if(air&&air.s.mil){
 const timer=air.cool.gun-now;
 if(timer>0){for(const j of [-1,1]){
 ctx.strokeStyle='#ffdb84';ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(w/2+j*w*.09,h*.58);ctx.lineTo(w/2+j*w*.018,sky+14);ctx.stroke()
 }}
 }
 if(!ride&&!air&&first&&militaryVehicles[$('vehicle').value]){
 const yaw=V3.updateTurret(d,now)-hull,x=w/2+f*Math.tan(yaw);
 if(cos(yaw)>0&&x>0&&x<w){ctx.beginPath();ctx.arc(x,sky+14,11,0,TAU);ctx.strokeStyle='#f9ffcc';ctx.lineWidth=2;ctx.stroke();disk(x,sky+14,2,'#fff')}
 }
 if(!air&&d.flash39>now){const flash=ctx.createRadialGradient(w/2,h*.55,0,w/2,h*.55,h*.24);flash.addColorStop(0,d.tint39+'77');flash.addColorStop(1,d.tint39+'00');disk(w/2,h*.55,h*.24,flash)}
 for(const b of blasts){if(!b.point)continue;const q=world3(b.point.x,b.point.y,unit*4);if(visible(q)){const p=project3(q),r=clamp(b.radius*f/q[1],3,h*.3);disk(...p,r,'#ff793055');disk(...p,r*.65,'#ffe68fac')}}
 if(mapSize>65&&w>640&&h>420){
 const x=air?16:w-mapSize-16,y=air?Math.min(108,h-mapSize-66):15;ctx.fillStyle='#0f3437';ctx.beginPath();ctx.roundRect(x-4,y-4,mapSize+8,mapSize+8,12);ctx.fill();
 ctx.save();ctx.beginPath();ctx.roundRect(x,y,mapSize,mapSize,9);ctx.clip();ctx.drawImage(mini,x,y);ctx.restore();
 disk(x+mapSize/2,y+mapSize/2,5,'#143839');disk(x+mapSize/2,y+mapSize/2,3,'#ffd468')
 }
 if(guests.size){
 const people=[{id:1,free:{point:P,angle:hull},speed:air?air.v:d.speed},...guests.values()];
 const side=Math.min(190,w*.34,h*.31),left=w-side-12,top=air?h-side-57:12;
 const spread=Math.max(300,...people.map(c=>distance(P,c.free.point)))*1.13;
 ctx.fillStyle='#0b2839ef';ctx.fillRect(left,top,side,side);
 ctx.textAlign='center';ctx.font='bold 11px system-ui';
 for(const c of people){
 const p=c.free.point,x=left+side/2+(p.x-P.x)*side/(2*spread),y=top+side/2+(p.y-P.y)*side/(2*spread);
 const fill=c.id===1?'#ffd553':'#81f2df';disk(x,y,4,fill);
 ctx.strokeStyle=fill;ctx.lineWidth=2;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(x+12*cos(c.free.angle),y+12*sin(c.free.angle));ctx.stroke();
 ctx.fillStyle=fill;ctx.fillText('P'+c.id,x,y-6);
 const q=world3(p.x,p.y,unit*14);if(c.id!==1&&visible(q)){
 const [xx,yy]=project3(q);ctx.fillStyle='#15213b';ctx.fillRect(xx-14,yy-14,28,17);ctx.fillStyle='#fff';ctx.fillText('P'+c.id,xx,yy-2)
 }}
}
if(!ride&&!air&&militaryVehicles[$('vehicle').value]){
 const degrees=((d.turret??hull)-hull)*180/pi;
 ctx.font='600 14px system-ui';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillStyle='#133d39eb';ctx.fillRect(w/2-70,h*.54,140,26);ctx.fillStyle='#fff4c7';ctx.fillText('Turret  '+(((degrees%360)+360)%360).toFixed(1)+'°',w/2,h*.54+13)
 }
 ctx.restore()
}
return {profiles,paint,reset,aim,set}
})();
</script>
</body>
</html>
'''
if __name__ == "__main__":
    main()
