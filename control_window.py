"""Cards W1 + W2 (view part). UNTESTED SKELETON: written without access to Windows or tkinter. The owner must run it
on Windows (see the cards' Done-when). Everything Tk-specific lives here so no other module imports tkinter.
Call run_control_window() ONLY on the main thread, and only when control_core.pick_run_mode(...) == 'window'."""
import webbrowser

import control_core
from ui_bridge import UiBridge


def run_control_window(server, port, tours_dir, job_active, request_cancel, on_ready=None):
    """server: the ThreadingHTTPServer (already serving in another thread).
    job_active(): bool.  request_cancel(): asks the running job to stop.
    on_ready(pick_folder): called once with a thread-safe function pick_folder(initialdir) -> path or "" ;
    the HTTP handler uses it so the folder dialog runs on THIS (Tk) thread (card W2)."""
    import tkinter as tk                                   # imported here, never at module top
    from tkinter import filedialog, messagebox

    root = tk.Tk()
    root.title("StreetView Studio")
    root.resizable(False, False)
    status = tk.StringVar()
    closing = {"value": False}

    def refresh():
        status.set(control_core.status_text(port, not closing["value"], job_active(), tours_dir))
        if not closing["value"]:
            root.after(1000, refresh)

    def open_browser():
        webbrowser.open(control_core.server_url(port))

    def quit_app():
        warning = control_core.quit_warning(job_active())
        if warning and not messagebox.askyesno("Quit StreetView Studio", warning, parent=root):
            return
        closing["value"] = True
        bridge.close()                                     # release any request thread waiting for a dialog
        if warning:
            request_cancel()
        control_core.stop_server(server)
        root.destroy()

    tk.Label(root, textvariable=status, justify="left", anchor="w", padx=16, pady=12).pack(fill="x")
    buttons = tk.Frame(root, padx=16, pady=12)
    buttons.pack(fill="x")
    tk.Button(buttons, text="Open in Browser", command=open_browser, width=16).pack(side="left", padx=(0, 8))
    tk.Button(buttons, text="Quit", command=quit_app, width=10).pack(side="right")
    root.protocol("WM_DELETE_WINDOW", quit_app)           # the X button == Quit (never leave a hidden server running)
    root.update_idletasks()
    x = max(0, (root.winfo_screenwidth() - root.winfo_width()) // 2)
    y = max(0, (root.winfo_screenheight() - root.winfo_height()) // 2)
    root.geometry(f"+{x}+{y}")

    bridge = UiBridge(root.after)                          # root.after(ms, fn) is exactly the schedule signature
    bridge.pump()

    def pick_on_tk_thread(initialdir):
        return filedialog.askdirectory(parent=root, title="Select Tours Directory", initialdir=initialdir) or ""

    if on_ready:
        on_ready(lambda initialdir: bridge.call(lambda: pick_on_tk_thread(initialdir)))

    refresh()
    open_browser()                                         # first launch: open the dashboard once
    root.mainloop()
