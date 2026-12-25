"""
SMART FLYING INSIGHTS - Frontend Web Service
Serves the UI (Jinja2 templates + static assets) and communicates with
the Backend API service over HTTP using BACKEND_URL from frontend/.env.
"""

import functools
import os

import requests
from dotenv import load_dotenv
from flask import (
    Flask,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from markupsafe import Markup

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=True)

BACKEND_URL = os.environ.get("BACKEND_URL", "http://127.0.0.1:5000").rstrip("/")

app = Flask(__name__)
app.secret_key = "flightdash-frontend-session-key"

_HTTP_TIMEOUT = 20


def _api(method, path, **kwargs):
    url = f"{BACKEND_URL}{path}"
    kwargs.setdefault("timeout", _HTTP_TIMEOUT)
    resp = requests.request(method, url, **kwargs)
    try:
        payload = resp.json()
    except ValueError:
        payload = {}
    return resp.status_code, payload


def _get_current_user():
    user_id = session.get("user_id")
    if not user_id:
        return None
    try:
        status, data = _api("GET", f"/api/users/{user_id}")
        if status == 200:
            return data.get("user")
    except requests.RequestException:
        return None
    return None


def login_required(view):
    @functools.wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            return redirect(url_for("login", next=request.path))
        user = _get_current_user()
        if not user:
            session.clear()
            return redirect(url_for("login", next=request.path))
        profile_incomplete = user and (
            not user.get("profile_complete")
            or not user.get("name")
            or not user.get("gender")
            or not user.get("academic_info")
        )
        if profile_incomplete and not user.get("is_admin") and request.endpoint != "profile_setup":
            return redirect(url_for("profile_setup"))
        return view(*args, **kwargs)
    return wrapped


@app.context_processor
def inject_current_user():
    user = _get_current_user()
    google_client_id = ""
    try:
        status, data = _api("GET", "/api/config")
        if status == 200:
            google_client_id = data.get("google_client_id", "")
    except requests.RequestException:
        pass
    return {"current_user": user, "google_client_id": google_client_id}


def gauge_svg(score, color="amber", big=False):
    """Render a small circular progress gauge as inline SVG for a 0-100 score."""
    score = max(0, min(100, score))
    size = 92 if big else 78
    stroke = 8
    radius = (size / 2) - stroke
    circumference = 2 * 3.14159265 * radius
    offset = circumference * (1 - score / 100)
    stroke_color = "#4FA48C" if color == "green" else "#E8A33D"
    cx = cy = size / 2
    svg = f"""
    <svg width="{size}" height="{size}" viewBox="0 0 {size} {size}" style="transform:rotate(-90deg)">
      <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="rgba(237,230,214,0.14)" stroke-width="{stroke}"/>
      <circle cx="{cx}" cy="{cy}" r="{radius}" fill="none" stroke="{stroke_color}" stroke-width="{stroke}"
        stroke-linecap="round" stroke-dasharray="{circumference:.2f}" stroke-dashoffset="{offset:.2f}"/>
      <text x="{cx}" y="{cy}" fill="{stroke_color}" font-family="JetBrains Mono, monospace"
        font-size="{'20' if big else '17'}" font-weight="700" text-anchor="middle" dominant-baseline="central"
        transform="rotate(90 {cx} {cy})">{score:.0f}</text>
    </svg>
    """
    return Markup(svg)


app.jinja_env.globals["gauge_svg"] = gauge_svg


# ============================================================
# PUBLIC LANDING PAGE + AUTH FLOWS
# ============================================================

@app.route("/")
def home():
    return render_template("home.html")


@app.route("/about")
def about_us():
    return render_template("home.html", current_section="about")


@app.route("/features")
def features():
    return render_template("home.html", current_section="features")


@app.route("/contact")
def contact_us():
    return render_template("home.html", current_section="contact")


@app.route("/register", methods=["GET", "POST"])
def register():
    stage = request.args.get("stage")
    if request.method == "POST":
        submit_type = request.form.get("submit_type", "request")
        if submit_type == "resend":
            pending = session.get("pending_registration")
            if not pending:
                flash("Please fill in your registration details first.")
                return redirect(url_for("register"))
            status, data = _api(
                "POST",
                "/api/auth/register",
                json={
                    "name": pending["name"],
                    "email": pending["email"],
                    "phone": pending["phone"],
                    "password": pending["password"],
                    "confirm_password": pending["password"],
                },
            )
            if status != 200:
                flash(data.get("error", "Could not resend verification OTP."))
            else:
                flash(f"A new 6-digit verification OTP has been sent to {pending['email']}.")
            return redirect(url_for("register", stage="verify"))

        if submit_type == "verify":
            pending = session.get("pending_registration")
            if not pending:
                flash("Please fill in your registration details first.")
                return redirect(url_for("register"))
            status, data = _api(
                "POST",
                "/api/auth/register/verify",
                json={
                    "name": pending["name"],
                    "email": pending["email"],
                    "phone": pending["phone"],
                    "password": pending["password"],
                    "otp": request.form.get("otp", ""),
                },
            )
            if status != 200:
                flash(data.get("error", "Verification failed."))
                return redirect(url_for("register", stage="verify"))

            session.pop("pending_registration", None)
            session["user_id"] = data["user"]["id"]
            session["login_method"] = "email"
            flash(data.get("message", "Registration successful. Complete your pilot profile to continue."))
            return redirect(url_for("profile_setup"))

        payload = {
            "name": request.form.get("name", ""),
            "email": request.form.get("email", ""),
            "phone": request.form.get("phone", ""),
            "password": request.form.get("password", ""),
            "confirm_password": request.form.get("confirm_password", ""),
        }
        status, data = _api("POST", "/api/auth/register", json=payload)
        if status != 200:
            flash(data.get("error", "Registration failed."))
            return redirect(url_for("register"))

        session["pending_registration"] = {
            "name": payload["name"],
            "email": data.get("email", payload["email"]),
            "phone": payload["phone"],
            "password": payload["password"],
        }
        flash(data.get("message", "Verification OTP sent to your email."))
        return redirect(url_for("register", stage="verify"))

    return render_template("register.html", stage=stage, pending=session.get("pending_registration"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        status, data = _api(
            "POST",
            "/api/auth/login",
            json={
                "identifier": request.form.get("identifier", ""),
                "password": request.form.get("password", ""),
            },
        )
        if status != 200:
            flash(data.get("error", "Invalid email or password. Please try again."))
            return redirect(url_for("login"))
        session["user_id"] = data["user"]["id"]
        session["login_method"] = "email"
        return redirect(url_for("dashboard"))

    if session.get("user_id"):
        return redirect(url_for("dashboard"))
    return render_template("login.html")


@app.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    stage = request.args.get("stage")

    if request.method == "POST":
        submit_type = request.form.get("submit_type")
        if submit_type == "request":
            session.pop("reset_target", None)
            session.pop("reset_verified_target", None)
            session.pop("reset_verified_until", None)

            status, data = _api(
                "POST",
                "/api/auth/forgot-password/request",
                json={
                    "contact_type": request.form.get("contact_type", "email"),
                    "contact_value": request.form.get("contact_value", ""),
                    "requester_ip": request.remote_addr or "unknown",
                },
            )
            if status >= 400:
                flash(data.get("error", "Could not process password reset request."))
                return redirect(url_for("forgot_password"))

            if data.get("sent"):
                session["reset_target"] = data.get("reset_target")
                session["reset_method"] = data.get("reset_method", "email")
                flash(data.get("message"))
                return redirect(url_for("forgot_password", stage="verify"))

            session.pop("reset_method", None)
            flash(data.get("message"))
            return redirect(url_for("forgot_password"))

        if submit_type == "resend":
            target = session.get("reset_target")
            method = session.get("reset_method", "email")
            if not target:
                flash("Please start a password reset request first.")
                return redirect(url_for("forgot_password"))
            status, data = _api(
                "POST",
                "/api/auth/forgot-password/request",
                json={
                    "contact_type": method,
                    "contact_value": target,
                    "requester_ip": request.remote_addr or "unknown",
                },
            )
            if status >= 400:
                flash(data.get("error", "Could not resend reset code."))
            else:
                flash("A new reset code has been sent. Check your inbox (and spam folder).")
            return redirect(url_for("forgot_password", stage="verify"))

        if submit_type == "verify":
            target = session.get("reset_target")
            if not target:
                flash("Please start a password reset request first.")
                return redirect(url_for("forgot_password"))
            status, data = _api(
                "POST",
                "/api/auth/forgot-password/verify",
                json={"target": target, "otp": request.form.get("otp", "")},
            )
            if status != 200:
                flash(data.get("error", "Invalid or expired reset code."))
                return redirect(url_for("forgot_password", stage="verify"))
            session.pop("reset_target", None)
            session["reset_verified_target"] = target
            return redirect(url_for("forgot_password", stage="reset"))

        if submit_type == "reset":
            target = session.get("reset_verified_target")
            if not target:
                flash("Code verification expired. Request a new reset code.")
                return redirect(url_for("forgot_password"))
            status, data = _api(
                "POST",
                "/api/auth/forgot-password/reset",
                json={
                    "target": target,
                    "password": request.form.get("password", ""),
                    "confirm_password": request.form.get("confirm_password", ""),
                },
            )
            if status != 200:
                flash(data.get("error", "Could not update password."))
                if data.get("redirect") == "register":
                    session.pop("reset_verified_target", None)
                    session.pop("reset_method", None)
                    return redirect(url_for("register"))
                return redirect(url_for("forgot_password", stage="reset"))

            session.pop("reset_verified_target", None)
            session.pop("reset_method", None)
            flash(data.get("message"))
            return redirect(url_for("login"))

    return render_template(
        "forgot_password.html",
        stage=stage,
        reset_method=session.get("reset_method", "email"),
    )


@app.route("/auth/google/callback", methods=["POST"])
def auth_google_callback():
    status, data = _api(
        "POST",
        "/api/auth/google",
        json={"credential": request.form.get("credential")},
    )
    if status != 200:
        flash(data.get("error", "Google sign-in failed."))
        return redirect(url_for("login"))
    user = data["user"]
    session["user_id"] = user["id"]
    session["login_method"] = "google"
    return redirect(url_for("profile_setup") if not user.get("profile_complete") else url_for("dashboard"))


@app.route("/auth/phone/send-otp", methods=["POST"])
def auth_phone_send_otp():
    phone = request.form.get("phone", "").strip()
    status, data = _api("POST", "/api/auth/phone/send-otp", json={"phone": phone})
    if status != 200:
        flash(data.get("error", "Please enter a phone number."))
        return redirect(url_for("login"))
    session["pending_phone"] = phone
    flash(data.get("message"))
    return redirect(url_for("login", stage="verify"))


@app.route("/auth/phone/verify-otp", methods=["POST"])
def auth_phone_verify_otp():
    phone = session.get("pending_phone")
    if not phone:
        flash("Please request a new OTP first.")
        return redirect(url_for("login"))
    status, data = _api(
        "POST",
        "/api/auth/phone/verify-otp",
        json={"phone": phone, "otp": request.form.get("otp", "")},
    )
    if status != 200:
        flash(data.get("error", "Invalid OTP."))
        return redirect(url_for("login", stage="verify"))
    session.pop("pending_phone", None)
    user = data["user"]
    session["user_id"] = user["id"]
    session["login_method"] = "phone"
    return redirect(url_for("profile_setup") if not user.get("profile_complete") else url_for("dashboard"))


@app.route("/profile/setup", methods=["GET", "POST"])
def profile_setup():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    user = _get_current_user()

    if request.method == "POST":
        status, data = _api(
            "POST",
            f"/api/users/{session['user_id']}/profile-setup",
            json={
                "name": request.form.get("name", ""),
                "gender": request.form.get("gender", ""),
                "academic_info": request.form.get("academic_info", ""),
            },
        )
        if status != 200:
            flash(data.get("error", "Please complete your profile."))
            return redirect(url_for("profile_setup"))
        return redirect(url_for("dashboard"))

    return render_template("profile_setup.html", user=user)


@app.route("/logout")
def logout():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    method = session.get("login_method")
    if method == "phone":
        status, data = _api(
            "POST",
            "/api/auth/logout/phone-otp",
            json={"user_id": session["user_id"]},
        )
        if status == 200:
            flash(data.get("message"))
        return render_template("logout_confirm.html", method="phone")
    if method == "google":
        return render_template("logout_confirm.html", method="google")
    session.clear()
    return redirect(url_for("login"))


@app.route("/logout/confirm/phone", methods=["POST"])
def logout_confirm_phone():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    status, data = _api(
        "POST",
        "/api/auth/logout/phone-verify",
        json={"user_id": session["user_id"], "otp": request.form.get("otp", "")},
    )
    if status != 200:
        flash(data.get("error", "Invalid OTP."))
        return render_template("logout_confirm.html", method="phone")
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


@app.route("/logout/confirm/google", methods=["POST"])
def logout_confirm_google():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    status, data = _api(
        "POST",
        "/api/auth/logout/google",
        json={"user_id": session["user_id"], "credential": request.form.get("credential")},
    )
    if status != 200:
        flash(data.get("error", "Google verification failed."))
        return render_template("logout_confirm.html", method="google")
    session.clear()
    flash("You have been logged out.")
    return redirect(url_for("login"))


# ============================================================
# DASHBOARD, FLIGHTS, UPLOAD, DETAIL, COMPARE, TRENDS, REPORTS
# ============================================================

@app.route("/dashboard")
@login_required
def dashboard():
    _, data = _api("GET", f"/api/dashboard/{session['user_id']}")
    return render_template(
        "dashboard.html",
        total_flights=data.get("total_flights", 0),
        total_hours=data.get("total_hours", 0),
        total_distance=data.get("total_distance", 0),
        avg_perf_index=data.get("avg_perf_index", 0),
        avg_stability=data.get("avg_stability", 0),
    )


@app.route("/flights")
@login_required
def flights_list():
    _, data = _api("GET", "/api/flights", params={"user_id": session["user_id"]})
    return render_template("flights.html", flights=data.get("flights", []))


@app.route("/upload", methods=["GET", "POST"])
@login_required
def upload():
    if request.method == "GET":
        return render_template("upload.html")

    file = request.files.get("gpx_file")
    if file is None or file.filename == "":
        flash("Please choose a .gpx file to upload.")
        return redirect(url_for("upload"))

    status, data = _api(
        "POST",
        "/api/flights/upload",
        data={"user_id": str(session["user_id"])},
        files={"gpx_file": (file.filename, file.stream, file.mimetype or "application/gpx+xml")},
    )
    if status != 200:
        flash(data.get("error", "Upload failed."))
        return redirect(url_for("upload"))

    flash(data.get("message", "Flight uploaded successfully."))
    return redirect(url_for("flight_detail", flight_id=data["flight"]["id"]))


@app.route("/flight/<int:flight_id>")
@login_required
def flight_detail(flight_id):
    status, data = _api("GET", f"/api/flights/{flight_id}", params={"user_id": session["user_id"]})
    if status == 404:
        abort(404)
    flight_numbers = {int(k): v for k, v in data.get("flight_numbers", {}).items()}
    return render_template(
        "flight_detail.html",
        m=data["flight"],
        remark=data.get("remark"),
        all_flights=data.get("all_flights", []),
        flight_numbers=flight_numbers,
    )


@app.route("/flight/<int:flight_id>/delete", methods=["POST"])
@login_required
def delete_flight(flight_id):
    status, data = _api(
        "POST",
        f"/api/flights/{flight_id}/delete",
        json={"user_id": session["user_id"]},
    )
    if status != 200:
        flash(data.get("error", "That flight is not available in your account."))
        return redirect(url_for("flight_detail", flight_id=flight_id))
    flash(data.get("message", "Flight deleted."))
    return redirect(url_for("flights_list"))


@app.route("/compare")
@login_required
def compare():
    _, data = _api("GET", "/api/flights", params={"user_id": session["user_id"]})
    return render_template("compare.html", flights=data.get("flights", []))


@app.route("/trends")
@login_required
def trends():
    _, data = _api("GET", f"/api/trends/{session['user_id']}")
    return render_template(
        "trends.html",
        series=data.get("series", {}),
        flights=data.get("flights", []),
    )


@app.route("/reports")
@login_required
def reports():
    _, data = _api("GET", "/api/flights", params={"user_id": session["user_id"]})
    return render_template("reports.html", flights=data.get("flights", []))


@app.route("/reports/<int:flight_id>")
@login_required
def report_detail(flight_id):
    status, data = _api("GET", f"/api/flights/{flight_id}", params={"user_id": session["user_id"]})
    if status == 404:
        abort(404)
    return render_template("report_detail.html", m=data["flight"], remark=data.get("remark"))


@app.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    user = _get_current_user()
    if request.method == "POST":
        status, data = _api(
            "POST",
            f"/api/users/{user['id']}/phone",
            json={"phone": request.form.get("phone", "")},
        )
        if status != 200:
            flash(data.get("error", "Could not save phone number."))
            return redirect(url_for("profile"))
        flash(data.get("message", "Recovery phone number saved."))
        return redirect(url_for("profile"))

    _, flights_data = _api("GET", "/api/flights", params={"user_id": session["user_id"]})
    flights = flights_data.get("flights", [])
    total_hours = round(sum(f["duration_s"] for f in flights) / 3600, 1)
    return render_template(
        "profile.html",
        user=user,
        total_flights=len(flights),
        total_hours=total_hours,
    )


@app.route("/admin")
@login_required
def admin():
    status, data = _api("GET", "/api/admin/overview", params={"user_id": session.get("user_id")})
    if status == 403:
        flash(data.get("error", "You do not have admin access."))
        return redirect(url_for("dashboard"))
    return render_template(
        "admin.html",
        users=data.get("users", []),
        total_users=data.get("total_users", 0),
        total_flights=data.get("total_flights", 0),
        total_hours=data.get("total_hours", 0),
    )


@app.route("/api/flight/<int:flight_id>")
@login_required
def api_flight(flight_id):
    status, data = _api("GET", f"/api/flights/{flight_id}", params={"user_id": session["user_id"]})
    if status == 404:
        abort(404)
    return jsonify(data["flight"])


@app.route("/api/report/full")
@login_required
def api_full_report():
    status, data = _api("GET", f"/api/report/full/{session['user_id']}")
    return jsonify(data), status


if __name__ == "__main__":
    app.run(debug=True, use_reloader=False, host="127.0.0.1", port=3000)
