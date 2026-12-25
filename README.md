# SMART FLYING INSIGHTS

A web dashboard that turns real GPX flight-track recordings into pilot
performance metrics, interactive maps/graphs, stability scores, and an
automated debrief for each flight.

## What's inside
- `app.py` — Flask application (routes, database setup)
- `metrics.py` — parses GPX files and computes all flight metrics
- `data/` — the 6 GPX flight recordings
- `templates/` — HTML pages (dashboard, flight detail, comparison)
- `static/` — CSS and JavaScript (charts, map)
- `flightdash.db` — created automatically on first run (SQLite, stores instructor remarks)

## Requirements
- A computer with Python 3.9 or newer installed
- An internet connection (for map/chart libraries and any email/SMS provider you configure)

## How to run it (step by step)

### 1. Install Python (skip if already installed)
Download from https://www.python.org/downloads/ and install it.
On Windows, tick **"Add Python to PATH"** during install.

### 2. Open a terminal in the project folder
- **Windows:** open the `flightdash` folder in File Explorer, click the address bar, type `cmd`, press Enter.
- **Mac:** right-click the `flightdash` folder → "New Terminal at Folder" (or open Terminal and `cd` into it).

### 3. Install the one dependency
```
pip install -r requirements.txt
```

### 4. Run the app
```
python app.py
```

You should see something like:
```
Running on http://127.0.0.1:5000
```

### 5. Open it in your browser
Go to **http://127.0.0.1:5000** — that's your dashboard.

### Password reset delivery
Reset codes are never displayed in the browser. Copy `.env.example` to `.env` in the project root and configure SMTP before starting the app. `.env` is ignored by Git and should never be committed.

For Gmail, enable 2-Step Verification on the sending account and create a Google **App Password** (do not use your regular Google password). Fill these values in `.env`:
```
MAIL_USERNAME=your-address@gmail.com
MAIL_PASSWORD=your-16-character-app-password
MAIL_FROM=your-address@gmail.com
```
The app always uses Gmail SMTP (`smtp.gmail.com` on port `587` with STARTTLS). `MAIL_FROM` is optional and defaults to `MAIL_USERNAME`. Google may display an App Password in four groups separated by spaces; the app removes those spaces before SMTP authentication. Restart the app after changing `.env`. Email reset codes expire after 10 minutes, allow up to five attempts, and reset requests are rate-limited.

SMS password reset is optional and requires a separately configured Twilio account. Add `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, and `TWILIO_FROM_NUMBER` to `.env`; use a Twilio sender number assigned to that account. Trial accounts may require verifying the destination number first. Reset phone numbers must use international format (for example `+15551234567`). Without Twilio credentials, the app explains that SMS is not configured and does not claim to have sent a code. New registrations store phone numbers; existing accounts created before phone storage must sign in and save a recovery number under Profile first.

### 6. Stop the server
Press `Ctrl + C` in the terminal when you're done.

## Page backgrounds
Every page has a distinct, bright aviation-themed illustration (clear sky, small aircraft, cockpit dials, runway,
compass/navigation, flight path) as its background, generated as crisp vector graphics (`static/img/bg/*.svg`) —
these are never blurry or pixelated at any screen size. Each page's background is set by a small CSS class on
the `<body>` tag (see `static/css/style.css`, the `body.bg-*` rules near the top) and the image files themselves
live in `static/img/bg/`.

**Want to use your own real photos instead?** It's a two-step swap, no code changes needed:
1. Download a free-to-use aviation photo (e.g. from unsplash.com or pexels.com) and save it into `static/img/bg/`
2. In `static/css/style.css`, find the matching `body.bg-...` rule and change the `url(...)` path to your new file name


Phone-number login works immediately with no setup. Google Sign-In needs your own free Client ID:
1. Go to https://console.cloud.google.com/apis/credentials
2. Create a project (or use an existing one), then click "Create Credentials" → "OAuth client ID" → "Web application"
3. Under "Authorized JavaScript origins", add both `http://127.0.0.1:5000` and `http://localhost:5000`
4. Copy the generated Client ID
5. Open `auth.py` in the project and paste it in place of `PASTE_YOUR_GOOGLE_CLIENT_ID_HERE.apps.googleusercontent.com`
6. Restart the app — the Google Sign-In button will now work for real

Until this is configured, the phone/OTP login path works fully; the Google button will show a clear error if clicked with the placeholder Client ID still in place.

## Notes for your viva
- All 6 flights' metrics (duration, distance, speed, altitude, climb/descent, scores) are computed live from the GPX files in `data/` — nothing is hardcoded.
- **Login system:** phone number + OTP (shown on-screen in demo mode; real SMS delivery needs a provider), email/password with SMTP-delivered password reset codes, and Google Sign-In (once you add your Client ID as above). Logging out asks you to re-confirm your identity before ending the session.
- **10 modules:** Login, Dashboard (analytics cards + trend chart), Flight History (search/filter/sort), Flight Detail (lettered sections A–G), Comparison (with auto-generated observations), GPX Upload (drag-and-drop), Performance Trends, Automated Insights, Reports (printable, "Save as PDF" via your browser's print dialog), and Profile/Settings.
- **Uploading new flights:** click "+ Upload" in the top nav to add any new GPX file. The system extracts and analyzes it exactly like the original 6 — this proves the metrics engine is generic, not tied to a fixed dataset. Uploaded flights are saved in `data/uploads/` and tracked in `data/uploads/manifest.json`, so they persist even after you restart the app.
- Instructor remarks are stored in a small SQLite database (`flightdash.db`), auto-created and auto-filled the first time you run the app (and generated on the fly for any newly uploaded flight).
- The "Flight Plan vs Actual" section only appears for the original 6 flights (since that data came from real paper flight-planning sheets) — uploaded flights simply skip that section, which is expected.
- The instructor shown is a generic placeholder (no real photo/identity used), since no real instructor data was available.
- **"Change password"**: accounts sign in via phone OTP or Google, not passwords, so there's genuinely no password to change — the Profile page explains this honestly rather than faking a password field.

## If something goes wrong
- **"python is not recognized"** → Python wasn't added to PATH during install; reinstall and tick that option.
- **"pip is not recognized"** → try `python -m pip install -r requirements.txt` instead.
- **Port 5000 already in use** → close other running Python programs, or edit the last line of `app.py` to use a different port (e.g. `port=5050`) and open that instead.
- **Map or charts don't show** → check your internet connection; they load from a CDN in the browser.
