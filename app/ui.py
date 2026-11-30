import queue
import threading
import time
import traceback
import logging
import tkinter as tk
from tkinter import messagebox

import version
from app import origins, update
from app.web_api import server_service

root = tk.Tk()
updater = update.Updater({'update_url': 'https://api.github.com/repos/Viindoo/sign-client/releases/latest'})
_logger = logging.getLogger(__name__)

UPDATE_CHECK_SECONDS = 12 * 60 * 60  # between two checks of the latest release
UPDATE_FIRST_CHECK_SECONDS = 3  # the first check, once the window is shown
UPDATE_RETRY_SECONDS = 30 * 60  # after a check that failed: offline, GitHub unreachable or rate limited
POLL_UPDATES_MS = 500


class ViinSignUI:
    def __init__(self, data=None):
        data = data or {}
        self._root = root
        self._reviewing = False
        # Tk is used by the main thread only: other threads leave what the window must do here
        self._events = queue.SimpleQueue()
        self._check_thread = None
        self._checking = False
        self._updating = False
        self._asking_update = False
        self._next_check = time.monotonic() + UPDATE_FIRST_CHECK_SECONDS
        self._update = None  # the data of the newer release, when there is one
        self._installed = None  # the version installed by this window, it runs after a restart
        self.window_width = data.get('window_width', 500)
        self.window_height = data.get('window_height', 400)
        self.min_width = data.get('min_width', self.window_width)
        self.min_height = data.get('min_width', self.window_height)

    def _render_window(self):
        screen_width = self._root.winfo_screenwidth()
        root.minsize(self.min_width, self.min_height)

        x = (screen_width // 2) - (self.window_width // 2)
        y = 100
        root.geometry(f"{self.window_width}x{self.window_height}+{x}+{y}")
        root.title(f"Viindoo Sign Client")

        # add the label to show version at bottom left
        version_text = f"Version: {version.__version__}"
        version_label = tk.Label(root, text=version_text, font=("Arial", 8), anchor="w")
        version_label.place(relx=0, rely=1, x=10, y=-10, anchor='sw')

        if server_service.is_started:
            text = "API is started"
        else:
            text = "API is stopped"
        label = tk.Label(root, text=text)
        label.pack(pady=20)

        def _toggle_api():
            if server_service.is_started:
                server_service.stop_api_service()
                btn_stop_start.config(text="Start")
                label.config(text="API is stopped")
            else:
                server_service.start_api_service()
                btn_stop_start.config(text="Stop")
                label.config(text="API is started")

        btn_stop_start = tk.Button(
            root, text="Stop" if server_service.is_started else "Start",
            command=_toggle_api
        )
        btn_stop_start.pack(pady=5)

        btn_check_for_update = tk.Button(text="Check for update", command=lambda: self._start_check(manual=True))
        btn_check_for_update.pack(pady=5)
        self._render_update_banner(after=btn_check_for_update)

        self._render_allowed_websites()
        self._poll_origins()
        self._poll_updates()

    def _render_allowed_websites(self):
        frame = tk.LabelFrame(self._root, text="Websites allowed to sign with this computer")
        frame.pack(fill='x', padx=15, pady=10)
        self._allowed_list = tk.Listbox(frame, height=4, exportselection=False)
        self._allowed_list.pack(side='left', fill='x', expand=True, padx=5, pady=5)

        def _remove_selected():
            for index in self._allowed_list.curselection():
                origins.remove(self._allowed_list.get(index))
            self._refresh_allowed_list()

        tk.Button(frame, text="Remove", command=_remove_selected).pack(side='right', padx=5)
        self._refresh_allowed_list()

    def _refresh_allowed_list(self):
        current = origins.allowed()
        if list(self._allowed_list.get(0, 'end')) != current:
            self._allowed_list.delete(0, 'end')
            for origin in current:
                self._allowed_list.insert('end', origin)

    def _ask_origin(self, origin):
        self._root.deiconify()
        self._root.lift()
        return messagebox.askyesno(
            "Viindoo Sign Client",
            f"This website asks to use the digital signatures of this computer:\n\n{origin}\n\n"
            "Allow it only if you opened it yourself and you trust it.",
            icon='warning', default='no',
        )

    def _poll_origins(self):
        """Ask about the websites that tried to sign, the API process leaves them in a file."""
        if not self._reviewing:  # the question below keeps the window loop running
            self._reviewing = True
            try:
                origins.review_pending(self._ask_origin)
                self._refresh_allowed_list()
            except Exception:
                _logger.exception('Cannot review the websites waiting for permission')
            finally:
                self._reviewing = False
        self._root.after(1000, self._poll_origins)

    def _render_update_banner(self, after):
        """What the window says about a newer release, with the button to install it."""
        self._banner_after = after
        self._banner = tk.Frame(self._root)
        self._banner_label = tk.Label(self._banner, wraplength=self.window_width - 40)
        self._banner_label.pack()
        self._banner_button = tk.Button(self._banner, text="Update now", command=self._update_now)
        self._banner_button.pack(pady=3)

    def _refresh_update_banner(self):
        required = update.required_update()
        if self._installed:
            text, color, button = f"Version {self._installed} is installed. Restart Viindoo Sign Client to use it.", 'black', False
        elif required or (self._update and self._update['required']):
            target = (self._update or {}).get('version') or required
            text = f"Update to version {target} is required: signing is paused until you install it."
            color, button = 'red', True
        elif self._update:
            text, color, button = f"Version {self._update['version']} is available.", 'black', True
        else:
            text, color, button = '', 'black', False
        if not text:
            self._banner.pack_forget()
            return
        self._banner_label.config(text=text, fg=color)
        if button:
            self._banner_button.pack(pady=3)
        else:
            self._banner_button.pack_forget()
        if not self._banner.winfo_manager():
            self._banner.pack(after=self._banner_after, pady=5)

    def _drain_events(self):
        while True:
            try:
                event = self._events.get_nowait()
            except queue.Empty:
                return
            try:
                event()
            except Exception:
                _logger.exception('Cannot show the result of a background task')

    def _poll_updates(self):
        """Check the latest release on start and every 12 hours, and show what the checks found."""
        self._drain_events()
        if not self._checking and not self._updating and time.monotonic() >= self._next_check:
            self._start_check()
        self._refresh_update_banner()
        self._root.after(POLL_UPDATES_MS, self._poll_updates)

    def _start_check(self, manual=False):
        if self._checking:
            return
        self._checking = True
        self._check_thread = threading.Thread(target=self._check_worker, args=(manual,), daemon=True)
        self._check_thread.start()

    def _check_worker(self, manual):
        """Runs in a thread: it waits for GitHub, so it must not touch the window."""
        try:
            available, data = updater.check()
        except Exception as error:
            self._events.put(lambda error=error: self._on_check_failed(error, manual))
        else:
            self._events.put(lambda: self._on_checked(available, data, manual))

    def _on_check_failed(self, error, manual):
        self._checking = False
        self._next_check = time.monotonic() + UPDATE_RETRY_SECONDS
        _logger.warning('Cannot check for a new version, retry later: %s', error)
        if manual:
            messagebox.showerror('error', str(error))

    def _on_checked(self, available, data, manual):
        self._checking = False
        self._next_check = time.monotonic() + UPDATE_CHECK_SECONDS
        self._update = data if available else None
        self._refresh_update_banner()
        if available:
            if data['version'] != self._installed:
                self._offer_update(data)
        elif manual:
            messagebox.showinfo('Information', 'You have installed the latest version')

    def _offer_update(self, data):
        """Ask to install the newer release. Postponing asks again at the next check."""
        if self._asking_update or self._updating:
            return
        self._asking_update = True
        try:
            self._root.deiconify()
            self._root.lift()
            message = f"Version {data['version']} is available. Update now?"
            if data['required']:
                message += "\n\nThis update is required: signing is paused until you install it."
            install = messagebox.askyesno("Viindoo Sign Client", message)
        finally:
            self._asking_update = False
        if install:
            self._update_with_progress_ui(data)

    def _update_now(self):
        if self._update:
            self._update_with_progress_ui(self._update)
        else:
            self._start_check(manual=True)  # the window was opened with a required update known and no release data yet

    def _update_with_progress_ui(self, updating_data):
        if self._updating:
            return
        self._updating = True
        progress_window = tk.Toplevel(self._root)
        progress_window.title("Updating...")
        progress_window.geometry("300x150")

        progress_label = tk.Label(progress_window, text="Updating... Please wait.")
        progress_label.pack(pady=10)

        def update_progress_message(message):
            # called by the update thread
            self._events.put(lambda: progress_label.config(text=message))

        def finish(failure):
            progress_window.destroy()
            self._updating = False
            if failure is not None:
                messagebox.showerror("Update", f"Update failed: {failure}")
            else:
                self._installed = updating_data['version']
                self._refresh_update_banner()
                messagebox.showinfo("Update", "The update has been completed. Please restart this app to finish.")

        def run_update():
            try:
                updater.update(updating_data, callback=update_progress_message)
            except Exception as error:
                _logger.error(traceback.format_exc())
                self._events.put(lambda error=error: finish(error))
            else:
                self._events.put(lambda: finish(None))

        threading.Thread(target=run_update).start()

    def start_ui(self, on_close=None):
        self._render_window()
        def close():
            if on_close:
                on_close()
            root.destroy()
        root.protocol('WM_DELETE_WINDOW', close)
        root.mainloop()
