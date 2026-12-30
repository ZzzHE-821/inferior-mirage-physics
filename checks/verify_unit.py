"""單元檢查：驗證數值防呆、延伸計算、LaTeX 格式、PDF/Zip 與 CLI 工具。"""

import csv
from math import cos, isfinite, pi
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.analysis import (
    convergence,
    flat_hydrostatic_comparison,
    imaging,
    layer_convergence_orders,
    layer_risk_rows,
    layer_risk_summary,
    scale_scan_rows,
    sensitivity_rows,
    spherical_scan_rows,
    visibility_map,
)
from src.physics_core import Profile, continuous_leg, layered_turn


def expect_value_error(fn, label):
    try:
        fn()
    except ValueError:
        return
    raise AssertionError(f"Expected ValueError for {label}")


def test_physics_guards_and_precision():
    expect_value_error(lambda: Profile(scale=0.0), "scale=0")
    expect_value_error(lambda: Profile(scale=-0.02), "scale<0")
    expect_value_error(lambda: Profile(ambient=0.0), "ambient=0")
    expect_value_error(lambda: Profile(pressure=-1.0), "pressure<0")
    expect_value_error(lambda: Profile(delta_t=-400.0), "ground_temp<=0")

    p = Profile()
    expect_value_error(lambda: p.critical_angle(-0.1), "eye<0")
    assert p.critical_angle(0.0) == 0.0
    assert Profile(delta_t=0.0).critical_angle(0.5) == 0.0
    assert Profile(delta_t=-5.0).critical_angle(0.5) == 0.0

    p_sph = Profile(0.1544, 0.02)
    dz = 1e-12
    dq = p_sph.spherical_index_difference(0.005 + dz, 0.005)
    dq_grad = p_sph.spherical_index_gradient(0.005)
    assert dq > 0 and abs(dq / dz - dq_grad) / dq_grad < 1e-4, (dq / dz, dq_grad)

    for bad_panels in (0, -4, 3, True):
        expect_value_error(
            lambda bp=bad_panels: continuous_leg(p, 0.0, 0.5, p.index(0.5), panels=bp),
            f"panels={bad_panels!r}",
        )
    angle = p.critical_angle(0.5) * 1.00001
    q = p.index(0.5) * cos(angle)
    leg_new = continuous_leg(p, 0.0, 0.5, q, turning=False, panels=4096, eye=0.5, angle=angle)
    leg_old = continuous_leg(p, 0.0, 0.5, q, turning=False, panels=4096)
    assert isfinite(leg_new) and leg_new > 0 and abs(leg_new - leg_old) < 1e-6, (leg_new, leg_old)

    for bad_angle in (0.0, -0.01, pi / 2, pi):
        for lin in (False, True):
            expect_value_error(lambda a=bad_angle, l=lin: layered_turn(p, 0.5, a, 10, linear=l), f"angle={bad_angle}")
    for bad_layers in (0, -5, True):
        for lin in (False, True):
            expect_value_error(lambda n=bad_layers, l=lin: layered_turn(p, 0.5, 0.005, n, linear=l), f"layers={bad_layers!r}")
    expect_value_error(lambda: layered_turn(p, 0.0, 0.005, 10, linear=True), "eye=0")
    expect_value_error(lambda: layered_turn(p, -0.5, 0.005, 10, linear=False), "eye<0")
    print("physics_guards_and_precision passed")


def test_core_and_extensions():
    _, images = imaging()
    assert len(images) == 2 and {r[0] for r in images} == {"upright", "inverted"}

    layers, _, _, _ = convergence()
    orders = layer_convergence_orders(layers)
    assert orders["linear_n2"]["slope_z"] > 1.0 and orders["linear_n2"]["slope_x"] > 0.8

    comp = flat_hydrostatic_comparison()
    assert len(comp) == 3 and comp[-1]["hydro_over_req"] > 10.0
    assert 7.8 < comp[-1]["tangent_eye_m"] < 7.9

    cells, summary = visibility_map()
    assert len(cells) == 7080
    assert summary[0.50]["double_image"] == 2434 and summary[1.50]["double_image"] == 1451
    assert summary[0.50]["no_image"] == 52 and summary[1.50]["no_image"] == 0

    # Custom eye heights must work without hitting hardcoded assertions.
    _, custom_summary = visibility_map(eye_heights=(0.30, 1.00))
    assert custom_summary[0.30]["total"] == 3540 and custom_summary[1.00]["total"] == 3540

    sens = sensitivity_rows()
    assert len(sens) == 6
    assert max(sens, key=lambda r: r[6])[0].startswith("地面溫差")

    scales = scale_scan_rows()
    assert len(scales) == 6 and scales[-1][4] > scales[0][4]

    sph = spherical_scan_rows()
    assert len(sph) == 30

    risk = layer_risk_rows()
    rsum = layer_risk_summary(risk)
    assert len(risk) == 256 and len(rsum) == 16
    assert rsum[0][2] == 9 and rsum[8][2] == 0 and all(r[3] == 0 for r in rsum)
    print("core_and_extensions passed")


def test_raw_and_deliverables():
    lit_path = ROOT / "data/raw/literature_cases.csv"
    with lit_path.open(encoding="utf-8", newline="") as f:
        lit_rows = list(csv.DictReader(f))
    assert len(lit_rows) == 2

    pdf_path = ROOT / "docs/report/海市蜃樓_作品說明書.pdf"
    zip_path = ROOT / "docs/report/overleaf_upload.zip"
    tex_path = ROOT / "docs/report/main.tex"
    html_path = ROOT / "docs/index.html"
    qr_path = ROOT / "figures/fig_qr.png"
    assert pdf_path.exists() and pdf_path.stat().st_size > 100_000
    assert zip_path.exists() and tex_path.exists()
    assert html_path.exists() and qr_path.exists()
    html = html_path.read_text(encoding="utf-8")
    assert "RK4" in html and "inferior-mirage-physics" in html

    tex = tex_path.read_text(encoding="utf-8")
    for bad_token in ("θ", "ρ", "∝", "≫", "≤", "≥", "≈", "√", "∫", "h_e", "T_∞", "P_0", "Δn_req", "Δn_hydro", "turn_distance", "zzzhe-821.github.io"):
        assert bad_token not in tex, f"Unexpected raw token in main.tex: {bad_token}"
    assert r"\theta" in tex
    assert tex.count(r"\begin{equation}") == 7 and tex.count(r"\end{equation}") == 7
    assert "$$" not in tex, "Accidental adjacent $$ in main.tex"
    assert r"$R\phi$" in tex
    assert r"-{}-target-x" in tex and r"-{}-target-z" in tex
    assert r"-(D_{c}^{2} / h_{e})" in tex
    assert r"$h_{e} / \tan(" in tex
    assert r"\pagenumbering{roman}" in tex and r"\pagenumbering{arabic}" in tex
    assert r"\tocmain{" in tex and "Nomenclature" in tex and "國立中興大學電機資訊學院學士班" in tex
    assert "https://github.com/ZzzHE-821/inferior-mirage-physics" in tex
    assert r"n_{\mathrm{top}}" in tex
    assert "tcolorbox" in tex and "fig_qr.png" in tex and r"\begin{document}" in tex
    assert tex.count(r"\begin{") == tex.count(r"\end{"), "Unbalanced LaTeX begin/end environments"

    with ZipFile(zip_path) as zf:
        names = set(zf.namelist())
        assert "main.tex" in names
        assert "figures/fig_qr.png" in names
        for i in range(1, 9):
            assert any(n.startswith(f"figures/fig{i}_") for n in names), f"missing fig{i}"
    print("raw_and_deliverables passed")


def test_cli_smoke():
    script = str(ROOT / "simulate.py")
    commands = (
        [sys.executable, script, "conditions", "--target-x", "280", "--target-z", "0.65"],
        [sys.executable, script, "distance"],
        [sys.executable, script, "error", "--layers", "10", "40", "160"],
        [sys.executable, script, "scale-scan"],
    )
    for cmd in commands:
        proc = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)
        assert proc.stdout.strip(), cmd
        if "conditions" in cmd:
            assert "-4.53" in proc.stdout and ("+4.88" in proc.stdout or "+4.89" in proc.stdout), proc.stdout

    # CLI validation must exit cleanly (non-zero, no traceback) on bad inputs.
    for bad_cmd in (
        [sys.executable, script, "conditions", "--angle", "0"],
        [sys.executable, script, "conditions", "--target-x", "280"],
    ):
        proc = subprocess.run(bad_cmd, cwd=ROOT, capture_output=True, text=True)
        assert proc.returncode != 0 and "Traceback" not in proc.stderr, (bad_cmd, proc.returncode, proc.stderr)
    print("cli_smoke passed")


if __name__ == "__main__":
    test_physics_guards_and_precision()
    test_core_and_extensions()
    test_raw_and_deliverables()
    test_cli_smoke()
    print("ALL UNIT CHECKS PASSED")
