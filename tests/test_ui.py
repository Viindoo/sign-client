import tempfile
import tkinter
import unittest
from unittest import mock

from app import origins, utils

try:
    from app import ui
except tkinter.TclError as e:  # no display on this machine
    ui = None
    NO_DISPLAY = str(e)

ODOO = 'https://odoo.example.com'


@unittest.skipIf(ui is None, 'no display')
class WindowTest(unittest.TestCase):
    def setUp(self):
        data_dir = tempfile.TemporaryDirectory()
        self.addCleanup(data_dir.cleanup)
        patcher = mock.patch.object(utils, 'data_dir_path', data_dir.name)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.window = ui.ViinSignUI()
        self.window._render_window()
        self.addCleanup(lambda: [self.window._root.after_cancel(job) for job in self.window._root.tk.call('after', 'info')])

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
