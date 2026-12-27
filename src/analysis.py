"""Reproducible experiments (Tasks I-IV + 4 freshman-physics extensions)."""

from math import atan, atan2, ceil, cos, degrees, expm1, log, log2, radians, sin, sqrt, tan

import numpy as np

from src.physics_core import (
    A, EARTH_RADIUS, G, P0, R_AIR, T_INF, Profile, apparent_conditions,
    bisect, continuous_leg, layered_turn, trace,
)


EYE = 0.5
BASE = Profile()
TARGET_X = 280.0
TARGET_Z = 0.65
SOURCE_DISTANCES = tuple(range(60, 651, 10))
SOURCE_HEIGHTS = tuple(round(0.05 + 0.025 * i, 3) for i in range(59))
LAYER_COUNTS = (10, 20, 40, 80, 160, 320, 640, 1280)
SPHERICAL_EYES = (0.2, 0.5, 1.0, 1.5, 2.0, 5.0, 8.0, 10.0, 15.0, 20.0)


def trajectory(profile, angle, *, eye=EYE, distance=360, step=0.25):
    def optics(z):
        return profile.index(z), profile.index_gradient(z)
    return trace(optics, eye, radians(angle), distance, step)


def profile_rows():
    return [
        (z, BASE.temperature(z) - 273.15, BASE.index(z), BASE.index_gradient(z))
        for z in (0, 0.005, 0.01, 0.02, 0.04, 0.06, 0.10, 0.20, 0.50, 1, 2)
    ]


def scenario_rows():
    for eye in (0.3, 0.5, 1.5):
        for scale in (0.02, 0.08, 0.20):
            for excess in (5, 10, 20, 30):
                beta = Profile(excess, scale).critical_angle(eye)
                yield eye, scale, excess, degrees(beta), eye / tan(beta)


def distance_rows():
    for distance in (100, 1000, 10000):
        cases = (("flat", 0.5), ("sphere", 0.5))
        if distance == 10000:
            cases += (("sphere", 20.0),)
        for geometry, eye in cases:
            for turn in (0.0, 0.005):
                angle, delta, horizon = apparent_conditions(
                    distance, eye, turn, BASE.scale, sphere=geometry == "sphere",
                )
                x_turn = None
                residual = None
                if delta is not None:
                    profile = Profile(delta, BASE.scale)
                    if geometry == "flat":
                        q = profile.index(turn)
                        x_turn = continuous_leg(profile, turn, eye, q, panels=4096)
                        residual = profile.index_difference(eye, turn) - 2 * profile.index(eye) * sin(angle / 2) ** 2
                    else:
                        q = profile.normalized_spherical_index(turn)
                        residual = profile.spherical_index_difference(eye, turn) - (
                            2 * profile.normalized_spherical_index(eye) * sin(angle / 2) ** 2
                        )
                        panels = 4096
                        du = sqrt(eye - turn) / panels
                        gradient = profile.spherical_index_gradient(turn)
                        total = 2 * q / (1 + turn / EARTH_RADIUS) / sqrt(2 * q * gradient)
                        for j in range(1, panels + 1):
                            u = j * du
                            z = turn + u * u
                            diff = profile.spherical_index_difference(z, turn)
                            value = profile.normalized_spherical_index(z)
                            integrand = 2 * u * q / ((1 + z / EARTH_RADIUS) * sqrt(diff * (value + q)))
                            weight = 1 if j == panels else (4 if j % 2 else 2)
                            total += weight * integrand
                        x_turn = total * du / 3
                    assert abs(residual) < 5e-14
                status = "grazing_limit" if turn == 0 else "interior_turn"
                if angle is None:
                    status = "beyond_geometric_horizon"
                elif delta is None:
                    status = "no_solution_in_0_to_70_K"
                yield (
                    geometry, distance, eye, turn, status,
                    None if angle is None else degrees(angle), delta, horizon, x_turn, residual,
                )


def imaging():
    angles = [i / 1000 for i in range(-300, 351)]
    mapping = []

    def endpoint(angle, step=0.25):
        return trajectory(BASE, angle, distance=TARGET_X, step=step)[-1]

    for angle in angles:
        x, height, alpha = endpoint(angle)
        if x == TARGET_X:
            mapping.append((angle, height, degrees(alpha)))
    solutions = []
    for (a, za, _), (b, zb, _) in zip(mapping, mapping[1:]):
        if b - a > 0.001001 or (za - TARGET_Z) * (zb - TARGET_Z) >= 0:
            continue
        angle = bisect(lambda candidate: endpoint(candidate, 0.125)[1] - TARGET_Z, a, b)
        x, z, alpha = endpoint(angle, 0.125)
        derivative = -(endpoint(angle + 0.00001, 0.125)[1] - endpoint(angle - 0.00001, 0.125)[1]) / 0.00002
        orientation = "upright" if derivative > 0 else "inverted"
        turn = BASE.turn(EYE, radians(angle))
        assert x == TARGET_X and abs(z - TARGET_Z) < 1e-10
        assert (turn is None) == (orientation == "upright")
        solutions.append((orientation, TARGET_X, TARGET_Z, angle, derivative, turn))
    assert {row[0] for row in solutions} == {"upright", "inverted"}
    return mapping, solutions


def convergence():
    angle = radians(0.28)
    turn = BASE.turn(EYE, angle)
    q = BASE.index(turn)
    reference = continuous_leg(BASE, turn, EYE, q, panels=8192)
    assert abs(reference - continuous_leg(BASE, turn, EYE, q, panels=4096)) < 1e-8

    def near_turn(x):
        return trajectory(BASE, 0.28, distance=x, step=0.25)[-1]

    rk_turn_x = bisect(lambda x: near_turn(x)[2], reference - 1, reference + 1)
    assert abs(rk_turn_x - reference) < 2e-7
    assert abs(near_turn(rk_turn_x)[1] - turn) < 1e-9
    rows = []
    for count in LAYER_COUNTS:
        for linear in (False, True):
            z, x = layered_turn(BASE, EYE, angle, count, linear=linear)
            rows.append((
                "linear_n2" if linear else "midpoint_n", count, EYE / count,
                z, x, None if z is None else abs(z - turn),
                None if z is None else abs(x - reference), turn, reference,
            ))
    assert rows[-1][5] < rows[1][5] and rows[-1][6] < rows[1][6]
    assert rows[-1][5] < rows[-2][5] and rows[-1][6] < rows[-2][6]

    uniform_slope = 0.005
    z_flat = trace(lambda z: (1.00026, 0), EYE, atan(uniform_slope), 70, 4)[-1][1]
    flat_error = abs(z_flat - (EYE - 70 * uniform_slope))
    assert flat_error < 2e-14
    n0, gradient_n2, case_angle = 1.00026, 0.003, 0.03
    p = n0 / sqrt(1 + tan(case_angle) ** 2)
    curvature = gradient_n2 / (2 * p * p)
    x_end = 35
    eye = 1
    z_exact = eye - tan(case_angle) * x_end + 0.5 * curvature * x_end**2

    def optics(z):
        n = sqrt(n0**2 + gradient_n2 * (z - eye))
        return n, gradient_n2 / (2 * n)

    rk = []
    for steps in (8, 16, 32, 64):
        h = x_end / steps
        z_num = trace(optics, eye, case_angle, x_end, h)[-1][1]
        error = abs(z_num - z_exact)
        rk.append((steps, h, z_exact, z_num, error, None if not rk else log2(rk[-1][4] / error)))
    assert all(3.8 < row[-1] < 4.2 for row in rk[1:])
    return rows, rk, flat_error, rk_turn_x


def _log_log_slope(xs, ys):
    """Least-squares slope of log(y) against log(x)."""
    lx = [log(x) for x in xs]
    ly = [log(y) for y in ys]
    mx = sum(lx) / len(lx)
    my = sum(ly) / len(ly)
    denom = sum((x - mx) ** 2 for x in lx)
    if denom == 0:
        return None
    return sum((x - mx) * (y - my) for x, y in zip(lx, ly)) / denom


def layer_convergence_orders(layers):
    """Compute step-to-step empirical orders and log-log slopes per method."""
    result = {}
    for method in ("midpoint_n", "linear_n2"):
        valid = [r for r in layers if r[0] == method and r[5] is not None and r[6] is not None]
        steps = []
        prev = None
        for r in valid:
            _, count, dz, _, _, ez, ex = r[:7]
            if prev is None:
                oz = ox = None
            else:
                oz = None if ez == 0 or prev[1] == 0 else log2(prev[1] / ez)
                ox = None if ex == 0 or prev[2] == 0 else log2(prev[2] / ex)
            steps.append((count, dz, ez, oz, ex, ox))
            prev = (dz, ez, ex)
        pos_z = [(r[1], r[2]) for r in steps if r[2] > 0]
        pos_x = [(r[1], r[4]) for r in steps if r[4] > 0]
        result[method] = {
            "rows": steps,
            "slope_z": _log_log_slope([p[0] for p in pos_z], [p[1] for p in pos_z]) if len(pos_z) >= 2 else None,
            "slope_x": _log_log_slope([p[0] for p in pos_x], [p[1] for p in pos_x]) if len(pos_x) >= 2 else None,
        }
    return result


def flat_hydrostatic_comparison(distances=(100, 1000, 10000), eye=EYE, profile=BASE):
    """Compare flat-isobaric required Δn against omitted hydrostatic Δn over eye height."""
    dn_hydro = (
        A * profile.pressure * expm1(-G * eye / (R_AIR * profile.ambient)) / profile.ambient
    )
    rows = []
    for d in distances:
        beta = atan2(eye, d)
        dn_req = 2 * profile.index(eye) * sin(beta / 2) ** 2
        phi = d / EARTH_RADIUS
        tangent_eye = EARTH_RADIUS * (1.0 / cos(phi) - 1.0)
        rows.append({
            "distance_m": d,
            "flat_beta_deg": degrees(beta),
            "dn_req": dn_req,
            "dn_hydro": dn_hydro,
            "hydro_over_req": abs(dn_hydro) / dn_req,
            "tangent_eye_m": tangent_eye,
        })
    return rows


# ---------------------------------------------------------------------------
# Extension 1: Visibility map (eye height 0.50 m vs 1.50 m)
# ---------------------------------------------------------------------------

def _trace_fan(profile, eye, distances, *, step=0.5):
    """Vectorized RK4 ray fan using exact Hermite + Citardauq ground detection."""
    critical = profile.critical_angle(eye)
    angle = np.unique(np.concatenate((
        np.linspace(-np.arctan2(eye, 50.0), -1.01 * critical, 401),
        np.linspace(-1.01 * critical, critical, 801),
        np.linspace(critical, 0.049, 241),
    )))
    z = np.full_like(angle, eye, dtype=float)
    alpha = angle.copy()
    active = np.ones_like(angle, dtype=bool)

    def field(height, slope):
        hc = np.maximum(height, 0.0)
        excess = profile.delta_t * np.exp(-hc / profile.scale)
        temp = profile.ambient + excess
        idx = 1.0 + A * profile.pressure / temp
        grad = A * profile.pressure * excess / (profile.scale * temp * temp)
        return np.tan(slope), grad / idx

    x = 0.0
    for target in distances:
        count = ceil((target - x) / step)
        h = (target - x) / count
        for _ in range(count):
            v1, a1 = field(z, alpha)
            v2, a2 = field(z + h * v1 / 2, alpha + h * a1 / 2)
            v3, a3 = field(z + h * v2 / 2, alpha + h * a2 / 2)
            v4, a4 = field(z + h * v3, alpha + h * a3)
            prev_z = z.copy()
            prev_slope = v1
            z += h * (v1 + 2 * v2 + 2 * v3 + v4) / 6
            alpha += h * (a1 + 2 * a2 + 2 * a3 + a4) / 6
            end_slope = np.tan(alpha)
            c3 = 2 * prev_z - 2 * z + h * (prev_slope + end_slope)
            c2 = -3 * prev_z + 3 * z - h * (2 * prev_slope + end_slope)
            c1 = h * prev_slope
            disc = c2 * c2 - 3 * c3 * c1
            root_disc = np.sqrt(np.maximum(disc, 0.0))
            with np.errstate(divide="ignore", invalid="ignore"):
                t = np.where(c2 >= 0, -c1 / (c2 + root_disc), (-c2 + root_disc) / (3 * c3))
            is_min = (c2 >= 0) | (c3 != 0)
            cand = (disc >= 0) & is_min & np.isfinite(t) & (t > 0) & (t < 1)
            safe_t = np.where(cand, t, 0.0)
            minimum = ((c3 * safe_t + c2) * safe_t + c1) * safe_t + prev_z
            interior_hit = cand & (minimum <= 0.0)
            active &= (z > 0.0) & ~interior_hit
            z[~active] = 0.0
            alpha[~active] = 0.0
        yield target, angle, np.where(active, z, np.nan)
        x = target


def _count_crossings(height, targets):
    valid = np.isfinite(height[:-1]) & np.isfinite(height[1:])
    indices = np.flatnonzero(valid & (height[:-1] != height[1:]))
    lo = np.minimum(height[indices], height[indices + 1])
    hi = np.maximum(height[indices], height[indices + 1])
    counts = []
    for target in targets:
        hits = indices[(target >= lo) & (target < hi)]
        upright = int(np.sum(height[hits + 1] > height[hits]))
        inverted = int(len(hits) - upright)
        counts.append((upright, inverted))
    return counts


def visibility_map(eye_heights=(0.50, 1.50)):
    """Compute (eye, distance, source_height) upright/inverted image counts."""
    cells = []
    summary = {}
    for eye in eye_heights:
        counts = {"no_image": 0, "upright_only": 0, "inverted_only": 0, "double_image": 0, "total": 0}
        for distance, _, heights in _trace_fan(BASE, eye, SOURCE_DISTANCES, step=0.5):
            for source_z, (up, down) in zip(SOURCE_HEIGHTS, _count_crossings(heights, SOURCE_HEIGHTS)):
                cells.append((eye, distance, source_z, up, down))
                counts["total"] += 1
                if up and down:
                    counts["double_image"] += 1
                elif up:
                    counts["upright_only"] += 1
                elif down:
                    counts["inverted_only"] += 1
                else:
                    counts["no_image"] += 1
        summary[eye] = counts
    assert summary[0.50]["total"] == 3540 and summary[1.50]["total"] == 3540
    assert summary[0.50]["double_image"] == 2434 and summary[1.50]["double_image"] == 1451
    assert summary[0.50]["no_image"] == 52 and summary[1.50]["no_image"] == 0
    return cells, summary


# ---------------------------------------------------------------------------
# Extension 2: Single-parameter sensitivity & thermal scale H scan
# ---------------------------------------------------------------------------

def sensitivity_rows():
    """Evaluate single-variable perturbations of the apparent near edge D_c."""
    def edge_of(eye, delta_t, scale, ambient, pressure):
        p = Profile(delta_t, scale, pressure, ambient)
        return eye / tan(p.critical_angle(eye))

    beta_nom = BASE.critical_angle(EYE)
    d_nom = EYE / tan(beta_nom)
    specs = (
        ("眼高 h_e", "0.50 m", "±0.01 m (±2.0%)",
         edge_of(EYE - 0.01, BASE.delta_t, BASE.scale, T_INF, P0),
         edge_of(EYE + 0.01, BASE.delta_t, BASE.scale, T_INF, P0)),
        ("地面溫差 ΔT", "20 K", "±2 K (±10.0%)",
         edge_of(EYE, BASE.delta_t - 2.0, BASE.scale, T_INF, P0),
         edge_of(EYE, BASE.delta_t + 2.0, BASE.scale, T_INF, P0)),
        ("熱層尺度 H", "0.02 m", "±0.004 m (±20.0%)",
         edge_of(EYE, BASE.delta_t, BASE.scale - 0.004, T_INF, P0),
         edge_of(EYE, BASE.delta_t, BASE.scale + 0.004, T_INF, P0)),
        ("背景氣溫 T_∞", "303.15 K", "±2 K (±0.66%)",
         edge_of(EYE, BASE.delta_t, BASE.scale, T_INF - 2.0, P0),
         edge_of(EYE, BASE.delta_t, BASE.scale, T_INF + 2.0, P0)),
        ("大氣壓力 P_0", "101,325 Pa", "±800 Pa (±0.79%)",
         edge_of(EYE, BASE.delta_t, BASE.scale, T_INF, P0 - 800.0),
         edge_of(EYE, BASE.delta_t, BASE.scale, T_INF, P0 + 800.0)),
        ("俯角讀值 β", f"{degrees(beta_nom):.3f}°", "±0.01°",
         EYE / tan(beta_nom - radians(0.01)),
         EYE / tan(beta_nom + radians(0.01))),
    )
    rows = []
    for name, nominal, delta_str, a, b in specs:
        lo, hi = min(a, b), max(a, b)
        rows.append((name, nominal, delta_str, lo, d_nom, hi, hi - lo))
    return rows


def scale_scan_rows(scales=(0.005, 0.01, 0.02, 0.05, 0.10, 0.20), angle_deg=0.28):
    """Fixed ΔT = 20 K scan of thermal layer scale H showing effect on z_t and x_t."""
    angle_rad = radians(angle_deg)
    rows = []
    for h in scales:
        p = Profile(BASE.delta_t, h)
        crit = p.critical_angle(EYE)
        edge = EYE / tan(crit)
        zt = p.turn(EYE, angle_rad)
        xt = None if zt is None else continuous_leg(p, zt, EYE, p.index(zt), panels=4096)
        rows.append((h, p.index_gradient(0.0), degrees(crit), edge, None if zt is None else zt * 1000.0, xt))
    return rows


# ---------------------------------------------------------------------------
# Extension 3: Spherical horizon and required ΔT scan
# ---------------------------------------------------------------------------

def spherical_scan_rows():
    """Scan spherical feasibility and ΔT across 3 target distances and 10 eye heights."""
    rows = []
    for distance in (100, 1000, 10000):
        for eye in SPHERICAL_EYES:
            beta, delta, horizon = apparent_conditions(distance, eye, 0.005, BASE.scale, sphere=True)
            if beta is None:
                status = "beyond_geometric_horizon"
            elif delta is None:
                status = "outside_0_to_70_K"
            else:
                status = "feasible"
            rows.append((distance, eye, horizon, None if beta is None else degrees(beta), delta, status))
    assert len(rows) == 30
    return rows


# ---------------------------------------------------------------------------
# Extension 4: Multi-angle layer missed-turn & P95 error risk
# ---------------------------------------------------------------------------

def layer_risk_rows():
    """Test 16 depression angles (14 turning, 2 ground) × 8 layer counts × 2 methods."""
    rows = []
    critical = BASE.critical_angle(EYE)
    fractions = (*np.linspace(0.15, 0.9, 10), 0.94, 0.965, 0.98, 0.99, 1.005, 1.03)
    for ratio in fractions:
        angle = float(critical * ratio)
        ref_z = BASE.turn(EYE, angle)
        ref_x = None if ref_z is None else continuous_leg(BASE, ref_z, EYE, BASE.index(ref_z), panels=4096)
        for count in LAYER_COUNTS:
            for linear in (False, True):
                z, x = layered_turn(BASE, EYE, angle, count, linear=linear)
                status = "turn" if z is not None else "ground"
                if (z is None) != (ref_z is None):
                    status = "missed_turn" if z is None else "false_turn"
                rows.append((
                    "linear_n2" if linear else "midpoint_n", count, float(ratio), degrees(angle), status,
                    ref_z, ref_x, z, x,
                    None if z is None or ref_z is None else z - ref_z,
                    None if z is None or ref_x is None else x - ref_x,
                ))
    assert len(rows) == 256
    return rows


def layer_risk_summary(risk_rows):
    """Aggregate missed turns, false turns, median, and P95 range error per (method, layers)."""
    summary = []
    for method in ("midpoint_n", "linear_n2"):
        for layers in LAYER_COUNTS:
            group = [r for r in risk_rows if r[0] == method and r[1] == layers]
            missed = sum(r[4] == "missed_turn" for r in group)
            false_t = sum(r[4] == "false_turn" for r in group)
            errors = [abs(r[10]) for r in group if r[10] is not None]
            summary.append((
                method, layers, missed, false_t, len(errors),
                float(np.median(errors)), float(np.percentile(errors, 95)),
            ))
    assert summary[0][2] == 9 and summary[8][2] == 0
    assert all(r[3] == 0 for r in summary)
    return summary
