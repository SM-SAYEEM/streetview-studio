"""Smoke test for control_window.py using a FAKE tkinter. It catches Python mistakes (wrong argument order, missing
names, wrong thread hand-off). It does NOT prove that real Tk works: the owner must still run the exe on Windows."""
import sys, threading, types, unittest


def make_fake_tk(script):
    tk = types.ModuleType("tkinter")
    fd = types.ModuleType("tkinter.filedialog")
    mb = types.ModuleType("tkinter.messagebox")
    state = {"after": [], "buttons": {}, "protocol": {}, "destroyed": False, "asked": [], "dialog_thread": None, "yes": True}

    class Var:
        def __init__(self): self.v = ""
        def set(self, v): self.v = v
        def get(self): return self.v

    class Widget:
        def __init__(self, *a, **k): self.k = k
        def pack(self, **k): return self

    class Button(Widget):
        def __init__(self, parent, text="", command=None, **k):
            state["buttons"][text] = command

    class Tk:
        def title(self, t): state["title"] = t
        def resizable(self, *a): pass
        def protocol(self, name, fn): state["protocol"][name] = fn
        def after(self, ms, fn): state["after"].append((ms, fn)); return len(state["after"])
        def destroy(self): state["destroyed"] = True
        def mainloop(self):
            main_thread = threading.get_ident()
            state["main_thread"] = main_thread
            script(state)                                   # the test drives the "UI" here, on the Tk (main) thread

    fd.askdirectory = lambda **k: (state.__setitem__("dialog_thread", threading.get_ident()) or "D:/Tours")
    mb.askyesno = lambda title, text, parent=None: (state["asked"].append(text) or state["yes"])
    tk.Tk, tk.StringVar, tk.Label, tk.Frame, tk.Button = Tk, Var, Widget, Widget, Button
    tk.filedialog, tk.messagebox = fd, mb
    return tk, fd, mb, state


class Smoke(unittest.TestCase):
    def run_window(self, script, job_active=lambda: False):
        import control_core, control_window
        tk, fd, mb, state = make_fake_tk(script)
        saved = {n: sys.modules.get(n) for n in ("tkinter", "tkinter.filedialog", "tkinter.messagebox")}
        sys.modules.update({"tkinter": tk, "tkinter.filedialog": fd, "tkinter.messagebox": mb})
        events = {"cancel": 0, "stopped": 0, "picker": None, "opened": []}
        orig_stop, orig_open = control_core.stop_server, control_window.webbrowser.open
        control_core.stop_server = lambda server, timeout=5.0: events.__setitem__("stopped", events["stopped"] + 1) or True
        control_window.webbrowser.open = lambda url: events["opened"].append(url)
        try:
            control_window.run_control_window(object(), 8080, "D:/Tours", job_active,
                                              lambda: events.__setitem__("cancel", events["cancel"] + 1),
                                              on_ready=lambda pick: events.__setitem__("picker", pick))
        finally:
            control_core.stop_server, control_window.webbrowser.open = orig_stop, orig_open
            for n, m in saved.items():
                if m is None: sys.modules.pop(n, None)
                else: sys.modules[n] = m
        return state, events

    def test_start_opens_browser_and_quit_stops_server(self):
        def script(state):
            state["buttons"]["Quit"]()
        state, events = self.run_window(script)
        self.assertEqual(events["opened"], ["http://localhost:8080"])
        self.assertEqual(events["stopped"], 1); self.assertEqual(events["cancel"], 0)
        self.assertTrue(state["destroyed"]); self.assertEqual(state["asked"], [])

    def test_window_close_button_equals_quit(self):
        state, events = self.run_window(lambda s: s["protocol"]["WM_DELETE_WINDOW"]())
        self.assertEqual(events["stopped"], 1)

    def test_quit_during_job_asks_and_cancels(self):
        state, events = self.run_window(lambda s: s["buttons"]["Quit"](), job_active=lambda: True)
        self.assertEqual(len(state["asked"]), 1); self.assertEqual(events["cancel"], 1); self.assertEqual(events["stopped"], 1)

    def test_quit_during_job_can_be_declined(self):
        def script(state):
            state["yes"] = False
            state["buttons"]["Quit"]()
        state, events = self.run_window(script, job_active=lambda: True)
        self.assertEqual((events["cancel"], events["stopped"], state["destroyed"]), (0, 0, False))

    def test_folder_picker_runs_on_the_tk_thread(self):
        result = {}

        def script(state):
            def request_thread():                           # plays the HTTP request thread
                result["path"] = result_holder["pick"]("D:/Old")
            result_holder["pick"] = events_ref["events"]["picker"]
            t = threading.Thread(target=request_thread); t.start()
            while t.is_alive():                             # the fake "mainloop" runs the scheduled pump like Tk would
                for ms, fn in list(state["after"]):
                    state["after"].remove((ms, fn)); fn()
                t.join(0.01)
            state["buttons"]["Quit"]()
        result_holder, events_ref = {}, {}
        import control_core, control_window
        # run_window creates `events` internally; expose it through the on_ready hook instead
        tk, fd, mb, state = make_fake_tk(script)
        saved = {n: sys.modules.get(n) for n in ("tkinter", "tkinter.filedialog", "tkinter.messagebox")}
        sys.modules.update({"tkinter": tk, "tkinter.filedialog": fd, "tkinter.messagebox": mb})
        orig_stop, orig_open = control_core.stop_server, control_window.webbrowser.open
        control_core.stop_server = lambda server, timeout=5.0: True
        control_window.webbrowser.open = lambda url: None
        events_ref["events"] = {}
        try:
            control_window.run_control_window(object(), 8080, "D:/Tours", lambda: False, lambda: None,
                                              on_ready=lambda pick: events_ref["events"].__setitem__("picker", pick))
        finally:
            control_core.stop_server, control_window.webbrowser.open = orig_stop, orig_open
            for n, m in saved.items():
                if m is None: sys.modules.pop(n, None)
                else: sys.modules[n] = m
        self.assertEqual(result["path"], "D:/Tours")
        self.assertEqual(state["dialog_thread"], state["main_thread"])   # dialog ran on the Tk thread, not the request thread


if __name__ == "__main__":
    unittest.main()
