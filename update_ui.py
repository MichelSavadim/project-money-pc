"""Tkinter controls for checking and accepting a GitHub release."""
import json
import os
import sqlite3
import subprocess
import sys
import tkinter as tk
import webbrowser
from pathlib import Path
from queue import Empty, SimpleQueue
from threading import Thread
from tkinter import messagebox, ttk

from updater import (
    REPOSITORY_URL, data_directory, download_windows_installer, install_release,
    latest_release, parse_version, read_version, version_text, windows_notes_path,
)

CHECK_INTERVAL_MS = 60 * 60 * 1000


class ReleaseControls:
    def __init__(self, root, sidebar, ledger):
        self.root = root
        self.ledger = ledger
        self.directory = Path(__file__).resolve().parent
        self.frozen = getattr(sys, "frozen", False)
        self.version = read_version(self.directory)
        self.results = SimpleQueue()
        self.task = None
        self.manual = False
        self.offer = None

        panel = ttk.Frame(sidebar, style="Paper.TFrame", padding=(12, 10))
        panel.pack(side="bottom", fill="x")
        ttk.Label(panel, text=f"Versão {version_text(self.version)}", style="Paper.TLabel").pack(
            anchor="w", pady=(0, 6)
        )
        self.check_button = ttk.Button(panel, text="Procurar atualizações", command=self.check)
        self.check_button.pack(fill="x", pady=(0, 6))
        ttk.Button(panel, text="Repositório no GitHub", command=lambda: webbrowser.open(REPOSITORY_URL)).pack(
            fill="x"
        )
        self.notes_timer = root.after(350, self._show_whats_new)
        self.check_timer = root.after(1500, self.background_check)
        self.poll_timer = None
        root.bind("<Destroy>", self._cancel_timers, add="+")

    def _cancel_timers(self, event):
        if event.widget is self.root:
            for timer in (self.notes_timer, self.check_timer, self.poll_timer):
                if timer:
                    self.root.after_cancel(timer)

    def background_check(self):
        self.check(manual=False)
        self.check_timer = self.root.after(CHECK_INTERVAL_MS, self.background_check)

    def check(self, manual=True):
        if self.offer:
            if manual:
                self.offer.lift()
            return
        if self.task == "check":
            self.manual = self.manual or manual
        elif self.task is None:
            self.manual = manual
            self.check_button.configure(text="Verificando…")
            self._start("check", lambda: latest_release(self.version))

    def _start(self, task, operation):
        self.task = task

        def worker():
            try:
                self.results.put((operation(), None))
            except Exception as error:
                self.results.put((None, error))

        Thread(target=worker, daemon=True).start()
        self.poll_timer = self.root.after(100, self._poll)

    def _poll(self):
        try:
            result, error = self.results.get_nowait()
        except Empty:
            self.poll_timer = self.root.after(100, self._poll)
            return
        task, self.task = self.task, None
        self.check_button.configure(text="Procurar atualizações", state="normal")
        if error is not None:
            if task == "install" or self.manual:
                messagebox.showerror("Atualizações", str(error), parent=self.root)
        elif task == "install":
            self._restart(result)
        elif result is None:
            if self.manual:
                messagebox.showinfo("Atualizações", "Você já está na versão atual.", parent=self.root)
        elif self.manual or self.ledger.setting("skipped_release") != version_text(result.version):
            self._show_offer(result)

    def _show_offer(self, release):
        dialog = tk.Toplevel(self.root)
        self.offer = dialog
        dialog.title("Atualização disponível")
        dialog.transient(self.root)
        dialog.resizable(False, False)
        frame = ttk.Frame(dialog, style="Paper.TFrame", padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"A versão {version_text(release.version)} está disponível",
                  style="Paper.TLabel", font=("Segoe UI", 14, "bold")).pack(anchor="w")
        ttk.Label(frame, text="Instale e reabra o aplicativo agora ou atualize quando preferir.",
                  style="Paper.TLabel", wraplength=400).pack(anchor="w", pady=(8, 12))
        ttk.Button(frame, text="Ver release no GitHub", command=lambda: webbrowser.open(release.url)).pack(
            anchor="w", pady=(0, 14)
        )
        actions = ttk.Frame(frame, style="Paper.TFrame")
        actions.pack(fill="x")

        def close():
            self.offer = None
            dialog.destroy()

        def skip():
            try:
                self.ledger.set_setting("skipped_release", version_text(release.version))
            except sqlite3.Error as error:
                messagebox.showerror("Atualizações", str(error), parent=dialog)
                return
            close()

        def accept():
            close()
            self.check_button.configure(text="Instalando…", state="disabled")
            install = download_windows_installer if self.frozen else install_release
            self._start("install", lambda: install(release, data_directory()))

        ttk.Button(actions, text="Agora não", command=close).pack(side="left")
        ttk.Button(actions, text="Pular esta versão", command=skip).pack(side="left", padx=8)
        ttk.Button(actions, text="Instalar agora", command=accept, style="Accent.TButton").pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda _: close())
        dialog.wait_visibility()
        dialog.grab_set()

    def _show_whats_new(self):
        version = version_text(self.version)
        seen_key = f"seen_release_notes_{version}"
        if self.ledger.setting(seen_key) == "1":
            return
        try:
            if self.frozen:
                receipt = windows_notes_path(data_directory(), self.version)
                payload = json.loads(receipt.read_text(encoding="utf-8"))
                tag, notes = payload["tag"], payload["notes"]
            else:
                notes = (self.directory / "UPDATE_NOTES.txt").read_text(encoding="utf-8")
                tag = (self.directory / "UPDATE_TAG").read_text(encoding="ascii").strip()
            if not isinstance(notes, str) or parse_version(tag) != self.version:
                return
        except (OSError, ValueError, TypeError, KeyError):
            return

        dialog = tk.Toplevel(self.root)
        self.offer = dialog
        dialog.title("O que há de novo")
        dialog.transient(self.root)
        frame = ttk.Frame(dialog, style="Paper.TFrame", padding=20)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text=f"O que há de novo na versão {version}", style="Paper.TLabel",
                  font=("Segoe UI", 14, "bold")).pack(anchor="w", pady=(0, 10))
        notes_frame = ttk.Frame(frame, style="Paper.TFrame")
        notes_frame.pack(fill="both", expand=True)
        style = ttk.Style(dialog)
        text = tk.Text(notes_frame, width=60, height=12, wrap="word", padx=10, pady=8,
                       background=style.lookup("Treeview", "background"),
                       foreground=style.lookup("Treeview", "foreground"),
                       font=("Segoe UI", 10), relief="flat")
        scroll = ttk.Scrollbar(notes_frame, command=text.yview)
        scroll.pack(side="right", fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.pack(side="left", fill="both", expand=True)
        text.insert("1.0", notes)
        text.configure(state="disabled")

        def close():
            self.offer = None
            dialog.destroy()

        actions = ttk.Frame(frame, style="Paper.TFrame")
        actions.pack(fill="x", pady=(12, 0))
        ttk.Button(actions, text="Ver release no GitHub",
                   command=lambda: webbrowser.open(f"{REPOSITORY_URL}/releases/tag/{tag}")).pack(side="left")
        ttk.Button(actions, text="Fechar", command=close, style="Accent.TButton").pack(side="right")
        dialog.protocol("WM_DELETE_WINDOW", close)
        dialog.bind("<Escape>", lambda _: close())
        dialog.wait_visibility()
        dialog.grab_set()
        try:
            self.ledger.set_setting(seen_key, "1")
        except sqlite3.Error as error:
            messagebox.showerror("Atualizações", str(error), parent=dialog)

    def _restart(self, update_path):
        try:
            if self.frozen:
                from ctypes import windll

                # The installer and the relaunched executable need clean runtime paths.
                set_dll_directory = windll.kernel32.SetDllDirectoryW
                set_dll_directory(None)
                try:
                    subprocess.Popen([
                        str(update_path), "/SILENT", "/NORESTART", "/RESTARTAPP=1",
                        f"/WAITPID={os.getpid()}", f"/DIR={Path(sys.executable).resolve().parent}",
                    ], cwd=update_path.parent, env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"})
                finally:
                    set_dll_directory(str(self.directory))
            else:
                subprocess.Popen([sys.executable, str(update_path / "app.py")], cwd=update_path,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except OSError:
            text = ("Não foi possível abrir o instalador. Tente pela página da release."
                    if self.frozen else "Atualização instalada. Reabra pelo atalho do Project Money.")
            messagebox.showerror("Atualizações", text, parent=self.root)
        else:
            self.root.destroy()
