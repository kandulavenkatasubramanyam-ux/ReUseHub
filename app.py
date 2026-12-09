import math
import os
import re
import secrets
import sqlite3
import uuid
from io import BytesIO
from datetime import datetime
from urllib.parse import urlencode

from flask import (
    Flask, Response, abort, flash, g, jsonify, redirect, render_template, request,
    send_from_directory, session, url_for,
)
from flask_wtf.csrf import CSRFProtect
from qrcode.image.svg import SvgPathImage
import qrcode
from werkzeug.security import check_password_hash, generate_password_hash
from werkzeug.utils import secure_filename

from database import BASE_DIR, get_connection, init_db


app = Flask(__name__)
app.config.update(
    SECRET_KEY=os.environ.get("REUSEHUB_SECRET_KEY", "dev-only-change-this-secret"),
    PUBLIC_BASE_URL=os.environ.get("REUSEHUB_PUBLIC_URL", "").rstrip("/"),
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    UPLOAD_FOLDER=os.path.join(BASE_DIR, "uploads"),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
)
csrf = CSRFProtect(app)

CATEGORIES = [
    "Books", "Electronics", "Stationery", "Lab Equipment",
    "Clothing", "Accessories", "Other",
]
CONDITIONS = ["Like New", "Good", "Fair"]
LISTING_TYPES = ["Sale", "Donation", "Exchange"]
ALLOWED_IMAGE_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "webp"}

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
init_db()


def get_db():
    if "db" not in g:
        g.db = get_connection()
    return g.db


@app.teardown_appcontext
def close_db(_error=None):
    connection = g.pop("db", None)
    if connection is not None:
        connection.close()


@app.context_processor
def inject_nav_data():
    user = current_user()
    unread_count = 0
    if user:
        unread_count = get_db().execute(
            "SELECT COUNT(*) AS count FROM notifications WHERE user_id = ? AND is_read = 0",
            (user["id"],),
        ).fetchone()["count"]
    return {"current_user": user, "unread_count": unread_count}


def current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    return get_db().execute(
        "SELECT id, full_name, student_id, email, role FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()


def login_required(view):
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


def admin_required(view):
    from functools import wraps

    @wraps(view)
    def wrapped(*args, **kwargs):
        user = current_user()
        if user is None:
            flash("Please sign in with an administrator account.", "warning")
            return redirect(url_for("admin_login"))
        if user["role"] != "admin":
            abort(403)
        return view(*args, **kwargs)
    return wrapped


def notify(connection, user_id, message, url):
    connection.execute(
        "INSERT INTO notifications (user_id, message, url) VALUES (?, ?, ?)",
        (user_id, message, url),
    )


def qr_response(data):
    image = qrcode.make(data, image_factory=SvgPathImage, border=4)
    output = BytesIO()
    image.save(output)
    response = Response(output.getvalue(), mimetype="image/svg+xml")
    response.headers["Cache-Control"] = "private, no-store"
    return response


def public_url(endpoint, **values):
    base_url = app.config["PUBLIC_BASE_URL"] or request.url_root.rstrip("/")
    return f"{base_url}{url_for(endpoint, **values)}"


def item_image_url(item):
    filename = item["image_filename"]
    if filename and filename.startswith(("https://", "http://")):
        return filename
    if filename:
        return url_for("uploaded_file", filename=filename)
    return url_for("static", filename="images/item-placeholder.svg")


app.jinja_env.globals["item_image_url"] = item_image_url


def save_uploaded_image(file_storage):
    if not file_storage or not file_storage.filename:
        return None
    filename = secure_filename(file_storage.filename)
    if "." not in filename or filename.rsplit(".", 1)[1].lower() not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError("Choose a PNG, JPG, JPEG, GIF, or WEBP image.")
    extension = filename.rsplit(".", 1)[1].lower()
    header = file_storage.stream.read(12)
    file_storage.stream.seek(0)
    valid_signatures = {
        "png": header.startswith(b"\x89PNG\r\n\x1a\n"),
        "jpg": header.startswith(b"\xff\xd8\xff"),
        "jpeg": header.startswith(b"\xff\xd8\xff"),
        "gif": header.startswith((b"GIF87a", b"GIF89a")),
        "webp": header.startswith(b"RIFF") and header[8:12] == b"WEBP",
    }
    if not valid_signatures[extension]:
        raise ValueError("The uploaded file does not match its image type.")
    stored_name = f"{uuid.uuid4().hex}.{extension}"
    file_storage.save(os.path.join(app.config["UPLOAD_FOLDER"], stored_name))
    return stored_name


def validate_item_form(form):
    title = form.get("title", "").strip()
    description = form.get("description", "").strip()
    category = form.get("category", "")
    condition = form.get("item_condition", "")
    listing_type = form.get("listing_type", "")
    contact = form.get("contact", "").strip()
    exchange_preference = form.get("exchange_preference", "").strip()
    price_raw = form.get("price", "0").strip()
    errors = []
    if listing_type == "Sale":
        try:
            price = float(price_raw)
            if not math.isfinite(price) or price < 0:
                raise ValueError
        except ValueError:
            price = 0
            errors.append("Enter a valid non-negative price.")
    else:
        price = 0
    if not title or len(title) > 100:
        errors.append("Item name is required and must be 100 characters or fewer.")
    if not description or len(description) > 2000:
        errors.append("Description is required and must be 2,000 characters or fewer.")
    if category not in CATEGORIES:
        errors.append("Choose a valid category.")
    if condition not in CONDITIONS:
        errors.append("Choose a valid condition.")
    if listing_type not in LISTING_TYPES:
        errors.append("Choose a valid listing type.")
    if not contact or len(contact) > 160:
        errors.append("Contact details are required and must be 160 characters or fewer.")
    if listing_type == "Exchange" and not exchange_preference:
        errors.append("Tell students what you would like to exchange for.")
    return {
        "title": title, "description": description, "category": category,
        "price": price, "item_condition": condition, "listing_type": listing_type,
        "exchange_preference": exchange_preference, "contact": contact,
    }, errors


def available_items():
    return get_db().execute(
        """SELECT items.*, users.full_name AS seller_name
           FROM items JOIN users ON users.id = items.seller_id
           WHERE items.status = 'Available' ORDER BY items.created_at DESC"""
    ).fetchall()


@app.route("/")
def index():
    db = get_db()
    stats = {
        "listed": db.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"],
        "reused": db.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"],
        "donations": db.execute(
            "SELECT COUNT(*) AS n FROM transactions WHERE transaction_type = 'Donation'"
        ).fetchone()["n"],
    }
    recent_items = db.execute(
        """SELECT items.*, users.full_name AS seller_name FROM items
           JOIN users ON users.id = items.seller_id
           WHERE items.status = 'Available' ORDER BY items.created_at DESC LIMIT 4"""
    ).fetchall()
    return render_template("index.html", stats=stats, recent_items=recent_items)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("full_name", "").strip()
        student_id = request.form.get("student_id", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        errors = []
        if len(name) < 2 or len(name) > 100:
            errors.append("Enter your full name (2–100 characters).")
        if len(student_id) < 2 or len(student_id) > 40:
            errors.append("Enter a valid student ID.")
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            errors.append("Enter a valid email address.")
        if len(password) < 8:
            errors.append("Password must contain at least 8 characters.")
        if password != confirm:
            errors.append("Passwords do not match.")
        if not errors:
            try:
                cursor = get_db().execute(
                    """INSERT INTO users (full_name, student_id, email, password_hash)
                       VALUES (?, ?, ?, ?)""",
                    (name, student_id, email, generate_password_hash(password)),
                )
                get_db().commit()
                session.clear()
                session["user_id"] = cursor.lastrowid
                flash("Welcome to ReUseHub! Your account is ready.", "success")
                return redirect(url_for("dashboard"))
            except sqlite3.IntegrityError:
                errors.append("That email address or student ID is already registered.")
        for error in errors:
            flash(error, "danger")
    return render_template("register.html")


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    user_id = current_user()["id"]
    if request.method == "POST":
        upi_id = request.form.get("upi_id", "").strip()
        errors = []
        if upi_id and (
            len(upi_id) > 100
            or not re.fullmatch(
                r"[A-Za-z0-9][A-Za-z0-9._-]{1,63}@[A-Za-z0-9][A-Za-z0-9.-]{1,31}",
                upi_id,
            )
        ):
            errors.append("Enter a valid UPI ID, such as name@bank.")
        if not errors:
            db.execute("UPDATE users SET upi_id = ? WHERE id = ?", (upi_id or None, user_id))
            db.commit()
            flash("Your payment details have been updated.", "success")
            return redirect(url_for("profile"))
        for error in errors:
            flash(error, "danger")
    user = db.execute(
        "SELECT full_name, email, student_id, upi_id FROM users WHERE id = ?",
        (user_id,),
    ).fetchone()
    return render_template("profile.html", profile=user)


def authenticate(redirect_endpoint):
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")
    user = get_db().execute(
        "SELECT * FROM users WHERE email = ?", (email,)
    ).fetchone()
    if user is None or not check_password_hash(user["password_hash"], password):
        flash("Email or password is incorrect.", "danger")
        return None
    if redirect_endpoint == "admin_dashboard" and user["role"] != "admin":
        flash("This account does not have administrator access.", "danger")
        return None
    session.clear()
    session["user_id"] = user["id"]
    return redirect(url_for(redirect_endpoint))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        destination = authenticate("dashboard")
        if destination:
            next_url = request.args.get("next", "")
            if next_url.startswith("/") and not next_url.startswith("//"):
                return redirect(next_url)
            flash("You are signed in.", "success")
            return destination
    return render_template("login.html")


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if request.method == "POST":
        destination = authenticate("admin_dashboard")
        if destination:
            flash("Administrator signed in.", "success")
            return destination
    return render_template("admin_login.html")


@app.route("/logout", methods=["POST"])
def logout():
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("index"))


@app.route("/dashboard")
@login_required
def dashboard():
    user = current_user()
    db = get_db()
    stats = {
        "available": db.execute(
            "SELECT COUNT(*) AS n FROM items WHERE status = 'Available'"
        ).fetchone()["n"],
        "listings": db.execute(
            "SELECT COUNT(*) AS n FROM items WHERE seller_id = ?", (user["id"],)
        ).fetchone()["n"],
        "requests": db.execute(
            """SELECT COUNT(*) AS n FROM requests
               WHERE requester_id = ? AND status = 'Pending'""", (user["id"],)
        ).fetchone()["n"],
        "completed": db.execute(
            """SELECT COUNT(*) AS n FROM transactions
               WHERE seller_id = ? OR buyer_id = ?""", (user["id"], user["id"])
        ).fetchone()["n"],
    }
    recent_items = db.execute(
        """SELECT items.*, users.full_name AS seller_name FROM items
           JOIN users ON users.id = items.seller_id
           WHERE items.status = 'Available' ORDER BY items.created_at DESC LIMIT 3"""
    ).fetchall()
    recently_viewed = db.execute(
        """SELECT items.*, users.full_name AS seller_name FROM recently_viewed
           JOIN items ON items.id = recently_viewed.item_id
           JOIN users ON users.id = items.seller_id
           WHERE recently_viewed.user_id = ? ORDER BY recently_viewed.viewed_at DESC LIMIT 4""",
        (user["id"],),
    ).fetchall()
    activity = db.execute(
        """SELECT notifications.* FROM notifications
           WHERE user_id = ? ORDER BY created_at DESC LIMIT 5""", (user["id"],)
    ).fetchall()
    return render_template(
        "dashboard.html", stats=stats, recent_items=recent_items,
        recently_viewed=recently_viewed, activity=activity
    )


@app.route("/items")
def browse():
    db = get_db()
    search = request.args.get("q", "").strip()[:100]
    category = request.args.get("category", "")
    condition = request.args.get("condition", "")
    listing_type = request.args.get("type", "")
    sort = request.args.get("sort", "newest")
    sql = """SELECT items.*, users.full_name AS seller_name FROM items
             JOIN users ON users.id = items.seller_id WHERE items.status = 'Available'"""
    params = []
    if search:
        sql += " AND (items.title LIKE ? OR items.description LIKE ?)"
        params.extend([f"%{search}%", f"%{search}%"])
    if category in CATEGORIES:
        sql += " AND items.category = ?"
        params.append(category)
    if condition in CONDITIONS:
        sql += " AND items.item_condition = ?"
        params.append(condition)
    if listing_type in LISTING_TYPES:
        sql += " AND items.listing_type = ?"
        params.append(listing_type)
    ordering = {
        "newest": "items.created_at DESC",
        "price_low": "items.price ASC, items.created_at DESC",
        "price_high": "items.price DESC, items.created_at DESC",
    }.get(sort, "items.created_at DESC")
    items = db.execute(sql + f" ORDER BY {ordering}", params).fetchall()

    suggestions = []
    if search:
        terms = [term.lower() for term in re.findall(r"[a-zA-Z0-9]+", search) if len(term) > 1]
        candidates = db.execute(
            """SELECT items.*, users.full_name AS seller_name FROM items
               JOIN users ON users.id = items.seller_id WHERE items.status = 'Available'"""
        ).fetchall()
        listed_ids = {item["id"] for item in items}
        ranked = []
        for item in candidates:
            if item["id"] in listed_ids:
                continue
            text = f'{item["title"]} {item["description"]} {item["category"]}'.lower()
            score = sum(2 if term in item["title"].lower() else 1 for term in terms if term in text)
            score += 1 if category and item["category"] == category else 0
            if score:
                ranked.append((score, item))
        suggestions = [item for _, item in sorted(ranked, key=lambda pair: pair[0], reverse=True)[:3]]

    return render_template(
        "browse.html", items=items, suggestions=suggestions, categories=CATEGORIES,
        conditions=CONDITIONS, listing_types=LISTING_TYPES, filters=request.args, sort=sort,
    )


@app.route("/items/<int:item_id>")
def item_details(item_id):
    db = get_db()
    item = db.execute(
        """SELECT items.*, users.full_name AS seller_name, users.email AS seller_email
           FROM items JOIN users ON users.id = items.seller_id WHERE items.id = ?""",
        (item_id,),
    ).fetchone()
    if item is None:
        abort(404)
    user = current_user()
    requested = None
    wishlisted = False
    if user:
        db.execute(
            """INSERT INTO recently_viewed (user_id, item_id, viewed_at)
               VALUES (?, ?, CURRENT_TIMESTAMP)
               ON CONFLICT(user_id, item_id) DO UPDATE SET viewed_at = CURRENT_TIMESTAMP""",
            (user["id"], item_id),
        )
        db.commit()
        requested = db.execute(
            """SELECT status FROM requests WHERE item_id = ? AND requester_id = ?
               ORDER BY created_at DESC LIMIT 1""", (item_id, user["id"])
        ).fetchone()
        wishlisted = db.execute(
            "SELECT 1 FROM wishlist WHERE user_id = ? AND item_id = ?",
            (user["id"], item_id),
        ).fetchone() is not None
    return render_template(
        "item_details.html", item=item, requested=requested, wishlisted=wishlisted
    )


@app.route("/items/<int:item_id>/request", methods=["POST"])
@login_required
def request_item(item_id):
    user = current_user()
    db = get_db()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if item["seller_id"] == user["id"]:
        flash("You cannot request your own listing.", "warning")
        return redirect(url_for("item_details", item_id=item_id))
    if item["status"] != "Available":
        flash("This item is no longer available for requests.", "warning")
        return redirect(url_for("item_details", item_id=item_id))
    duplicate = db.execute(
        """SELECT id FROM requests WHERE item_id = ? AND requester_id = ?
           AND status IN ('Pending', 'Accepted')""", (item_id, user["id"])
    ).fetchone()
    if duplicate:
        flash("You already have an active request for this item.", "info")
        return redirect(url_for("item_details", item_id=item_id))
    message = request.form.get("message", "").strip()[:500]
    db.execute(
        "INSERT INTO requests (item_id, requester_id, message) VALUES (?, ?, ?)",
        (item_id, user["id"], message),
    )
    notify(db, item["seller_id"], f'{user["full_name"]} requested "{item["title"]}".',
           url_for("requests_page"))
    db.commit()
    flash("Your request has been sent to the student.", "success")
    return redirect(url_for("requests_page"))


@app.route("/items/new", methods=["GET", "POST"])
@login_required
def add_item():
    if request.method == "POST":
        values, errors = validate_item_form(request.form)
        if not errors:
            try:
                filename = save_uploaded_image(request.files.get("image"))
            except ValueError as error:
                errors.append(str(error))
                filename = None
            if not errors:
                db = get_db()
                db.execute(
                    """INSERT INTO items
                       (seller_id, title, description, category, price, item_condition,
                        listing_type, exchange_preference, image_filename, contact)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        current_user()["id"], values["title"], values["description"],
                        values["category"], values["price"], values["item_condition"],
                        values["listing_type"], values["exchange_preference"], filename,
                        values["contact"],
                    ),
                )
                db.commit()
                flash("Your item is now listed.", "success")
                return redirect(url_for("my_listings"))
        for error in errors:
            flash(error, "danger")
    return render_template("add_item.html", categories=CATEGORIES, conditions=CONDITIONS)


@app.route("/items/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(item_id):
    db = get_db()
    item = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if item["seller_id"] != current_user()["id"]:
        abort(403)
    if item["status"] != "Available":
        flash("Reserved or completed items can no longer be edited.", "warning")
        return redirect(url_for("my_listings"))
    if request.method == "POST":
        values, errors = validate_item_form(request.form)
        filename = item["image_filename"]
        if not errors and request.files.get("image") and request.files["image"].filename:
            try:
                filename = save_uploaded_image(request.files["image"])
            except ValueError as error:
                errors.append(str(error))
        if not errors:
            db.execute(
                """UPDATE items SET title = ?, description = ?, category = ?, price = ?,
                   item_condition = ?, listing_type = ?, exchange_preference = ?,
                   image_filename = ?, contact = ?, updated_at = CURRENT_TIMESTAMP
                   WHERE id = ? AND seller_id = ?""",
                (
                    values["title"], values["description"], values["category"],
                    values["price"], values["item_condition"], values["listing_type"],
                    values["exchange_preference"], filename, values["contact"],
                    item_id, current_user()["id"],
                ),
            )
            db.commit()
            flash("Your listing has been updated.", "success")
            return redirect(url_for("my_listings"))
        for error in errors:
            flash(error, "danger")
    return render_template(
        "edit_item.html", item=item, categories=CATEGORIES, conditions=CONDITIONS
    )


@app.route("/items/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(item_id):
    db = get_db()
    item = db.execute(
        "SELECT status FROM items WHERE id = ? AND seller_id = ?",
        (item_id, current_user()["id"]),
    ).fetchone()
    if item is None:
        abort(404)
    if item["status"] != "Available":
        flash("Reserved or completed listings cannot be deleted.", "warning")
        return redirect(url_for("my_listings"))
    cursor = db.execute("DELETE FROM items WHERE id = ?", (item_id,))
    db.commit()
    if cursor.rowcount == 0:
        abort(404)
    flash("Your listing was deleted.", "info")
    return redirect(url_for("my_listings"))


@app.route("/my-listings")
@login_required
def my_listings():
    items = get_db().execute(
        """SELECT * FROM items WHERE seller_id = ? ORDER BY created_at DESC""",
        (current_user()["id"],),
    ).fetchall()
    return render_template("my_listings.html", items=items)


@app.route("/requests")
@login_required
def requests_page():
    user_id = current_user()["id"]
    db = get_db()
    incoming = db.execute(
        """SELECT requests.*, items.title AS item_title, items.status AS item_status,
                  items.listing_type, users.full_name AS requester_name
           FROM requests JOIN items ON items.id = requests.item_id
           JOIN users ON users.id = requests.requester_id
           WHERE items.seller_id = ? ORDER BY requests.created_at DESC""", (user_id,)
    ).fetchall()
    outgoing = db.execute(
        """SELECT requests.*, items.title AS item_title, items.status AS item_status,
                  items.contact AS seller_contact, items.listing_type, items.price,
                  users.full_name AS seller_name,
                  COALESCE(requests.payment_upi_id, users.upi_id) AS seller_upi_id
           FROM requests JOIN items ON items.id = requests.item_id
           JOIN users ON users.id = items.seller_id
           WHERE requests.requester_id = ? ORDER BY requests.created_at DESC""", (user_id,)
    ).fetchall()
    return render_template("requests.html", incoming=incoming, outgoing=outgoing)


@app.route("/requests/<int:request_id>/<action>", methods=["POST"])
@login_required
def update_request(request_id, action):
    if action not in {"accept", "reject"}:
        abort(404)
    db = get_db()
    row = db.execute(
        """SELECT requests.*, items.seller_id, items.title, items.price,
                  items.status AS item_status
           FROM requests JOIN items ON items.id = requests.item_id WHERE requests.id = ?""",
        (request_id,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["seller_id"] != current_user()["id"]:
        abort(403)
    if row["status"] != "Pending":
        flash("This request has already been processed.", "info")
        return redirect(url_for("requests_page"))
    if action == "accept":
        seller = db.execute(
            """SELECT users.upi_id, items.listing_type FROM users
               JOIN items ON items.seller_id = users.id WHERE items.id = ?""",
            (row["item_id"],),
        ).fetchone()
        if seller["listing_type"] == "Sale" and row["price"] > 0 and not seller["upi_id"]:
            flash("Add your UPI ID in your profile before accepting a sale request.", "warning")
            return redirect(url_for("profile"))
        cursor = db.execute(
            "UPDATE items SET status = 'Reserved', updated_at = CURRENT_TIMESTAMP WHERE id = ? AND status = 'Available'",
            (row["item_id"],),
        )
        if cursor.rowcount != 1:
            db.rollback()
            flash("This item is no longer available to reserve.", "warning")
            return redirect(url_for("requests_page"))
        request_cursor = db.execute(
            """UPDATE requests SET status = 'Accepted', handoff_token = ?,
               payment_upi_id = ?, updated_at = CURRENT_TIMESTAMP
               WHERE id = ? AND status = 'Pending'""",
            (
                secrets.token_urlsafe(32),
                seller["upi_id"] if seller["listing_type"] == "Sale" and row["price"] > 0 else None,
                request_id,
            ),
        )
        if request_cursor.rowcount != 1:
            db.rollback()
            flash("This request has already been processed.", "info")
            return redirect(url_for("requests_page"))
        pending = db.execute(
            """SELECT id, requester_id FROM requests
               WHERE item_id = ? AND id != ? AND status = 'Pending'""",
            (row["item_id"], request_id),
        ).fetchall()
        for other in pending:
            db.execute(
                "UPDATE requests SET status = 'Rejected', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
                (other["id"],),
            )
            notify(db, other["requester_id"], f'"{row["title"]}" was reserved for another student.',
                   url_for("requests_page"))
        notify(db, row["requester_id"], f'Your request for "{row["title"]}" was accepted.',
               url_for("requests_page"))
        if seller["listing_type"] == "Sale" and row["price"] > 0:
            flash("Request accepted. The buyer can now pay by UPI and show their handoff QR.", "success")
        else:
            flash("Request accepted. Ask the buyer to show their handoff QR.", "success")
    else:
        db.execute(
            "UPDATE requests SET status = 'Rejected', updated_at = CURRENT_TIMESTAMP WHERE id = ?",
            (request_id,),
        )
        notify(db, row["requester_id"], f'Your request for "{row["title"]}" was declined.',
               url_for("requests_page"))
        flash("Request declined.", "info")
    db.commit()
    return redirect(url_for("requests_page"))


@app.route("/requests/<int:request_id>/payment-qr")
@login_required
def payment_qr(request_id):
    db = get_db()
    row = db.execute(
        """SELECT requests.requester_id, requests.status, items.listing_type, items.price,
                  users.full_name AS seller_name,
                  COALESCE(requests.payment_upi_id, users.upi_id) AS upi_id
           FROM requests JOIN items ON items.id = requests.item_id
           JOIN users ON users.id = items.seller_id WHERE requests.id = ?""",
        (request_id,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["requester_id"] != current_user()["id"]:
        abort(403)
    if (
        row["status"] != "Accepted"
        or row["listing_type"] != "Sale"
        or row["price"] <= 0
        or not row["upi_id"]
    ):
        abort(404)
    payment_uri = "upi://pay?" + urlencode({
        "pa": row["upi_id"],
        "pn": row["seller_name"],
        "am": f'{row["price"]:.2f}',
        "cu": "INR",
        "tn": f"ReUseHub request {request_id}",
    })
    return qr_response(payment_uri)


@app.route("/requests/<int:request_id>/handoff-qr")
@login_required
def handoff_qr(request_id):
    row = get_db().execute(
        "SELECT requester_id, status, handoff_token FROM requests WHERE id = ?",
        (request_id,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["requester_id"] != current_user()["id"]:
        abort(403)
    if row["status"] != "Accepted" or not row["handoff_token"]:
        abort(404)
    return qr_response(public_url("confirm_handoff", token=row["handoff_token"]))


@app.route("/handoff/<token>", methods=["GET", "POST"])
@login_required
def confirm_handoff(token):
    db = get_db()
    row = db.execute(
        """SELECT requests.id AS request_id, requests.requester_id, requests.status,
                  items.id AS item_id, items.title, items.seller_id, items.listing_type,
                  items.status AS item_status, items.price
           FROM requests JOIN items ON items.id = requests.item_id
           WHERE requests.handoff_token = ?""",
        (token,),
    ).fetchone()
    if row is None:
        abort(404)
    if row["seller_id"] != current_user()["id"]:
        abort(403)
    if row["status"] != "Accepted" or row["item_status"] != "Reserved":
        abort(409)
    payment_required = row["listing_type"] == "Sale" and row["price"] > 0
    if request.method == "POST":
        payment_confirmed = request.form.get("payment_confirmed") == "yes"
        if payment_required and not payment_confirmed:
            flash("Confirm that you received the UPI payment before completing the handoff.", "warning")
            return redirect(url_for("confirm_handoff", token=token))
        item_update = db.execute(
            """UPDATE items SET status = 'Completed', updated_at = CURRENT_TIMESTAMP
               WHERE id = ? AND seller_id = ? AND status = 'Reserved'""",
            (row["item_id"], current_user()["id"]),
        )
        request_update = db.execute(
            """UPDATE requests SET status = 'Completed', updated_at = CURRENT_TIMESTAMP
               WHERE id = ? AND status = 'Accepted'""",
            (row["request_id"],),
        )
        if item_update.rowcount != 1 or request_update.rowcount != 1:
            db.rollback()
            abort(409)
        db.execute(
            """INSERT INTO transactions
               (item_id, seller_id, buyer_id, request_id, transaction_type,
                payment_method, payment_status)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (
                row["item_id"], row["seller_id"], row["requester_id"],
                row["request_id"], row["listing_type"],
                "UPI QR" if payment_required else None,
                "Seller confirmed" if payment_required else "Not required",
            ),
        )
        notify(db, row["requester_id"], f'"{row["title"]}" has been marked as reused. Thank you!',
               url_for("impact"))
        notify(db, row["seller_id"], f'"{row["title"]}" is now marked complete.',
               url_for("impact"))
        db.commit()
        flash("Handoff complete! Your reuse impact has been updated.", "success")
        return redirect(url_for("my_listings"))
    return render_template(
        "confirm_handoff.html", item=row, payment_required=payment_required
    )


@app.route("/notifications")
@login_required
def notifications_page():
    notifications = get_db().execute(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC",
        (current_user()["id"],),
    ).fetchall()
    return render_template("notifications.html", notifications=notifications)


@app.route("/notifications/read", methods=["POST"])
@login_required
def mark_notifications_read():
    get_db().execute(
        "UPDATE notifications SET is_read = 1 WHERE user_id = ?",
        (current_user()["id"],),
    )
    get_db().commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("notifications_page"))


@app.route("/wishlist")
@login_required
def wishlist_page():
    items = get_db().execute(
        """SELECT items.*, users.full_name AS seller_name FROM wishlist
           JOIN items ON items.id = wishlist.item_id
           JOIN users ON users.id = items.seller_id
           WHERE wishlist.user_id = ? ORDER BY wishlist.created_at DESC""",
        (current_user()["id"],),
    ).fetchall()
    return render_template("wishlist.html", items=items)


@app.route("/items/<int:item_id>/wishlist", methods=["POST"])
@login_required
def toggle_wishlist(item_id):
    db = get_db()
    item = db.execute("SELECT id FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    user_id = current_user()["id"]
    existing = db.execute(
        "SELECT 1 FROM wishlist WHERE user_id = ? AND item_id = ?", (user_id, item_id)
    ).fetchone()
    if existing:
        db.execute("DELETE FROM wishlist WHERE user_id = ? AND item_id = ?", (user_id, item_id))
        flash("Removed from your wishlist.", "info")
    else:
        db.execute("INSERT INTO wishlist (user_id, item_id) VALUES (?, ?)", (user_id, item_id))
        flash("Added to your wishlist.", "success")
    db.commit()
    return redirect(request.referrer or url_for("wishlist_page"))


@app.route("/items/<int:item_id>/report", methods=["POST"])
@login_required
def report_item(item_id):
    reason = request.form.get("reason", "").strip()
    db = get_db()
    item = db.execute("SELECT seller_id FROM items WHERE id = ?", (item_id,)).fetchone()
    if item is None:
        abort(404)
    if item["seller_id"] == current_user()["id"]:
        flash("You cannot report your own listing.", "warning")
    elif len(reason) < 5 or len(reason) > 500:
        flash("Please provide a reason (5–500 characters).", "danger")
    else:
        duplicate = db.execute(
            "SELECT id FROM reports WHERE item_id = ? AND reporter_id = ? AND status = 'Pending'",
            (item_id, current_user()["id"]),
        ).fetchone()
        if duplicate:
            flash("You already have a pending report for this listing.", "info")
        else:
            db.execute(
                "INSERT INTO reports (item_id, reporter_id, reason) VALUES (?, ?, ?)",
                (item_id, current_user()["id"], reason),
            )
            db.commit()
            flash("Thank you. The report has been sent to the admin team.", "success")
    return redirect(url_for("item_details", item_id=item_id))


@app.route("/impact")
@login_required
def impact():
    db = get_db()
    user_id = current_user()["id"]
    totals = db.execute(
        """SELECT COUNT(*) AS completed,
           SUM(CASE WHEN transaction_type = 'Donation' THEN 1 ELSE 0 END) AS donations,
           SUM(CASE WHEN transaction_type = 'Exchange' THEN 1 ELSE 0 END) AS exchanges,
           SUM(CASE WHEN transaction_type = 'Sale' THEN 1 ELSE 0 END) AS sales
           FROM transactions"""
    ).fetchone()
    my_total = db.execute(
        "SELECT COUNT(*) AS n FROM transactions WHERE seller_id = ? OR buyer_id = ?",
        (user_id, user_id),
    ).fetchone()["n"]
    categories = db.execute(
        """SELECT items.category, COUNT(*) AS count FROM transactions
           JOIN items ON items.id = transactions.item_id GROUP BY items.category
           ORDER BY count DESC"""
    ).fetchall()
    monthly = db.execute(
        """SELECT strftime('%Y-%m', completed_at) AS month, COUNT(*) AS count
           FROM transactions WHERE completed_at >= date('now', '-5 months', 'start of month')
           GROUP BY month ORDER BY month"""
    ).fetchall()
    category_data = {row["category"]: row["count"] for row in categories}
    month_counts = {row["month"]: row["count"] for row in monthly}
    month_labels = []
    month_values = []
    today = datetime.utcnow()
    for offset in range(5, -1, -1):
        month_number = today.month - offset
        year = today.year + (month_number - 1) // 12
        month_number = (month_number - 1) % 12 + 1
        month_key = f"{year:04d}-{month_number:02d}"
        month_labels.append(datetime(year, month_number, 1).strftime("%b %Y"))
        month_values.append(month_counts.get(month_key, 0))
    return render_template(
        "impact.html", totals=totals, my_total=my_total, categories=category_data,
        month_labels=month_labels, month_values=month_values,
        impact_score=my_total * 10,
    )


@app.route("/admin")
@admin_required
def admin_dashboard():
    db = get_db()
    stats = {
        "users": db.execute("SELECT COUNT(*) AS n FROM users WHERE role = 'student'").fetchone()["n"],
        "items": db.execute("SELECT COUNT(*) AS n FROM items").fetchone()["n"],
        "available": db.execute("SELECT COUNT(*) AS n FROM items WHERE status = 'Available'").fetchone()["n"],
        "transactions": db.execute("SELECT COUNT(*) AS n FROM transactions").fetchone()["n"],
        "reports": db.execute("SELECT COUNT(*) AS n FROM reports WHERE status = 'Pending'").fetchone()["n"],
    }
    users = db.execute(
        "SELECT id, full_name, student_id, email, created_at FROM users WHERE role = 'student' ORDER BY created_at DESC LIMIT 8"
    ).fetchall()
    items = db.execute(
        """SELECT items.*, users.full_name AS seller_name FROM items
           JOIN users ON users.id = items.seller_id ORDER BY items.created_at DESC LIMIT 12"""
    ).fetchall()
    reports = db.execute(
        """SELECT reports.*, items.title AS item_title, users.full_name AS reporter_name
           FROM reports JOIN items ON items.id = reports.item_id
           JOIN users ON users.id = reports.reporter_id
           ORDER BY CASE reports.status WHEN 'Pending' THEN 0 ELSE 1 END, reports.created_at DESC LIMIT 12"""
    ).fetchall()
    transactions = db.execute(
        """SELECT transactions.*, items.title AS item_title,
                  seller.full_name AS seller_name, buyer.full_name AS buyer_name
           FROM transactions LEFT JOIN items ON items.id = transactions.item_id
           LEFT JOIN users AS seller ON seller.id = transactions.seller_id
           LEFT JOIN users AS buyer ON buyer.id = transactions.buyer_id
           ORDER BY transactions.completed_at DESC LIMIT 8"""
    ).fetchall()
    return render_template(
        "admin_dashboard.html", stats=stats, users=users, items=items,
        reports=reports, transactions=transactions,
    )


@app.route("/admin/items/<int:item_id>/delete", methods=["POST"])
@admin_required
def admin_delete_item(item_id):
    db = get_db()
    cursor = db.execute("DELETE FROM items WHERE id = ?", (item_id,))
    db.commit()
    if cursor.rowcount == 0:
        abort(404)
    flash("Listing removed by administrator.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/reports/<int:report_id>/resolve", methods=["POST"])
@admin_required
def resolve_report(report_id):
    cursor = get_db().execute(
        "UPDATE reports SET status = 'Resolved' WHERE id = ?", (report_id,)
    )
    get_db().commit()
    if cursor.rowcount == 0:
        abort(404)
    flash("Report marked as resolved.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    return send_from_directory(app.config["UPLOAD_FOLDER"], filename)


@app.errorhandler(413)
def file_too_large(_error):
    flash("The image must be smaller than 5 MB.", "danger")
    return redirect(request.referrer or url_for("add_item"))


@app.route("/health")
def health():
    return jsonify(status="ok")


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG") == "1")
