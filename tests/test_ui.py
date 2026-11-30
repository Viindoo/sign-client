import tempfile
import threading
import time
import tkinter
import unittest
from unittest import mock

import requests

from app import datafiles, origins, update, utils

try:
    from app import ui
except tkinter.TclError as e:  # no display on this machine
    ui = None
    NO_DISPLAY = str(e)

ODOO = 'https://odoo.example.com'


class WindowCase(unittest.TestCase):
    def setUp(self):
        data_dir = tempfile.TemporaryDirectory()
        self.addCleanup(data_dir.cleanup)
        patcher = mock.patch.object(utils, 'data_dir_path', data_dir.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.updater = mock.Mock(spec=update.Updater)
        self.updater.check.return_value = (False, {})
        patcher = mock.patch.object(ui, 'updater', self.updater)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.window = ui.ViinSignUI()
        self.window._render_window()
        self.addCleanup(lambda: [self.window._root.after_cancel(job) for job in self.window._root.tk.call('after', 'info')])


@unittest.skipIf(ui is None, 'no display')
class WindowTest(WindowCase):
    def _shown(self):
        return list(self.window._allowed_list.get(0, 'end'))

    def test_the_user_is_asked_about_a_website_that_tried_to_sign(self):
        origins.request_access(ODOO)
        with mock.patch.object(ui.messagebox, 'askyesno', return_value=True) as ask:
            self.window._poll_origins()
        self.assertIn(ODOO, ask.call_args.args[1])
        self.assertEqual(ask.call_args.kwargs['default'], 'no')
        self.assertTrue(origins.is_allowed(ODOO))
        self.assertEqual(self._shown(), [ODOO])

    def test_answering_no_leaves_the_website_refused(self):
        origins.request_access(ODOO)
        with mock.patch.object(ui.messagebox, 'askyesno', return_value=False):
            self.window._poll_origins()
        self.assertFalse(origins.is_allowed(ODOO))
        self.assertEqual(origins.pending(), [])

    def test_nobody_is_asked_when_no_website_is_waiting(self):
        with mock.patch.object(ui.messagebox, 'askyesno') as ask:
            self.window._poll_origins()
        ask.assert_not_called()

    def test_the_user_removes_an_allowed_website_from_the_list(self):
        origins.allow(ODOO)
        self.window._refresh_allowed_list()
        self.window._allowed_list.selection_set(0)
        remove = [w for w in self.window._allowed_list.master.winfo_children() if isinstance(w, tkinter.Button)][0]
        remove.invoke()
        self.assertFalse(origins.is_allowed(ODOO))
        self.assertEqual(self._shown(), [])


def _release(number='9.9.9', required=False):
    return {'version': number, 'description': '', 'download_link': 'zip', 'required': required}


@unittest.skipIf(ui is None, 'no display')
class UpdateWindowTest(WindowCase):
    def _check(self, manual=False):
        """Run a check as the window does, and show its result."""
        self.window._start_check(manual)
        self.window._check_thread.join(10)
        self.window._drain_events()

    def _ask_update(self, answer=True):
        return mock.patch.object(ui.messagebox, 'askyesno', return_value=answer)

    def test_the_user_is_offered_a_newer_release(self):
        self.updater.check.return_value = (True, _release('0.10.0'))
        with self._ask_update(True) as ask, mock.patch.object(self.window, '_update_with_progress_ui') as install:
            self._check()
        self.assertEqual(ask.call_args.args[1], 'Version 0.10.0 is available. Update now?')
        install.assert_called_once_with(_release('0.10.0'))

    def test_postponing_asks_again_at_the_next_check_only(self):
        self.updater.check.return_value = (True, _release())
        with self._ask_update(False) as ask, mock.patch.object(self.window, '_update_with_progress_ui') as install:
            self._check()
            for i in range(5):
                self.window._poll_updates()
            self.assertEqual(ask.call_count, 1)
            self.window._next_check = 0  # the next check is due
            self.window._poll_updates()
            self.window._check_thread.join(10)
            self.window._drain_events()
        self.assertEqual(ask.call_count, 2)
        install.assert_not_called()

    def test_a_release_is_looked_for_when_the_window_starts(self):
        self.window._next_check = 0
        self.window._poll_updates()
        self.window._check_thread.join(10)
        self.updater.check.assert_called_once_with()

    def test_nobody_is_asked_when_the_client_is_up_to_date(self):
        with self._ask_update() as ask:
            self._check()
        ask.assert_not_called()

    def test_the_window_waits_twelve_hours_after_a_check(self):
        self._check()
        self.assertGreater(self.window._next_check - time.monotonic(), 11.9 * 3600)

    def test_the_release_is_looked_for_off_the_window_thread(self):
        threads = []
        self.updater.check.side_effect = lambda: threads.append(threading.current_thread()) or (False, {})
        self._check()
        self.assertEqual(len(threads), 1)
        self.assertIsNot(threads[0], threading.main_thread())

    def test_an_unreachable_github_is_logged_and_retried_sooner_without_a_dialog(self):
        self.updater.check.side_effect = requests.ConnectionError('offline')
        with mock.patch.object(ui.messagebox, 'showerror') as error, self._ask_update() as ask:
            self._check()
        error.assert_not_called()
        ask.assert_not_called()
        self.assertLess(self.window._next_check - time.monotonic(), 3600)

    def test_a_check_the_user_asks_for_tells_when_it_fails(self):
        self.updater.check.side_effect = requests.ConnectionError('offline')
        with mock.patch.object(ui.messagebox, 'showerror') as error:
            self._check(manual=True)
        self.assertIn('offline', error.call_args.args[1])

    def test_a_check_the_user_asks_for_tells_the_client_is_up_to_date(self):
        with mock.patch.object(ui.messagebox, 'showinfo') as info:
            self._check(manual=True)
        info.assert_called_once()

    def test_a_required_release_says_that_signing_is_paused_and_stays_in_the_window(self):
        self.updater.check.return_value = (True, _release('0.3.0', required=True))
        with self._ask_update(False) as ask:
            self._check()
        self.assertIn('required', ask.call_args.args[1])
        self.assertIn('Update to version 0.3.0 is required', self.window._banner_label.cget('text'))
        self.assertTrue(self.window._banner.winfo_manager())
        self.assertTrue(self.window._banner_button.winfo_manager())

    def test_a_release_that_is_not_required_is_shown_without_the_requirement(self):
        self.updater.check.return_value = (True, _release('0.3.0'))
        with self._ask_update(False):
            self._check()
        self.assertEqual(self.window._banner_label.cget('text'), 'Version 0.3.0 is available.')

    def test_the_window_shows_a_requirement_remembered_by_an_earlier_check(self):
        datafiles.write(update.REQUIRED_FILE, {'version': '9.9.9'})
        self.window._poll_updates()
        self.assertIn('Update to version 9.9.9 is required', self.window._banner_label.cget('text'))

    def test_the_progress_of_an_update_is_shown_by_the_window_thread(self):
        shown = []
        original = tkinter.Label.config

        def spy(label, *args, **kwargs):
            shown.append(threading.current_thread())
            if threading.current_thread() is threading.main_thread():  # Tk can crash when another thread uses it
                return original(label, *args, **kwargs)

        def install(data, callback):
            callback('Updating: 40%')

        self.updater.update.side_effect = install
        with mock.patch.object(tkinter.Label, 'config', spy), mock.patch.object(ui.messagebox, 'showinfo'):
            self.window._update_with_progress_ui(_release('0.3.0'))
            deadline = time.monotonic() + 10
            while self.window._updating and time.monotonic() < deadline:
                self.window._drain_events()
                time.sleep(0.01)
        self.assertFalse(self.window._updating)
        self.assertTrue(shown)
        self.assertEqual(set(shown), {threading.main_thread()})
        self.assertIn('Version 0.3.0 is installed', self.window._banner_label.cget('text'))

    def test_a_failed_update_is_reported_and_can_be_tried_again(self):
        self.updater.update.side_effect = OSError('disk full')
        with mock.patch.object(ui.messagebox, 'showerror') as error:
            self.window._update_with_progress_ui(_release('0.3.0'))
            deadline = time.monotonic() + 10
            while self.window._updating and time.monotonic() < deadline:
                self.window._drain_events()
                time.sleep(0.01)
        self.assertIn('disk full', error.call_args.args[1])
        self.assertFalse(self.window._updating)
