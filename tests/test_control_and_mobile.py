import builtins
import importlib
import os
import sys
import threading
import time
import types
import unittest
from unittest import mock

import server


class ControlCoreTests(unittest.TestCase):
    def setUp(self):
        import control_core
        self.c = control_core

    def test_modes(self):
        pick = self.c.pick_run_mode
        self.assertEqual(pick(False, [], {}), "headless")
        self.assertEqual(pick(True, [], {}), "window")
        self.assertEqual(pick(True, ["--headless"], {}), "headless")
        self.assertEqual(pick(True, [], {"STUDIO_HEADLESS": "1"}), "headless")
        self.assertEqual(pick(False, ["--window"], {}), "window")
        self.assertEqual(pick(False, ["--window", "--headless"], {}), "headless")
        self.assertEqual(pick(False, None, None), "headless")

    def test_texts(self):
        self.assertEqual(self.c.server_url("8081"), "http://localhost:8081")
        text = self.c.status_text(8080, True, True, "D:/Tours")
        self.assertIn("Running", text)
        self.assertIn("http://localhost:8080", text)
        self.assertIn("job", text)
        self.assertIsNone(self.c.quit_warning(False))
        self.assertIn("resumed", self.c.quit_warning(True))

    def test_stop_server_from_other_thread(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        server_instance = ThreadingHTTPServer(("127.0.0.1", 0), BaseHTTPRequestHandler)
        thread = threading.Thread(target=server_instance.serve_forever, daemon=True)
        thread.start()
        self.assertTrue(self.c.stop_server(server_instance, timeout=5))
        thread.join(2)
        self.assertFalse(thread.is_alive())

    def test_headless_environment_suppresses_browser_for_existing_instance(self):
        with mock.patch.object(
            server.instance_probe, "find_running_instance", return_value=8080
        ), mock.patch.object(server, "setup_log_file"), mock.patch.object(
            server.webbrowser, "open"
        ) as open_browser, mock.patch.dict(os.environ, {"STUDIO_HEADLESS": "1"}):
            server.main([])
        open_browser.assert_not_called()

    def test_headless_environment_suppresses_frozen_startup_browser(self):
        running_server = mock.Mock()
        running_server.server_address = ("127.0.0.1", 8080)
        running_server.serve_forever.side_effect = KeyboardInterrupt

        with mock.patch.object(
            server.instance_probe, "find_running_instance", return_value=None
        ), mock.patch.object(server, "setup_log_file"), mock.patch.object(
            server, "create_http_server", return_value=running_server
        ), mock.patch.object(server, "sweep_deleting_startup"), mock.patch.object(
            server.sys, "frozen", True, create=True
        ), mock.patch.object(server.threading, "Thread") as thread, mock.patch.dict(
            os.environ, {"STUDIO_HEADLESS": "1"}
        ):
            server.main([])
        thread.assert_not_called()


class BridgeTests(unittest.TestCase):
    def test_runs_on_pump_thread_and_propagates_errors(self):
        import ui_bridge

        bridge = ui_bridge.UiBridge(lambda ms, fn: None)
        ui_thread = threading.get_ident()
        seen = {}

        def request():
            seen["value"] = bridge.call(lambda: threading.get_ident())
            try:
                bridge.call(lambda: 1 / 0)
            except ZeroDivisionError:
                seen["raised"] = True

        thread = threading.Thread(target=request)
        thread.start()
        deadline = time.time() + 5
        while thread.is_alive() and time.time() < deadline:
            bridge.pump()
            time.sleep(0.01)
        thread.join(1)
        self.assertEqual(seen["value"], ui_thread)
        self.assertTrue(seen["raised"])

    def test_close_releases_waiters(self):
        import ui_bridge

        bridge = ui_bridge.UiBridge(lambda ms, fn: None)
        out = {}

        def request():
            try:
                bridge.call(lambda: 1, timeout=5)
            except RuntimeError as error:
                out["error"] = str(error)

        thread = threading.Thread(target=request)
        thread.start()
        time.sleep(0.2)
        bridge.close()
        thread.join(2)
        self.assertIn("closed", out["error"])
        with self.assertRaises(RuntimeError):
            bridge.call(lambda: 1)


def make_fake_tk(script):
    tk = types.ModuleType("tkinter")
    filedialog = types.ModuleType("tkinter.filedialog")
    messagebox = types.ModuleType("tkinter.messagebox")
    state = {
        "after": [], "buttons": {}, "protocol": {}, "destroyed": False,
        "asked": [], "dialog_thread": None, "yes": True
    }

    class Var:
        def __init__(self):
            self.value = ""

        def set(self, value):
            self.value = value

        def get(self):
            return self.value

    class Widget:
        def __init__(self, *args, **kwargs):
            self.kwargs = kwargs

        def pack(self, **kwargs):
            return self

    class Button(Widget):
        def __init__(self, parent, text="", command=None, **kwargs):
            state["buttons"][text] = command

    class Tk:
        def update_idletasks(self):
            state["updated_idletasks"] = True

        def winfo_screenwidth(self):
            return 1920

        def winfo_screenheight(self):
            return 1080

        def winfo_width(self):
            return 600

        def winfo_height(self):
            return 300

        def geometry(self, value):
            state["geometry"] = value

        def title(self, title):
            state["title"] = title

        def resizable(self, *args):
            pass

        def protocol(self, name, fn):
            state["protocol"][name] = fn

        def after(self, ms, fn):
            state["after"].append((ms, fn))
            return len(state["after"])

        def destroy(self):
            state["destroyed"] = True

        def mainloop(self):
            state["main_thread"] = threading.get_ident()
            script(state)

    filedialog.askdirectory = lambda **kwargs: (
        state.__setitem__("dialog_thread", threading.get_ident()) or "D:/Tours"
    )
    messagebox.askyesno = lambda title, text, parent=None: (
        state["asked"].append(text) or state["yes"]
    )
    tk.Tk, tk.StringVar, tk.Label, tk.Frame, tk.Button = Tk, Var, Widget, Widget, Button
    tk.filedialog, tk.messagebox = filedialog, messagebox
    return tk, filedialog, messagebox, state


class ControlWindowSmokeTests(unittest.TestCase):
    def run_window(self, script, job_active=lambda: False):
        import control_core
        import control_window

        tk, filedialog, messagebox, state = make_fake_tk(script)
        names = ("tkinter", "tkinter.filedialog", "tkinter.messagebox")
        saved = {name: sys.modules.get(name) for name in names}
        sys.modules.update({
            "tkinter": tk,
            "tkinter.filedialog": filedialog,
            "tkinter.messagebox": messagebox
        })
        events = {"cancel": 0, "stopped": 0, "picker": None, "opened": []}
        original_stop, original_open = control_core.stop_server, control_window.webbrowser.open
        control_core.stop_server = lambda server, timeout=5.0: (
            events.__setitem__("stopped", events["stopped"] + 1) or True
        )
        control_window.webbrowser.open = lambda url: events["opened"].append(url)
        try:
            control_window.run_control_window(
                object(), 8080, "D:/Tours", job_active,
                lambda: events.__setitem__("cancel", events["cancel"] + 1),
                on_ready=lambda picker: events.__setitem__("picker", picker)
            )
        finally:
            control_core.stop_server, control_window.webbrowser.open = original_stop, original_open
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
        return state, events

    def test_start_opens_browser_and_quit_stops_server(self):
        state, events = self.run_window(lambda state: state["buttons"]["Quit"]())
        self.assertEqual(events["opened"], ["http://localhost:8080"])
        self.assertTrue(state["updated_idletasks"])
        self.assertEqual(state["geometry"], "+660+390")
        self.assertEqual(events["stopped"], 1)
        self.assertEqual(events["cancel"], 0)
        self.assertTrue(state["destroyed"])
        self.assertEqual(state["asked"], [])

    def test_window_close_button_equals_quit(self):
        _, events = self.run_window(lambda state: state["protocol"]["WM_DELETE_WINDOW"]())
        self.assertEqual(events["stopped"], 1)

    def test_quit_during_job_asks_and_cancels(self):
        state, events = self.run_window(
            lambda state: state["buttons"]["Quit"](), job_active=lambda: True
        )
        self.assertEqual(len(state["asked"]), 1)
        self.assertEqual(events["cancel"], 1)
        self.assertEqual(events["stopped"], 1)

    def test_quit_during_job_can_be_declined(self):
        def decline(state):
            state["yes"] = False
            state["buttons"]["Quit"]()

        state, events = self.run_window(decline, job_active=lambda: True)
        self.assertEqual((events["cancel"], events["stopped"], state["destroyed"]), (0, 0, False))

    def test_folder_picker_runs_on_the_tk_thread(self):
        import control_core
        import control_window

        result, holder = {}, {}

        def script(state):
            holder["picker"] = holder["ready"]["picker"]

            def request():
                result["path"] = holder["picker"]("D:/Old")

            thread = threading.Thread(target=request)
            thread.start()
            while thread.is_alive():
                for item in list(state["after"]):
                    state["after"].remove(item)
                    item[1]()
                thread.join(0.01)
            state["buttons"]["Quit"]()

        tk, filedialog, messagebox, state = make_fake_tk(script)
        names = ("tkinter", "tkinter.filedialog", "tkinter.messagebox")
        saved = {name: sys.modules.get(name) for name in names}
        sys.modules.update({
            "tkinter": tk,
            "tkinter.filedialog": filedialog,
            "tkinter.messagebox": messagebox
        })
        original_stop, original_open = control_core.stop_server, control_window.webbrowser.open
        control_core.stop_server = lambda server, timeout=5.0: True
        control_window.webbrowser.open = lambda url: None
        holder["ready"] = {}
        try:
            control_window.run_control_window(
                object(), 8080, "D:/Tours", lambda: False, lambda: None,
                on_ready=lambda picker: holder["ready"].__setitem__("picker", picker)
            )
        finally:
            control_core.stop_server, control_window.webbrowser.open = original_stop, original_open
            for name, module in saved.items():
                if module is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = module
        self.assertEqual(result["path"], "D:/Tours")
        self.assertEqual(state["dialog_thread"], state["main_thread"])


class FolderPickerTests(unittest.TestCase):
    def setUp(self):
        self.original_picker = server.FOLDER_PICKER
        server.set_folder_picker(None)

    def tearDown(self):
        server.set_folder_picker(self.original_picker)

    def call_get(self, path):
        response = []
        handler = types.SimpleNamespace(
            path=path,
            request_allowed=lambda: True,
            send_json=lambda data, code=200: response.append((data, code))
        )
        server.StudioHandler.do_GET(handler)
        return response[0]

    def test_control_window_picker_is_used_and_errors_are_reported(self):
        server.set_folder_picker(lambda initialdir: "D:/Selected")
        body, code = self.call_get("/api/browse-folder")
        self.assertEqual((body, code), ({"ok": True, "path": "D:/Selected"}, 200))

        server.set_folder_picker(lambda initialdir: (_ for _ in ()).throw(TimeoutError("timed out")))
        body, code = self.call_get("/api/browse-folder")
        self.assertEqual(code, 500)
        self.assertIn("timed out", body["error"])

    def test_missing_tkinter_returns_picker_unavailable(self):
        original_import = builtins.__import__

        def block_tkinter(name, *args, **kwargs):
            if name == "tkinter" or name.startswith("tkinter."):
                raise ImportError("tkinter is not installed")
            return original_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=block_tkinter):
            body, code = self.call_get("/api/browse-folder")
        self.assertEqual(code, 501)
        self.assertEqual(body["code"], "picker_unavailable")
        self.assertIn("Type the path instead", body["error"])

    def test_config_reports_folder_picker_capability(self):
        with mock.patch.object(server.importlib.util, "find_spec", return_value=None):
            body, code = self.call_get("/api/config")
        self.assertEqual(code, 200)
        self.assertEqual(body["capabilities"]["folder_picker"], False)

    def test_server_import_does_not_require_tkinter(self):
        original_import = builtins.__import__

        def block_tkinter(name, *args, **kwargs):
            if name == "tkinter" or name.startswith("tkinter."):
                raise ImportError("tkinter is not installed")
            return original_import(name, *args, **kwargs)

        with mock.patch("builtins.__import__", side_effect=block_tkinter):
            importlib.reload(server)


class MobileViewerTests(unittest.TestCase):
    def test_mobile_stylesheet_follows_viewer_stylesheet_and_supports_narrow_layout(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "studio", "viewer.html"), encoding="utf-8") as file:
            viewer_html = file.read()
        self.assertLess(viewer_html.index('href="viewer.css"'), viewer_html.index('href="mobile_viewer.css"'))

        with open(os.path.join(root, "studio", "mobile_viewer.css"), encoding="utf-8") as file:
            mobile_css = file.read()
        self.assertIn("@media (max-width: 720px)", mobile_css)
        self.assertRegex(mobile_css, r"#nav-controls\s*\{[^}]*display:\s*grid;")
        self.assertIn("grid-template-columns: repeat(12, minmax(0, 1fr));", mobile_css)


if __name__ == "__main__":
    unittest.main()
