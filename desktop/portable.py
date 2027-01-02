"""Desktop controller for Windows and Linux. The default browser hosts the UI."""

import os
import socket
import sys
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox

import uvicorn
from service import main as check

from adv_detection.api import create_app


def storage():
    if sys.platform == "win32":
        return Path(os.environ["LOCALAPPDATA"]) / "Adv Detection"
    return (
        Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "adv-detection"
    )


def main():
    os.umask(0o077)
    home = storage()
    home.mkdir(mode=0o700, parents=True, exist_ok=True)
    saved = home / "model.txt"
    win = tk.Tk()
    win.title("Adv Detection")
    win.configure(bg="black", padx=26, pady=24)
    win.option_add("*Font", "TkFixedFont")

    def choose():
        path = filedialog.askopenfilename(
            title="Choose a trusted local ChatML model", filetypes=[("GGUF", "*.gguf")]
        )
        if not path:
            return
        try:
            with open(path, "rb") as f:
                if f.read(4) != b"GGUF":
                    raise ValueError
            saved.write_text(path, encoding="utf-8")
        except (ValueError, OSError):
            messagebox.showerror("Model unavailable", "Choose a readable GGUF model.")
            return
        messagebox.showinfo("Model saved", "Your selection takes effect at the next service start.")

    if not saved.is_file():
        choose()
    model = Path(saved.read_text(encoding="utf-8")) if saved.is_file() else home / ".no-model"
    app = create_app(root=home / "runs", model_path=model)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/"
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host="127.0.0.1",
            port=port,
            proxy_headers=False,
            ws="none",
            access_log=False,
            log_config=None,
        )
    )
    worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]})
    worker.start()
    status = tk.StringVar(value="starting local service")
    tk.Label(win, bg="black", fg="white", text="/// adv-detection").pack(anchor="w")
    tk.Label(win, bg="black", fg="#bbbbbb", textvariable=status).pack(anchor="w", pady=15)
    launch = tk.Button(
        win, text="[ open local workspace ]", command=lambda: webbrowser.open(url), state="disabled"
    )
    launch.pack(fill="x")
    tk.Button(win, text="[ choose model for next start ]", command=choose).pack(fill="x", pady=8)

    def stop():
        status.set("closing service")
        launch.config(state="disabled")
        server.should_exit = True
        if worker.is_alive():
            win.after(100, stop)
        else:
            win.destroy()

    def ready():
        if server.should_exit:
            return
        if not worker.is_alive():
            status.set("local service stopped")
            launch.config(state="disabled")
        elif not server.started:
            win.after(150, ready)
        else:
            if launch["state"] == "disabled":
                status.set(url + " / " + ("model selected" if model.is_file() else "no model"))
                launch.config(state="normal")
                webbrowser.open(url)
            win.after(1000, ready)

    win.protocol("WM_DELETE_WINDOW", stop)
    win.after(150, ready)
    win.mainloop()


if __name__ == "__main__":
    if "--check" in sys.argv:
        check()
    else:
        main()
