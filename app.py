import hashlib


import os

from dotenv import load_dotenv

load_dotenv()

import secrets

import smtplib

from datetime import timedelta

from email.message import EmailMessage

import base64

import binascii

import json

import os

import re

from datetime import date, datetime

from functools import wraps
from urllib import error as urllib_error, parse as urllib_parse, request as urllib_request
from concurrent.futures import ThreadPoolExecutor
import threading

from flask import (

    Flask,

    flash,

    jsonify,

    redirect,

    render_template,

    request,

    session,

    url_for,

)

from werkzeug.security import check_password_hash, generate_password_hash

from db import get_db_connection

# -----------------------------------------------------------------------------

# APPLICATION CONFIGURATION

# -----------------------------------------------------------------------------

app = Flask(__name__, template_folder="flask_templates")

# -------------------- PASSWORD RESET EMAIL --------------------

app.config["SMTP_SERVER"] = os.getenv("SHADAST_SMTP_SERVER", "")

app.config["SMTP_PORT"] = int(os.getenv("SHADAST_SMTP_PORT", "587"))

app.config["SMTP_USERNAME"] = os.getenv("SHADAST_SMTP_USERNAME", "")

app.config["SMTP_PASSWORD"] = os.getenv("SHADAST_SMTP_PASSWORD", "")

app.config["MAIL_SENDER"] = os.getenv("SHADAST_MAIL_SENDER", "")

app.config["SMTP_USE_SSL"] = (

    os.getenv("SHADAST_SMTP_USE_SSL", "").lower() == "true"

    or int(os.getenv("SHADAST_SMTP_PORT", "587")) == 465

)

def send_password_reset_email(recipient, reset_url):

    server = app.config["SMTP_SERVER"]

    port = app.config["SMTP_PORT"]

    username = app.config["SMTP_USERNAME"]

    password = app.config["SMTP_PASSWORD"]

    sender = app.config["MAIL_SENDER"] or username

    if not all([server, username, password, sender]):

        raise RuntimeError("SMTP email settings are not configured.")

    message = EmailMessage()

    message["Subject"] = "Reset Your Shadast Password"

    message["From"] = sender

    message["To"] = recipient

    message.set_content(

        f"""Hello,

We received a request to reset your Shadast account password.

Use the link below to create a new password:

{reset_url}

This link expires in 60 minutes and can only be used once.

If you did not request this, please ignore this email.

Regards,

Shadast Team

"""

    )

    if app.config["SMTP_USE_SSL"]:

        with smtplib.SMTP_SSL(server, port, timeout=20) as smtp:

            smtp.login(username, password)

            smtp.send_message(message)

    else:

        with smtplib.SMTP(server, port, timeout=20) as smtp:

            smtp.ehlo()

            smtp.starttls()

            smtp.ehlo()

            smtp.login(username, password)

            smtp.send_message(message)

def send_registration_otp_email(recipient, otp):
    server = app.config["SMTP_SERVER"]
    port = app.config["SMTP_PORT"]
    username = app.config["SMTP_USERNAME"]
    password = app.config["SMTP_PASSWORD"]
    sender = app.config["MAIL_SENDER"] or username

    if not all([server, username, password, sender]):
        raise RuntimeError("SMTP email settings are not configured.")

    message = EmailMessage()
    message["Subject"] = "Your Shadast Registration OTP"
    message["From"] = sender
    message["To"] = recipient

    message.set_content(
        f"""Hello,

Welcome to Shadast!

Your email verification OTP is: {otp}

This code expires in 5 minutes.

If you did not request this registration, please ignore this email.

Regards,
Shadast Team
"""
    )

    if app.config["SMTP_USE_SSL"]:
        with smtplib.SMTP_SSL(server, port, timeout=20) as smtp:
            smtp.login(username, password)
            smtp.send_message(message)
    else:
        with smtplib.SMTP(server, port, timeout=20) as smtp:
            smtp.ehlo()
            smtp.starttls()
            smtp.ehlo()
            smtp.login(username, password)
            smtp.send_message(message)


IS_PRODUCTION = os.getenv(

    "APP_ENV",

    os.getenv("FLASK_ENV", "development")

).lower() == "production"

SECRET_KEY = os.getenv("FLASK_SECRET_KEY")

if not SECRET_KEY:

    if IS_PRODUCTION:

        raise RuntimeError(

            "FLASK_SECRET_KEY must be configured in the production environment."

        )

    # Local-development fallback only. Set FLASK_SECRET_KEY before deployment.

    SECRET_KEY = "shadast-development-only-change-before-hosting"

app.config.update(

    SECRET_KEY=SECRET_KEY,

    MAX_CONTENT_LENGTH=4 * 1024 * 1024,

    SESSION_COOKIE_HTTPONLY=True,

    SESSION_COOKIE_SAMESITE="Lax",

    SESSION_COOKIE_SECURE=IS_PRODUCTION,

    PERMANENT_SESSION_LIFETIME=60 * 60 * 24 * 7,

)

# -----------------------------------------------------------------------------

# SHARED HELPERS

# -----------------------------------------------------------------------------

EMAIL_PATTERN = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")

HEX_PATTERN = re.compile(r"^#[0-9a-fA-F]{6}$")

PROFILE_PHOTO_PATTERN = re.compile(

    r"^data:image/(jpeg|png|webp);base64,([A-Za-z0-9+/=]+)$",

    re.IGNORECASE,

)

def login_required(view_function):

    """Require an authenticated session before opening a page or API."""

    @wraps(view_function)

    def wrapped_view(*args, **kwargs):

        if "user_id" not in session:

            if request.path.startswith("/api/"):

                return jsonify({

                    "success": False,

                    "error": "Please log in first.",

                }), 401

            flash("Please log in to access this page.", "error")

            return redirect(url_for("login"))

        return view_function(*args, **kwargs)

    return wrapped_view

def get_db_or_none():

    """Return a database connection, or None if the database is unavailable."""

    try:

        return get_db_connection()

    except Exception:

        app.logger.exception("Could not establish a database connection")

        return None

def close_db_resources(cursor, connection):

    """Close cursor and connection without hiding the original error."""

    if cursor is not None:

        try:

            cursor.close()

        except Exception:

            app.logger.exception("Could not close database cursor")

    if connection is not None:

        try:

            connection.close()

        except Exception:

            app.logger.exception("Could not close database connection")

def api_error(message, status=400):

    response = jsonify({

        "success": False,

        "error": message

    })

    response.headers["Cache-Control"] = "no-store"

    return response, status

def no_store_json(data, status=200):

    response = jsonify(data)

    response.headers["Cache-Control"] = "no-store"

    return response, status

def load_profile_json(profile_row):

    """Safely decode a user_profiles.profile_json database value."""

    if not profile_row:

        return {}

    raw_value = profile_row.get("profile_json")

    try:

        parsed = json.loads(raw_value) if isinstance(raw_value, str) else raw_value

    except (TypeError, ValueError, json.JSONDecodeError):

        app.logger.warning("A user's stored profile JSON could not be decoded")

        return {}

    return parsed if isinstance(parsed, dict) else {}

def profile_name_defaults(full_name):

    parts = (full_name or "").strip().split()

    first_name = parts[0] if parts else ""

    last_name = " ".join(parts[1:]) if len(parts) > 1 else ""

    return first_name, last_name

# -----------------------------------------------------------------------------

# HOME AND AUTHENTICATION

# -----------------------------------------------------------------------------

@app.route("/")

def home():

    return render_template("home.html")

@app.route("/api/register/send-otp", methods=["POST"])
def send_registration_otp():
    data = request.get_json(silent=True) or {}
    full_name = str(data.get("fullname", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = data.get("password", "")
    confirm_password = data.get("confirm_password", "")

    if not full_name or not email or not password or not confirm_password:
        return api_error("Please complete all registration fields.")
    if len(full_name) > 150:
        return api_error("Your name is too long.")
    if not EMAIL_PATTERN.fullmatch(email):
        return api_error("Please enter a valid email address.")
    if password != confirm_password:
        return api_error("Passwords do not match.")
    if len(password) < 8 or not re.search(r"[A-Z]", password) or not re.search(r"[a-z]", password) or not re.search(r"\d", password) or not re.search(r"[^A-Za-z0-9\s]", password):
        return api_error("Password must contain at least 8 characters, including uppercase, lowercase, a number and a symbol.")

    connection = get_db_or_none()
    if connection is None:
        return api_error("Unable to connect to the database. Please try again.", 503)

    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute("SELECT id FROM users WHERE email = %s LIMIT 1", (email,))
        if cursor.fetchone():
            return api_error("This email is already registered.", 409)

        cursor.execute(
            "SELECT last_sent_at FROM pending_registrations WHERE email = %s LIMIT 1",
            (email,)
        )
        existing = cursor.fetchone()
        if existing and existing.get("last_sent_at"):
            cursor.execute(
                "SELECT TIMESTAMPDIFF(SECOND, %s, NOW()) AS elapsed",
                (existing["last_sent_at"],)
            )
            elapsed_row = cursor.fetchone()
            elapsed = elapsed_row["elapsed"] if elapsed_row else 60
            if elapsed < 60:
                return api_error(f"Please wait {60 - max(0, elapsed)} seconds before requesting another OTP.", 429)

        otp = f"{secrets.randbelow(1000000):06d}"
        otp_hash = hashlib.sha256(otp.encode("utf-8")).hexdigest()
        password_hash = generate_password_hash(password)

        cursor.execute(
            """
            INSERT INTO pending_registrations
                (full_name, email, password_hash, otp_hash, expires_at, attempts, last_sent_at)
            VALUES (%s, %s, %s, %s, DATE_ADD(NOW(), INTERVAL 5 MINUTE), 0, NOW())
            ON DUPLICATE KEY UPDATE
                full_name = VALUES(full_name),
                password_hash = VALUES(password_hash),
                otp_hash = VALUES(otp_hash),
                expires_at = VALUES(expires_at),
                attempts = 0,
                last_sent_at = NOW()
            """,
            (full_name, email, password_hash, otp_hash)
        )
        connection.commit()

        try:
            send_registration_otp_email(email, otp)
        except Exception:
            app.logger.exception("Registration OTP email could not be sent.")
            cursor.execute("DELETE FROM pending_registrations WHERE email = %s", (email,))
            connection.commit()
            return api_error("Could not send the verification email. Please check your email settings and try again.", 503)

        session.pop("verified_registration_email", None)
        return no_store_json({
            "success": True,
            "message": "A 6-digit verification code has been sent to your email."
        })
    except Exception:
        connection.rollback()
        app.logger.exception("Registration OTP request failed.")
        return api_error("Could not send the verification code right now.", 500)
    finally:
        close_db_resources(cursor, connection)


@app.route("/api/register/verify-otp", methods=["POST"])
def verify_registration_otp():
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    otp = str(data.get("otp", "")).strip()

    if not EMAIL_PATTERN.fullmatch(email) or not re.fullmatch(r"\d{6}", otp):
        return api_error("Enter the 6-digit verification code.")

    connection = get_db_or_none()
    if connection is None:
        return api_error("Unable to connect to the database. Please try again.", 503)

    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT otp_hash, expires_at, attempts
            FROM pending_registrations
            WHERE email = %s
            LIMIT 1
            """,
            (email,)
        )
        pending = cursor.fetchone()

        if not pending:
            return api_error("Please request a new verification code.", 404)
        if pending["expires_at"] <= datetime.now():
            cursor.execute("DELETE FROM pending_registrations WHERE email = %s", (email,))
            connection.commit()
            return api_error("This verification code has expired. Please request a new one.", 400)
        if int(pending["attempts"] or 0) >= 5:
            return api_error("You have used all 5 attempts. Please request a new code.", 429)

        submitted_hash = hashlib.sha256(otp.encode("utf-8")).hexdigest()
        if not secrets.compare_digest(submitted_hash, pending["otp_hash"]):
            cursor.execute(
                "UPDATE pending_registrations SET attempts = attempts + 1 WHERE email = %s",
                (email,)
            )
            connection.commit()
            return api_error("Incorrect verification code. Please try again.", 400)

        session["verified_registration_email"] = email
        return no_store_json({
            "success": True,
            "message": "Email verified successfully. You can now create your account."
        })
    except Exception:
        connection.rollback()
        app.logger.exception("Registration OTP verification failed.")
        return api_error("Could not verify the code right now.", 500)
    finally:
        close_db_resources(cursor, connection)


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "GET":
        return render_template("register.html")

    full_name = request.form.get("fullname", "").strip()
    email = request.form.get("email", "").strip().lower()

    if not full_name or not email:
        flash("Please complete all registration fields.", "error")
        return redirect(url_for("register"))

    if session.get("verified_registration_email") != email:
        flash("Please verify your email address before creating your account.", "error")
        return redirect(url_for("register"))

    connection = get_db_or_none()
    if connection is None:
        flash("Unable to connect to the database. Please try again.", "error")
        return redirect(url_for("register"))

    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)
        cursor.execute(
            """
            SELECT full_name, email, password_hash
            FROM pending_registrations
            WHERE email = %s AND expires_at > NOW()
            LIMIT 1
            """,
            (email,)
        )
        pending = cursor.fetchone()

        if not pending or pending["email"] != email:
            session.pop("verified_registration_email", None)
            flash("Your verification has expired. Please request a new OTP.", "error")
            return redirect(url_for("register"))

        cursor.execute(
            """
            INSERT INTO users (full_name, email, password_hash)
            VALUES (%s, %s, %s)
            """,
            (pending["full_name"], pending["email"], pending["password_hash"])
        )
        cursor.execute("DELETE FROM pending_registrations WHERE email = %s", (email,))
        connection.commit()

        session.pop("verified_registration_email", None)
        flash("Account created successfully! You can now log in.", "success")
        return redirect(url_for("login"))
    except Exception as error:
        connection.rollback()
        if getattr(error, "errno", None) == 1062:
            flash("This email is already registered.", "error")
        else:
            app.logger.exception("Registration failed")
            flash("Registration failed. Please try again.", "error")
        return redirect(url_for("register"))
    finally:
        close_db_resources(cursor, connection)


@app.route("/login", methods=["GET", "POST"])

def login():

    if request.method == "GET":

        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()

    password = request.form.get("password", "")

    if not email or not password:

        flash("Please enter your email and password.", "error")

        return redirect(url_for("login"))

    connection = get_db_or_none()

    if connection is None:

        flash("Unable to connect to the database. Please try again.", "error")

        return redirect(url_for("login"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute(

            """

            SELECT id, full_name, email, password_hash

            FROM users

            WHERE email = %s

            LIMIT 1

            """,

            (email,)

        )

        user = cursor.fetchone()

        if user and check_password_hash(user["password_hash"], password):

            session.clear()

            session["user_id"] = user["id"]

            session["user_name"] = user["full_name"]

            session["user_email"] = user["email"]

            session.permanent = True

            flash("Welcome back!", "success")

            return redirect(url_for("dashboard"))

        flash("Invalid email or password.", "error")

        return redirect(url_for("login"))

    except Exception:

        app.logger.exception("Login failed")

        flash("Login failed. Please try again.", "error")

        return redirect(url_for("login"))

    finally:

        close_db_resources(cursor, connection)

@app.route("/forgot-password", methods=["GET", "POST"])

def forgot_password():

    if request.method == "GET":

        return render_template("forgot_password.html")

    email = request.form.get("email", "").strip().lower()

    if not email or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):

        flash("Please enter a valid email address.", "error")

        return redirect(url_for("forgot_password"))

    generic_message = (

        "If an account with that email exists, "

        "a password reset link will be sent."

    )

    connection = get_db_connection()

    if connection is None:

        flash("Unable to process your request right now.", "error")

        return redirect(url_for("forgot_password"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute(

            "SELECT id, email FROM users WHERE email = %s LIMIT 1",

            (email,)

        )

        user = cursor.fetchone()

        if user:

            raw_token = secrets.token_urlsafe(32)

            token_hash = hashlib.sha256(

                raw_token.encode("utf-8")

            ).hexdigest()

            expires_at = datetime.now() + timedelta(minutes=60)

            cursor.execute(

                """

                UPDATE password_reset_tokens

                SET used_at = NOW()

                WHERE user_id = %s AND used_at IS NULL

                """,

                (user["id"],)

            )

            cursor.execute(

                """

                INSERT INTO password_reset_tokens

                (user_id, token_hash, expires_at)

                VALUES (%s, %s, %s)

                """,

                (user["id"], token_hash, expires_at)

            )

            connection.commit()

            reset_url = url_for(

                "reset_password",

                token=raw_token,

                _external=True

            )

            try:

                send_password_reset_email(email, reset_url)

            except Exception:

                app.logger.exception("Password reset email failed.")

                cursor.execute(

                    """

                    UPDATE password_reset_tokens

                    SET used_at = NOW()

                    WHERE token_hash = %s

                    """,

                    (token_hash,)

                )

                connection.commit()

        flash(generic_message, "success")

        return redirect(url_for("forgot_password"))

    except Exception:

        connection.rollback()

        app.logger.exception("Forgot password request failed.")

        flash("Unable to process your request right now.", "error")

        return redirect(url_for("forgot_password"))

    finally:

        if cursor is not None:

            cursor.close()

        connection.close()

# -----------------------------------------------------------------------------

# AUTHENTICATED APPLICATION PAGES

# -----------------------------------------------------------------------------

@app.route("/dashboard")

@login_required

def dashboard():

    return render_template("dashboard.html")

# -------------------- RESET PASSWORD --------------------

@app.route("/reset-password/<token>", methods=["GET", "POST"])

def reset_password(token):

    if request.method == "POST":

        password = request.form.get("password", "")

        confirm_password = request.form.get("confirm_password", "")

        if len(password) < 8:

            flash("Password must contain at least 8 characters.", "error")

            return redirect(url_for("reset_password", token=token))

        if len(password) > 256:

            flash("Password is too long.", "error")

            return redirect(url_for("reset_password", token=token))

        if password != confirm_password:

            flash("Passwords do not match.", "error")

            return redirect(url_for("reset_password", token=token))

    connection = get_db_connection()

    if connection is None:

        flash("Unable to connect to the database.", "error")

        return redirect(url_for("forgot_password"))

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        token_hash = hashlib.sha256(

            token.encode("utf-8")

        ).hexdigest()

        cursor.execute(

            """

            SELECT id, user_id

            FROM password_reset_tokens

            WHERE token_hash = %s

              AND used_at IS NULL

              AND expires_at > NOW()

            LIMIT 1

            FOR UPDATE

            """,

            (token_hash,)

        )

        reset_record = cursor.fetchone()

        if not reset_record:

            connection.rollback()

            flash("This reset link is invalid or has expired.", "error")

            return redirect(url_for("forgot_password"))

        if request.method == "GET":

            connection.rollback()

            return render_template(

                "reset_password.html",

                token=token

            )

        new_password_hash = generate_password_hash(password)

        cursor.execute(

            """

            UPDATE users

            SET password_hash = %s

            WHERE id = %s

            """,

            (new_password_hash, reset_record["user_id"])

        )

        if cursor.rowcount != 1:

            connection.rollback()

            flash("Unable to update your password.", "error")

            return redirect(url_for("forgot_password"))

        cursor.execute(

            """

            UPDATE password_reset_tokens

            SET used_at = NOW()

            WHERE user_id = %s

              AND used_at IS NULL

            """,

            (reset_record["user_id"],)

        )

        connection.commit()

        flash(

            "Your password has been reset successfully. Please log in.",

            "success"

        )

        return redirect(url_for("login"))

    except Exception:

        connection.rollback()

        app.logger.exception("Password reset failed.")

        flash("Unable to reset your password right now.", "error")

        return redirect(url_for("forgot_password"))

    finally:

        if cursor is not None:

            cursor.close()

        connection.close()

@app.route("/colour-analysis")

@login_required

def colour_analysis():

    return render_template("colour_analysis.html")

@app.route("/upload-image")

@login_required

def upload_image():

    return render_template("upload_image.html")

@app.route("/saved-palettes")

@login_required

def saved_palettes():

    return render_template("saved_palettes.html")

@app.route("/profile")

@login_required

def profile():

    return render_template("profile.html")

@app.route("/settings")

@login_required

def settings():

    return render_template("settings.html")

# -----------------------------------------------------------------------------

# USER PROFILE API

# -----------------------------------------------------------------------------

PROFILE_TEXT_LIMITS = {

    "firstName": 60,

    "lastName": 60,

    "email": 120,

    "phone": 25,

    "dateOfBirth": 10,

    "gender": 20,

    "location": 100,

    "bio": 300,

}

PROFILE_GENDERS = {"", "Female", "Male", "Other"}

@app.route("/api/profile", methods=["GET", "PUT"])

@login_required

def user_profile_api():

    user_id = str(session["user_id"])

    connection = get_db_or_none()

    if connection is None:

        return api_error("Database connection unavailable.", 503)

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute(

            """

            SELECT id, full_name, email

            FROM users

            WHERE id = %s

            LIMIT 1

            """,

            (user_id,)

        )

        user = cursor.fetchone()

        if user is None:

            session.clear()

            return api_error(

                "Your account could not be found. Please log in again.",

                401

            )

        cursor.execute(

            """

            SELECT profile_json, updated_at

            FROM user_profiles

            WHERE user_id = %s

            LIMIT 1

            """,

            (user_id,)

        )

        profile_row = cursor.fetchone()

        stored_profile = load_profile_json(profile_row)

        default_first, default_last = profile_name_defaults(

            user.get("full_name")

        )

        # GET: Load current profile information.

        if request.method == "GET":

            updated_at = (

                profile_row.get("updated_at")

                if profile_row

                else None

            )

            saved_at = (

                updated_at.isoformat()

                if hasattr(updated_at, "isoformat")

                else stored_profile.get("savedAt")

            )

            response_data = {

                "firstName": stored_profile.get(

                    "firstName",

                    default_first

                ),

                "lastName": stored_profile.get(

                    "lastName",

                    default_last

                ),

                "email": user.get("email") or "",

                "phone": stored_profile.get("phone", ""),

                "dateOfBirth": stored_profile.get("dateOfBirth", ""),

                "gender": stored_profile.get("gender", ""),

                "location": stored_profile.get("location", ""),

                "bio": stored_profile.get("bio", ""),

                "profilePhoto": stored_profile.get("profilePhoto", ""),

                "accountId": "SHD-" + str(user["id"]),

                "memberSince": stored_profile.get("memberSince", "—"),

                "savedAt": saved_at,

                "analysisCount": max(0, int(stored_profile.get("analysisCount", 0) or 0)),

                "hasSavedProfile": profile_row is not None,

            }

            return no_store_json(response_data)

        # PUT: Save profile information.

        data = request.get_json(silent=True)

        if not isinstance(data, dict):

            return api_error("Invalid profile data.")

        # Preserve fields that the frontend did not send.

        clean_profile = {

            "firstName": stored_profile.get("firstName", default_first),

            "lastName": stored_profile.get("lastName", default_last),

            "email": user.get("email") or "",

            "phone": stored_profile.get("phone", ""),

            "dateOfBirth": stored_profile.get("dateOfBirth", ""),

            "gender": stored_profile.get("gender", ""),

            "location": stored_profile.get("location", ""),

            "bio": stored_profile.get("bio", ""),

            "profilePhoto": stored_profile.get("profilePhoto", ""),

            "analysisCount": max(0, int(stored_profile.get("analysisCount", 0) or 0)),

        }

        for field, limit in PROFILE_TEXT_LIMITS.items():

            if field not in data:

                continue

            value = data[field]

            if not isinstance(value, str):

                return api_error("Invalid value for " + field + ".")

            value = value.strip()

            if len(value) > limit:

                return api_error(field + " is too long.")

            clean_profile[field] = value

        clean_profile["email"] = clean_profile["email"].lower()

        if not clean_profile["firstName"] or not clean_profile["lastName"]:

            return api_error(

                "First name and last name are required."

            )

        if not EMAIL_PATTERN.fullmatch(clean_profile["email"]):

            return api_error("Please enter a valid email address.")

        if clean_profile["gender"] not in PROFILE_GENDERS:

            return api_error(

                "Please select a valid gender option."

            )

        if clean_profile["dateOfBirth"]:

            try:

                birth_date = datetime.strptime(

                    clean_profile["dateOfBirth"],

                    "%Y-%m-%d"

                ).date()

            except ValueError:

                return api_error(

                    "Please enter a valid date of birth."

                )

            if birth_date > date.today():

                return api_error(

                    "Date of birth cannot be in the future."

                )

        # Validate profile picture.

        if "profilePhoto" in data:

            photo = data["profilePhoto"]

            if not isinstance(photo, str):

                return api_error("Invalid profile picture.")

            clean_profile["profilePhoto"] = photo.strip()

        photo = clean_profile["profilePhoto"]

        if photo:

            match = PROFILE_PHOTO_PATTERN.fullmatch(photo)

            if not match:

                return api_error(

                    "The profile picture must be a JPG, PNG, or WEBP image."

                )

            try:

                image_bytes = base64.b64decode(

                    match.group(2),

                    validate=True

                )

            except (ValueError, binascii.Error):

                return api_error(

                    "The profile picture data is invalid."

                )

            if len(image_bytes) > 2 * 1024 * 1024:

                return api_error(

                    "The profile picture must be under 2 MB."

                )

        # Prevent duplicate email addresses.

        cursor.execute(

            """

            SELECT id

            FROM users

            WHERE email = %s AND id <> %s

            LIMIT 1

            """,

            (

                clean_profile["email"],

                user_id

            )

        )

        if cursor.fetchone():

            return api_error(

                "That email address is already being used by another account.",

                409

            )

        clean_profile["savedAt"] = datetime.now().isoformat(

            timespec="seconds"

        )

        clean_profile["memberSince"] = stored_profile.get(

            "memberSince",

            "—"

        )

        full_name = (

            clean_profile["firstName"]

            + " "

            + clean_profile["lastName"]

        )

        # Update main user account.

        cursor.execute(

            """

            UPDATE users

            SET full_name = %s, email = %s

            WHERE id = %s

            """,

            (

                full_name,

                clean_profile["email"],

                user_id

            )

        )

        # Save the additional profile information.

        cursor.execute(

            """

            INSERT INTO user_profiles (user_id, profile_json)

            VALUES (%s, %s)

            ON DUPLICATE KEY UPDATE

                profile_json = VALUES(profile_json)

            """,

            (

                user_id,

                json.dumps(clean_profile, ensure_ascii=False)

            )

        )

        connection.commit()

        # Update active session information.

        session["user_name"] = full_name

        session["user_email"] = clean_profile["email"]

        return no_store_json({

            "success": True,

            "message": "Your profile has been saved successfully.",

            "profile": clean_profile,

            "accountId": "SHD-" + str(user["id"]),

            "memberSince": clean_profile["memberSince"],

        })

    except Exception:

        connection.rollback()

        app.logger.exception("User profile API failed")

        return api_error(

            "Could not save or load your profile right now.",

            500

        )

    finally:

        close_db_resources(cursor, connection)

# -----------------------------------------------------------------------------

# CHANGE PASSWORD API

# -----------------------------------------------------------------------------

@app.route("/api/profile/analysis", methods=["POST"])
@login_required
def increment_profile_analysis_count_api():
    """Record one successfully completed colour or image analysis."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get("source") not in {"colour", "image"}:
        return api_error("Invalid analysis event.")

    user_id = session["user_id"]
    connection = get_db_or_none()
    if connection is None:
        return api_error("Database connection unavailable.", 503)

    cursor = None
    try:
        cursor = connection.cursor(dictionary=True)

        # Lock the owning account row so simultaneous analysis events are not lost.
        cursor.execute(
            "SELECT id FROM users WHERE id = %s FOR UPDATE",
            (user_id,)
        )
        if cursor.fetchone() is None:
            return api_error("Your account could not be found. Please log in again.", 401)

        cursor.execute(
            """
            SELECT profile_json
            FROM user_profiles
            WHERE user_id = %s
            LIMIT 1
            FOR UPDATE
            """,
            (user_id,)
        )
        profile_row = cursor.fetchone()
        stored_profile = load_profile_json(profile_row)

        try:
            current_count = int(stored_profile.get("analysisCount", 0) or 0)
        except (TypeError, ValueError, OverflowError):
            current_count = 0
        current_count = max(0, current_count) + 1
        stored_profile["analysisCount"] = current_count

        cursor.execute(
            """
            INSERT INTO user_profiles (user_id, profile_json)
            VALUES (%s, %s)
            ON DUPLICATE KEY UPDATE
                profile_json = VALUES(profile_json)
            """,
            (user_id, json.dumps(stored_profile, ensure_ascii=False))
        )
        connection.commit()

        return no_store_json({
            "success": True,
            "analysisCount": current_count,
            "message": "Analysis counted successfully."
        })

    except Exception:
        connection.rollback()
        app.logger.exception("Could not update the user's analysis count")
        return api_error("Could not update your analysis count right now.", 500)

    finally:
        close_db_resources(cursor, connection)


@app.route("/api/profile/password", methods=["POST"])

@login_required

def change_profile_password_api():

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return api_error("Invalid password data.")

    current_password = data.get("currentPassword")

    new_password = data.get("newPassword")

    if (

        not isinstance(current_password, str)

        or not isinstance(new_password, str)

    ):

        return api_error(

            "Please provide both password fields."

        )

    if not current_password or not new_password:

        return api_error(

            "Please complete both password fields."

        )

    if len(new_password) < 8:

        return api_error(

            "Your new password must contain at least 8 characters."

        )

    if new_password == current_password:

        return api_error(

            "Choose a new password that differs from your current password."

        )

    connection = get_db_or_none()

    if connection is None:

        return api_error(

            "Database connection unavailable.",

            503

        )

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        cursor.execute(

            """

            SELECT password_hash

            FROM users

            WHERE id = %s

            LIMIT 1

            """,

            (str(session["user_id"]),)

        )

        user = cursor.fetchone()

        if user is None:

            session.clear()

            return api_error(

                "Your account could not be found. Please log in again.",

                401

            )

        if not check_password_hash(

            user["password_hash"],

            current_password

        ):

            return api_error(

                "Your current password is incorrect.",

                403

            )

        cursor.execute(

            """

            UPDATE users

            SET password_hash = %s

            WHERE id = %s

            """,

            (

                generate_password_hash(new_password),

                str(session["user_id"])

            )

        )

        connection.commit()

        return no_store_json({

            "success": True,

            "message": "Your password has been changed successfully."

        })

    except Exception:

        connection.rollback()

        app.logger.exception("Profile password update failed")

        return api_error(

            "Could not change your password right now.",

            500

        )

    finally:

        close_db_resources(cursor, connection)

# -----------------------------------------------------------------------------

# USER SETTINGS API

# -----------------------------------------------------------------------------

DEFAULT_SETTINGS = {

    "language": "en",

    "darkMode": True,

    "accentColor": "#ed60ff",

    "paletteNotifications": True,

    "productUpdates": False,

    "rememberPreferences": True,

}

ALLOWED_LANGUAGES = {
    "en", "si", "ta", "hi", "ar", "bn", "ur", "zh-CN",
    "ja", "ko", "fr", "es", "de", "it", "pt", "ru",
    "nl", "tr", "id", "ms", "th", "vi", "pl", "sv", "el",
}

ALLOWED_ACCENT_COLOURS = {

    "#ed60ff",

    "#ff4f91",

    "#56a8ff",

    "#4ee0a0",

}

def get_saved_settings(cursor, user_id):

    cursor.execute(

        """

        SELECT settings_json

        FROM user_settings

        WHERE user_id = %s

        LIMIT 1

        """,

        (user_id,)

    )

    row = cursor.fetchone()

    settings_data = DEFAULT_SETTINGS.copy()

    if row:

        try:

            stored = json.loads(row["settings_json"])

            if isinstance(stored, dict):

                for key in DEFAULT_SETTINGS:

                    if key in stored:

                        settings_data[key] = stored[key]

        except (TypeError, ValueError, json.JSONDecodeError):

            app.logger.warning(

                "A user's settings JSON could not be decoded"

            )

    return settings_data

@app.route("/api/settings", methods=["GET", "PUT"])

@login_required

def user_settings_api():

    user_id = str(session["user_id"])

    connection = get_db_or_none()

    if connection is None:

        return api_error(

            "Database connection unavailable.",

            503

        )

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # GET: Load saved settings.

        if request.method == "GET":

            return no_store_json(

                get_saved_settings(cursor, user_id)

            )

        # PUT: Save settings.

        data = request.get_json(silent=True)

        if not isinstance(data, dict):

            return api_error("Invalid settings data.")

        # Merge partial updates with existing settings.

        settings_data = get_saved_settings(cursor, user_id)

        for key in DEFAULT_SETTINGS:

            if key in data:

                settings_data[key] = data[key]

        if (

            not isinstance(settings_data["language"], str)

            or settings_data["language"] not in ALLOWED_LANGUAGES

        ):

            return api_error("Invalid language selection.")

        if not isinstance(settings_data["accentColor"], str):

            return api_error("Invalid accent colour selection.")

        settings_data["accentColor"] = settings_data["accentColor"].lower()

        if settings_data["accentColor"] not in ALLOWED_ACCENT_COLOURS:

            return api_error("Invalid accent colour selection.")

        boolean_fields = (

            "darkMode",

            "paletteNotifications",

            "productUpdates",

            "rememberPreferences",

        )

        for field in boolean_fields:

            if type(settings_data[field]) is not bool:

                return api_error("Invalid value for " + field + ".")

        cursor.execute(

            """

            INSERT INTO user_settings (user_id, settings_json)

            VALUES (%s, %s)

            ON DUPLICATE KEY UPDATE

                settings_json = VALUES(settings_json)

            """,

            (

                user_id,

                json.dumps(settings_data)

            )

        )

        connection.commit()

        return no_store_json({

            "success": True,

            "message": "Settings saved successfully.",

            "settings": settings_data

        })

    except Exception:

        connection.rollback()

        app.logger.exception("User settings API failed")

        return api_error(

            "Could not process settings right now.",

            500

        )

    finally:

        close_db_resources(cursor, connection)

# -----------------------------------------------------------------------------

# LOGOUT

# -----------------------------------------------------------------------------


# -----------------------------------------------------------------------------
# NO-KEY GOOGLE WEB TRANSLATION BRIDGE (UNOFFICIAL)
# -----------------------------------------------------------------------------
# This endpoint uses Google's public web translation endpoint, not the official
# Google Cloud Translation API. It requires no account or API key, but Google
# may rate-limit or change the endpoint without notice. For production use an
# official translation service or reviewed static translations.

GOOGLE_WEB_LANGUAGE_CODES = {
    "en": "en", "si": "si", "ta": "ta", "hi": "hi", "ar": "ar",
    "bn": "bn", "ur": "ur", "zh-CN": "zh-CN", "ja": "ja", "ko": "ko",
    "fr": "fr", "es": "es", "de": "de", "it": "it", "pt": "pt",
    "ru": "ru", "nl": "nl", "tr": "tr", "id": "id", "ms": "ms",
    "th": "th", "vi": "vi", "pl": "pl", "sv": "sv", "el": "el",
}

_GOOGLE_TRANSLATION_CACHE = {}
_GOOGLE_TRANSLATION_CACHE_LOCK = threading.Lock()
_GOOGLE_TRANSLATION_CACHE_LIMIT = 5000


def _google_web_translate_one(text, target_language):
    """Translate one UI string through Google's undocumented web endpoint."""
    cache_key = (target_language, text)
    with _GOOGLE_TRANSLATION_CACHE_LOCK:
        cached = _GOOGLE_TRANSLATION_CACHE.get(cache_key)
    if cached is not None:
        return cached

    query = urllib_parse.urlencode({
        "client": "dict-chrome-ex",
        "sl": "en",
        "tl": target_language,
        "q": text,
    })
    # This GET endpoint is used by Google's web dictionary/translation clients.
    url = "https://translate.googleapis.com/translate_a/t?" + query
    outgoing = urllib_request.Request(
        url,
        headers={
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
            "Accept": "application/json,text/plain,*/*",
        },
        method="GET",
    )
    try:
        with urllib_request.urlopen(outgoing, timeout=15) as upstream:
            payload = json.loads(upstream.read().decode("utf-8"))
    except urllib_error.HTTPError as error:
        app.logger.warning("Public web translator returned HTTP %s", error.code)
        if error.code == 429:
            raise RuntimeError("The free web translator is temporarily rate-limiting requests. Please wait and try again.") from error
        raise RuntimeError(f"The free web translator returned HTTP {error.code}.") from error
    except (urllib_error.URLError, TimeoutError, OSError) as error:
        app.logger.warning("Public web translator could not be reached.")
        raise RuntimeError("Could not connect to the online translator. Check your internet connection.") from error
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as error:
        app.logger.warning("Public web translator returned an unreadable response.")
        raise RuntimeError("The online translator returned an invalid response.") from error

    translated = None
    # The dict-chrome-ex endpoint normally returns [[translated, detected_lang]].
    if (isinstance(payload, list) and payload and isinstance(payload[0], list)
            and payload[0] and isinstance(payload[0][0], str)):
        translated = payload[0][0]
    # Keep a compatible parser for Google's alternate segmented JSON shape.
    elif isinstance(payload, list) and payload and isinstance(payload[0], list):
        translated = "".join(
            segment[0]
            for segment in payload[0]
            if isinstance(segment, list) and segment and isinstance(segment[0], str)
        )
    translated = translated.strip() if isinstance(translated, str) else ""
    if not translated:
        raise RuntimeError("The online translator returned an empty translation.")

    with _GOOGLE_TRANSLATION_CACHE_LOCK:
        if len(_GOOGLE_TRANSLATION_CACHE) >= _GOOGLE_TRANSLATION_CACHE_LIMIT:
            _GOOGLE_TRANSLATION_CACHE.clear()
        _GOOGLE_TRANSLATION_CACHE[cache_key] = translated
    return translated


@app.route("/api/translate", methods=["POST"])
@login_required
def translate_interface_api():
    """Translate small interface batches without requiring a provider account."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return api_error("Invalid translation request.")

    language = data.get("language")
    texts = data.get("texts")
    if language not in GOOGLE_WEB_LANGUAGE_CODES or language == "en":
        return api_error("Unsupported target language.")
    if not isinstance(texts, list) or not texts or len(texts) > 25:
        return api_error("A translation request must contain between 1 and 25 text items.")
    if any(not isinstance(value, str) or not value.strip() or len(value) > 1500 for value in texts):
        return api_error("Each translation text must be non-empty and under 1,500 characters.")
    if sum(len(value) for value in texts) > 4500:
        return api_error("The translation batch is too large. Please try again.")

    target_language = GOOGLE_WEB_LANGUAGE_CODES[language]
    try:
        # Two workers keep the no-key public endpoint's request rate conservative.
        with ThreadPoolExecutor(max_workers=2) as pool:
            translated_texts = list(pool.map(
                lambda value: _google_web_translate_one(value, target_language),
                texts,
            ))
    except RuntimeError as error:
        return api_error(str(error), 503)

    return no_store_json({"translations": translated_texts, "language": language})


# -------------------- DELETE USER ACCOUNT --------------------

@app.route("/api/account/delete", methods=["POST"])

def delete_account_api():

    if "user_id" not in session:

        return jsonify({"error": "Please log in first."}), 401

    data = request.get_json(silent=True) or {}

    password = data.get("password", "")

    confirmation = data.get("confirmation", "")

    if not isinstance(password, str) or not password:

        return jsonify({"error": "Please enter your current password."}), 400

    if confirmation != "DELETE":

        return jsonify({"error": "Please type DELETE to confirm."}), 400

    user_id = session["user_id"]

    connection = get_db_connection()

    if connection is None:

        return jsonify({"error": "Database connection unavailable."}), 503

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # Verify the current account password.

        cursor.execute(

            """

            SELECT password_hash

            FROM users

            WHERE id = %s

            FOR UPDATE

            """,

            (user_id,)

        )

        user = cursor.fetchone()

        if not user:

            connection.rollback()

            session.clear()

            return jsonify({"error": "Account not found."}), 404

        if not check_password_hash(user["password_hash"], password):

            connection.rollback()

            return jsonify({"error": "Incorrect current password."}), 403

        # Delete all account-related information.

        cursor.execute(

            "DELETE FROM saved_palettes WHERE user_id = %s",

            (user_id,)

        )

        cursor.execute(

            "DELETE FROM user_settings WHERE user_id = %s",

            (user_id,)

        )

        cursor.execute(

            "DELETE FROM user_profiles WHERE user_id = %s",

            (user_id,)

        )

        cursor.execute(

            "DELETE FROM password_reset_tokens WHERE user_id = %s",

            (user_id,)

        )

        # Finally, delete the account.

        cursor.execute(

            "DELETE FROM users WHERE id = %s",

            (user_id,)

        )

        if cursor.rowcount != 1:

            connection.rollback()

            return jsonify({"error": "Account deletion failed."}), 500

        connection.commit()

        session.clear()

        return jsonify({

            "success": True,

            "message": "Your account has been permanently deleted.",

            "redirect": url_for("logout")

        }), 200

    except Exception:

        connection.rollback()

        app.logger.exception("Account deletion failed.")

        return jsonify({

            "error": "Could not delete your account right now."

        }), 500

    finally:

        if cursor is not None:

            cursor.close()

        connection.close()

# -----------------------------------------------------------------------------

# SAVED PALETTES API

# -----------------------------------------------------------------------------

# -------------------- LOGOUT --------------------

@app.route("/logout")

def logout():

    session.clear()

    return render_template("logout.html")

def valid_palette_colours(colours):

    return (

        isinstance(colours, list)

        and 1 <= len(colours) <= 20

        and all(

            isinstance(colour, str)

            and HEX_PATTERN.fullmatch(colour)

            for colour in colours

        )

    )

def decode_palette_colours(value):

    try:

        colours = json.loads(value) if isinstance(value, str) else value

    except (TypeError, ValueError, json.JSONDecodeError):

        return []

    return colours if isinstance(colours, list) else []

@app.route("/api/palettes", methods=["GET", "POST"])

@login_required

def palettes_api():

    user_id = session["user_id"]

    connection = get_db_or_none()

    if connection is None:

        return api_error(

            "Database connection unavailable.",

            503

        )

    cursor = None

    try:

        cursor = connection.cursor(dictionary=True)

        # GET: Retrieve the logged-in user's palettes.

        if request.method == "GET":

            cursor.execute(

                """

                SELECT

                    id,

                    palette_name,

                    source_colour,

                    colours,

                    is_favourite,

                    created_at AS date

                FROM saved_palettes

                WHERE user_id = %s

                ORDER BY created_at DESC, id DESC

                """,

                (user_id,)

            )

            palettes = []

            for row in cursor.fetchall():

                palette_date = row["date"]

                if hasattr(palette_date, "isoformat"):

                    palette_date = palette_date.isoformat()

                elif palette_date is not None:

                    palette_date = str(palette_date)

                palettes.append({

                    "id": str(row["id"]),

                    "name": row["palette_name"],

                    "colours": decode_palette_colours(row["colours"]),

                    "sourceColour": row["source_colour"],

                    "favourite": bool(row["is_favourite"]),

                    "date": palette_date,

                })

            return no_store_json(palettes)

        # POST: Save a new palette.

        data = request.get_json(silent=True)

        if not isinstance(data, dict):

            return api_error("Invalid palette data.")

        name = data.get("name")

        colours = data.get("colours")

        source_colour = data.get("sourceColour")

        favourite = data.get("favourite", False)

        if not isinstance(name, str) or not name.strip():

            return api_error("Please provide a palette name.")

        name = name.strip()[:100]

        if not valid_palette_colours(colours):

            return api_error(

                "Colours must contain 1–20 valid six-digit HEX codes."

            )

        if source_colour is not None and (

            not isinstance(source_colour, str)

            or not HEX_PATTERN.fullmatch(source_colour)

        ):

            return api_error("Invalid source colour.")

        if not isinstance(favourite, bool):

            return api_error("Invalid favourite value.")

        cursor.execute(

            """

            INSERT INTO saved_palettes

                (user_id, palette_name, source_colour, colours, is_favourite)

            VALUES (%s, %s, %s, %s, %s)

            """,

            (

                user_id,

                name,

                source_colour,

                json.dumps(colours),

                int(favourite)

            )

        )

        connection.commit()

        return no_store_json({

            "success": True,

            "message": "Palette saved successfully.",

            "id": str(cursor.lastrowid)

        }, 201)

    except Exception:

        connection.rollback()

        app.logger.exception("Saved palettes API failed")

        return api_error(

            "Could not process palettes right now.",

            500

        )

    finally:

        close_db_resources(cursor, connection)

@app.route(

    "/api/palettes/<int:palette_id>",

    methods=["PATCH", "DELETE"]

)

@login_required

def palette_item_api(palette_id):

    connection = get_db_or_none()

    if connection is None:

        return api_error(

            "Database connection unavailable.",

            503

        )

    cursor = None

    try:

        cursor = connection.cursor()

        # PATCH: Update favourite status.

        if request.method == "PATCH":

            data = request.get_json(silent=True)

            if not isinstance(data, dict):

                return api_error("Invalid favourite data.")

            favourite = data.get("favourite")

            if not isinstance(favourite, bool):

                return api_error("Invalid favourite value.")

            cursor.execute(

                """

                UPDATE saved_palettes

                SET is_favourite = %s

                WHERE id = %s AND user_id = %s

                """,

                (

                    int(favourite),

                    palette_id,

                    session["user_id"]

                )

            )

            if cursor.rowcount == 0:

                cursor.execute(

                    """

                    SELECT id

                    FROM saved_palettes

                    WHERE id = %s AND user_id = %s

                    LIMIT 1

                    """,

                    (

                        palette_id,

                        session["user_id"]

                    )

                )

                if cursor.fetchone() is None:

                    return api_error("Palette not found.", 404)

            connection.commit()

            return no_store_json({

                "success": True,

                "message": "Favourite updated."

            })

        # DELETE: Delete only the logged-in user's palette.

        cursor.execute(

            """

            DELETE FROM saved_palettes

            WHERE id = %s AND user_id = %s

            """,

            (

                palette_id,

                session["user_id"]

            )

        )

        if cursor.rowcount == 0:

            return api_error("Palette not found.", 404)

        connection.commit()

        return no_store_json({

            "success": True,

            "message": "Palette deleted."

        })

    except Exception:

        connection.rollback()

        app.logger.exception("Palette update failed")

        return api_error(

            "Could not update this palette.",

            500

        )

    finally:

        close_db_resources(cursor, connection)

# -----------------------------------------------------------------------------

# APPLICATION ERROR HANDLING

# -----------------------------------------------------------------------------

@app.errorhandler(413)

def request_entity_too_large(_error):

    if request.path.startswith("/api/"):

        return api_error(

            "The submitted data is too large.",

            413

        )

    return "The submitted file or form is too large.", 413

# -----------------------------------------------------------------------------

# RUN APPLICATION

# -----------------------------------------------------------------------------

if __name__ == "__main__":

    debug_mode = (

        os.getenv("FLASK_DEBUG", "1").lower() in {"1", "true", "yes"}

        and not IS_PRODUCTION

    )

    app.run(debug=debug_mode)