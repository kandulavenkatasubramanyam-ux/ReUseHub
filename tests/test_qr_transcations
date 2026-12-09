import os
import sqlite3
import tempfile
import unittest

import database


_test_directory = tempfile.TemporaryDirectory()
_test_database_path = os.path.join(_test_directory.name, "test.db")
database.DATABASE_PATH = _test_database_path

import app as app_module


class QRTransactionTests(unittest.TestCase):
    def setUp(self):
        database.DATABASE_PATH = _test_database_path
        if os.path.exists(database.DATABASE_PATH):
            os.remove(database.DATABASE_PATH)
        database.init_db()
        app_module.app.config.update(TESTING=True, WTF_CSRF_ENABLED=False)
        connection = database.get_connection()
        self.seller_id = connection.execute(
            """INSERT INTO users (full_name, student_id, email, password_hash)
               VALUES (?, ?, ?, ?)""",
            ("Seller", "SELLER-1", "seller@example.test", "hash"),
        ).lastrowid
        self.buyer_id = connection.execute(
            """INSERT INTO users (full_name, student_id, email, password_hash)
               VALUES (?, ?, ?, ?)""",
            ("Buyer", "BUYER-1", "buyer@example.test", "hash"),
        ).lastrowid
        self.item_id = connection.execute(
            """INSERT INTO items
               (seller_id, title, description, category, price, item_condition, listing_type, contact)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (self.seller_id, "Test book", "Description", "Books", 42.5, "Good", "Sale", "Campus"),
        ).lastrowid
        self.request_id = connection.execute(
            "INSERT INTO requests (item_id, requester_id) VALUES (?, ?)",
            (self.item_id, self.buyer_id),
        ).lastrowid
        connection.commit()
        connection.close()
        self.client = app_module.app.test_client()

    def login_as(self, user_id):
        with self.client.session_transaction() as session:
            session["user_id"] = user_id

    def accept_with_upi(self):
        self.login_as(self.seller_id)
        self.client.post("/profile", data={"upi_id": "seller@upi"})
        response = self.client.post(f"/requests/{self.request_id}/accept")
        self.assertEqual(response.status_code, 302)
        connection = database.get_connection()
        row = connection.execute(
            """SELECT handoff_token, payment_upi_id FROM requests WHERE id = ?""",
            (self.request_id,),
        ).fetchone()
        connection.close()
        return row

    def test_sale_acceptance_requires_a_seller_upi_id(self):
        self.login_as(self.seller_id)
        response = self.client.post(f"/requests/{self.request_id}/accept")
        self.assertEqual(response.status_code, 302)
        connection = database.get_connection()
        item = connection.execute(
            "SELECT status FROM items WHERE id = ?", (self.item_id,)
        ).fetchone()
        request_row = connection.execute(
            "SELECT status FROM requests WHERE id = ?", (self.request_id,)
        ).fetchone()
        connection.close()
        self.assertEqual(item["status"], "Available")
        self.assertEqual(request_row["status"], "Pending")

    def test_buyer_can_view_payment_and_handoff_qrs(self):
        self.accept_with_upi()
        self.login_as(self.buyer_id)
        response = self.client.get("/requests")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"UPI payment QR", response.data)
        for endpoint in (
            f"/requests/{self.request_id}/payment-qr",
            f"/requests/{self.request_id}/handoff-qr",
        ):
            response = self.client.get(endpoint)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.mimetype, "image/svg+xml")
        self.login_as(self.seller_id)
        self.assertEqual(
            self.client.get(f"/requests/{self.request_id}/payment-qr").status_code,
            403,
        )

    def test_only_seller_can_confirm_handoff_after_confirming_payment(self):
        accepted = self.accept_with_upi()
        token = accepted["handoff_token"]
        self.login_as(self.buyer_id)
        self.assertEqual(self.client.get(f"/handoff/{token}").status_code, 403)
        self.login_as(self.seller_id)
        self.assertEqual(self.client.get(f"/handoff/{token}").status_code, 200)
        response = self.client.post(f"/handoff/{token}", data={})
        self.assertEqual(response.status_code, 302)
        connection = database.get_connection()
        self.assertEqual(
            connection.execute(
                "SELECT status FROM requests WHERE id = ?", (self.request_id,)
            ).fetchone()["status"],
            "Accepted",
        )
        connection.close()
        self.client.post(
            f"/handoff/{token}", data={"payment_confirmed": "yes"}
        )
        connection = database.get_connection()
        transaction = connection.execute(
            """SELECT payment_method, payment_status FROM transactions
               WHERE request_id = ?""",
            (self.request_id,),
        ).fetchone()
        connection.close()
        self.assertEqual(
            tuple(transaction), ("UPI QR", "Seller confirmed")
        )

    def test_startup_migrates_existing_accepted_requests(self):
        legacy_path = os.path.join(_test_directory.name, "legacy.db")
        schema_path = os.path.join(database.BASE_DIR, "schema.sql")
        with open(schema_path, encoding="utf-8") as schema_file:
            legacy_schema = schema_file.read()
        legacy_schema = legacy_schema.replace("    upi_id TEXT,\n", "")
        legacy_schema = legacy_schema.replace(
            "    handoff_token TEXT,\n    payment_upi_id TEXT,\n", ""
        )
        legacy_schema = legacy_schema.replace(
            "    payment_method TEXT CHECK (payment_method IS NULL OR payment_method = 'UPI QR'),\n"
            "    payment_status TEXT NOT NULL DEFAULT 'Not required'\n"
            "        CHECK (payment_status IN ('Not required', 'Seller confirmed')),\n",
            "",
        )
        connection = sqlite3.connect(legacy_path)
        connection.executescript(legacy_schema)
        seller_id = connection.execute(
            """INSERT INTO users (full_name, student_id, email, password_hash)
               VALUES ('Legacy seller', 'LS', 'legacy@example.test', 'hash')"""
        ).lastrowid
        buyer_id = connection.execute(
            """INSERT INTO users (full_name, student_id, email, password_hash)
               VALUES ('Legacy buyer', 'LB', 'buyer-legacy@example.test', 'hash')"""
        ).lastrowid
        item_id = connection.execute(
            """INSERT INTO items
               (seller_id, title, description, category, price, item_condition, listing_type, contact, status)
               VALUES (?, 'Legacy book', 'Description', 'Books', 10, 'Good', 'Sale', 'Campus', 'Reserved')""",
            (seller_id,),
        ).lastrowid
        request_id = connection.execute(
            """INSERT INTO requests (item_id, requester_id, status)
               VALUES (?, ?, 'Accepted')""",
            (item_id, buyer_id),
        ).lastrowid
        connection.commit()
        connection.close()
        database.DATABASE_PATH = legacy_path
        database.init_db()
        connection = database.get_connection()
        migrated = connection.execute(
            """SELECT handoff_token, payment_upi_id FROM requests WHERE id = ?""",
            (request_id,),
        ).fetchone()
        connection.close()
        self.assertTrue(migrated["handoff_token"])


if __name__ == "__main__":
    unittest.main()
