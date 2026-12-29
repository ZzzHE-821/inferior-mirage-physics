"""Render crisp 300 DPI report figures with Pillow (Microsoft JhengHei)."""

import os
from math import log10, radians, tan
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.graphics.barcode import qr

from src.analysis import BASE, EYE, TARGET_X, TARGET_Z, trajectory
from src.physics_core import Profile


REPO_URL = "https://github.com/ZzzHE-821/inferior-mirage-physics"
NAVY = "#1B2A4A"
TEAL = "#117571"
RED = "#B83232"
BLUE = "#4B7799"
MUTED = "#4F5D70"
GRID = "#D5DCDF"


def font_path(bold=False):
    directory = Path(os.environ.get("MIRAGE_FONT_DIR", "C:/Windows/Fonts"))
    return str(directory / ("msjhbd.ttc" if bold else "msjh.ttc"))


class Figure:
    def __init__(self, panels=2):
        self.width = 1550 if panels == 2 else 1140
        self.height = 650
        self.image = Image.new("RGB", (self.width, self.height), "white")
        self.draw = ImageDraw.Draw(self.image)
        self.regular = ImageFont.truetype(font_path(), 29)
        self.small = ImageFont.truetype(font_path(), 24)
        self.bold = ImageFont.truetype(font_path(True), 34)
        self.panel_width = self.width / panels

    def text(self, xy, label, *, anchor="mm", color=NAVY, bold=False, small=False):
        font = self.bold if bold else (self.small if small else self.regular)
        self.draw.text(xy, label, fill=color, font=font, anchor=anchor)

    def axes(self, panel, title, x_range, y_range, x_ticks, y_ticks, xlabel, ylabel,
             *, margin=92, right_margin=46, right_ticks=None, right_label=None):
        x0 = margin + panel * self.panel_width
        x1 = (panel + 1) * self.panel_width - right_margin
        y0 = 114
        y1 = self.height - 150

        def xy(x, y):
            return (
                x0 + (x - x_range[0]) * (x1 - x0) / (x_range[1] - x_range[0]),
                y1 - (y - y_range[0]) * (y1 - y0) / (y_range[1] - y_range[0]),
            )

        self.text((x0, 20), title, anchor="lt", bold=True)
        if "^" in ylabel:
            base, exp = ylabel.split("^", 1)
            self.text((x0, y0 - 16), base, anchor="lb", color=MUTED)
            bx = x0 + self.draw.textlength(base, font=self.regular)
            self.text((bx + 1, y0 - 30), exp, anchor="lb", color=MUTED, small=True)
        else:
            self.text((x0, y0 - 16), ylabel, anchor="lb", color=MUTED)
        for y, label in y_ticks:
            _, yp = xy(0, y)
            self.draw.line((x0, yp, x1, yp), fill=GRID, width=2)
            self.text((x0 - 12, yp), label, anchor="rm", color=MUTED)
        for x, label in x_ticks:
            xp, _ = xy(x, 0)
            self.draw.line((xp, y1, xp, y1 + 8), fill=MUTED, width=2)
            self.text((xp, y1 + 12), label, anchor="mt", color=MUTED)
        self.draw.line((x0, y0, x0, y1, x1, y1), fill=MUTED, width=3)
        if right_ticks is not None:
            self.draw.line((x1, y0, x1, y1), fill=MUTED, width=3)
            r_min, r_max = right_ticks[0][0], right_ticks[-1][0]
            if right_label:
                self.text((x1, y0 - 16), right_label, anchor="rb", color=NAVY)
            for ry, rlabel in right_ticks:
                yp = y1 - (ry - r_min) * (y1 - y0) / (r_max - r_min)
                self.draw.line((x1, yp, x1 + 7, yp), fill=NAVY, width=2)
                self.text((x1 + 11, yp), rlabel, anchor="lm", color=NAVY)
        self.text(((x0 + x1) / 2, y1 + 68), xlabel, color=MUTED)
        return xy

    def line(self, xy, data, color, *, marks=False, width=5):
        points = [xy(*point) for point in data]
        if len(points) >= 2:
            self.draw.line(points, fill=color, width=width, joint="curve")
        if marks:
            radius = 7
            for x, y in points:
                self.draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=color)

    def dashed(self, xy, start, end, color):
        for j in range(0, 40, 2):
            points = [
                xy(*(a + (b - a) * k / 40 for a, b in zip(start, end)))
                for k in (j, j + 1)
            ]
            self.draw.line(points, fill=color, width=4)

    def legend(self, panel, entries, *, margin=92):
        x = panel * self.panel_width + margin
        y = self.height - 30
        for label, color in entries:
            self.draw.line((x, y, x + 25, y), fill=color, width=6)
            self.text((x + 34, y), label, anchor="lm")
            x += self.draw.textlength(label, font=self.regular) + 60


def ticks(values):
    return [(value, f"{value:g}") for value in values]


def logticks(values):
    return [(log10(v), f"{v:g}") for v in values]


def profile_plot():
    figure = Figure()
    heights = [i / 4000 for i in range(401)]
    for panel, (title, function, bounds, yticks, unit) in enumerate((
        ("近地空氣溫度", lambda z: BASE.temperature(z) - 273.15, (29, 51), (30, 35, 40, 45, 50), "溫度 (°C)"),
        ("空氣折射率", lambda z: BASE.refractivity(z) * 1e6, (244, 265), (245, 250, 255, 260, 265), "(n - 1) × 10^6"),
    )):
        xy = figure.axes(panel, title, (0, 10), bounds, ticks(range(0, 11, 2)), ticks(yticks), "離地高度 (cm)", unit)
        figure.line(xy, [(z * 100, function(z)) for z in heights], (RED, TEAL)[panel])
    return figure


def ray_plot():
    figure = Figure()
    variants = (
        ("改變入射俯角", [(BASE, a) for a in (0.18, 0.28, 0.38)], ("0.18°", "0.28°", "0.38°")),
        ("改變地面溫差（近轉向處）", [(Profile(t), 0.28) for t in (10, 20, 30)], ("10 K", "20 K", "30 K")),
    )
    colors = (NAVY, TEAL, RED)
    for panel, (title, cases, labels) in enumerate(variants):
        start, end = (0, 200) if panel == 0 else (90, 130)
        y_bounds = (0, 0.65) if panel == 0 else (0, 0.13)
        step = 50 if panel == 0 else 10
        heights = (0, 0.2, 0.4, 0.6) if panel == 0 else (0, 0.03, 0.06, 0.09, 0.12)
        xy = figure.axes(panel, title, (start, end), y_bounds, ticks(range(start, end + 1, step)),
                         ticks(heights), "水平距離 (m)", "離地高度 (m)")
        for (profile, angle), color in zip(cases, colors):
            points = trajectory(profile, angle, distance=end)
            figure.line(xy, [(x, max(0, z)) for x, z, _ in points if x >= start], color)
        figure.legend(panel, zip(labels, colors))
    return figure


def image_plot(mapping, images):
    figure = Figure()
    xy = figure.axes(0, "同一物點的兩條光路", (0, 280), (0, 0.8), ticks(range(0, 281, 70)),
                     ticks((0, 0.2, 0.4, 0.6, 0.8)), "水平距離 (m)", "離地高度 (m)")
    for row, color in zip(images, (NAVY, TEAL)):
        points = trajectory(BASE, row[3], distance=TARGET_X, step=0.125)
        figure.line(xy, [(x, z) for x, z, _ in points], color)
    d = EYE / tan(radians(images[1][3]))
    figure.dashed(xy, (0, EYE), (d, 0), RED)
    figure.legend(0, (("直達", NAVY), ("轉向", TEAL), ("視線延長", RED)))
    xy = figure.axes(1, "物高與視角的局部斜率", (-0.35, 0.15), (0, 1.05),
                     ticks((-0.3, -0.2, -0.1, 0, 0.1)), ticks((0, 0.25, 0.5, 0.75, 1)),
                     "觀測仰角 (°)", "物點高度 (m)")
    pieces = []
    for angle, z, _ in reversed(mapping):
        elevation = -angle
        if not -0.35 <= elevation <= 0.15 or not 0 <= z <= 1.05:
            if pieces and pieces[-1]:
                pieces.append([])
            continue
        if not pieces:
            pieces.append([])
        if pieces[-1] and elevation - pieces[-1][-1][0] > 0.001001:
            pieces.append([])
        pieces[-1].append((elevation, z))
    for piece in pieces:
        figure.line(xy, piece, NAVY)
    figure.dashed(xy, (-0.35, TARGET_Z), (0.15, TARGET_Z), MUTED)
    for row, color in zip(images, (NAVY, TEAL)):
        figure.line(xy, [(-row[3], TARGET_Z)], color, marks=True)
    return figure


def visibility_plot(cells):
    """Extension 1: Visibility and double-image map for eye heights 0.50 m vs 1.50 m."""
    row_colors = {0: "#ADB7AE", 1: "#76A2B9", 3: "#399590"}
    figure = Figure()
    for i, eye in enumerate((0.50, 1.50)):
        xy = figure.axes(i, f"眼高 {eye:.2f} m", (55, 655), (0.0375, 1.5125),
                         ticks(range(100, 651, 100)), ticks((0.25, 0.5, 0.75, 1, 1.25, 1.5)),
                         "物距 (m)", "物高 (m)")
        for h, x, z, up, down in cells:
            if h != eye:
                continue
            code = bool(up) + 2 * bool(down)
            left, top = xy(x - 5, z + 0.0125)
            right, bottom = xy(x + 5, z - 0.0125)
            figure.draw.rectangle((left, top, right, bottom), fill=row_colors[code])
        figure.line(xy, [(55, 0.0375), (655, 0.0375)], MUTED, width=3)
        figure.line(xy, [(55, 0.0375), (55, 1.5125)], MUTED, width=3)
        if i == 0:
            figure.line(xy, [(TARGET_X, TARGET_Z)], RED, marks=True)
    figure.legend(0, (("無像盲區", "#ADB7AE"), ("僅正像", "#76A2B9"), ("正倒雙像", "#399590")))
    figure.legend(1, (("代表物點 (280 m, 0.65 m)", RED),))
    return figure


def sensitivity_plot(sensitivity, scale_rows):
    """Extension 2: Single-parameter sensitivity on D_c and H scan on (z_t, x_t)."""
    figure = Figure()
    short_labels = ("眼高", "地面溫差", "熱層尺度", "背景氣溫", "大氣壓力", "俯角讀值")
    d_nom = sensitivity[0][4]
    xy = figure.axes(0, "單一參數微調對近緣的影響", (82, 94), (0.3, 6.7),
                     ticks(range(82, 95, 2)),
                     [(6 - i, lbl) for i, lbl in enumerate(short_labels)],
                     "表觀近緣 (m)", "", margin=155)
    figure.dashed(xy, (d_nom, 0.4), (d_nom, 6.6), MUTED)
    for i, (_, _, _, lo, nom, hi, span) in enumerate(sensitivity):
        y = 6 - i
        figure.line(xy, [(lo, y), (hi, y)], TEAL, marks=False, width=7)
        figure.line(xy, [(nom, y)], NAVY, marks=True)
        if span < 0.001:
            figure.text(xy(nom + 0.35, y), "寬度 < 0.001 m", anchor="lm", color=MUTED, small=True)
    figure.legend(0, (("微調範圍", TEAL), ("基準值", NAVY)), margin=155)

    # Right panel: dual y-axis showing H effect on z_t (mm) and x_t (m) at fixed ΔT = 20 K.
    x_range = (log10(0.0042), log10(0.24))
    z_min, z_max = 0.0, 50.0
    x_min, x_max = 100.0, 150.0
    xy_r = figure.axes(
        1, "固定 ΔT = 20 K 改變熱層尺度 H",
        x_range, (z_min, z_max),
        logticks((0.005, 0.01, 0.02, 0.05, 0.1, 0.2)),
        ticks((0, 10, 20, 30, 40, 50)),
        "熱層尺度 H (m，對數軸)", "轉向高度 (mm)",
        margin=88, right_margin=82,
        right_ticks=ticks((100, 110, 120, 130, 140, 150)),
        right_label="轉向距離 (m)",
    )
    pts_z = [(log10(r[0]), r[4]) for r in scale_rows if r[4] is not None]
    pts_x = [(log10(r[0]), z_min + (r[5] - x_min) * (z_max - z_min) / (x_max - x_min))
             for r in scale_rows if r[5] is not None]
    figure.line(xy_r, pts_z, TEAL, marks=True)
    figure.line(xy_r, pts_x, NAVY, marks=True)
    figure.legend(1, (("轉向高度", TEAL), ("轉向距離", NAVY)), margin=88)
    return figure


def distance_plot(sph_scan):
    """Extension 3: Spherical geometric horizon and required ΔT vs eye height."""
    figure = Figure()
    xy = figure.axes(
        0, "球面可行距離的幾何上限",
        (log10(0.19), log10(22)), (log10(0.85), log10(19)),
        logticks((0.2, 0.5, 1, 2, 5, 10, 20)), logticks((1, 2, 5, 10, 15)),
        "眼高 (m，對數軸)", "地平線弧長 (km)",
    )
    horizon_rows = [r for r in sph_scan if r[0] == 100]
    figure.line(xy, [(log10(r[1]), log10(r[2] / 1000.0)) for r in horizon_rows], NAVY, marks=True)
    figure.dashed(xy, (log10(0.19), 1.0), (log10(22), 1.0), RED)
    figure.legend(0, (("幾何地平線", NAVY), ("10 km 目標", RED)))

    xy = figure.axes(
        1, "有解時的 5 mm 轉向溫差",
        (log10(0.19), log10(22)), (log10(0.004), log10(75)),
        logticks((0.2, 0.5, 1, 2, 5, 10, 20)), logticks((0.01, 0.1, 1, 10)),
        "眼高 (m，對數軸)", "地面溫差 (K，對數軸)",
    )
    for d, color in zip((100, 1000, 10000), (NAVY, TEAL, RED)):
        pts = [(log10(r[1]), log10(r[4])) for r in sph_scan if r[0] == d and r[4] is not None and r[4] >= 0.004]
        figure.line(xy, pts, color, marks=True)
    figure.legend(1, (("100 m", NAVY), ("1 km", TEAL), ("10 km", RED)))
    return figure


def error_plot(convergence):
    figure = Figure()
    for panel, (title, column, limits, yticks, unit) in enumerate((
        ("轉向高度誤差", 5, (-7, -1.5), range(-7, -1), "log10 |Δz|（m）"),
        ("轉向距離誤差", 6, (-4, 1), range(-4, 2), "log10 |Δx|（m）"),
    )):
        xy = figure.axes(panel, title, (-3.45, -1.25), limits,
                         ticks((-3.4, -3, -2.5, -2, -1.5)), ticks(yticks), "log10 層厚（m）", unit)
        for method, color in (("midpoint_n", NAVY), ("linear_n2", TEAL)):
            rows = [r for r in convergence if r[0] == method and r[column] is not None]
            figure.line(xy, [(log10(r[2]), log10(r[column])) for r in rows], color, marks=True)
        if panel == 0:
            figure.legend(panel, (("層中點常值", NAVY), ("層內線性 n²", TEAL)))
    return figure


def layer_risk_plot(risk_summary):
    """Extension 4: Multi-angle missed-turn count and P95 range error."""
    figure = Figure()
    for i, (title, bounds, ys, ylabel) in enumerate((
        ("多角度漏判轉向數", (-0.55, 10.0), ticks((0, 2, 4, 6, 8, 10)), "漏判案例數（共 14 個）"),
        ("成功追跡轉向距離誤差", (-2.5, 2.6), logticks((0.01, 0.1, 1, 10, 100)), "絕對誤差 P95 (m)"),
    )):
        xy = figure.axes(i, title, (0.85, 3.22), bounds,
                         logticks((10, 40, 160, 640, 1280)), ys,
                         "分層數（對數軸）", ylabel)
        for method, color in (("midpoint_n", NAVY), ("linear_n2", TEAL)):
            pts = [(log10(r[1]), r[2] if i == 0 else log10(r[6])) for r in risk_summary if r[0] == method]
            figure.line(xy, pts, color, marks=True)
    figure.legend(0, (("層中點常值", NAVY), ("層內線性 n²", TEAL)))
    return figure


def qr_image(url=REPO_URL, module_px=14, border=2):
    """Render a crisp dark-navy QR code Pillow image using ReportLab's built-in encoder."""
    widget = qr.QrCodeWidget(url, barLevel="M")
    widget.qr.make()
    n = widget.qr.getModuleCount()
    size = (n + 2 * border) * module_px
    image = Image.new("RGB", (size, size), "white")
    draw = ImageDraw.Draw(image)
    for r in range(n):
        for c in range(n):
            if widget.qr.isDark(r, c):
                x0 = (c + border) * module_px
                y0 = (r + border) * module_px
                draw.rectangle((x0, y0, x0 + module_px - 1, y0 + module_px - 1), fill=NAVY)
    return image


def render_figures(root, mapping, images, layers, vis_cells, sensitivity, scale_rows, sph_scan, risk_summary):
    outputs = (
        ("fig1_profile.png", profile_plot),
        ("fig2_rays.png", ray_plot),
        ("fig3_images.png", lambda: image_plot(mapping, images)),
        ("fig4_visibility.png", lambda: visibility_plot(vis_cells)),
        ("fig5_sensitivity.png", lambda: sensitivity_plot(sensitivity, scale_rows)),
        ("fig6_distance.png", lambda: distance_plot(sph_scan)),
        ("fig7_error.png", lambda: error_plot(layers)),
        ("fig8_layer_risk.png", lambda: layer_risk_plot(risk_summary)),
    )
    figures = root / "figures"
    figures.mkdir(parents=True, exist_ok=True)
    for name, builder in outputs:
        builder().image.save(figures / name, dpi=(300, 300))
    qr_image().save(figures / "fig_qr.png", dpi=(300, 300))
