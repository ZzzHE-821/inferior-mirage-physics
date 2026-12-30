"""Run all experiments, generate 8 report figures, and build the 15-page PDF report."""

import argparse
import csv
from pathlib import Path

from src.analysis import (
    BASE,
    EYE,
    convergence,
    distance_rows,
    flat_hydrostatic_comparison,
    imaging,
    layer_convergence_orders,
    layer_risk_rows,
    layer_risk_summary,
    profile_rows,
    scale_scan_rows,
    scenario_rows,
    sensitivity_rows,
    spherical_scan_rows,
    trajectory,
    visibility_map,
)
from src.deliverables import render_deliverables
from src.physics_core import Profile
from src.plotting import render_figures


ROOT = Path(__file__).resolve().parent


def csv_output(folder, name, columns, rows):
    with (folder / name).open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(columns.split())
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latex", action="store_true", help="Compile the report with Tectonic")
    parser.add_argument("--sources-only", action="store_true", help="Generate CSVs, figures, and LaTeX bundle only")
    args = parser.parse_args()

    data = ROOT / "data" / "processed"
    data.mkdir(parents=True, exist_ok=True)

    profiles = profile_rows()
    scenarios = list(scenario_rows())
    distances = list(distance_rows())
    mapping, images = imaging()
    layers, rk, flat_error, rk_turn_x = convergence()
    conv_orders = layer_convergence_orders(layers)
    hydro_comp = flat_hydrostatic_comparison()

    # 4 selected freshman-physics extensions
    vis_cells, vis_summary = visibility_map()
    sensitivity = sensitivity_rows()
    scale_rows = scale_scan_rows()
    sph_scan = spherical_scan_rows()
    risk_rows = layer_risk_rows()
    risk_summary = layer_risk_summary(risk_rows)

    ray_rows = []
    for experiment, cases in (
        ("angle", [(BASE, a) for a in (0.18, 0.28, 0.38)]),
        ("gradient", [(Profile(t), 0.28) for t in (10, 20, 30)]),
    ):
        for profile, angle in cases:
            ray_rows.extend(
                (experiment, EYE, angle, profile.delta_t, x, z, slope)
                for x, z, slope in trajectory(profile, angle, distance=200)
            )

    results = (
        ("profile", "z_m temp_c n dn_dz_per_m", profiles),
        ("near_edge", "eye_m scale_m delta_t_k critical_depression_deg apparent_edge_m", scenarios),
        ("ray_paths", "experiment eye_m depression_deg delta_t_k x_m z_m slope_rad", ray_rows),
        ("imaging_map", "depression_deg source_height_m source_slope_deg", mapping),
        ("imaging_solutions", "orientation source_distance_m source_height_m depression_deg dz_d_elevation_m_per_deg turn_height_m", images),
        ("distance", "geometry apparent_m eye_m turn_height_m status depression_deg delta_t_k horizon_m turn_distance_m invariant_residual", distances),
        ("layer_convergence", "method layers dz_m turn_z_m turn_x_m error_z_m error_x_m exact_z_m exact_x_m", layers),
        ("rk4_verification", "steps dx_m exact_z_m computed_z_m absolute_error_m observed_order", rk),
        ("visibility_map", "eye_m distance_m source_height_m upright_count inverted_count", vis_cells),
        ("sensitivity", "factor nominal perturbation edge_low_m edge_nominal_m edge_high_m span_m", sensitivity),
        ("scale_scan", "H_m dn_dz0_per_m critical_deg near_edge_m turn_z_mm turn_x_m", scale_rows),
        ("spherical_scan", "apparent_m eye_m horizon_m depression_deg delta_t_k status", sph_scan),
        ("layer_risk", "method layers angle_over_critical depression_deg state ref_turn_m ref_range_m layer_turn_m layer_range_m signed_height_err_m signed_range_err_m", risk_rows),
        ("layer_risk_summary", "method layers missed_turn false_turn success_count median_abs_x_m p95_abs_x_m", risk_summary),
    )
    for name, columns, rows in results:
        csv_output(data, name + ".csv", columns, rows)

    assert len(scenarios) == 36 and len(distances) == 14 and len(layers) == 16
    assert sum(row[3] is None for row in layers) == 2
    assert len(vis_cells) == 7080 and len(sph_scan) == 30 and len(risk_rows) == 256
    assert vis_summary[0.50]["total"] == 3540 and vis_summary[1.50]["total"] == 3540
    assert vis_summary[0.50]["double_image"] == 2434 and vis_summary[1.50]["double_image"] == 1451
    assert vis_summary[0.50]["no_image"] == 52 and vis_summary[1.50]["no_image"] == 0
    assert risk_summary[0][2] == 9 and risk_summary[8][2] == 0
    assert all(r[3] == 0 for r in risk_summary)

    render_figures(ROOT, mapping, images, layers, vis_cells, sensitivity, scale_rows, sph_scan, risk_summary)
    render_deliverables(
        ROOT, profiles, scenarios, distances, images, layers, rk, flat_error, rk_turn_x,
        conv_orders, hydro_comp, vis_summary, sensitivity, scale_rows, sph_scan, risk_summary,
        latex=args.latex, sources_only=args.sources_only,
    )
    print("Verified core tasks (I)-(IV) + 4 extensions; generated 14 CSVs, 8 figures + QR code, and 15-page PDF report (cover + i-iii + 1-11).")


if __name__ == "__main__":
    main()
