"""Finestrella dei programmi pronti all'uso: riapre la pagina e chiude l'app."""
from .system import MAC, open_browser


def build(url, busy, demo=False):
    import tkinter as tk
    from tkinter import messagebox

    root = tk.Tk()
    root.title("Garmin Backup" + (" (demo)" if demo else ""))
    root.resizable(False, False)
    box = tk.Frame(root, padx=24, pady=18)
    box.pack()
    tk.Label(box, text="Garmin Backup è aperto", font=("", 15, "bold")).pack(anchor="w")
    tk.Label(box, text=f"Si usa dal browser: {url}\nChiudi questa finestra quando hai finito.",
             justify="left").pack(anchor="w", pady=(6, 14))

    def leave():
        if busy() and not messagebox.askyesno("Garmin Backup", "C'è un'operazione in corso. Se esci si "
                                              "interrompe e potrai rilanciarla. Uscire?"):
            return
        root.destroy()

    row = tk.Frame(box)
    row.pack(anchor="w")
    tk.Button(row, text="Apri nel browser", command=lambda: open_browser(url)).pack(side="left")
    tk.Button(row, text="Esci", command=leave).pack(side="left", padx=(10, 0))
    root.protocol("WM_DELETE_WINDOW", leave)
    if MAC:
        root.createcommand("tk::mac::Quit", leave)
        root.createcommand("tk::mac::ReopenApplication", root.deiconify)
    return root
