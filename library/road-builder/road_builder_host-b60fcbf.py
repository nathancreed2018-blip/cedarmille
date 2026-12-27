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
            self.page = self.directory / "road-builder.html"
            materialize(self.page, GAME_HTML.replace("\n", "\r\n").encode("utf-8"))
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
        check(com_call(self.webview, 5, HRESULT, (wt.LPCWSTR,), self.page.as_uri()), "Loading Road Builder")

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
    for (const item of document.querySelectorAll('header, #build-toolbar, .map-header, .workspace .status')) {
        observer.observe(item);
    }
    window.addEventListener('resize', fit);
    fit();
})();
"""

