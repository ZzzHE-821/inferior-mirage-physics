"""Interactive CLI simulator for inferior mirage optics and numerical checks."""

import argparse
from math import acos, atan2, degrees, radians, sin, tan

from src.analysis import BASE, EYE, bisect, flat_hydrostatic_comparison, layer_convergence_orders
from src.physics_core import (
    EARTH_RADIUS,
    P0,
    T_INF,
    Profile,
    apparent_conditions,
    continuous_leg,
    layered_turn,
    trace,
)


def _find_target_images(profile, eye, target_x, target_z, crit_rad):
    """Find upright/inverted rays reaching (target_x, target_z) using scalar RK4 + bisection."""
    def optics(z):
        return profile.index(z), profile.index_gradient(z)

    def endpoint(deg, step=0.25):
        return trace(optics, eye, radians(deg), target_x, step)[-1]

    deg_min = -degrees(atan2(max(target_z - eye, 0.0) + 1.0, target_x)) - 0.1
    deg_max = degrees(crit_rad) + 0.05
    span = deg_max - deg_min
    step_deg = 0.001 if span <= 2.0 else max(0.002, span / 2000.0)
    count = int(span / step_deg) + 1

    samples = []
    for i in range(count + 1):
        deg = deg_min + i * step_deg
        x, z, _ = endpoint(deg, step=0.25)
        if x == target_x:
            samples.append((deg, z))

    solutions = []
    for (a, za), (b, zb) in zip(samples, samples[1:]):
        if b - a > step_deg * 1.01:
            continue
        if (za - target_z) * (zb - target_z) > 0:
            continue
        root = bisect(lambda c: endpoint(c, 0.125)[1] - target_z, a, b)
        x, z, _ = endpoint(root, 0.125)
        if x != target_x:
            continue
        dz_d_elev = -(endpoint(root + 1e-5, 0.125)[1] - endpoint(root - 1e-5, 0.125)[1]) / 2e-5
        orientation = "upright" if dz_d_elev > 0 else "inverted"
        solutions.append((orientation, -root, dz_d_elev))
    # Sort from lower elevation (inverted) to higher elevation (upright) for consistent display.
    solutions.sort(key=lambda item: item[1])
    return solutions


def cmd_conditions(args):
    if not 0 < args.angle < 90:
        raise SystemExit("Depression angle --angle must be between 0 and 90 degrees.")
    if (args.target_x is None) != (args.target_z is None):
        raise SystemExit("Please provide both --target-x and --target-z together.")
    profile = Profile(args.delta_t, args.scale, args.pressure, args.ambient)
    crit_rad = profile.critical_angle(args.eye)
    crit_deg = degrees(crit_rad)
    print(f"Profile      : exponential (dT={args.delta_t:g} K, H={args.scale:g} m, T_inf={args.ambient:g} K, P0={args.pressure:g} Pa)")
    print(f"Eye height   : {args.eye:g} m")
    if args.delta_t <= 0 or crit_rad == 0.0:
        print("Critical deg : 0.00000 deg (no inferior mirage for dT <= 0)")
    else:
        near_edge = args.eye / tan(crit_rad)
        print(f"Critical deg : {crit_deg:.5f} deg")
        print(f"Near edge D_c: {near_edge:.3f} m")

    angle_rad = radians(args.angle)
    turn_z = profile.turn(args.eye, angle_rad)
    if turn_z is None:
        q = profile.index(args.eye) * (1.0 - 2.0 * (sin(angle_rad / 2.0) ** 2))
        ground_x = continuous_leg(
            profile, 0.0, args.eye, q, turning=False, panels=4096, eye=args.eye, angle=angle_rad,
        )
        print(f"Ray {args.angle:g} deg : hits ground at x = {ground_x:.4f} m")
    else:
        q = profile.index(turn_z)
        turn_x = continuous_leg(profile, turn_z, args.eye, q, panels=4096)
        print(f"Ray {args.angle:g} deg : turns at z_t = {turn_z * 1000:.4f} mm, x_t = {turn_x:.4f} m")

    if args.target_x is not None and args.target_z is not None:
        solutions = _find_target_images(profile, args.eye, args.target_x, args.target_z, crit_rad)
        print(f"Target       : x_s = {args.target_x:g} m, z_s = {args.target_z:g} m")
        if not solutions:
            print("Images found : 0 (no visible ray)")
        else:
            print(f"Images found : {len(solutions)}")
            for idx, (kind, elev_deg, dz_d_elev) in enumerate(solutions, 1):
                print(f"  #{idx} {kind:8s}: elevation = {elev_deg:+.5f} deg, dz/d(elev) = {dz_d_elev:+.3f} m/deg")
            if len(solutions) >= 2:
                elevs = [item[1] for item in solutions]
                print(f"Angular sep  : {max(elevs) - min(elevs):.5f} deg")


def cmd_distance(args):
    comp = {r["distance_m"]: r for r in flat_hydrostatic_comparison(args.targets, eye=args.eye, profile=Profile(scale=args.scale))}
    horizon = EARTH_RADIUS * acos(EARTH_RADIUS / (EARTH_RADIUS + args.eye))
    print(f"Eye height: {args.eye:g} m | Turn height: {args.turn_height * 1000:g} mm | H: {args.scale:g} m | Geometric horizon: {horizon / 1000:.3f} km")
    header = f"{'D (m)':>8} | {'Flat dT (K)':>11} | {'|dn_h|/dn_req':>13} | {'Sphere dT (K)':>13} | {'Tangent eye (m)':>15} | Status"
    print(header)
    print("-" * len(header))
    for d in args.targets:
        _, flat_dt, _ = apparent_conditions(d, args.eye, args.turn_height, args.scale, sphere=False)
        sph_ang, sph_dt, _ = apparent_conditions(d, args.eye, args.turn_height, args.scale, sphere=True)
        row = comp[d]
        if sph_ang is None:
            status = "beyond_geometric_horizon"
        elif sph_dt is None:
            status = "no_solution_in_0_to_70_K"
        else:
            status = "feasible"
        flat_s = f"{flat_dt:.5g}" if flat_dt is not None else "—"
        sph_s = f"{sph_dt:.5g}" if sph_dt is not None else "—"
        print(f"{d:8.0f} | {flat_s:>11} | {row['hydro_over_req']:13.4f} | {sph_s:>13} | {row['tangent_eye_m']:15.4f} | {status}")


def cmd_error(args):
    profile = Profile(args.delta_t, args.scale)
    angle_rad = radians(args.angle)
    turn_z = profile.turn(args.eye, angle_rad)
    if turn_z is None:
        raise SystemExit(f"Angle {args.angle:g} deg exceeds critical angle {degrees(profile.critical_angle(args.eye)):.4f} deg (ray hits ground).")
    ref_x = continuous_leg(profile, turn_z, args.eye, profile.index(turn_z), panels=8192)
    print(f"Reference (Simpson 8192): z_t = {turn_z * 1000:.6f} mm, x_t = {ref_x:.6f} m")

    rows = []
    for n in args.layers:
        for linear in (False, True):
            z, x = layered_turn(profile, args.eye, angle_rad, n, linear=linear)
            rows.append((
                "linear_n2" if linear else "midpoint_n",
                n,
                args.eye / n,
                z,
                x,
                None if z is None else abs(z - turn_z),
                None if z is None else abs(x - ref_x),
            ))
    orders = layer_convergence_orders(rows)
    for method in ("midpoint_n", "linear_n2"):
        info = orders[method]
        print(f"\nMethod: {method}")
        print(f"  {'N':>5} | {'dz (mm)':>9} | {'|err_z| (m)':>11} | {'ord_z':>7} | {'|err_x| (m)':>11} | {'ord_x':>7}")
        print("  " + "-" * 62)
        missed = [r[1] for r in rows if r[0] == method and r[5] is None]
        if missed:
            print(f"  Missed turn at N = {missed}")
        for n, dz, ez, oz, ex, ox in info["rows"]:
            oz_s = f"{oz:+.2f}" if oz is not None else "—"
            ox_s = f"{ox:+.2f}" if ox is not None else "—"
            print(f"  {n:5d} | {dz * 1000:9.4f} | {ez:11.3e} | {oz_s:>7} | {ex:11.3e} | {ox_s:>7}")
        sz = f"{info['slope_z']:.3f}" if info["slope_z"] is not None else "—"
        sx = f"{info['slope_x']:.3f}" if info["slope_x"] is not None else "—"
        print(f"  Log-log slope vs dz: z -> {sz}, x -> {sx}")


def cmd_scale_scan(args):
    angle_rad = radians(args.angle)
    print(f"Fixed dT = {args.delta_t:g} K, eye = {args.eye:g} m, test depression = {args.angle:g} deg")
    header = f"{'H (m)':>8} | {'dn/dz(0) (1/m)':>14} | {'beta_c (deg)':>12} | {'D_c (m)':>10} | {'z_t (mm)':>10} | {'x_t (m)':>10}"
    print(header)
    print("-" * len(header))
    for h in args.scales:
        profile = Profile(args.delta_t, h)
        crit = profile.critical_angle(args.eye)
        edge = args.eye / tan(crit) if crit > 0 else float("inf")
        zt = profile.turn(args.eye, angle_rad)
        if zt is None:
            zt_s, xt_s = "ground", "—"
        else:
            xt = continuous_leg(profile, zt, args.eye, profile.index(zt), panels=4096)
            zt_s, xt_s = f"{zt * 1000:.4f}", f"{xt:.3f}"
        print(f"{h:8.4f} | {profile.index_gradient(0.0):14.3e} | {degrees(crit):12.5f} | {edge:10.2f} | {zt_s:>10} | {xt_s:>10}")


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_cond = sub.add_parser("conditions", help="Evaluate critical angle, near edge, ray turn, and optional target images.")
    p_cond.add_argument("--eye", type=float, default=EYE)
    p_cond.add_argument("--delta-t", type=float, default=BASE.delta_t)
    p_cond.add_argument("--scale", type=float, default=BASE.scale)
    p_cond.add_argument("--ambient", type=float, default=T_INF)
    p_cond.add_argument("--pressure", type=float, default=P0)
    p_cond.add_argument("--angle", type=float, default=0.28, help="Depression angle in degrees")
    p_cond.add_argument("--target-x", type=float, default=None, help="Optional target distance (m)")
    p_cond.add_argument("--target-z", type=float, default=None, help="Optional target height (m)")
    p_cond.set_defaults(func=cmd_conditions)

    p_dist = sub.add_parser("distance", help="Compare flat-isobaric and spherical-hydrostatic distance inversions.")
    p_dist.add_argument("--targets", type=float, nargs="+", default=[100, 1000, 10000])
    p_dist.add_argument("--eye", type=float, default=EYE)
    p_dist.add_argument("--turn-height", type=float, default=0.005)
    p_dist.add_argument("--scale", type=float, default=BASE.scale)
    p_dist.set_defaults(func=cmd_distance)

    p_err = sub.add_parser("error", help="Show layered-model errors, empirical orders, and log-log slopes.")
    p_err.add_argument("--eye", type=float, default=EYE)
    p_err.add_argument("--delta-t", type=float, default=BASE.delta_t)
    p_err.add_argument("--scale", type=float, default=BASE.scale)
    p_err.add_argument("--angle", type=float, default=0.28)
    p_err.add_argument("--layers", type=int, nargs="+", default=[10, 20, 40, 80, 160, 320, 640, 1280])
    p_err.set_defaults(func=cmd_error)

    p_scale = sub.add_parser("scale-scan", help="Scan thermal layer thickness H at fixed delta-T.")
    p_scale.add_argument("--eye", type=float, default=EYE)
    p_scale.add_argument("--delta-t", type=float, default=BASE.delta_t)
    p_scale.add_argument("--angle", type=float, default=0.28)
    p_scale.add_argument("--scales", type=float, nargs="+", default=[0.005, 0.01, 0.02, 0.05, 0.10, 0.20])
    p_scale.set_defaults(func=cmd_scale_scan)

    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
