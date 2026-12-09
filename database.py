import os
import secrets
import sqlite3

from werkzeug.security import generate_password_hash


BASE_DIR = os.path.abspath(os.path.dirname(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "reusehub.db")

SAMPLE_ITEMS = (
    (
        "Calculus: Early Transcendentals",
        "A well-kept edition with a few highlighted examples. Great for first-year calculus.",
        "Books", 280, "Good", "Sale", None,
        "https://images.unsplash.com/photo-1544947950-fa07a98d237f?auto=format&fit=crop&w=1000&q=80",
        "Contact through ReUseHub",
    ),
    (
        "Scientific Calculator",
        "Reliable scientific calculator, all buttons work. Ideal for exams and lab work.",
        "Electronics", 0, "Like New", "Donation", None,
        "https://images.unsplash.com/photo-1587145820266-a5951ee6f620?auto=format&fit=crop&w=1000&q=80",
        "Contact through ReUseHub",
    ),
    (
        "White Lab Coat",
        "Clean, gently used lab coat. Size M. Looking to exchange for a size L coat.",
        "Lab Equipment", 0, "Good", "Exchange", "Lab coat, size L",
        "https://images.unsplash.com/photo-1584982751601-97dcc096659c?auto=format&fit=crop&w=1000&q=80",
        "Contact through ReUseHub",
    ),
    (
        "Canvas Backpack",
        "Sturdy everyday backpack with a padded laptop sleeve and plenty of life left.",
        "Accessories", 350, "Fair", "Sale", None,
        "https://images.unsplash.com/photo-1553062407-98eeb64c6a62?auto=format&fit=crop&w=1000&q=80",
        "Contact through ReUseHub",
    ),
)


def get_connection():
    connection = sqlite3.connect(DATABASE_PATH)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 5000")
    return connection


def ensure_column(connection, table, column, definition):
    columns = {
        row["name"] for row in connection.execute(f"PRAGMA table_info({table})")
    }
    if column not in columns:
        connection.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    with open(os.path.join(BASE_DIR, "schema.sql"), encoding="utf-8") as schema_file:
        schema = schema_file.read()

    connection = get_connection()
    try:
        connection.executescript(schema)
        ensure_column(connection, "users", "upi_id", "TEXT")
        ensure_column(connection, "requests", "handoff_token", "TEXT")
        ensure_column(connection, "requests", "payment_upi_id", "TEXT")
        ensure_column(connection, "transactions", "payment_method", "TEXT")
        ensure_column(
            connection,
            "transactions",
            "payment_status",
            "TEXT NOT NULL DEFAULT 'Not required'",
        )
        connection.execute(
            """CREATE UNIQUE INDEX IF NOT EXISTS idx_requests_handoff_token
               ON requests(handoff_token) WHERE handoff_token IS NOT NULL"""
        )
        accepted_requests = connection.execute(
            """SELECT requests.id, items.listing_type, items.price, users.upi_id
               FROM requests JOIN items ON items.id = requests.item_id
               JOIN users ON users.id = items.seller_id
               WHERE requests.status = 'Accepted' AND requests.handoff_token IS NULL"""
        ).fetchall()
        for accepted in accepted_requests:
            connection.execute(
                """UPDATE requests SET handoff_token = ?, payment_upi_id = ?
                   WHERE id = ?""",
                (
                    secrets.token_urlsafe(32),
                    accepted["upi_id"] if accepted["listing_type"] == "Sale" else None,
                    accepted["id"],
                ),
            )
        admin = connection.execute(
            "SELECT id FROM users WHERE email = ?", ("admin@reusehub.local",)
        ).fetchone()
        if admin is None:
            cursor = connection.execute(
                """INSERT INTO users (full_name, student_id, email, password_hash, role)
                   VALUES (?, ?, ?, ?, 'admin')""",
                (
                    "ReUseHub Admin",
                    "ADMIN-001",
                    "admin@reusehub.local",
                    generate_password_hash("ChangeMe123!"),
                ),
            )
            admin_id = cursor.lastrowid
        else:
            admin_id = admin["id"]

        item_count = connection.execute("SELECT COUNT(*) AS count FROM items").fetchone()["count"]
        if item_count == 0:
            connection.executemany(
                """INSERT INTO items
                   (seller_id, title, description, category, price, item_condition,
                    listing_type, exchange_preference, image_filename, contact)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(admin_id, *item) for item in SAMPLE_ITEMS],
            )
        connection.commit()
    finally:
        connection.close()
