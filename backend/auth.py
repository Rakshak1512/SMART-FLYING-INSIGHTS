"""
auth.py
Authentication, OTP, and password-reset helpers backed by the unified
DatabaseRepository (SQLite locally, Supabase-ready for cloud).
"""

import base64
import hashlib
import hmac
import os
import random
import re
import secrets
import smtplib
import ssl
import time
from email.message import EmailMessage
from email.utils import parseaddr
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from werkzeug.security import check_password_hash, generate_password_hash

OTP_VALID_SECONDS = 300  # 5 minutes
RESET_CODE_VALID_SECONDS = 600
RESET_CODE_MAX_ATTEMPTS = 5
RESET_REQUEST_WINDOW_SECONDS = 900
RESET_REQUEST_MAX_PER_ACCOUNT = 3
RESET_REQUEST_MAX_PER_IP = 10


class ResetRateLimitError(RuntimeError):
    pass


def get_google_client_id() -> str:
    return os.environ.get(
        "GOOGLE_CLIENT_ID",
        "PASTE_YOUR_GOOGLE_CLIENT_ID_HERE.apps.googleusercontent.com",
    )


def _get_reset_pepper() -> bytes:
    pepper = os.environ.get("RESET_CODE_PEPPER", "")
    if pepper:
        return pepper.encode("utf-8")
    return b"flightdash-default-reset-pepper-change-in-env"


def ensure_default_admin(db):
    admin_email = "admin@flightdebrief.app"
    user = db.get_user_by_identifier(admin_email)
    if user:
        if user.get("is_admin") == 1 and user.get("name"):
            return
        db.update_user(
            user["id"],
            {"is_admin": 1, "name": user.get("name") or "Administrator"},
        )
        return

    db.create_user(
        login_method="email",
        identifier=admin_email,
        name="Administrator",
        password_hash=generate_password_hash("admin123"),
        is_admin=1,
        profile_complete=1,
    )


def is_user_admin(db, user_id):
    user = db.get_user(user_id)
    return bool(user and user.get("is_admin") == 1)


def get_all_users(db):
    return db.get_all_users()


def get_or_create_user(db, login_method, identifier):
    """Returns (user_dict, is_new_user)."""
    existing = db.get_user_by_identifier(identifier)
    if existing:
        return existing, False
    created = db.create_user(
        login_method=login_method,
        identifier=identifier,
        profile_complete=0,
    )
    return created, True


def normalize_phone(phone):
    return "".join(
        character for character in (phone or "").strip()
        if character.isdigit() or character == "+"
    )


def update_user_phone(db, user_id, phone):
    normalized = normalize_phone(phone)
    digits = normalized.lstrip("+")
    if not normalized.startswith("+") or not digits.isdigit() or not 8 <= len(digits) <= 15:
        return False, "Enter a phone number in international format, for example +15551234567."

    if db.is_phone_taken(normalized, user_id):
        return False, "That phone number is already linked to another account."
    db.update_user(user_id, {"phone": normalized})
    return True, None


def complete_profile(db, user_id, name, gender, academic_info):
    profile_complete = 1 if (name and gender and academic_info) else 0
    return db.update_user(
        user_id,
        {
            "name": name,
            "gender": gender,
            "academic_info": academic_info,
            "profile_complete": profile_complete,
        },
    )


def register_user(db, name, email, phone, password):
    name = (name or "").strip()
    email = (email or "").strip().lower()
    phone = normalize_phone(phone)
    if not name or not email or not phone or not password:
        return None, "Please complete the full registration form."
    if len(password) < 6:
        return None, "Password must be at least 6 characters long."

    password_hash = generate_password_hash(password)
    existing = db.get_user_by_identifier(email)
    if existing:
        updated = db.update_user(
            existing["id"],
            {"name": name, "password_hash": password_hash, "phone": phone},
        )
        return updated, None

    created = db.create_user(
        login_method="email",
        identifier=email,
        name=name,
        password_hash=password_hash,
        phone=phone,
        profile_complete=0,
    )
    return created, None


def authenticate_user(db, identifier, password):
    identifier = (identifier or "").strip().lower()
    if not identifier or not password:
        return None
    user = db.get_user_by_identifier(identifier)
    if user and user.get("password_hash") and check_password_hash(user["password_hash"], password):
        return user
    return None


def send_otp_demo(db, phone):
    code = f"{random.randint(0, 999999):06d}"
    code_hash = hmac.new(_get_reset_pepper(), code.encode(), hashlib.sha256).hexdigest()
    db.save_auth_token(
        target=phone,
        token_type="phone_otp",
        delivery_method="demo",
        code_hash=code_hash,
        expires_at=time.time() + OTP_VALID_SECONDS,
    )
    return code


def verify_otp(db, phone, code):
    entry = db.get_auth_token(phone, "phone_otp")
    if not entry:
        return False, "No OTP was requested for this number. Please request a new one."
    if time.time() > entry["expires_at"]:
        db.delete_auth_token(phone, "phone_otp")
        return False, "This OTP has expired. Please request a new one."
    candidate_hash = hmac.new(
        _get_reset_pepper(), (code or "").strip().encode(), hashlib.sha256
    ).hexdigest()
    if not hmac.compare_digest(entry["code_hash"], candidate_hash):
        return False, "Incorrect OTP. Please check and try again."
    db.delete_auth_token(phone, "phone_otp")
    return True, None


def mail_sender_configured():
    username = os.environ.get("SMTP_USERNAME") or os.environ.get("MAIL_USERNAME")
    password = os.environ.get("SMTP_PASSWORD") or os.environ.get("MAIL_PASSWORD")
    return bool(username and password)


def reset_email_configured():
    return mail_sender_configured()


def reset_email_missing_settings():
    missing = []
    if not (os.environ.get("SMTP_USERNAME") or os.environ.get("MAIL_USERNAME")):
        missing.append("MAIL_USERNAME")
    if not (os.environ.get("SMTP_PASSWORD") or os.environ.get("MAIL_PASSWORD")):
        missing.append("MAIL_PASSWORD")
    return list(dict.fromkeys(missing))


def reset_sms_configured():
    return all(
        os.environ.get(key)
        for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")
    )


def reset_sms_missing_settings():
    return [
        key for key in ("TWILIO_ACCOUNT_SID", "TWILIO_AUTH_TOKEN", "TWILIO_FROM_NUMBER")
        if not os.environ.get(key)
    ]


def is_valid_email_address(email):
    email = (email or "").strip()
    parsed_name, parsed_email = parseaddr(email)
    return (
        len(email) <= 254
        and not parsed_name
        and parsed_email == email
        and re.fullmatch(
            r"[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[A-Za-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
            r"@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
            r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+",
            email,
        ) is not None
    )


def send_reset_email(email, code):
    host = os.environ.get("SMTP_HOST") or os.environ.get("MAIL_HOST") or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT") or os.environ.get("MAIL_PORT") or "587")
    username = os.environ.get("SMTP_USERNAME") or os.environ.get("MAIL_USERNAME")
    password = (os.environ.get("SMTP_PASSWORD") or os.environ.get("MAIL_PASSWORD") or "").replace(" ", "")
    sender = os.environ.get("SMTP_FROM") or os.environ.get("MAIL_FROM") or username

    if not username or not password:
        raise RuntimeError("MAIL_USERNAME and MAIL_PASSWORD must be configured in .env.")

    message = EmailMessage()
    message["Subject"] = "Your SMART FLYING INSIGHTS password reset code"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"Your SMART FLYING INSIGHTS password reset code is {code}. "
        f"It expires in {RESET_CODE_VALID_SECONDS // 60} minutes. If you did not request this, ignore this email."
    )

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
            server.login(username, password)
            server.send_message(message)
    except smtplib.SMTPException as exc:
        print(f"[SMTP] Password reset email failed for {email}: {exc}")
        raise RuntimeError("The reset code could not be sent right now. Please try again later.") from exc
    except OSError as exc:
        print(f"[SMTP] Network failure while sending reset email to {email}: {exc}")
        raise RuntimeError("The reset code could not be sent right now. Please try again later.") from exc


def send_reset_sms(phone, code):
    account_sid = os.environ["TWILIO_ACCOUNT_SID"]
    auth_token = os.environ["TWILIO_AUTH_TOKEN"]
    from_number = os.environ["TWILIO_FROM_NUMBER"]
    endpoint = f"https://api.twilio.com/2010-04-01/Accounts/{account_sid}/Messages.json"
    credentials = base64.b64encode(f"{account_sid}:{auth_token}".encode()).decode()
    request = Request(
        endpoint,
        data=urlencode({
            "To": normalize_phone(phone),
            "From": from_number,
            "Body": f"Your SMART FLYING INSIGHTS password reset code is {code}. It expires in 10 minutes.",
        }).encode(),
        headers={
            "Authorization": f"Basic {credentials}",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    with urlopen(request, timeout=15) as response:
        response.read()


def check_reset_request_limit(db, identifier, requester_ip):
    now = time.time()
    window_start = now - RESET_REQUEST_WINDOW_SECONDS
    checks = (
        ("account", identifier, RESET_REQUEST_MAX_PER_ACCOUNT),
        ("ip", requester_ip, RESET_REQUEST_MAX_PER_IP),
    )
    for scope, key, limit in checks:
        count = db.prune_and_count_rate_limit(scope, key, window_start)
        if count >= limit:
            raise ResetRateLimitError(
                "Too many reset requests. Please wait 15 minutes before trying again."
            )
    for scope, key, _ in checks:
        db.record_rate_limit(scope, key, now)


def send_reset_code(db, identifier, delivery_method, destination):
    account_identifier = (identifier or "").strip().lower()
    contact = (destination or "").strip()
    if not account_identifier or not contact:
        raise ValueError("An account and reset destination are required.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    if delivery_method == "email":
        send_reset_email(contact.lower(), code)
    elif delivery_method == "phone":
        send_reset_sms(contact, code)
    else:
        raise ValueError("Unsupported password reset delivery method.")
    code_hash = hmac.new(_get_reset_pepper(), code.encode(), hashlib.sha256).hexdigest()
    db.save_auth_token(
        target=account_identifier,
        token_type="password_reset",
        delivery_method=delivery_method,
        code_hash=code_hash,
        expires_at=time.time() + RESET_CODE_VALID_SECONDS,
    )


def verify_reset_code(db, value, code):
    key = (value or "").strip().lower()
    entry = db.get_auth_token(key, "password_reset")
    if not entry:
        return False, "The reset code is invalid or expired. Request a new code and try again."
    if time.time() > entry["expires_at"]:
        db.delete_auth_token(key, "password_reset")
        return False, "The reset code is invalid or expired. Request a new code and try again."
    attempts = db.increment_auth_token_attempts(entry["id"])
    candidate_hash = hmac.new(
        _get_reset_pepper(),
        (code or "").strip().encode(),
        hashlib.sha256,
    ).hexdigest()
    if attempts > RESET_CODE_MAX_ATTEMPTS or not hmac.compare_digest(entry["code_hash"], candidate_hash):
        if attempts >= RESET_CODE_MAX_ATTEMPTS:
            db.delete_auth_token(key, "password_reset")
        return False, "The reset code is invalid or expired. Request a new code and try again."
    db.delete_auth_token(key, "password_reset")
    return True, None


def send_registration_otp(db, email):
    email = (email or "").strip().lower()
    if not is_valid_email_address(email):
        raise ValueError("Enter a valid email address.")
    code = f"{secrets.randbelow(1_000_000):06d}"
    host = os.environ.get("SMTP_HOST") or os.environ.get("MAIL_HOST") or "smtp.gmail.com"
    port = int(os.environ.get("SMTP_PORT") or os.environ.get("MAIL_PORT") or "587")
    username = os.environ.get("SMTP_USERNAME") or os.environ.get("MAIL_USERNAME")
    password = (os.environ.get("SMTP_PASSWORD") or os.environ.get("MAIL_PASSWORD") or "").replace(" ", "")
    sender = os.environ.get("SMTP_FROM") or os.environ.get("MAIL_FROM") or username

    if not username or not password:
        raise RuntimeError("MAIL_USERNAME and MAIL_PASSWORD must be configured in backend/.env.")

    message = EmailMessage()
    message["Subject"] = "Your SMART FLYING INSIGHTS account verification code"
    message["From"] = sender
    message["To"] = email
    message.set_content(
        f"Your SMART FLYING INSIGHTS account verification OTP is {code}. "
        f"It expires in {RESET_CODE_VALID_SECONDS // 60} minutes."
    )

    try:
        with smtplib.SMTP(host, port, timeout=15) as server:
            server.ehlo()
            server.starttls(context=ssl.create_default_context())
            server.ehlo()
            server.login(username, password)
            server.send_message(message)
    except (smtplib.SMTPException, OSError) as exc:
        print(f"[SMTP] Registration OTP email failed for {email}: {exc}")
        raise RuntimeError("Could not send verification OTP email right now. Please try again.") from exc

    code_hash = hmac.new(_get_reset_pepper(), code.encode(), hashlib.sha256).hexdigest()
    db.save_auth_token(
        target=email,
        token_type="registration",
        delivery_method="email",
        code_hash=code_hash,
        expires_at=time.time() + RESET_CODE_VALID_SECONDS,
    )


def verify_registration_otp(db, email, code):
    key = (email or "").strip().lower()
    entry = db.get_auth_token(key, "registration")
    if not entry:
        return False, "The verification OTP is invalid or expired. Please register again."
    if time.time() > entry["expires_at"]:
        db.delete_auth_token(key, "registration")
        return False, "The verification OTP has expired. Please register again."
    attempts = db.increment_auth_token_attempts(entry["id"])
    candidate_hash = hmac.new(
        _get_reset_pepper(),
        (code or "").strip().encode(),
        hashlib.sha256,
    ).hexdigest()
    if attempts > RESET_CODE_MAX_ATTEMPTS or not hmac.compare_digest(entry["code_hash"], candidate_hash):
        if attempts >= RESET_CODE_MAX_ATTEMPTS:
            db.delete_auth_token(key, "registration")
        return False, "Incorrect verification OTP. Please check and try again."
    db.delete_auth_token(key, "registration")
    return True, None


def update_password_for_identifier(db, identifier, password):
    identifier = (identifier or "").strip().lower()
    if not identifier or len(password) < 6:
        return False
    user = db.get_user_by_identifier(identifier)
    if not user:
        return False
    db.update_user(user["id"], {"password_hash": generate_password_hash(password)})
    return True


def verify_google_id_token(credential):
    from google.oauth2 import id_token as google_id_token
    from google.auth.transport import requests as google_requests

    client_id = get_google_client_id()
    if client_id.startswith("PASTE_YOUR"):
        raise ValueError(
            "Google Sign-In isn't configured yet -- add your own Client ID in backend/.env."
        )
    idinfo = google_id_token.verify_oauth2_token(
        credential, google_requests.Request(), client_id
    )
    return idinfo.get("email"), idinfo.get("name")
