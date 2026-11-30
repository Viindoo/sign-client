"""End-to-end check of an installed client: start the API, sign a PDF over a real WebSocket as
a browser page would, and validate the signature in the signed PDF.

    python tests/e2e_sign.py pkcs11 --module <PKCS#11 library> --pin <PIN> --subject <certificate name>
    python tests/e2e_sign.py windows --subject <certificate name>

Run it with the Python of the client's .venv. It starts the API itself and stops it at the end.
"""
import argparse
import base64
import http.server
import json
import os
import subprocess
import sys
import threading
import time
from io import BytesIO

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import requests
from PIL import Image
from pyhanko.pdf_utils import generic
from pyhanko.pdf_utils.reader import PdfFileReader
from pyhanko.pdf_utils.writer import PdfFileWriter
from pyhanko.sign.validation import validate_pdf_signature
from pyhanko_certvalidator import ValidationContext
from websockets.sync.client import connect

from app import origins, utils

ORIGIN = 'https://odoo.example.com'
WS_URL = 'ws://localhost:8169/ws/v1/1'


def make_pdf():
    writer = PdfFileWriter()
    writer.insert_page(generic.DictionaryObject({
        generic.pdf_name('/Type'): generic.pdf_name('/Page'),
        generic.pdf_name('/MediaBox'): generic.ArrayObject([generic.NumberObject(v) for v in (0, 0, 595, 842)]),
        generic.pdf_name('/Resources'): generic.DictionaryObject(),
    }))
    out = BytesIO()
    writer.write(out)
    return out.getvalue()


def serve(pdf):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Type', 'application/pdf')
            self.end_headers()
            self.wfile.write(pdf)

        def log_message(self, *args):
            pass

    server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def ask(request):
    with connect(WS_URL, origin=ORIGIN, open_timeout=10, max_size=None) as ws:
        ws.send(json.dumps(request))
        return json.loads(ws.recv(timeout=120))


def start_api():
    process = subprocess.Popen(
        [sys.executable, '-c', 'from app.web_api import server_service as s; s.start_api_service(new_process=False)'],
        cwd=ROOT)
    deadline = time.time() + 60
    while time.time() < deadline:
        try:
            if requests.get('http://localhost:8169/version', timeout=2).status_code == 200:
                return process
        except requests.RequestException:
            time.sleep(0.5)
    process.kill()
    raise SystemExit('The API did not start')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['pkcs11', 'windows'])
    parser.add_argument('--module')
    parser.add_argument('--pin', default='')
    parser.add_argument('--subject', required=True)
    args = parser.parse_args()
    print('Python', sys.version)

    for name in (origins.ALLOWED_FILE, origins.PENDING_FILE, origins.DECLINED_FILE):
        if os.path.exists(origins._path(name)):
            os.remove(origins._path(name))

    pdf_server = serve(make_pdf())
    api = start_api()
    try:
        if args.mode == 'pkcs11':
            list_request = {'action': 'pkcs11_path_get_all_certs_and_token_info', 'path': args.module}
        else:
            list_request = {'action': 'get_windows_certs'}

        # 1. a website that was not allowed is told so, and nothing runs
        refused = ask(list_request)
        assert refused == {'error': f'Allow {ORIGIN} in the Viindoo Sign Client window, then try again.'}, refused
        assert origins.pending() == [ORIGIN], origins.pending()

        # 2. the user answers yes in the window
        origins.review_pending(lambda origin: True)

        # 3. the same website now lists the certificates and signs
        listed = ask(list_request)
        certs = listed['certs']
        cert = next(c for c in certs if c['name'] == args.subject)
        print('Certificate:', cert['name'], cert['serial_number'])
        cert_data = {'type': 'windows_cert' if args.mode == 'windows' else 'pkcs11_cert', 'serial_number': cert['serial_number']}
        if args.mode == 'pkcs11':
            cert_data.update(pkcs11_path=args.module, pin_code=args.pin)

        image = BytesIO()
        Image.new('RGB', (60, 30), 'navy').save(image, 'PNG')
        y_low, y_high = (50, 100)
        if os.name == 'nt':
            y_low, y_high = y_high, y_low  # the client swaps them on Windows
        signed = ask({
            'action': 'sign',
            'cert_data': cert_data,
            'file_url': f'http://127.0.0.1:{pdf_server.server_address[1]}/doc.pdf',
            'signature_field_name': None,
            'signature_image': base64.b64encode(image.getvalue()).decode(),
            'signature_coords': {'x1': 50, 'y1': y_low, 'x2': 200, 'y2': y_high},
            'on_page': 1,
            'has_border': True,
        })
        assert signed.get('action') == 'sign_done', signed

        # 4. the signature in the PDF is valid
        reader = PdfFileReader(BytesIO(base64.b64decode(signed['pdf_data'])))
        signatures = reader.embedded_signatures
        assert len(signatures) == 1, signatures
        signer_cert = signatures[0].signer_cert
        status = validate_pdf_signature(signatures[0], ValidationContext(trust_roots=[signer_cert]))
        assert status.intact and status.valid, status.pretty_print_details()
        assert status.coverage.name == 'ENTIRE_FILE', status.coverage
        assert signer_cert.subject.native['common_name'] == args.subject
        print('Signature valid, signed by', signer_cert.subject.native['common_name'])
    finally:
        api.kill()
        pdf_server.shutdown()
    print('E2E OK')


if __name__ == '__main__':
    main()
