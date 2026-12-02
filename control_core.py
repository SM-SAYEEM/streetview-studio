"""Card W1 (logic part). Decides HOW the app runs and builds the texts the control window shows.
Standard library only; no tkinter here, so it is testable everywhere (Termux, Linux, CI)."""
import threading


def pick_run_mode(frozen, argv, env):
    """'window'   -> small native control window owns the main thread (frozen Windows exe by default)
       'headless' -> plain terminal server (python server.py, Termux, Linux, macOS, --headless)
       Rules: --headless always wins; --window forces the window (Windows/macOS/Linux desktop with tkinter);
       otherwise the window is used only for a frozen build. STUDIO_HEADLESS=1 is the same as --headless."""
    argv = list(argv or [])
    env = env or {}
    if "--headless" in argv or env.get("STUDIO_HEADLESS") == "1":
        return "headless"
    if "--window" in argv:
        return "window"
    return "window" if frozen else "headless"


def server_url(port):
    return f"http://localhost:{int(port)}"


def status_text(port, running, job_active, tours_dir):
    state = "Running" if running else "Stopped"
    lines = [f"Status: {state}", f"Address: {server_url(port)}", f"Tours folder: {tours_dir}"]
    if job_active:
        lines.append("A download/repair job is running.")
    return "\n".join(lines)


def quit_warning(job_active):
    """None when quitting is harmless, otherwise the text for the confirmation dialog."""
    if not job_active:
        return None
    return ("A download or repair is still running. Quitting will stop it; "
            "already saved images are kept and the job can be resumed later. Quit anyway?")


def stop_server(server, timeout=5.0):
    """Stop serve_forever() from ANY thread without deadlocking. Returns True if it stopped in time."""
    done = threading.Event()

    def worker():
        try:
            server.shutdown()          # blocks until serve_forever() returns; must not run on the serving thread
            server.server_close()
        finally:
            done.set()

    threading.Thread(target=worker, daemon=True).start()
    return done.wait(timeout)
