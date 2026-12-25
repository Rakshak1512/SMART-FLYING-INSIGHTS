"""
SMART FLYING INSIGHTS - Backend API Service
Pure REST API service owning the database (SQLite / Supabase-ready),
GPX processing, metrics calculation, authentication, and SMTP email delivery.
"""

import os
import uuid
from urllib.parse import urlparse

from dotenv import load_dotenv
from flask import Flask, jsonify, request
from werkzeug.utils import secure_filename

import auth
from db import get_db
from metrics import parse_gpx, compute_metrics, debrief_text, generate_insights

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)

DATA_DIR = "/tmp/flightdash_data" if os.environ.get("VERCEL") else os.path.join(BASE_DIR, "data")
UPLOAD_DIR = os.path.join(DATA_DIR, "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = {".gpx"}

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "flightdash-backend-secret")

db = get_db(BASE_DIR)

if not auth.mail_sender_configured():
    print(
        "WARNING: MAIL_USERNAME and MAIL_PASSWORD are missing in backend/.env. "
        "Password reset emails will not be sent until configured."
    )


def _generate_remark(m):
    bits = []
    if m["speed_consistency_score"] >= 80:
        bits.append("Good throttle discipline -- speed stayed consistent throughout.")
    elif m["speed_consistency_score"] < 60:
        bits.append("Watch your speed control; there was more variation than I'd like to see.")

    if m["altitude_stability_score"] >= 80:
        bits.append("Altitude holding was smooth and well managed.")
    elif m["altitude_stability_score"] < 50:
        bits.append("Work on holding a steadier altitude during cruise segments.")

    if m["overall_index"] >= 80:
        bits.append("Overall a confident, well-flown sortie. Keep this up.")
    elif m["overall_index"] >= 60:
        bits.append("Solid flight overall -- a couple of areas to tighten up before the next check.")
    else:
        bits.append("Let's debrief this one in detail before your next flight; several basics to revisit.")
    return " ".join(bits)


def _get_or_create_remark(flight):
    remark = db.get_remark(flight["id"])
    if remark is None:
        remark = db.create_remark_if_missing(
            flight["id"],
            "Flight Instructor",
            "Chief Flying Instructor",
            _generate_remark(flight),
        )
    return remark


@app.after_request
def add_cors_headers(response):
    frontend_url = os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000").rstrip("/")
    origin = request.headers.get("Origin", "")
    if origin and origin.rstrip("/") == frontend_url:
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
        response.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization, X-API-Secret"
        response.headers["Access-Control-Allow-Methods"] = "GET, POST, PUT, DELETE, OPTIONS"
    return response


# ============================================================
# HEALTH & CONFIG
# ============================================================

@app.route("/", methods=["GET"])
def index():
    return jsonify({
        "status": "ok",
        "service": "SMART FLYING INSIGHTS Backend API",
        "health": "/api/health",
        "frontend_url": os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000"),
    })


@app.route("/favicon.ico", methods=["GET"])
def favicon():
    return "", 204


@app.route("/api/health", methods=["GET"])
def health():
    return jsonify({
        "status": "ok",
        "service": "backend",
        "db_backend": os.environ.get("DB_BACKEND", "sqlite"),
        "frontend_url": os.environ.get("FRONTEND_URL", "http://127.0.0.1:3000"),
    })


@app.route("/api/config", methods=["GET"])
def public_config():
    return jsonify({"google_client_id": auth.get_google_client_id()})


# ============================================================
# AUTHENTICATION & USERS
# ============================================================

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = auth.normalize_phone(data.get("phone") or "")
    password = data.get("password") or ""
    confirm = data.get("confirm_password") or ""

    if not name or not email or not phone or not password:
        return jsonify({"error": "Please complete all required fields."}), 400
    if not auth.is_valid_email_address(email):
        return jsonify({"error": "Enter a valid email address."}), 400
    if len(password) < 6:
        return jsonify({"error": "Password must be at least 6 characters long."}), 400
    if password != confirm:
        return jsonify({"error": "Passwords do not match."}), 400

    try:
        auth.send_registration_otp(db, email)
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 502

    return jsonify({
        "pending_verification": True,
        "email": email,
        "message": f"A 6-digit verification OTP has been sent to {email}. Enter it below to complete registration.",
    })


@app.route("/api/auth/register/verify", methods=["POST"])
def api_register_verify():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    email = (data.get("email") or "").strip().lower()
    phone = (data.get("phone") or "").strip()
    password = data.get("password") or ""
    otp = (data.get("otp") or "").strip()

    if not name or not email or not phone or not password or not otp:
        return jsonify({"error": "Please enter the verification OTP."}), 400

    ok, error = auth.verify_registration_otp(db, email, otp)
    if not ok:
        return jsonify({"error": error}), 400

    user, error = auth.register_user(db, name, email, phone, password)
    if error:
        return jsonify({"error": error}), 400
    return jsonify({"user": user, "message": "Registration successful. Complete your pilot profile to continue."})


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or {}
    identifier = (data.get("identifier") or "").strip().lower()
    password = data.get("password") or ""
    user = auth.authenticate_user(db, identifier, password)
    if not user:
        return jsonify({"error": "Invalid email or password. Please try again."}), 401
    return jsonify({"user": user})


@app.route("/api/auth/google", methods=["POST"])
def api_google_auth():
    data = request.get_json(silent=True) or {}
    credential = data.get("credential")
    try:
        email, name = auth.verify_google_id_token(credential)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400

    user, is_new = auth.get_or_create_user(db, "google", email)
    if is_new and name:
        user = db.update_user(user["id"], {"name": name})
    return jsonify({"user": user, "is_new": is_new})


@app.route("/api/auth/phone/send-otp", methods=["POST"])
def api_phone_send_otp():
    data = request.get_json(silent=True) or {}
    phone = (data.get("phone") or "").strip()
    if not phone:
        return jsonify({"error": "Please enter a phone number."}), 400
    code = auth.send_otp_demo(db, phone)
    return jsonify({
        "phone": phone,
        "demo_code": code,
        "message": f"Demo mode: your OTP is {code} (in a production system this would be sent by SMS/WhatsApp).",
    })


@app.route("/api/auth/phone/verify-otp", methods=["POST"])
def api_phone_verify_otp():
    data = request.get_json(silent=True) or {}
    phone = (data.get("phone") or "").strip()
    otp = (data.get("otp") or "").strip()
    if not phone:
        return jsonify({"error": "Please request a new OTP first."}), 400
    ok, error = auth.verify_otp(db, phone, otp)
    if not ok:
        return jsonify({"error": error}), 400
    user, is_new = auth.get_or_create_user(db, "phone", phone)
    return jsonify({"user": user, "is_new": is_new})


@app.route("/api/auth/logout/phone-otp", methods=["POST"])
def api_logout_phone_otp():
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    user = db.get_user(int(user_id)) if user_id else None
    if not user:
        return jsonify({"error": "User not found."}), 404
    code = auth.send_otp_demo(db, user["identifier"])
    return jsonify({"message": f"Demo mode: your logout confirmation OTP is {code}."})


@app.route("/api/auth/logout/phone-verify", methods=["POST"])
def api_logout_phone_verify():
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    otp = (data.get("otp") or "").strip()
    user = db.get_user(int(user_id)) if user_id else None
    if not user:
        return jsonify({"error": "User not found."}), 404
    ok, error = auth.verify_otp(db, user["identifier"], otp)
    if not ok:
        return jsonify({"error": error}), 400
    return jsonify({"ok": True})


@app.route("/api/auth/logout/google", methods=["POST"])
def api_logout_google():
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id")
    credential = data.get("credential")
    user = db.get_user(int(user_id)) if user_id else None
    try:
        email, _ = auth.verify_google_id_token(credential)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 400
    if not user or email != user["identifier"]:
        return jsonify({"error": "That doesn't match the account you're logged in as."}), 400
    return jsonify({"ok": True})


@app.route("/api/auth/forgot-password/request", methods=["POST"])
def api_forgot_password_request():
    data = request.get_json(silent=True) or {}
    method = data.get("contact_type", "email")
    contact_value = (data.get("contact_value") or "").strip()
    requester_ip = data.get("requester_ip") or request.remote_addr or "unknown"

    if not contact_value:
        return jsonify({"error": "Please enter your email address or phone number."}), 400
    if method not in {"email", "phone"}:
        return jsonify({"error": "Choose email or SMS delivery."}), 400

    if method == "email":
        contact_value = contact_value.lower()
        if not auth.is_valid_email_address(contact_value):
            return jsonify({"error": "Enter a valid email address."}), 400
        if auth.reset_email_missing_settings():
            return jsonify({
                "error": (
                    "Email reset is not configured. Add MAIL_USERNAME and MAIL_PASSWORD to your local .env file. "
                    "For Gmail, use an App Password and restart the app. SMTP_HOST, SMTP_USERNAME, and SMTP_PASSWORD "
                    "are legacy compatibility keys and may be present but are not required."
                )
            }), 400
        destination_user = db.get_user_by_identifier(contact_value)
    else:
        contact_value = auth.normalize_phone(contact_value)
        if not auth.reset_sms_configured():
            return jsonify({
                "error": (
                    "SMS reset requires a configured Twilio account. Add "
                    + ", ".join(auth.reset_sms_missing_settings())
                    + " to your local .env file and restart the app, or choose Email."
                )
            }), 400
        destination_user = db.get_user_by_phone(contact_value)

    try:
        auth.check_reset_request_limit(db, contact_value, requester_ip)
    except auth.ResetRateLimitError as exc:
        return jsonify({"error": str(exc)}), 429

    user = destination_user
    if method == "email" and not user:
        user = {"identifier": contact_value}

    if user:
        try:
            auth.send_reset_code(db, user["identifier"], method, contact_value)
        except Exception:
            app.logger.exception("Password-reset delivery failed")
            return jsonify({
                "error": "We couldn't send the reset code right now. Please try again later. The email/SMS provider did not accept the reset code."
            }), 502
        return jsonify({
            "sent": True,
            "reset_target": user["identifier"],
            "reset_method": method,
            "message": "If the account exists, a reset code has been sent. Check your inbox (and spam folder).",
        })

    return jsonify({
        "sent": False,
        "message": "If the account exists, a reset code has been sent. Check your inbox (and spam folder).",
    })


@app.route("/api/auth/forgot-password/verify", methods=["POST"])
def api_forgot_password_verify():
    data = request.get_json(silent=True) or {}
    target = data.get("target")
    otp = (data.get("otp") or "").strip()
    if not target:
        return jsonify({"error": "Please start a password reset request first."}), 400
    ok, error = auth.verify_reset_code(db, target, otp)
    if not ok:
        return jsonify({"error": error}), 400
    return jsonify({"verified": True, "valid_seconds": auth.RESET_CODE_VALID_SECONDS})


@app.route("/api/auth/forgot-password/reset", methods=["POST"])
def api_forgot_password_reset():
    data = request.get_json(silent=True) or {}
    target = data.get("target")
    new_password = data.get("password") or ""
    confirm_password = data.get("confirm_password") or ""

    if not target:
        return jsonify({"error": "Code verification expired. Request a new reset code."}), 400
    if len(new_password) < 6:
        return jsonify({"error": "New password must be at least 6 characters long."}), 400
    if new_password != confirm_password:
        return jsonify({"error": "Passwords do not match."}), 400

    updated = auth.update_password_for_identifier(db, target, new_password)
    if not updated and not db.get_user_by_identifier(target):
        return jsonify({
            "error": "Your email is verified, but no account is registered with it yet. Please create an account first.",
            "redirect": "register",
        }), 404
    if not updated:
        return jsonify({"error": "We could not update the password. Please request a new reset code."}), 400
    return jsonify({"ok": True, "message": "Your password has been updated successfully. Please sign in with your new password."})


@app.route("/api/users/<int:user_id>", methods=["GET"])
def api_get_user(user_id):
    user = db.get_user(user_id)
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": user})


@app.route("/api/users/<int:user_id>/profile-setup", methods=["POST"])
def api_profile_setup(user_id):
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    gender = (data.get("gender") or "").strip()
    academic_info = (data.get("academic_info") or "").strip()
    if not name or not gender or not academic_info:
        return jsonify({"error": "Please complete your name, gender preference, and training information."}), 400
    user = auth.complete_profile(db, user_id, name, gender, academic_info)
    if not user:
        return jsonify({"error": "User not found"}), 404
    return jsonify({"user": user})


@app.route("/api/users/<int:user_id>/phone", methods=["POST"])
def api_update_phone(user_id):
    data = request.get_json(silent=True) or {}
    phone = data.get("phone", "")
    saved, error = auth.update_user_phone(db, user_id, phone)
    if not saved:
        return jsonify({"error": error}), 400
    return jsonify({"ok": True, "message": "Recovery phone number saved."})


# ============================================================
# FLIGHTS, DASHBOARD, TRENDS, REPORTS, ADMIN
# ============================================================

@app.route("/api/dashboard/<int:user_id>", methods=["GET"])
def api_dashboard(user_id):
    flights = db.list_flights_for_user(user_id)
    total_flights = len(flights)
    total_hours = sum(f["duration_s"] for f in flights) / 3600
    total_distance = sum(f["total_distance_km"] for f in flights)
    avg_perf_index = (
        sum(f["overall_index"] for f in flights) / total_flights
        if total_flights else 0
    )
    avg_stability = (
        sum((f["flight_stability_score"] + f["altitude_stability_score"]) / 2 for f in flights) / total_flights
        if total_flights else 0
    )
    return jsonify({
        "total_flights": total_flights,
        "total_hours": round(total_hours, 1),
        "total_distance": round(total_distance, 1),
        "avg_perf_index": round(avg_perf_index, 1),
        "avg_stability": round(avg_stability, 1),
    })


@app.route("/api/flights", methods=["GET"])
def api_list_flights():
    user_id = request.args.get("user_id", type=int)
    if not user_id:
        return jsonify({"error": "user_id is required"}), 400
    flights = db.list_flights_for_user(user_id)
    return jsonify({"flights": flights})


@app.route("/api/flights/upload", methods=["POST"])
def api_upload_flight():
    user_id = request.form.get("user_id", type=int)
    if not user_id:
        return jsonify({"error": "user_id is required"}), 400

    file = request.files.get("gpx_file")
    if file is None or file.filename == "":
        return jsonify({"error": "Please choose a .gpx file to upload."}), 400

    ext = os.path.splitext(file.filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        return jsonify({"error": "Only .gpx files are supported."}), 400

    stored_name = f"{uuid.uuid4().hex}.gpx"
    stored_path = os.path.join(UPLOAD_DIR, stored_name)
    file.save(stored_path)

    try:
        points = parse_gpx(stored_path)
        if len(points) < 2:
            raise ValueError("File has fewer than 2 track points")
        flight_number = db.get_next_flight_number(user_id)
        m = compute_metrics(points, 0, f"Flight {flight_number}")
        m["debrief"] = debrief_text(m)
        m["insights"] = generate_insights(m)
        m["plan"] = None
    except Exception:
        if os.path.exists(stored_path):
            os.remove(stored_path)
        return jsonify({
            "error": "That file doesn't look like a valid GPX track with timestamped points. Please check it and try again."
        }), 400

    created = db.create_flight({
        "user_id": user_id,
        "flight_number": flight_number,
        "original_filename": secure_filename(file.filename),
        "stored_filename": stored_name,
        "is_base_flight": False,
        "metrics": m,
    })
    return jsonify({
        "flight": created,
        "message": f"Flight {created['display_id']} processed successfully from {secure_filename(file.filename)}.",
    })


@app.route("/api/flights/<int:flight_id>", methods=["GET"])
def api_get_flight(flight_id):
    user_id = request.args.get("user_id", type=int)
    if not user_id:
        return jsonify({"error": "user_id is required"}), 400
    user_flights = db.list_flights_for_user(user_id)
    flight_numbers = {f["id"]: f["display_id"] for f in user_flights}
    if flight_id not in flight_numbers:
        return jsonify({"error": "Flight not found"}), 404
    flight = next(f for f in user_flights if f["id"] == flight_id)
    remark = _get_or_create_remark(flight)
    return jsonify({
        "flight": flight,
        "remark": remark,
        "all_flights": list(flight_numbers.keys()),
        "flight_numbers": {str(k): v for k, v in flight_numbers.items()},
    })


@app.route("/api/flights/<int:flight_id>/delete", methods=["POST", "DELETE"])
def api_delete_flight(flight_id):
    data = request.get_json(silent=True) or {}
    user_id = data.get("user_id") or request.args.get("user_id", type=int)
    if not user_id:
        return jsonify({"error": "user_id is required"}), 400

    user_flights = db.list_flights_for_user(int(user_id))
    target = next((f for f in user_flights if f["id"] == flight_id), None)
    if not target or not target.get("is_upload"):
        return jsonify({"error": "That flight is not available in your account."}), 404

    display_id = target["display_id"]
    stored_filename = target.get("stored_filename")
    db.delete_flight(flight_id)
    if stored_filename:
        gpx_path = os.path.join(UPLOAD_DIR, stored_filename)
        if os.path.exists(gpx_path):
            os.remove(gpx_path)

    return jsonify({
        "ok": True,
        "message": f"Flight {display_id} and all of its related data has been permanently deleted.",
    })


@app.route("/api/trends/<int:user_id>", methods=["GET"])
def api_trends(user_id):
    flights = db.list_flights_for_user(user_id)
    series = {
        "labels": [f"Flight {f['display_id']}" for f in flights],
        "overall_index": [f["overall_index"] for f in flights],
        "stability": [round((f["flight_stability_score"] + f["altitude_stability_score"]) / 2, 1) for f in flights],
        "avg_speed": [f["avg_speed_kmh"] for f in flights],
        "duration_min": [round(f["duration_s"] / 60, 1) for f in flights],
    }
    return jsonify({"series": series, "flights": flights})


@app.route("/api/report/full/<int:user_id>", methods=["GET"])
def api_full_report(user_id):
    user = db.get_user(user_id) or {}
    flights = db.list_flights_for_user(user_id)
    for f in flights:
        f["remark"] = _get_or_create_remark(f)

    n = len(flights)
    summary = {
        "total_flights": n,
        "total_hours": round(sum(f["duration_s"] for f in flights) / 3600, 2),
        "total_distance_km": round(sum(f["total_distance_km"] for f in flights), 1),
        "avg_perf_index": round(sum(f["overall_index"] for f in flights) / n, 1) if n else 0,
        "avg_stability": round(
            sum((f["flight_stability_score"] + f["altitude_stability_score"]) / 2 for f in flights) / n, 1
        ) if n else 0,
    }
    trends = {
        "labels": [f"Flight {f['display_id']}" for f in flights],
        "overall_index": [f["overall_index"] for f in flights],
        "stability": [round((f["flight_stability_score"] + f["altitude_stability_score"]) / 2, 1) for f in flights],
        "avg_speed": [f["avg_speed_kmh"] for f in flights],
        "duration_min": [round(f["duration_s"] / 60, 1) for f in flights],
    }
    profile_info = {
        "pilot_id": "PLT-%04d" % user.get("id", 0),
        "name": user.get("name") or "",
        "gender": user.get("gender") or "",
        "academic_info": user.get("academic_info") or "",
        "login_method": user.get("login_method") or "",
        "identifier": user.get("identifier") or "",
        "created_at": (user.get("created_at") or "")[:10],
    }
    return jsonify({"profile": profile_info, "summary": summary, "trends": trends, "flights": flights})


@app.route("/api/admin/overview", methods=["GET"])
def api_admin_overview():
    user_id = request.args.get("user_id", type=int)
    if not user_id or not auth.is_user_admin(db, user_id):
        return jsonify({"error": "You do not have admin access."}), 403
    users = auth.get_all_users(db)
    flights = db.list_all_flights()
    return jsonify({
        "users": users,
        "total_users": len(users),
        "total_flights": len(flights),
        "total_hours": round(sum(f["duration_s"] for f in flights) / 3600, 1),
    })


if __name__ == "__main__":
    db.init_schema()
    auth.ensure_default_admin(db)
    backend_url = os.environ.get("BACKEND_URL", "http://127.0.0.1:5000")
    parsed = urlparse(backend_url)
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or 5000
    app.run(debug=True, use_reloader=False, host=host, port=port)
