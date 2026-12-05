import base64
import json
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer
from pathlib import Path
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import Request, build_opener, HTTPCookieProcessor

import server


class ApplicationApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.original_data_root = server.DATA_ROOT
        self.original_upload_root = server.UPLOAD_ROOT
        self.original_database = server.DATABASE
        root = Path(self.temp_dir.name)
        server.DATA_ROOT = root
        server.UPLOAD_ROOT = root / "uploads"
        server.DATABASE = root / "test.sqlite3"
        server.initialize_db()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.AppHandler)
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.httpd.server_port}"
        self.opener = build_opener(HTTPCookieProcessor(CookieJar()))
        status, _ = self.request_json("/api/auth/register", "POST", {
            "name": "Test Buyer",
            "email": "buyer@example.test",
            "password": "test-password-123",
            "role": "buyer",
        })
        self.assertEqual(status, 201)

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)
        server.DATA_ROOT = self.original_data_root
        server.UPLOAD_ROOT = self.original_upload_root
        server.DATABASE = self.original_database
        self.temp_dir.cleanup()

    def request_json(self, path, method="GET", payload=None):
        data = json.dumps(payload).encode() if payload is not None else None
        request = Request(self.base_url + path, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        try:
            with self.opener.open(request) as response:
                return response.status, json.loads(response.read())
        except HTTPError as error:
            return error.code, json.loads(error.read())

    def test_account_registration_login_and_session_protection(self):
        status, result = self.request_json("/api/auth/register", "POST", {
            "name": "Test Supplier",
            "email": "supplier@example.test",
            "password": "supplier-password",
            "role": "supplier",
        })
        self.assertEqual(status, 201)
        self.assertEqual(result["user"]["role"], "supplier")

        with server.connect_db() as db:
            account = db.execute("SELECT password_hash,password_salt FROM accounts WHERE email=?", ("supplier@example.test",)).fetchone()
        self.assertNotEqual(account["password_hash"], "supplier-password")
        self.assertNotEqual(account["password_hash"], account["password_salt"])

        status, duplicate = self.request_json("/api/auth/register", "POST", {
            "name": "Duplicate",
            "email": "SUPPLIER@example.test",
            "password": "supplier-password",
            "role": "buyer",
        })
        self.assertEqual(status, 409)
        self.assertIn("already exists", duplicate["error"])

        status, invalid_role = self.request_json("/api/auth/register", "POST", {
            "name": "Invalid",
            "email": "invalid@example.test",
            "password": "supplier-password",
            "role": "administrator",
        })
        self.assertEqual(status, 400)
        self.assertIn("buyer or supplier", invalid_role["error"])

    def test_unauthenticated_api_access_logout_and_relogin(self):
        anonymous = build_opener(HTTPCookieProcessor(CookieJar()))
        request = Request(self.base_url + "/api/dashboard")
        with self.assertRaises(HTTPError) as error:
            anonymous.open(request)
        self.assertEqual(error.exception.code, 401)

        status, _ = self.request_json("/api/auth/logout", "POST", {})
        self.assertEqual(status, 200)
        status, _ = self.request_json("/api/auth/session")
        self.assertEqual(status, 401)

        status, result = self.request_json("/api/auth/login", "POST", {
            "email": "BUYER@example.test",
            "password": "test-password-123",
        })
        self.assertEqual(status, 200)
        self.assertEqual(result["user"]["role"], "buyer")
        status, session = self.request_json("/api/auth/session")
        self.assertEqual(status, 200)
        self.assertEqual(session["user"]["email"], "buyer@example.test")

    def create_supplier(self):
        return self.request_json("/api/suppliers", "POST", {
            "name": "Test Materials Ltd",
            "category": "Industrial metals",
            "location": "Pune, India",
            "website": "testmaterials.example",
            "domain_age": 4,
        })

    def test_dashboard_returns_seeded_registry_and_relationship_signals(self):
        status, dashboard = self.request_json("/api/dashboard")
        self.assertEqual(status, 200)
        self.assertEqual(dashboard["metrics"]["suppliers"], 8)
        self.assertGreater(dashboard["metrics"]["transactions"], 0)
        self.assertGreater(dashboard["metrics"]["shared_identity_signals"], 0)
        self.assertIn("assessment", dashboard["suppliers"][0])

    def test_supplier_creation_and_assessment_snapshot(self):
        status, supplier = self.create_supplier()
        self.assertEqual(status, 201)
        self.assertEqual(supplier["name"], "Test Materials Ltd")
        status, result = self.request_json(f"/api/suppliers/{supplier['id']}/assess", "POST", {})
        self.assertEqual(status, 200)
        self.assertIn("trust_score", result["assessment"])
        self.assertEqual(set(result["assessment"]["model_scores"]), {
            "logistic_regression",
            "gaussian_naive_bayes",
            "k_nearest_neighbors",
        })
        self.assertIn("model_consensus", result["assessment"])
        self.assertIn("response", result["assessment"])
        status, detail = self.request_json(f"/api/suppliers/{supplier['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(len(detail["assessments"]), 1)

    def test_transaction_updates_supplier_history_and_assessment_inputs(self):
        status, supplier = self.create_supplier()
        self.assertEqual(status, 201)
        today = "2026-10-30"
        status, result = self.request_json("/api/transactions", "POST", {
            "supplier_id": supplier["id"],
            "purchase_order": "PO-TEST-1",
            "material": "Aluminum billets",
            "ordered_at": today,
            "due_at": today,
            "delivered_at": today,
            "quality": "accepted",
            "amount": 1250,
        })
        self.assertEqual(status, 201)
        self.assertEqual(result["transaction"]["purchase_order"], "PO-TEST-1")
        _, detail = self.request_json(f"/api/suppliers/{supplier['id']}")
        self.assertEqual(detail["orders"], 1)
        self.assertEqual(detail["on_time_rate"], 100)
        self.assertEqual(detail["transactions"][0]["quality"], "accepted")

    def test_document_metadata_and_local_file_download(self):
        _, supplier = self.create_supplier()
        document_bytes = b"%PDF-1.4\nDemo evidence\n%%EOF"
        status, result = self.request_json(f"/api/suppliers/{supplier['id']}/documents", "POST", {
            "document_type": "Quality certificate",
            "issuer": "Test Authority",
            "reference_number": "CERT-TEST-42",
            "expiry_date": "2027-10-30",
            "filename": "certificate.pdf",
            "file_base64": base64.b64encode(document_bytes).decode(),
        })
        self.assertEqual(status, 201)
        self.assertEqual(result["document"]["status"], "recorded")
        request = Request(self.base_url + f"/api/documents/{result['document']['id']}/download")
        with self.opener.open(request) as response:
            self.assertEqual(response.read(), document_bytes)

    def test_invalid_inputs_are_reported_and_bad_file_signatures_rejected(self):
        status, result = self.request_json("/api/suppliers", "POST", {
            "name": "Missing fields",
            "category": "Raw materials",
        })
        self.assertEqual(status, 400)
        self.assertIn("Location is required", result["error"])
        _, supplier = self.create_supplier()
        status, result = self.request_json(f"/api/suppliers/{supplier['id']}/documents", "POST", {
            "document_type": "Fake PDF",
            "filename": "not-a-pdf.pdf",
            "file_base64": base64.b64encode(b"not a PDF").decode(),
        })
        self.assertEqual(status, 400)
        self.assertIn("does not match", result["error"])


if __name__ == "__main__":
    unittest.main() 



