import os
import tempfile
import unittest
from unittest import mock

import requests
import version

from app import datafiles, update, utils


def _release(tag='v9.9.9', body='', name=None):
    response = mock.Mock()
    response.json.return_value = {
        'tag_name': tag, 'name': tag.lstrip('v') if name is None else name,
        'body': body, 'zipball_url': 'https://example.com/zip',
    }
    return response


class VersionTest(unittest.TestCase):
    def test_versions_are_compared_by_their_numbers_not_their_text(self):
        self.assertTrue(update.is_newer('0.10.0', '0.2.0'))
        self.assertFalse(update.is_newer('0.2.0', '0.10.0'))

    def test_the_same_version_is_not_newer(self):
        self.assertFalse(update.is_newer('0.2.1', '0.2.1'))
        self.assertFalse(update.is_newer('0.2', '0.2.0'))

    def test_a_longer_version_is_newer_than_its_start(self):
        self.assertTrue(update.is_newer('0.2.0.1', '0.2'))
        self.assertTrue(update.is_newer('1', '0.99.99'))

    def test_the_v_of_a_tag_is_ignored(self):
        self.assertTrue(update.is_newer('v0.3.0', '0.2.9'))

    def test_a_text_that_is_not_a_version_is_never_newer(self):
        for text in (None, '', 'latest', '0.3.0-beta', 'v', '0..1'):
            self.assertFalse(update.is_newer(text, '0.2.0'), text)
            self.assertFalse(update.is_newer('0.3.0', text), text)


class MarkerTest(unittest.TestCase):
    def test_the_marker_alone_on_a_line_makes_the_release_required(self):
        for notes in ('[required-update]', 'Fixes a security issue.\n\n[required-update]\n\n**Full Changelog**: x',
                      '[required-update]\r\nFixes', '  [Required Update]  ', '[REQUIRED_UPDATE]'):
            self.assertTrue(update.is_required(notes), notes)

    def test_notes_without_the_marker_do_not_require_anything(self):
        for notes in (None, '', '## What\'s Changed\n* [IMP] A required update is now offered by @x in #3'):
            self.assertFalse(update.is_required(notes), notes)

    def test_the_words_inside_a_sentence_are_not_the_marker(self):
        self.assertFalse(update.is_required('This is not a [required-update] for you'))
        self.assertFalse(update.is_required('required update'))


class CheckTest(unittest.TestCase):
    def setUp(self):
        data_dir = tempfile.TemporaryDirectory()
        self.addCleanup(data_dir.cleanup)
        for patcher in (mock.patch.object(utils, 'data_dir_path', data_dir.name),
                        mock.patch.object(version, '__version__', '0.2.0')):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.updater = update.Updater()

    def _check(self, **release):
        with mock.patch.object(update.requests, 'get', return_value=_release(**release)) as get:
            return self.updater.check(), get

    def test_a_release_with_a_higher_number_is_offered(self):
        (available, data), _ = self._check(tag='v0.10.0')
        self.assertTrue(available)
        self.assertEqual(data['version'], '0.10.0')
        self.assertFalse(data['required'])

    def test_the_installed_version_and_older_releases_are_not_offered(self):
        for tag in ('v0.2.0', 'v0.1.0'):
            (available, data), _ = self._check(tag=tag)
            self.assertEqual((available, data), (False, {}), tag)

    def test_the_title_of_the_release_is_used_when_the_tag_is_not_a_version(self):
        (available, data), _ = self._check(tag='release-3', name='0.3.0')
        self.assertEqual((available, data['version']), (True, '0.3.0'))

    def test_a_check_never_waits_for_ever(self):
        _, get = self._check(tag='v0.3.0')
        self.assertIsNotNone(get.call_args.kwargs.get('timeout'))

    def test_a_required_release_is_remembered_for_the_api_process(self):
        self._check(tag='v0.3.0', body='[required-update]')
        self.assertEqual(update.required_update(), '0.3.0')

    def test_a_release_that_is_not_required_is_never_remembered(self):
        self._check(tag='v0.3.0', body='Some new feature')
        self.assertIsNone(update.required_update())

    def test_the_requirement_ends_when_the_maintainers_remove_the_marker(self):
        self._check(tag='v0.3.0', body='[required-update]')
        self._check(tag='v0.3.1', body='Fix')
        self.assertIsNone(update.required_update())

    def test_the_requirement_ends_once_that_version_is_installed(self):
        self._check(tag='v0.3.0', body='[required-update]')
        with mock.patch.object(version, '__version__', '0.3.0'):
            self.assertIsNone(update.required_update())

    def test_an_unreachable_github_does_not_set_nor_clear_the_requirement(self):
        self._check(tag='v0.3.0', body='[required-update]')
        for failure in (requests.ConnectionError('offline'), requests.Timeout('slow')):
            with mock.patch.object(update.requests, 'get', side_effect=failure):
                with self.assertRaises(requests.RequestException):
                    self.updater.check()
            self.assertEqual(update.required_update(), '0.3.0')

    def test_a_rate_limited_github_is_an_error_to_retry_later_not_a_requirement(self):
        limited = mock.Mock()
        limited.raise_for_status.side_effect = requests.HTTPError('403 rate limit exceeded')
        with mock.patch.object(update.requests, 'get', return_value=limited):
            with self.assertRaises(requests.HTTPError):
                self.updater.check()
        self.assertIsNone(update.required_update())

    def test_an_answer_that_is_not_a_release_is_an_error_not_a_requirement(self):
        garbage = mock.Mock()
        garbage.json.return_value = {'message': 'Not Found'}
        with mock.patch.object(update.requests, 'get', return_value=garbage):
            with self.assertRaises(Exception):
                self.updater.check()
        self.assertIsNone(update.required_update())

    @unittest.skipUnless(os.name == 'posix', 'file modes')
    def test_a_requirement_written_by_other_users_is_ignored(self):
        datafiles.write(update.REQUIRED_FILE, {'version': '9.9.9'})
        os.chmod(datafiles.path(update.REQUIRED_FILE), 0o666)
        self.assertIsNone(update.required_update())

    def test_the_requirement_file_stays_private_to_the_user(self):
        self._check(tag='v0.3.0', body='[required-update]')
        if os.name == 'posix':
            self.assertEqual(os.stat(datafiles.path(update.REQUIRED_FILE)).st_mode & 0o077, 0)
