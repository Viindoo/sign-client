import json
import socket
import tempfile
import threading
import time
import unittest
from unittest import mock

import requests
import uvicorn
import version
from websockets.sync.client import connect

from app import datafiles, origins, update, utils
from app.web_api import server_service

ODOO = 'https://odoo.example.com'
# an action no machine can run: it answers with its own error, so it shows whether the request got through
PROBE = {'action': 'sign', 'cert_data': {'type': 'no_such_type'}}
PROBE_ANSWER = 'unknown type: no_such_type'


def _free_port():
    with socket.socket() as s:
        s.bind(('127.0.0.1', 0))
        return s.getsockname()[1]


class ApiTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = _free_port()
        cls.server = uvicorn.Server(uvicorn.Config(
            server_service.app, host='127.0.0.1', port=cls.port, log_config=None))
        cls.thread = threading.Thread(target=cls.server.run, daemon=True)
        cls.thread.start()
        deadline = time.time() + 30
        while not cls.server.started and time.time() < deadline:
            time.sleep(0.05)
        assert cls.server.started, 'the API did not start'

    @classmethod
    def tearDownClass(cls):
        cls.server.should_exit = True
        cls.thread.join(10)

    def setUp(self):
        data_dir = tempfile.TemporaryDirectory()
        self.addCleanup(data_dir.cleanup)
        patcher = mock.patch.object(utils, 'data_dir_path', data_dir.name)
        patcher.start()
        self.addCleanup(patcher.stop)

    def _ask(self, origin, request=PROBE):
        url = f'ws://127.0.0.1:{self.port}/ws/v1/1'
        with connect(url, origin=origin, open_timeout=10) as ws:
            ws.send(json.dumps(request))
            return json.loads(ws.recv(timeout=10))


class OriginGuardTest(ApiTestCase):
    def test_a_website_not_allowed_is_refused_and_nothing_runs(self):
        answer = self._ask(ODOO)
        self.assertEqual(answer, {'error': f'Allow {ODOO} in the Viindoo Sign Client window, then try again.'})

    def test_the_refused_website_waits_for_the_user_answer(self):
        self._ask(ODOO)
        self.assertEqual(origins.pending(), [ODOO])

    def test_the_website_works_once_the_user_allowed_it(self):
        self._ask(ODOO)
        origins.review_pending(lambda origin: True)
        self.assertEqual(self._ask(ODOO), {'error': PROBE_ANSWER})

    def test_the_website_stays_refused_when_the_user_answered_no(self):
        self._ask(ODOO)
        origins.review_pending(lambda origin: False)
        self.assertNotEqual(self._ask(ODOO), {'error': PROBE_ANSWER})

    def test_another_website_is_still_refused(self):
        origins.allow(ODOO)
        self.assertIn('Allow https://evil.example.org', self._ask('https://evil.example.org')['error'])

    def test_a_second_website_does_not_get_a_question_while_one_waits(self):
        self._ask(ODOO)
        answer = self._ask('https://evil.example.org')
        self.assertIn('asking about another website', answer['error'])
        self.assertEqual(origins.pending(), [ODOO])

    def test_a_website_the_user_declined_gets_no_new_question(self):
        self._ask(ODOO)
        origins.review_pending(lambda origin: False)
        answer = self._ask(ODOO)
        self.assertIn('declined', answer['error'])
        self.assertEqual(origins.pending(), [])

    def test_an_open_connection_stops_when_the_user_removes_the_website(self):
        origins.allow(ODOO)
        with connect(f'ws://127.0.0.1:{self.port}/ws/v1/1', origin=ODOO, open_timeout=10) as ws:
            ws.send(json.dumps(PROBE))
            self.assertEqual(json.loads(ws.recv(timeout=10)), {'error': PROBE_ANSWER})
            origins.remove(ODOO)
            ws.send(json.dumps(PROBE))
            self.assertIn('Allow', json.loads(ws.recv(timeout=10))['error'])

    def test_a_page_without_a_web_address_cannot_be_allowed(self):
        answer = self._ask('null')
        self.assertEqual(answer, {'error': 'Viindoo Sign Client cannot be used from this page.'})
        self.assertEqual(origins.pending(), [])

    def test_a_program_that_is_not_a_browser_is_served(self):
        self.assertEqual(self._ask(None), {'error': PROBE_ANSWER})

    def test_the_version_stays_readable_by_any_website(self):
        res = requests.get(f'http://127.0.0.1:{self.port}/version', headers={'Origin': 'https://evil.example.org'})
        self.assertEqual(res.json(), {'version': version.__version__})
        self.assertIn(res.headers['access-control-allow-origin'], ('*', 'https://evil.example.org'))


class RequiredUpdateGuardTest(ApiTestCase):
    """The window leaves a required update in data_dir: the API refuses to sign until it is installed."""
    REFUSAL = 'Update Viindoo Sign Client to 9.9.9: open its window and click Update.'

    def setUp(self):
        super().setUp()
        origins.allow(ODOO)

    def _require(self, number='9.9.9'):
        datafiles.write(update.REQUIRED_FILE, {'version': number})

    def test_signing_is_refused_while_a_required_update_is_pending(self):
        self._require()
        self.assertEqual(self._ask(ODOO), {'error': self.REFUSAL})

    def test_the_certificates_are_not_listed_while_a_required_update_is_pending(self):
        self._require()
        for action in ('get_windows_certs', 'pkcs11_path_get_all_certs_and_token_info'):
            self.assertEqual(self._ask(ODOO, {'action': action}), {'error': self.REFUSAL}, action)

    def test_a_program_that_is_not_a_browser_is_refused_too(self):
        self._require()
        self.assertEqual(self._ask(None), {'error': self.REFUSAL})

    def test_an_open_connection_stops_when_the_requirement_appears(self):
        with connect(f'ws://127.0.0.1:{self.port}/ws/v1/1', origin=ODOO, open_timeout=10) as ws:
            ws.send(json.dumps(PROBE))
            self.assertEqual(json.loads(ws.recv(timeout=10)), {'error': PROBE_ANSWER})
            self._require()
            ws.send(json.dumps(PROBE))
            self.assertEqual(json.loads(ws.recv(timeout=10)), {'error': self.REFUSAL})

    def test_signing_works_again_once_the_required_version_is_installed(self):
        self._require()
        with mock.patch.object(version, '__version__', '9.9.9'):
            self.assertEqual(self._ask(ODOO), {'error': PROBE_ANSWER})

    def test_signing_works_when_nothing_is_required(self):
        self.assertEqual(self._ask(ODOO), {'error': PROBE_ANSWER})

    def _check_release(self, body='', **failure):
        release = mock.Mock()
        release.json.return_value = {'tag_name': 'v9.9.9', 'name': '9.9.9', 'body': body, 'zipball_url': 'z'}
        with mock.patch.object(update.requests, 'get', return_value=release, **failure):
            update.Updater().check()

    def test_a_required_release_found_by_a_check_refuses_signing(self):
        self._check_release('Security fix\n\n[required-update]')
        self.assertEqual(self._ask(ODOO), {'error': self.REFUSAL})

    def test_a_newer_release_that_is_not_required_never_refuses_signing(self):
        self._check_release('A new feature')
        self.assertEqual(self._ask(ODOO), {'error': PROBE_ANSWER})

    def test_signing_is_not_refused_when_github_cannot_be_reached(self):
        with mock.patch.object(update.requests, 'get', side_effect=requests.ConnectionError('offline')):
            with self.assertRaises(requests.ConnectionError):
                update.Updater().check()
        self.assertEqual(self._ask(ODOO), {'error': PROBE_ANSWER})
