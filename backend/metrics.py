"""
metrics.py
Parses GPX flight-track files and computes all performance metrics used
across the dashboard: duration, distance, speed stats, altitude stats,
climb/descent rate, stability scores and route geometry.
"""

import math
import xml.etree.ElementTree as ET
from datetime import datetime

GPX_NS = "{http://www.topografix.com/GPX/1/0}"


def _parse_time(raw):
    return datetime.strptime(raw, "%Y-%m-%dT%H:%M:%S.%fZ")


def haversine_m(lat1, lon1, lat2, lon2):
    """Great-circle distance between two lat/lon points, in metres."""
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dlmb = math.radians(lon2 - lon1)
    x = math.sin(dlmb) * math.cos(p2)
    y = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dlmb)
    return (math.degrees(math.atan2(x, y)) + 360) % 360


def parse_gpx(path):
    """Return a list of trackpoint dicts: lat, lon, ele, time, speed(optional), hdop(optional)."""
    tree = ET.parse(path)
    root = tree.getroot()
    points = []
    for trkpt in root.iter(f"{GPX_NS}trkpt"):
        lat = float(trkpt.attrib["lat"])
        lon = float(trkpt.attrib["lon"])
        ele_el = trkpt.find(f"{GPX_NS}ele")
        time_el = trkpt.find(f"{GPX_NS}time")
        speed_el = trkpt.find(f"{GPX_NS}speed")
        hdop_el = trkpt.find(f"{GPX_NS}hdop")
        if time_el is None:
            continue
        points.append({
            "lat": lat,
            "lon": lon,
            "ele": float(ele_el.text) if ele_el is not None else None,
            "time": _parse_time(time_el.text),
            "speed_raw": float(speed_el.text) if speed_el is not None else None,
            "hdop": float(hdop_el.text) if hdop_el is not None else None,
        })
    points.sort(key=lambda p: p["time"])
    return points


def _stddev(values):
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / len(values)
    return math.sqrt(var)


def compute_metrics(points, flight_id, name):
    """Compute the full metric set for one flight's trackpoints."""
    if len(points) < 2:
        raise ValueError("Not enough trackpoints to compute metrics")

    n = len(points)
    t0, t1 = points[0]["time"], points[-1]["time"]
    duration_s = (t1 - t0).total_seconds()

    seg_dist = []          # metres between consecutive points
    seg_time = []          # seconds between consecutive points
    seg_speed_kmh = []     # derived speed per segment
    seg_speed_provided = []  # speed field from GPX (m/s -> km/h) when present
    seg_climb = []         # m/s vertical rate per segment (+climb / -descent)
    route = []

    total_dist = 0.0
    for i in range(n):
        p = points[i]
        route.append([p["lat"], p["lon"]])
        if i == 0:
            continue
        prev = points[i - 1]
        d = haversine_m(prev["lat"], prev["lon"], p["lat"], p["lon"])
        dt = (p["time"] - prev["time"]).total_seconds()
        total_dist += d
        seg_dist.append(d)
        seg_time.append(dt)

        # Reliable-interval window: excludes duplicate/near-zero timestamps
        # (sensor jitter -> absurd instantaneous rates) and long recorder
        # pauses (gap averaged over minutes -> meaningless instantaneous rate).
        reliable_interval = 1.0 <= dt <= 120.0

        if reliable_interval:
            seg_speed_kmh.append((d / dt) * 3.6)
        if p["speed_raw"] is not None:
            seg_speed_provided.append(p["speed_raw"] * 3.6)  # GPX speed is m/s
        if p["ele"] is not None and prev["ele"] is not None and reliable_interval:
            seg_climb.append((p["ele"] - prev["ele"]) / dt)

    # Prefer speed values actually present in the GPX; fall back to derived.
    speeds_kmh = seg_speed_provided if len(seg_speed_provided) >= n * 0.5 else seg_speed_kmh
    avg_speed = sum(speeds_kmh) / len(speeds_kmh) if speeds_kmh else 0.0
    max_speed = max(speeds_kmh) if speeds_kmh else 0.0
    min_speed = min(speeds_kmh) if speeds_kmh else 0.0
    speed_std = _stddev(speeds_kmh)

    elevations = [p["ele"] for p in points if p["ele"] is not None]
    min_alt = min(elevations) if elevations else 0.0
    max_alt = max(elevations) if elevations else 0.0
    avg_alt = sum(elevations) / len(elevations) if elevations else 0.0
    alt_variation = max_alt - min_alt
    alt_std = _stddev(elevations)

    climb_rates = [c for c in seg_climb if c > 0]
    descent_rates = [c for c in seg_climb if c < 0]
    avg_climb_rate = (sum(climb_rates) / len(climb_rates)) if climb_rates else 0.0
    avg_descent_rate = (sum(descent_rates) / len(descent_rates)) if descent_rates else 0.0
    max_climb_rate = max(climb_rates) if climb_rates else 0.0
    max_descent_rate = min(descent_rates) if descent_rates else 0.0

    # --- Scores (0-100). Lower variability -> higher stability/consistency. ---
    speed_cv = (speed_std / avg_speed) if avg_speed > 0 else 0
    speed_consistency_score = max(0, min(100, 100 - speed_cv * 100))

    # Altitude stability reflects how *smooth* the altitude trace is (few erratic
    # oscillations) rather than raw climb/descent range, since a normal flight's
    # climb-cruise-descent profile naturally spans a wide altitude range.
    alt_path_length = sum(abs(elevations[i] - elevations[i - 1]) for i in range(1, len(elevations)))
    ideal_path = 2 * alt_variation if alt_variation > 0 else 1  # one climb + one descent
    smoothness_ratio = alt_path_length / ideal_path if ideal_path else 1
    altitude_stability_score = max(0, min(100, 100 - (smoothness_ratio - 1) * 12))

    # Smooth climb-rate over a short rolling window before scoring stability,
    # so single-second GPS altitude jitter doesn't dominate the score.
    window = 5
    smoothed_climb = []
    for i in range(0, len(seg_climb), window):
        chunk = seg_climb[i:i + window]
        if chunk:
            smoothed_climb.append(sum(chunk) / len(chunk))
    climb_std = _stddev(smoothed_climb)
    flight_stability_score = max(0, min(100, 100 - climb_std * 20))

    overall_index = round(
        0.35 * speed_consistency_score
        + 0.35 * altitude_stability_score
        + 0.30 * flight_stability_score,
        1,
    )

    # Down-sample route for lighter payloads on very dense tracks
    max_route_points = 800
    if len(route) > max_route_points:
        step = len(route) / max_route_points
        route_ds = [route[int(i * step)] for i in range(max_route_points)]
        route_ds.append(route[-1])
    else:
        route_ds = route

    # Time-series for charts (also down-sampled)
    series_step = max(1, n // 400)
    series = []
    for i in range(0, n, series_step):
        p = points[i]
        elapsed_min = (p["time"] - t0).total_seconds() / 60.0
        spd = None
        if p["speed_raw"] is not None:
            spd = round(p["speed_raw"] * 3.6, 1)
        series.append({
            "t_min": round(elapsed_min, 2),
            "alt": round(p["ele"], 1) if p["ele"] is not None else None,
            "speed": spd,
        })

    return {
        "id": flight_id,
        "name": name,
        "start_time": t0.isoformat(),
        "end_time": t1.isoformat(),
        "point_count": n,
        "duration_s": duration_s,
        "duration_hms": _fmt_hms(duration_s),
        "total_distance_km": round(total_dist / 1000, 2),
        "avg_speed_kmh": round(avg_speed, 1),
        "max_speed_kmh": round(max_speed, 1),
        "min_speed_kmh": round(min_speed, 1),
        "min_alt_m": round(min_alt, 1),
        "max_alt_m": round(max_alt, 1),
        "avg_alt_m": round(avg_alt, 1),
        "alt_variation_m": round(alt_variation, 1),
        "avg_climb_rate_ms": round(avg_climb_rate, 2),
        "avg_descent_rate_ms": round(avg_descent_rate, 2),
        "max_climb_rate_ms": round(max_climb_rate, 2),
        "max_descent_rate_ms": round(max_descent_rate, 2),
        "speed_consistency_score": round(speed_consistency_score, 1),
        "altitude_stability_score": round(altitude_stability_score, 1),
        "flight_stability_score": round(flight_stability_score, 1),
        "overall_index": overall_index,
        "route": route_ds,
        "series": series,
        "start_point": route[0],
        "end_point": route[-1],
    }


def _fmt_hms(seconds):
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def generate_insights(m):
    """
    Structured automated insights for a flight (Module 8), derived only from
    the GPX-computed metrics already available. Deliberately uses neutral,
    descriptive wording ("area to review", "variation detected") rather than
    any safety/regulatory judgement, since the system has no rule-compliance
    data to justify claims like that.
    """
    positives = []
    areas_to_review = []

    if m["speed_consistency_score"] >= 75:
        positives.append("Speed consistency score of {:.0f} indicates steady throttle/speed control.".format(
            m["speed_consistency_score"]))
    else:
        areas_to_review.append("Speed consistency score of {:.0f} -- variation detected in speed across the flight.".format(
            m["speed_consistency_score"]))

    if m["altitude_stability_score"] >= 75:
        positives.append("Altitude stability score of {:.0f} indicates a smooth altitude profile.".format(
            m["altitude_stability_score"]))
    else:
        areas_to_review.append("Altitude stability score of {:.0f} -- more altitude variation than a smooth profile.".format(
            m["altitude_stability_score"]))

    if m["flight_stability_score"] >= 75:
        positives.append("Flight stability score of {:.0f} indicates controlled climb/descent transitions.".format(
            m["flight_stability_score"]))
    else:
        areas_to_review.append("Flight stability score of {:.0f} -- climb/descent rate varied more than average.".format(
            m["flight_stability_score"]))

    if not positives:
        positives.append("No metric scored in the strong range for this flight; see areas to review.")
    if not areas_to_review:
        areas_to_review.append("No specific area stood out as needing review for this flight.")

    if m["overall_index"] >= 80:
        overall_summary = "Performance observation: strong overall performance index of {:.1f}/100.".format(m["overall_index"])
    elif m["overall_index"] >= 60:
        overall_summary = "Performance observation: moderate overall performance index of {:.1f}/100.".format(m["overall_index"])
    else:
        overall_summary = "Performance observation: overall performance index of {:.1f}/100 -- several areas to review.".format(m["overall_index"])

    stability_observation = (
        "Altitude ranged {:.0f}-{:.0f} m with a stability score of {:.0f}."
    ).format(m["min_alt_m"], m["max_alt_m"], m["altitude_stability_score"])

    speed_observation = (
        "Speed ranged {:.0f}-{:.0f} km/h (avg {:.0f} km/h) with a consistency score of {:.0f}."
    ).format(m["min_speed_kmh"], m["max_speed_kmh"], m["avg_speed_kmh"], m["speed_consistency_score"])

    altitude_observation = (
        "Average climb rate +{:.2f} m/s, average descent rate {:.2f} m/s."
    ).format(m["avg_climb_rate_ms"], m["avg_descent_rate_ms"])

    return {
        "overall_summary": overall_summary,
        "positive_observations": positives,
        "areas_to_review": areas_to_review,
        "stability_observation": stability_observation,
        "speed_observation": speed_observation,
        "altitude_observation": altitude_observation,
    }


def debrief_text(m):
    """Generate a short plain-English auto-debrief from computed metrics."""
    lines = []

    if m["speed_consistency_score"] >= 80:
        lines.append("Speed was held very consistently throughout the flight, "
                      "with little deviation from the average cruise speed.")
    elif m["speed_consistency_score"] >= 60:
        lines.append("Speed control was reasonably steady, with some noticeable "
                      "variation during parts of the flight.")
    else:
        lines.append("Speed varied significantly during the flight, suggesting "
                      "frequent throttle or configuration changes.")

    if m["altitude_stability_score"] >= 80:
        lines.append("Altitude was maintained tightly, indicating good level-flight discipline.")
    elif m["altitude_stability_score"] >= 60:
        lines.append("Altitude control was fair, with moderate climbs and descents outside cruise segments.")
    else:
        lines.append("Altitude varied a lot across the flight, which may reflect terrain, "
                      "training manoeuvres, or altitude-holding difficulty.")

    if m["avg_climb_rate_ms"] > 3:
        lines.append(f"Climb segments averaged a brisk {m['avg_climb_rate_ms']} m/s.")
    if m["avg_descent_rate_ms"] < -3:
        lines.append(f"Descents averaged {abs(m['avg_descent_rate_ms'])} m/s, on the steeper side.")

    if m["overall_index"] >= 80:
        verdict = "Overall, this was a strong, well-controlled flight."
    elif m["overall_index"] >= 60:
        verdict = "Overall, this was a solid flight with a few areas to refine."
    else:
        verdict = "Overall, this flight shows clear areas for improvement in the next session."
    lines.append(verdict)

    return " ".join(lines)
