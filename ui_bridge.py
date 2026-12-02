"""Card W2. Run a callable on the Tk (main) thread from an HTTP request thread.
Tk must only be touched from one thread; the control window owns it."""
import queue
import threading


class UiBridge:
    def __init__(self, schedule):
        """schedule(ms, fn) is Tk's root.after."""
        self._schedule = schedule
        self._jobs = queue.Queue()
        self.closed = False

    def pump(self):
        """Call once from the Tk thread; it re-arms itself every 50 ms."""
        while True:
            try:
                fn, box, done = self._jobs.get_nowait()
            except queue.Empty:
                break
            try:
                box["value"] = fn()
            except Exception as error:          # report to the waiting request thread
                box["error"] = error
            done.set()
        if not self.closed:
            self._schedule(50, self.pump)

    def call(self, fn, timeout=300):
        """Block the calling (request) thread until fn ran on the Tk thread."""
        if self.closed:
            raise RuntimeError("The control window is closed.")
        box, done = {}, threading.Event()
        self._jobs.put((fn, box, done))
        if not done.wait(timeout):
            raise TimeoutError("The dialog did not respond in time.")
        if "error" in box:
            raise box["error"]
        return box.get("value")

    def close(self):
        self.closed = True
        while True:                              # release anyone still waiting
            try:
                _, box, done = self._jobs.get_nowait()
            except queue.Empty:
                break
            box["error"] = RuntimeError("The control window was closed.")
            done.set()
