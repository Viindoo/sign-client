import os
import tempfile
import unittest
from unittest import mock

from app import origins, utils


class OriginsTest(unittest.TestCase):
    def setUp(self):
        data_dir = tempfile.TemporaryDirectory()
        self.addCleanup(data_dir.cleanup)
        patcher = mock.patch.object(utils, 'data_dir_path', data_dir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_website_is_unknown_until_the_user_allows_it(self):
        self.assertFalse(origins.is_allowed('https://odoo.example.com'))
        origins.allow('https://odoo.example.com')
        self.assertTrue(origins.is_allowed('https://odoo.example.com'))
        self.assertFalse(origins.is_allowed('https://other.example.com'))

    def test_the_same_website_written_differently_is_one_website(self):
        origins.allow('https://Odoo.Example.com/')
        self.assertTrue(origins.is_allowed('https://odoo.example.com'))
        self.assertEqual(origins.allowed(), ['https://odoo.example.com'])

    def test_a_port_or_a_scheme_makes_another_website(self):
        origins.allow('https://odoo.example.com')
        self.assertFalse(origins.is_allowed('http://odoo.example.com'))
        self.assertFalse(origins.is_allowed('https://odoo.example.com:8443'))

    def test_only_web_addresses_can_be_allowed(self):
        for origin in ('null', '', None, 'file://', 'https://a.example.com/path', 'javascript:alert(1)'):
            origins.allow(origin)
            origins.request_access(origin)
        self.assertEqual(origins.allowed(), [])
        self.assertEqual(origins.pending(), [])

    def test_a_website_asking_twice_waits_once(self):
        origins.request_access('https://odoo.example.com')
        origins.request_access('https://odoo.example.com')
        self.assertEqual(origins.pending(), ['https://odoo.example.com'])

    def test_an_allowed_website_does_not_wait_again(self):
        origins.allow('https://odoo.example.com')
        origins.request_access('https://odoo.example.com')
        self.assertEqual(origins.pending(), [])

    def test_answering_yes_allows_the_website(self):
        origins.request_access('https://yes.example.com')
        origins.review_pending(lambda origin: True)
        self.assertEqual(origins.allowed(), ['https://yes.example.com'])
        self.assertEqual(origins.pending(), [])

    def test_answering_no_does_not_allow_the_website(self):
        origins.request_access('https://no.example.com')
        origins.review_pending(lambda origin: False)
        self.assertEqual(origins.allowed(), [])
        self.assertEqual(origins.pending(), [])

    def test_only_one_website_waits_for_an_answer_at_a_time(self):
        self.assertEqual(origins.request_access('https://first.example.com'), origins.QUEUED)
        self.assertEqual(origins.request_access('https://second.example.com'), origins.BUSY)
        self.assertEqual(origins.pending(), ['https://first.example.com'])

    def test_the_next_website_can_ask_once_the_user_answered(self):
        origins.request_access('https://first.example.com')
        origins.review_pending(lambda origin: True)
        self.assertEqual(origins.request_access('https://second.example.com'), origins.QUEUED)

    def test_a_question_nobody_answered_expires(self):
        with mock.patch.object(origins, '_now', return_value=1000.0):
            origins.request_access('https://first.example.com')
        with mock.patch.object(origins, '_now', return_value=1000.0 + origins.PENDING_SECONDS + 1):
            self.assertEqual(origins.pending(), [])
            self.assertEqual(origins.request_access('https://second.example.com'), origins.QUEUED)

    def test_a_declined_website_is_not_asked_about_again_for_a_while(self):
        with mock.patch.object(origins, '_now', return_value=1000.0):
            origins.request_access('https://no.example.com')
            origins.review_pending(lambda origin: False)
            self.assertEqual(origins.request_access('https://no.example.com'), origins.DECLINED)
        self.assertEqual(origins.pending(), [])

    def test_a_declined_website_may_ask_again_after_the_cooldown(self):
        with mock.patch.object(origins, '_now', return_value=1000.0):
            origins.request_access('https://no.example.com')
            origins.review_pending(lambda origin: False)
        with mock.patch.object(origins, '_now', return_value=1000.0 + origins.DECLINED_SECONDS + 1):
            self.assertEqual(origins.request_access('https://no.example.com'), origins.QUEUED)

    def test_allowing_a_website_does_not_start_a_cooldown(self):
        origins.request_access('https://yes.example.com')
        origins.review_pending(lambda origin: True)
        origins.remove('https://yes.example.com')
        self.assertEqual(origins.request_access('https://yes.example.com'), origins.QUEUED)

    @unittest.skipUnless(os.name == 'posix', 'file permissions')
    def test_a_list_that_other_users_can_write_allows_nobody(self):
        origins.allow('https://odoo.example.com')
        os.chmod(origins._path(origins.ALLOWED_FILE), 0o666)
        self.assertFalse(origins.is_allowed('https://odoo.example.com'))

    @unittest.skipUnless(os.name == 'posix', 'file permissions')
    def test_a_folder_that_other_users_can_write_allows_nobody(self):
        origins.allow('https://odoo.example.com')
        os.chmod(utils.data_dir_path, 0o777)
        self.assertFalse(origins.is_allowed('https://odoo.example.com'))

    @unittest.skipUnless(os.name == 'posix', 'file permissions')
    def test_the_lists_are_written_for_the_owner_only(self):
        origins.allow('https://odoo.example.com')
        self.assertEqual(os.stat(origins._path(origins.ALLOWED_FILE)).st_mode & 0o077, 0)

    def test_no_temporary_file_is_left_behind(self):
        origins.allow('https://odoo.example.com')
        self.assertEqual([f for f in os.listdir(utils.data_dir_path) if f.endswith('.tmp')], [])

    def test_a_removed_website_is_not_allowed_any_more(self):
        origins.allow('https://odoo.example.com')
        origins.remove('https://odoo.example.com')
        self.assertFalse(origins.is_allowed('https://odoo.example.com'))

    def test_a_damaged_file_allows_nobody(self):
        origins.allow('https://odoo.example.com')
        with open(origins._path(origins.ALLOWED_FILE), 'w') as f:
            f.write('{broken')
        self.assertFalse(origins.is_allowed('https://odoo.example.com'))
