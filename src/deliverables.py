"""產生 15 頁書面作品說明書（封面 + i–iii 前置頁 + 正文 1–11 頁，含 Overleaf 上傳包）。"""

from collections import Counter
from io import BytesIO
from math import acos, cos, degrees, floor, log10, radians, tan
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Flowable, Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.analysis import BASE, EYE
from src.physics_core import EARTH_RADIUS
from src.plotting import GRID, MUTED, NAVY, REPO_URL, TEAL, font_path


PAPER_URL = "https://siebrenvanderwerf.nl/docs/2011_AsphaltMirage_AO.pdf"
NIST_URL = "https://emtoolbox.nist.gov/wavelength/documentation.asp"
EARTH_URL = "https://nssdc.gsfc.nasa.gov/planetary/factsheet/sunfact.html"
AIR_URL = "https://www.grc.nasa.gov/www/k-12/airplane/atmosmet.html"
ALT_URL = "https://doi.org/10.1007/s11434-011-4347-9"


def _sci(value, digits=2):
    if value == 0:
        return "0"
    exp = floor(log10(abs(value)))
    mant = value / (10 ** exp)
    sup_map = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
    return f"{mant:.{digits}f} × 10{str(exp).translate(sup_map)}"


def table_distance(distances):
    rows = [("路面", "表觀距離", "眼高", "俯角", "擦地 ΔT", "5 mm ΔT", "5 mm 轉向距離")]
    for limit, case in zip(distances[::2], distances[1::2]):
        geometry, d, eye, _, _, angle, delta, _, xt, _ = case
        rows.append((
            "平面" if geometry == "flat" else "球面", f"{d:,.0f} m", f"{eye:g} m",
            "—" if angle is None else f"{angle:.5f}°",
            "—" if delta is None else f"{limit[6]:.5g} K",
            "—" if delta is None else f"{delta:.5g} K",
            "超過地平線" if xt is None else f"{xt:,.1f} m",
        ))
    return rows


def table_near_edge(scenarios):
    by_key = {(row[0], row[2]): (row[3], row[4]) for row in scenarios if abs(row[1] - 0.02) < 1e-12}
    rows = [("地面溫差 ΔT", "臨界俯角 βc", "hₑ = 0.3 m 近緣", "hₑ = 0.5 m 近緣", "hₑ = 1.5 m 近緣")]
    for dt in (5, 10, 20, 30):
        crit_05, edge_05 = by_key[(0.5, dt)]
        _, edge_03 = by_key[(0.3, dt)]
        _, edge_15 = by_key[(1.5, dt)]
        rows.append((
            f"{dt} K",
            f"{crit_05:.5f}°",
            f"{edge_03:.1f} m",
            f"{edge_05:.1f} m",
            f"{edge_15:.1f} m",
        ))
    return rows


def report_pages(
    profiles, scenarios, distances, images, layers, rk, flat_error, rk_turn_x,
    conv_orders, hydro_comp, vis_summary, sensitivity, scale_rows, sph_scan, risk_summary,
):
    beta = BASE.critical_angle(EYE)
    edge = EYE / tan(beta)
    edge_03 = 0.3 / tan(BASE.critical_angle(0.3))
    edge_10 = 1.0 / tan(BASE.critical_angle(1.0))
    edge_15 = 1.5 / tan(BASE.critical_angle(1.5))
    horizon_05_km = EARTH_RADIUS * acos(EARTH_RADIUS / (EARTH_RADIUS + EYE)) / 1000.0
    min_eye_10km = EARTH_RADIUS * (1.0 / cos(10000.0 / EARTH_RADIUS) - 1.0)
    sph_10km_20m = next(
        row for row in distances
        if row[0] == "sphere" and row[1] == 10000 and row[2] == 20.0 and row[3] == 0.005
    )
    horizon_20_km = sph_10km_20m[7] / 1000.0
    dt_10km_20m = sph_10km_20m[6]

    direct, inverse = images
    near = EYE / tan(radians(inverse[3]))
    lin_640 = layers[-3]
    midpoint, linear = layers[-2:]
    rk_turn_diff = abs(rk_turn_x - linear[8])

    mid_orders = conv_orders["midpoint_n"]
    lin_orders = conv_orders["linear_n2"]
    mid_10 = risk_summary[0]
    mid_1280 = risk_summary[7]
    lin_1280 = risk_summary[15]
    p95_ratio = round(mid_1280[6] / lin_1280[6])
    double_gain_pct = round((vis_summary[0.5]["double_image"] / vis_summary[1.5]["double_image"] - 1.0) * 100.0)

    sph_counts = Counter((r[0], r[5]) for r in sph_scan)
    h_sens = next(r for r in sensitivity if "H" in r[0])

    toc_entries = [
        (0, "符號與物理常數總表", "iii"),
        (0, "1　梯度折射率與光線行進模型（任務 I）", "1"),
        (1, "1.1　座標系、折射不變量與連續光線微分方程", "1"),
        (1, "1.2　入射俯角與折射率梯度的影響", "1"),
        (0, "2　地表空氣折射率與形成條件（任務 II）", "2"),
        (1, "2.1　指數溫度剖面、乾空氣折射率與臨界俯角", "2"),
        (1, "2.2　形成條件對照與正倒雙像", "3"),
        (0, "3　遠距成像條件：100 m、1 km 與 10 km（任務二 III）", "4"),
        (1, "3.1　平面與球面靜力氣壓反推及氣壓量級比較", "4"),
        (1, "3.2　地球曲率與幾何地平線上限", "5"),
        (0, "4　分層計算誤差與改善證明（任務三 IV）", "6"),
        (1, "4.1　中點常值法 vs. 層內線性 n² 分層與多角度統計", "6"),
        (1, "4.2　RK4 積分器解析驗證", "7"),
        (0, "5　補充討論：眼高分區與參數敏感度", "8"),
        (1, "5.1　不同眼高（0.50 m vs. 1.50 m）的可見性分區", "8"),
        (1, "5.2　參數敏感度分析與熱層尺度 H 掃描", "9"),
        (0, "6　結論、模型限制與參考資料", "10"),
        (0, "A　開源程式碼與精簡重現說明", "11"),
    ]

    nomenclature_rows = [
        ("符號", "物理意義", "採用數值／定義", "SI 單位", "備註與適用條件"),
        ("x、z", "水平距離與離地高度", "x ≥ 0、z ≥ 0", "m", "眼睛位於 (0, hₑ)，z = 0 為平坦路面"),
        ("hₑ", "觀測者眼高", "0.50（掃描 0.2–20）", "m", "基準設 0.50 m；球面 10 km 示範取 20 m"),
        ("α、β", "觀測仰角與俯角", "β = −α", "rad（°）", "自水平線起算，仰角向上為正、俯角向下為正"),
        ("βc", "臨界俯角", "0.32694°（基準）", "rad（°）", "arccos[n(0)/n(hₑ)]，碰地前可轉向最大俯角"),
        ("xₛ、zₛ", "目標物距與物高", "280、0.65（代表點）", "m", "可見分區掃描 60–650 m × 0.05–1.50 m"),
        ("xₜ、zₜ", "轉向距離與轉向高度", "106.84 m、6.55 mm", "m", "彎曲光線最低點（α = 0），基準 0.28° 射線"),
        ("D、Dc", "表觀距離與表觀近緣", "Dc = 87.62 m（基準）", "m", "視線直線延長撞地距離；Dc = hₑ / tan βc"),
        ("T(z)、T∞", "空氣溫度與背景氣溫", "T∞ = 303.15（30 °C）", "K", "指數剖面 T(z) = T∞ + ΔT exp(−z/H) [1]"),
        ("ΔT", "貼地空氣溫差", "20（掃描 5–30）", "K", "基準貼地氣溫 50 °C（參考 [1] 式 5 與圖 3）"),
        ("H", "熱層特徵厚度（尺度）", "0.02（0.005–0.20）", "m", "溫差衰減至 1/e 之特徵高度"),
        ("A", "乾空氣可見光折射係數", "7.872 × 10⁻⁷", "K/Pa", "n(z) = 1 + AP/T(z)（[1] 式 1 換算）[1,2]"),
        ("P₀、P(z)", "地表氣壓與靜力氣壓", "P₀ = 101,325", "Pa", "標準大氣壓；球面模型納入重力靜力衰減"),
        ("n(z)、q", "空氣折射率與折射不變量", "q = n(z) cos α", "無因次", "水平分層守恆量；轉向點滿足 q = n(zₜ)"),
        ("R、φ", "地球平均半徑與地心弧角", "R = 6.371 × 10⁶", "m、rad", "地表弧長 Rφ；球面守恆 Q(z) cos α = q [3]"),
        ("g、Rₐ", "標準重力與乾空氣常數", "9.80665、287.05", "m/s²、J/(kg·K)", "靜力大氣壓強公式 P(z) 參數 [3,4]"),
        ("N、Δz", "垂直分層數與單層厚度", "N = 10–1280", "無因次、m", "Δz = hₑ/N；層上下端點折射率 ntop、nbot"),
    ]

    return [
        # PDF p.1: Cover Page (unnumbered)
        ("cover", "熱路面上的下現海市蜃樓", [
            ("cover", {
                "school": "國立中興大學電機資訊學院學士班",
                "course": "普通物理期末專題書面報告",
                "title": "熱路面上的下現海市蜃樓",
                "subtitle": "基於梯度折射率光線追蹤之成像條件、遠距曲率與分層誤差分析",
                "en_subtitle": "Inferior Mirage over Hot Asphalt: Gradient-Index Ray Tracing,\nDistance Inversion, and Layer-Discretization Error Analysis",
                "members": [("林育賢", "4115064210"), ("董亮廷", "4115064232")],
                "date": "中華民國 115 年 12 月（2026 年 12 月）",
            }),
        ]),
        # PDF p.2 (i): Abstract + Keywords (clean MLB-style layout)
        ("abstract", "摘　要", [
            ("center_title", "摘　要"),
            ("p", "炎熱夏季的柏油路常在遠方出現宛如積水的倒影，這類現象屬於貼地熱空氣所造成的下現海市蜃樓。本專題使用 Python 建立二維梯度折射率光線追蹤程式，從司乃耳定律導出水平分層的折射不變量與連續光線微分方程，結合乾空氣指數溫度剖面與四階 Runge–Kutta（RK4）數值積分，依序完成光路與俯角／梯度分析（任務 I）、折射率剖面與形成條件（任務 II）、100 m／1 km／10 km 遠距反推（任務二 III），以及數值分層誤差與改善證明（任務三 IV），並於後方補充眼高可見分區與參數敏感度討論。"),
            ("p", f"在背景氣溫 30 °C、貼地空氣溫差 ΔT = 20 K、熱層特徵厚度 H = 2 cm、眼高 hₑ = 0.50 m 的基準設定下，臨界俯角約 βc = {degrees(beta):.3f}°，最靠近眼睛的表觀積水邊緣約在 Dc = {edge:.1f} m；距離 280 m、高 0.65 m 的目標點會同時形成上方直達正像與下方彎曲倒像，轉向點離地僅 {inverse[5]*1000:.2f} mm。延伸至遠距情境時，10 km 處受地球曲率與幾何地平線限制，0.50 m 眼高無法直接看見第一交點（相切眼高需約 {min_eye_10km:.2f} m），且球面模型中的靜力氣壓差已是平面熱層所需折射率差的 {hydro_comp[-1]['hydro_over_req']:.1f} 倍，說明遠距計算不可直接忽略大氣壓力隨高度的變化。"),
            ("p", f"在數值誤差驗證方面，將傳統中點常值分層改寫為層內線性 n² 分層後，10 層的轉向漏判從 {mid_10[2]}/14 降至 0/14，1280 層之 P95 轉向距離誤差則從 {mid_1280[6]:.2f} m 縮小至 {lin_1280[6]*1000:.2f} mm（改善 {p95_ratio} 倍），並以拋物線折射率剖面的解析解驗證 RK4 具四階收斂特性。補充討論亦顯示，將眼高由 1.50 m 降至 0.50 m 可使掃描範圍內的雙像格點增加 {double_gain_pct}%；參數敏感度分析則指出 ΔT 與 hₑ 主導表觀近緣距離 Dc，而熱層尺度 H 主要改變轉向高度與成像距離分佈。"),
            ("keywords", "下現海市蜃樓、梯度折射率、司乃耳定律、四階 Runge–Kutta 法、靜力大氣模型、幾何地平線、層內線性 n² 分層法"),
        ]),
        # PDF p.3 (ii): Table of Contents
        ("front", "目　錄", [
            ("rule",),
            ("toc", toc_entries),
        ]),
        # PDF p.4 (iii): Nomenclature
        ("nomenclature", "符號與物理常數總表（Nomenclature）", [
            ("rule",),
            ("p", "全篇物理推導、數值模擬與圖表座標軸皆採用國際單位制（SI）；僅於小尺度高度與視角讀值時輔以 mm、cm、km 或度（°）標示。核心物理量、座標變數與採用常數彙整如表 1。"),
            ("caption", "表 1：本專題採用之物理符號、數值常數與 SI 單位定義。"),
            ("table", nomenclature_rows, (0.10, 0.205, 0.19, 0.13, 0.375)),
            ("h", "座標系與三個容易搞混的距離"),
            ("p", "我們把眼睛放在 (0, hₑ)，x 軸水平朝遠方，z 軸垂直向上，路面設在 z = 0；仰角 α 向上為正，俯角 β = −α。為避免計算時混淆，全篇分開記錄三個距離：物距 xₛ（物體實際距離）、轉向距離 xₜ（彎曲光線最低點位置），以及表觀距離 D（視線直線延長第一次撞到路面的距離）。球面模型中，水平距離改以地表弧長 Rφ 表示。"),
        ]),
        # Body p.1 (PDF p.5): Task (I)
        ("body", "1　梯度折射率與光線行進模型（任務 I）", [
            ("h", "1.1　座標系、折射不變量與連續光線微分方程"),
            ("p", "因為模型假設折射率只跟高度 z 有關，可以把路面上的空氣想像成很多片疊在一起的水平薄層。光線穿過每一片薄層的邊界時都會遵守司乃耳定律 n sin θ = 常數，其中 θ 是光線和垂直法線的夾角。改成從水平線算起的仰角 α（θ = 90° − α）後，就得到沿著整條光路都保持不變的量 q = n(z) cos α。"),
            ("p", "把 n(z) cos α = 常數對水平距離 x 微分，可以得到 (dn/dz)(dz/dx) cos α − n sin α (dα/dx) = 0；再把幾何斜率關係 dz/dx = tan α = sin α / cos α 代進去消掉 sin α 與 cos α，就整理出下面這組連續光線的微分方程："),
            ("eq", "dz/dx = tan α，　dα/dx = (1/n) (dn/dz)",
             r"\frac{dz}{dx} = \tan\alpha, \qquad \frac{d\alpha}{dx} = \frac{1}{n}\frac{dn}{dz}.",
             r"\frac{dz}{dx} = \tan\alpha,\quad\quad \frac{d\alpha}{dx} = \frac{1}{n}\frac{dn}{dz}."),
            ("p", "光線在最接近地面的轉向點剛好呈水平（α = 0），因此轉向高度 zₜ 滿足 q = n(zₜ)。在這個專題裡，我們使用四階 Runge–Kutta（RK4）法從眼睛的位置往遠方一步一步推進，算出整條光線的軌跡 (x, z) 與斜率 tan α；RK4 的數值收斂階數會在第 7 頁用已知解析解驗證。"),
            ("fig", "fig2_rays.png"),
            ("caption", "圖 1：眼高 0.50 m、H = 0.02 m 時的光線路徑。左：固定 ΔT = 20 K 改變俯角（0.38° 超過臨界角直接觸地）；右：固定俯角 0.28° 改變地面溫差 ΔT（10 K 時折射彎曲不足而觸地）。"),
            ("h", "1.2　入射俯角與折射率梯度的影響"),
            ("p", "1. 改變俯角（左圖）：貼地空氣越靠近路面溫度越高，dn/dz > 0，所以 dα/dx > 0，光線會不斷往上方彎回去。俯角比較小時，光線斜斜進入熱層的時間較長、在離地較高的地方就能轉向；俯角接近臨界角時，光線會貼近地面才勉強折返；一旦超過臨界角，轉向之前就會直接打到柏油路。"),
            ("p", f"2. 改變折射率梯度（右圖）：地面與背景的溫差 ΔT 越大，垂直折射率梯度 dn/dz 也越大，光線曲率 dα/dx 就越強。在同一個 0.28° 的俯角下，ΔT = 10 K 會直接撞地，ΔT = 20 K 會在離地約 {linear[7]*1000:.2f} mm 處轉向，ΔT = 30 K 則在更靠前、更高的位置就提早彎起來。另一項決定梯度的熱層厚度 H，會在第 9 頁補充討論（二）中另做掃描比較。"),
        ]),
        # Body p.2 (PDF p.6): Task (II) part 1
        ("body_med", "2　地表空氣折射率與形成條件（任務 II）", [
            ("h", "2.1　指數溫度剖面、乾空氣折射率與臨界俯角"),
            ("p", "大太陽把柏油路曬熱之後，貼近路面的空氣溫度明顯高於上方。由理想氣體密度 ρ ∝ P/T 與稀薄氣體折射度 n − 1 ∝ ρ 可知，熱空氣分子比較疏，光走起來稍微快一點，折射率 n 比較小；光線從上方冷空氣斜斜往下進入熱空氣時，就會往折射率比較大的上方彎曲。我們參考 van der Werf（2011）研究公路蜃景所使用的指數溫度剖面，把背景氣溫設在 30 °C、標準氣壓 101,325 Pa 來計算。[1,2,5]"),
            ("eq", "T(z) = T∞ + ΔT exp(−z / H)",
             r"T(z) = T_{\infty} + \Delta T \exp\!\left(-\frac{z}{H}\right).",
             r"T(z) = T_{\infty} + \Delta T \exp\left(-\frac{z}{H}\right)."),
            ("eq", "n(z) = 1 + AP / T(z)，　dn/dz = APΔT exp(−z / H) / (H T²)",
             r"n(z) = 1 + \frac{AP}{T(z)}, \qquad \frac{dn}{dz} = \frac{AP\Delta T \exp(-z/H)}{H\,T(z)^{2}}.",
             r"n(z) = 1 + \frac{AP}{T(z)},\quad\quad \frac{dn}{dz} = \frac{AP\Delta T \exp(-z/H)}{H\,T(z)^{2}}."),
            ("table", [
                ("符號", "使用數值", "說明與參考來源"),
                ("A", "7.872 × 10⁻⁷ K/Pa", "乾空氣可見光折射係數（[1] 式 1，換算為 Pa）"),
                ("P₀、T∞", "101,325 Pa、303.15 K", "標準大氣壓與 30 °C 背景氣溫"),
                ("ΔT、H、hₑ", "20 K、0.02 m、0.50 m", "基準設定（參考 [1] 式 5 與圖 3，貼地空氣 50 °C）"),
                ("R、g、Rₐ", "6,371 km、9.80665 m/s²、287.05 J/(kg·K)", "地球平均半徑、重力加速度與乾空氣常數 [3,4]"),
            ], (0.21, 0.34, 0.45)),
            ("caption", "表 2：本報告採用的主要常數與基準模擬參數。"),
            ("fig", "fig1_profile.png"),
            ("caption", "圖 2：貼近地面 10 cm 內的溫度（左）與折射度 (n − 1) × 10⁶（右）。可以看出越貼地折射率越低。"),
            ("p", f"代入基準參數後，高度 z = 0、2、10 cm 的氣溫分別是 {profiles[0][1]:.2f}、{profiles[3][1]:.2f}、{profiles[6][1]:.2f} °C，折射率則是 {profiles[0][2]:.9f}、{profiles[3][2]:.9f}、{profiles[6][2]:.9f}。因為兩點之間的 n 只差到小數點後第五位左右，如果直接把兩個接近 1.00025 的數相減容易損失精度，所以程式裡先做代數化簡，再用 expm1 算溫差。"),
            ("eq", "βc = arccos[n(0)/n(hₑ)] = 2 arcsin√[(n(hₑ) − n(0))/(2 n(hₑ))]，　Dc = hₑ / tan βc",
             r"\beta_{c} = \arccos\!\left[\frac{n(0)}{n(h_{e})}\right] = 2\arcsin\!\sqrt{\frac{n(h_{e}) - n(0)}{2\,n(h_{e})}}, \qquad D_{c} = \frac{h_{e}}{\tan\beta_{c}}.",
             r"\beta_{c} = \arccos\left[\frac{n(0)}{n(h_{e})}\right] = 2\arcsin\sqrt{\frac{n(h_{e}) - n(0)}{2\,n(h_{e})}},\quad\quad D_{c} = \frac{h_{e}}{\tan\beta_{c}}."),
            ("p", f"下現海市蜃樓的幾何形成條件有兩個：第一，近地必須出現正的折射率梯度（dn/dz > 0，路面比上方空氣熱）；第二，視線的俯角要滿足 0 < β < βc，光線才能在碰到路面之前轉向。式 (4) 的 arcsin 形式是用半角恆等式 1 − cos βc = 2 sin²(βc/2) 改寫，用來避免 cos βc 非常接近 1 時的數值誤差。簡單對照論文照片：van der Werf [1] 在眼高約 1 m 的照片裡估計積水邊緣約在 160 m（當時路面略帶起伏）；同樣 1 m 眼高代入本平路基準得到 {edge_10:.1f} m，數量級一致。"),
        ]),
        # Body p.3 (PDF p.7): Task (II) part 2
        ("body_med", "2.2　形成條件對照與正倒雙像（任務 II）", [
            ("p", "為了直接比較眼高與地面溫差對形成條件的影響，我們固定熱層尺度 H = 0.02 m，整理了 3 種眼高（0.3、0.5、1.5 m）與 4 種溫差（5、10、20、30 K）共 12 組臨界俯角與表觀近緣距離（完整 36 組含 H = 0.08、0.20 m 存在 data/processed/near_edge.csv）。"),
            ("table", table_near_edge(scenarios), (0.18, 0.22, 0.20, 0.20, 0.20)),
            ("caption", "表 3：固定 H = 0.02 m 時，不同溫差與眼高下的臨界俯角 βc 與表觀近緣距離 Dc（βc 取眼高 0.5 m；在此尺度下 0.3 m 與 1.5 m 的 βc 與之相差不到 6 × 10⁻⁵ °）。"),
            ("p", f"可以看到在 hₑ ≫ H 時，溫差越強、臨界俯角越大，積水邊緣就越靠近腳邊；而當 ΔT 固定時，眼高從 1.5 m 降到 0.3 m，表觀近緣會從 {edge_15:.1f} m 大幅拉近到 {edge_03:.1f} m（ΔT = 20 K），幾乎是跟眼高成正比縮小。"),
            ("fig", "fig3_images.png"),
            ("caption", "圖 3：基準設定（hₑ = 0.50 m、ΔT = 20 K、H = 0.02 m）下，物距 280 m、物高 0.65 m 的兩條成像光路（左），以及固定 280 m 時物高對觀測仰角的關係（右）。"),
            ("h", "正像、倒像與表觀積水邊緣"),
            ("p", "我們利用光路可逆原理從眼睛反向射光，找出距離 280 m、高 0.65 m 的物點所對應的兩個觀測仰角："),
            ("p", f"1. 正像（上方直達光）：仰角 {(-direct[3]):+.5f}°，在物平面上的斜率 dz/dα = {direct[4]:+.2f} m/°。斜率為正代表物體越高，視線也要抬越高，所以影像方向和實物一樣。"),
            ("p", f"2. 倒像（下方彎曲光）：仰角 {f'{(-inverse[3]):+.5f}'.replace('-', '−')}°，在物平面上的斜率 dz/dα = {f'{inverse[4]:+.2f}'.replace('-', '−')} m/°。斜率為負代表物體越高的地方反而要往下看，所以看到的是倒過來的虛像；這道光線最低點離地 {inverse[5]*1000:.2f} mm，把它的視線往回直線延長到路面 hₑ / tan({inverse[3]:.5f}°) 約落在 {near:.1f} m。"),
            ("p", "從圖 3 右圖也能看出一個轉折點：在該曲線上斜率由負轉正的極小值位置，就是這條距離下能看到的最矮高度；低於這個高度的物體不會有光線連到眼睛。不同眼高下整個平面的可見分區變化，會在第 8 頁補充討論（一）呈現。"),
        ]),
        # Body p.4 (PDF p.8): Task II (III) part 1
        ("body", "3　遠距成像條件：100 m、1 km 與 10 km（任務二 III）", [
            ("h", "3.1　平面與球面靜力氣壓反推及氣壓量級比較"),
            ("p", "固定背景 30 °C、P₀ = 101,325 Pa 與 H = 0.02 m，我們用表觀路面交點 D 反推需要的地面溫差 ΔT。除了剛好擦地 zₜ = 0 的極限，也另外算了一組離地 5 mm 轉向的案例。平面模型直接解 n(zₜ) = n(hₑ) cos β；球面模型則設 φ = D/R、r = R + z，加上靜力大氣壓強公式，由球對稱守恆量 n(r) r cos α = 常數兩邊同除以 R，改寫成 Q(z) cos α = q，其中 Q(z) = n(z)(1 + z/R)："),
            ("eq", "P(z) = P₀ exp[−(g / Rₐ) ∫₀ᶻ dz′ / T(z′)]，　tan β = [hₑ + R(1 − cos φ)] / (R sin φ)",
             r"P(z) = P_{0}\exp\!\left(-\frac{g}{R_{a}}\int_{0}^{z}\frac{dz'}{T(z')}\right), \qquad \tan\beta = \frac{h_{e} + R(1 - \cos\phi)}{R\sin\phi}.",
             r"P(z) = P_{0}\exp\left(-\frac{g}{R_{a}}\int_{0}^{z}\frac{dz^{\prime}}{T(z^{\prime})}\right),\quad\quad \tan\beta = \frac{h_{e} + R(1 - \cos\phi)}{R\sin\phi}."),
            ("table", table_distance(distances), (0.10, 0.15, 0.09, 0.14, 0.15, 0.16, 0.21)),
            ("caption", "表 4：平面與球面模型反推 100 m、1 km、10 km 的結果（共 14 組，10 km 球面改用眼高 20 m 的原因見下頁）。最右欄為光路最低點距離，表觀距離 D 在第二欄。"),
            ("h", "為什麼遠距離不能只用平面等壓模型？"),
            ("p", "把距離從 100 m 拉到 10 km，俯角 β 縮小一百倍，平面模型算出來的所需折射率差 Δn ≈ 2 n sin²(β/2) 則縮小一萬倍。可是空氣壓強本來就會隨高度變小（0.5 m 的靜力壓差會讓光線略微往下彎，方向跟蜃景相反）。下表把兩者拿來直接比較："),
            ("table", [
                ("目標距離 D", "平面俯角 β", "所需 Δn（熱層）", "省略的 |Δn（靜力）|", "靜力／所需比值"),
                *((f"{r['distance_m']:,.0f} m", f"{r['flat_beta_deg']:.5f}°", _sci(r["dn_req"], 2), _sci(abs(r["dn_hydro"]), 2),
                   f"{r['hydro_over_req']:.4f} ({r['hydro_over_req']*100:.2f}%)")
                  for r in hydro_comp),
            ], (0.15, 0.17, 0.22, 0.22, 0.24)),
            ("caption", "表 5：眼高 0.5 m 時，平面等壓模型忽略的重力靜力折射率差與熱層所需值比較。"),
            ("p", f"100 m 時靜力氣壓差只佔 {hydro_comp[0]['hydro_over_req']*100:.2f}%，所以平面近似很夠用；到了 1 km 就佔了 {hydro_comp[1]['hydro_over_req']*100:.1f}%；到了 10 km，靜力氣壓差反而比熱層所需值大 {hydro_comp[2]['hydro_over_req']:.1f} 倍而且方向相反。這也說明為什麼距離一拉遠，一定要把球面跟氣壓變化加進來算。"),
        ]),
        # Body p.5 (PDF p.9): Task II (III) part 2
        ("body", "3.2　地球曲率與幾何地平線上限（任務二 III）", [
            ("p", f"除了氣壓之外，地球是圓的這件事也直接決定了視線摸不摸得到遠方路面。在半徑 R = 6,371 km 的球面上，直線視線跟地面的第一個交點必須滿足 D ≤ R arccos[R/(R + hₑ)] ≈ √(2 R hₑ)。眼高只有 0.5 m 時，幾何地平線大約在 {horizon_05_km:.3f} km，所以 10 km 遠的路面其實已經被地球彎下去擋住，不管路面加熱到幾度都沒辦法直接連到眼睛。"),
            ("fig", "fig6_distance.png"),
            ("caption", "圖 4：左：幾何地平線弧長隨眼高變化與 10 km 目標線；右：固定 H = 0.02 m、轉向高度 5 mm 時，各眼高需要的地面溫差。"),
            ("table", [
                ("目標距離 D", "可行解 (0–70 K)", "超過幾何地平線", "超出 0–70 K 範圍"),
                *((f"{d:,.0f} m", f"{sph_counts[d, 'feasible']} / 10", f"{sph_counts[d, 'beyond_geometric_horizon']} / 10",
                   f"{sph_counts[d, 'outside_0_to_70_K']} / 10")
                  for d in (100, 1000, 10000)),
            ], (0.22, 0.26, 0.26, 0.26)),
            ("caption", "表 6：10 種眼高（0.2–20 m）在 H = 0.02 m、5 mm 轉向條件下的球面可行性分類。"),
            ("p", f"反過來算，如果想讓視線剛好切到 10 km 的地面，眼高至少要 hₑ,min = R[sec(D/R) − 1] ≈ {min_eye_10km:.2f} m。所以表 4 的示範改取眼高 20 m（這時地平線拉遠到約 {horizon_20_km:.2f} km），在離地 5 mm 處轉向只需要大約 {dt_10km_20m:.2f} K 的地面溫差。"),
            ("p", "不過實務上要注意兩點：第一，看 100 m 這麼近時，如果眼高超過 1 m，需要超過 70 K 的溫差才能轉向，一般馬路很難達到；第二，公里尺度的模擬雖然溫差需求不高，但現實中很難維持好幾公里都平坦、無風又溫度均勻，所以遠距蜃景比較常出現在海面或大型機場跑道上。"),
        ]),
        # Body p.6 (PDF p.10): Task III (IV) part 1
        ("compact_2fig", "4　分層計算誤差與改善證明（任務三 IV）", [
            ("h", "4.1　中點常值法 vs. 層內線性 n² 分層與多角度統計"),
            ("p", f"把高度 0 到 0.50 m 均分成 N = 10–1280 層，用眼高 0.50 m、俯角 0.28°、ΔT = 20 K 測試兩種分層方法。因為靠近轉向點時 n² − q² ∝ (z − zₜ) = u²，我們做變數代換 z = zₜ + u² 後分母開根號的 u 剛好和 dz = 2u du 約掉，消除奇異點，再用 8192 格 Simpson 積分算出精確參考解：zₜ = {linear[7]*1000:.6f} mm、xₜ = {linear[8]:.6f} m（和 4096 格的結果相差不到 10⁻⁸ m）。"),
            ("p", "舊的中點常值法把每一層當成均勻空氣，轉向只能卡在層與層的邊界；只要層切得比熱層厚，光線甚至會漏判轉向直接撞地。改成層內線性 n² 法後，每一層端點的 n² 用直線連接，轉向可以發生在層中間，而且這層的水平距離剛好有精確的積分公式（其中 ntop、nbot 分別為該層上下端點的折射率）："),
            ("eq", "Δx = 2 q Δz / [√(ntop² − q²) + √(nbot² − q²)]",
             r"\Delta x = \frac{2q\,\Delta z}{\sqrt{n_{\mathrm{top}}^{2} - q^{2}} + \sqrt{n_{\mathrm{bot}}^{2} - q^{2}}}.",
             r"\Delta x = \frac{2q\,\Delta z}{\sqrt{n_{\mathrm{top}}^{2} - q^{2}} + \sqrt{n_{\mathrm{bot}}^{2} - q^{2}}}."),
            ("fig", "fig7_error.png"),
            ("caption", "圖 5：0.28° 射線的轉向高度與距離誤差（log-log）。中點常值法在 10、20 層漏判轉向，因此圖上缺了這兩點。"),
            ("table", [
                ("1280 層（層厚 0.391 mm）", "轉向高度誤差", "轉向距離誤差", "z 收斂斜率", "x 收斂斜率"),
                ("中點常值法 (n)", f"{midpoint[5]*1000:.5f} mm", f"{midpoint[6]:.5f} m",
                 f"{mid_orders['slope_z']:.3f}", f"{mid_orders['slope_x']:.3f}"),
                ("層內線性法 (n²)", f"{linear[5]*1000:.5f} mm", f"{linear[6]*1000:.4f} mm",
                 f"{lin_orders['slope_z']:.3f}", f"{lin_orders['slope_x']:.3f}"),
            ], (0.28, 0.18, 0.18, 0.18, 0.18)),
            ("caption", f"表 7：1280 層單射線誤差與整體 log-log 收斂斜率。線性法在 640→1280 層因轉向點落在層內的位置不同，距離誤差由 {lin_640[6]*1000:.2f} mm 微升至 {linear[6]*1000:.2f} mm，但整體高度斜率從 {mid_orders['slope_z']:.2f} 提升到 {lin_orders['slope_z']:.2f}。"),
            ("fig", "fig8_layer_risk.png"),
            ("caption", "圖 6：為了確認不是單一角度的巧合，我們掃描 16 個俯角（14 條轉向＋2 條觸地對照）× 8 種層數 × 2 方法（共 256 組）。左：漏判數；右：成功追跡案例的距離誤差 P95。"),
            ("table", [
                ("層數 N", "常值漏判", "常值中位 (m)", "常值 P95 (m)", "線性漏判", "線性中位 (m)", "線性 P95 (m)"),
                *((str(a[1]), f"{a[2]}/14", f"{a[5]:.4g}", f"{a[6]:.4g}", f"{b[2]}/14", f"{b[5]:.4g}", f"{b[6]:.4g}")
                  for a, b in zip(risk_summary[:8], risk_summary[8:])),
            ], (0.12, 0.13, 0.16, 0.15, 0.13, 0.16, 0.15)),
            ("caption", f"表 8：多角度分層統計摘要（兩種方法都沒有把觸地對照誤判為轉向）。P95 為第 95 百分位數，代表各角度中偏極端的誤差水準；1280 層時兩邊皆成功找出 14 條轉向，P95 誤差縮小約 {p95_ratio} 倍。"),
        ]),
        # Body p.7 (PDF p.11): Task III (IV) part 2
        ("body", "4.2　RK4 積分器解析驗證（任務三 IV）", [
            ("p", "上一頁比較的是離散分層近似的誤差；這一頁另外檢查用來畫連續光線軌跡的四階 Runge–Kutta（RK4）積分器本身是不是寫對、有沒有達到理論上的四階收斂。我們設計了三個已知答案的檢查案例："),
            ("p", f"1. 均勻空氣直線測試：把折射率設成常數 n = 1.00026（沒有梯度），光線必須走直線。RK4 算出的終點高度和直線公式 z = hₑ − x tan β 相差只有 {_sci(flat_error, 2)} m，幾乎等於浮點數精度極限。"),
            ("p", f"2. 完整溫度剖面比對：對基準 0.28° 射線改用 RK4 直接往外追蹤並內插出 α = 0 的位置，算出的轉向距離和 8192 格 Simpson 積分參考解只差 {_sci(rk_turn_diff, 2)} m，確認兩種完全不同的算法結果一致。"),
            ("p", "3. 線性 n² 拋物線解析測試：故意構造一個虛擬剖面 n²(z) = n₀² + k(z − hₑ)。利用折射不變量 n cos α = q 與 dz/dx = tan α，可以推得 z″ = k / (2q²) 為常數，所以光路的精確解就是一條標準拋物線。每次把步長 Δx 減半，理論上四階方法的誤差應該縮小 2⁴ = 16 倍。實測結果如下："),
            ("table", [("RK4 步數", "步長 Δx (m)", "終點高度絕對誤差 (m)", "觀察收斂階數")] + [
                (str(row[0]), f"{row[1]:.6g}", _sci(row[4], 2), "—" if row[5] is None else f"{row[5]:.3f}")
                for row in rk
            ], (0.18, 0.20, 0.39, 0.23)),
            ("caption", "表 9：線性 n² 拋物線解析測試的 RK4 步長收斂結果（觀察階數穩定在 4 附近）。"),
            ("h", "其他交叉檢查"),
            ("p", "除了上述三個測試，表 4 裡所有平面與球面反推解的折射不變量殘差都小於 5 × 10⁻¹⁴。另外我們也為球面靜力模型獨立寫了一支球面 RK4 追蹤腳本，對 6 組球面可行解重新積分比對表觀交點距離，誤差全部小於 10⁻³ m。"),
            ("p", "到此為止，教授題目要求的任務 (I)、(II)、任務二 (III) 與任務三 (IV) 核心內容與數值驗證已全部完成。接下來第 8–9 頁是兩項跟大一物理有關的補充討論，分別看眼高對可見分區的影響，以及各參數對近緣距離的敏感度。"),
        ]),
        # Body p.8 (PDF p.12): Supplementary Discussion 1
        ("body", "5　補充討論：眼高分區與參數敏感度", [
            ("h", "5.1　不同眼高（0.50 m vs. 1.50 m）的可見性分區"),
            ("p", "前面的任務 (II) 只看了 280 m 一個代表物點，但實際看馬路時常會好奇：「為什麼蹲低看海市蜃樓特別明顯？」以及「為什麼遠處貼近路面的東西有時好像不見了？」。所以我們把物距從 60 m 掃到 650 m（60 格）、物高從 0.05 m 掃到 1.50 m（59 格），用 RK4 同時追蹤一整束光線，畫出眼高 0.50 m 與 1.50 m 的成像分區圖（共 7,080 格）。"),
            ("fig", "fig4_visibility.png"),
            ("caption", "圖 7：眼高 0.50 m（左）與 1.50 m（右）的可見性分區。灰：無像盲區；藍：只有正像；綠：同時有正像和倒像；紅點為第 3 頁的 (280 m, 0.65 m)。"),
            ("table", [
                ("眼高 hₑ", "無像盲區", "只有正像", "正倒雙像", "格點合計"),
                ("0.50 m", f"{vis_summary[0.5]['no_image']:,}", f"{vis_summary[0.5]['upright_only']:,}", f"{vis_summary[0.5]['double_image']:,}", f"{vis_summary[0.5]['total']:,}"),
                ("1.50 m", f"{vis_summary[1.5]['no_image']:,}", f"{vis_summary[1.5]['upright_only']:,}", f"{vis_summary[1.5]['double_image']:,}", f"{vis_summary[1.5]['total']:,}"),
            ], (0.18, 0.20, 0.20, 0.22, 0.20)),
            ("caption", "表 10：兩個眼高在 60 × 59 格點中各區域的格數統計（依到達物平面的光線數與斜率正負分類）。"),
            ("h", "從分區圖看到的現象"),
            ("p", "1. 比較近的區域只有正像：距離不夠遠，光線還沒累積足夠的彎曲量就已經抵達物體平面，所以只能看到直達光。"),
            ("p", "2. 比較遠且貼地的角落會出現盲區：往下看的光線不是先撞到柏油路，就是在熱層彎起來後高度已經飛過物點，結果低矮的物體在這個距離看不到，這就是為什麼遠處路面看起來像浮起或少了一段。"),
            ("p", f"3. 蹲低真的比較容易看到：把眼高從 1.50 m 降到 0.50 m 時，視線能用更小的角度長距離貼著熱層走，雙像格數從 {vis_summary[1.5]['double_image']:,} 增加到 {vis_summary[0.5]['double_image']:,}（多了約 {double_gain_pct}%），近緣距離也跟著拉近。"),
            ("p", "這邊判斷的是幾何上「有沒有光線連過來」，實際用肉眼或相機看不看得清楚，還是會受到亮度對比、解析度和熱空氣擾動的影響。"),
        ]),
        # Body p.9 (PDF p.13): Supplementary Discussion 2
        ("compact_sens", "5.2　參數敏感度分析與熱層尺度 H 掃描", [
            ("p", "我們想知道眼高 hₑ、地面溫差 ΔT、熱層尺度 H、背景氣溫 T∞ 與氣壓 P₀ 當中，到底是誰最左右積水近緣的距離。因為基準設定 hₑ ≫ H（0.50 m 是 0.02 m 的 25 倍），眼高處氣溫已接近 T∞，兩端折射率差 Δn ≈ (AP / T∞²) ΔT 與 ΔT 近似成正比；俯角很小時 Dc ≈ hₑ / √(2Δn/n)，用大一微積分對數全微分估算一下："),
            ("eq", "δDc / Dc ≈ δhₑ / hₑ − (1/2) δ(ΔT) / ΔT",
             r"\frac{\delta D_{c}}{D_{c}} \approx \frac{\delta h_{e}}{h_{e}} - \frac{1}{2}\frac{\delta(\Delta T)}{\Delta T}.",
             r"\frac{\delta D_{c}}{D_{c}} \approx \frac{\delta h_{e}}{h_{e}} - \frac{1}{2}\frac{\delta(\Delta T)}{\Delta T}."),
            ("p", "意思是近緣大致和眼高成正比，對地面溫差則是 −1/2 次方關係；如果溫差多 10%，近緣會往近處移約 5%。下面我們一次只微調一個參數，並順便加入實際量角時的讀值誤差（俯角 ±0.01°，依 δDc ≈ −(Dc² / hₑ) δβ 會被放大成距離誤差）："),
            ("table", [
                ("參數", "基準值", "微調範圍", "近緣下界 (m)", "近緣上界 (m)", "變化寬度 (m)"),
                *((r[0], r[1], r[2], f"{r[3]:.3f}", f"{r[5]:.3f}", f"{r[6]:.3f}" if r[6] >= 0.001 else "< 0.001")
                  for r in sensitivity),
            ], (0.17, 0.16, 0.22, 0.15, 0.15, 0.15)),
            ("caption", f"表 11：其餘參數固定時，單獨改變一個變因對基準近緣 {edge:.3f} m 的影響。溫差 ±2 K 造成的變化最大。"),
            ("fig", "fig5_sensitivity.png"),
            ("caption", "圖 8：左：單一參數微調下的近緣變化範圍；右：固定 ΔT = 20 K、俯角 0.28°，改變熱層尺度 H 對轉向高度與轉向距離的影響。"),
            ("table", [
                ("熱層尺度 H (m)", "dn/dz(0) (m⁻¹)", "臨界俯角 (°)", "表觀近緣 (m)", "轉向高度 zₜ (mm)", "轉向距離 xₜ (m)"),
                *((f"{r[0]:.4f}", _sci(r[1], 2), f"{r[2]:.5f}", f"{r[3]:.2f}", f"{r[4]:.4f}", f"{r[5]:.3f}")
                  for r in scale_rows),
            ], (0.16, 0.19, 0.15, 0.16, 0.17, 0.17)),
            ("caption", "表 12：固定 ΔT = 20 K、眼高 0.50 m 時，不同熱層尺度 H 對應的地面梯度、臨界角、近緣與 0.28° 射線轉向位置。"),
            ("p", f"從表 11 跟表 12 可以看到一個很有趣的差別：在 H 還遠小於眼高時，把它微調 ±20%，近緣變化不到 {max(h_sens[6], 0.001):.3f} m，看起來好像沒影響；但如果從圖 8 右圖把 H 由 0.005 m 增厚到 0.20 m，同樣 0.28° 光線的轉向高度卻從 {scale_rows[0][4]:.2f} mm 升到 {scale_rows[-1][4]:.2f} mm，轉向距離也從 {scale_rows[0][5]:.1f} m 變到 {scale_rows[-1][5]:.1f} m，會直接影響遠景能不能看到倒像。"),
        ]),
        # Body p.10 (PDF p.14): Conclusion, limits, references
        ("body", "6　結論、模型限制與參考資料", [
            ("h", "結論"),
            ("p", f"1. 貼地熱空氣讓折射率往上遞增，俯角小於臨界角的光線就會在碰地前轉向，形成下現海市蜃樓與倒像；基準設定下臨界俯角約 {degrees(beta):.3f}°、近緣約 {edge:.1f} m，280 m 高 0.65 m 的物點會同時出現正像與下方倒像。"),
            ("p", f"2. 10 km 遠距模擬必須同時考慮地球曲率與重力靜力氣壓：眼高 0.5 m 的幾何地平線只有 {horizon_05_km:.3f} km（10 km 至少需眼高 {min_eye_10km:.2f} m），且省略的靜力氣壓差是平面熱層所需值的 {hydro_comp[-1]['hydro_over_req']:.1f} 倍。"),
            ("p", f"3. 把中點常值分層改成層內線性 n² 後，10 層的漏判從 {mid_10[2]}/14 降到 0/14，1280 層 P95 轉向距離誤差縮小 {p95_ratio} 倍；RK4 積分器在拋物線解析測試中也驗證達到四階收斂。"),
            ("p", f"4. 補充討論顯示，眼高由 1.5 m 降到 0.5 m 時雙像範圍增加約 {double_gain_pct}%；近緣距離最受眼高與溫差影響，熱層尺度 H 則主要改變轉向高度與遠景倒像位置。"),
            ("h", "模型限制"),
            ("p", "本模型假設路面平坦、空氣水平均勻且乾燥，沒有模擬風場、濕度、波長色散與熱空氣湍流造成的閃爍；實際在馬路上看到的影像對比與邊界清晰度，會受這些環境條件影響。[1,2,5]"),
            ("h", "參考資料"),
            ("ref", ("[1] van der Werf, S. Y. (2011). Noninverted images in inferior mirages. Applied Optics 50, F12–F15.", PAPER_URL)),
            ("ref", ("[2] NIST. Index of Refraction of Air. Engineering Metrology Toolbox.", NIST_URL)),
            ("ref", ("[3] NASA NSSDC. Sun Fact Sheet, Earth comparison column.", EARTH_URL)),
            ("ref", ("[4] NASA Glenn Research Center. Earth Atmosphere Model, Metric Units.", AIR_URL)),
            ("ref", ("[5] Zhou, H. et al. (2011). Road surface mirage: A bunch of hot air? Chin. Sci. Bull. 56, 962–968.", ALT_URL)),
        ]),
        # Body p.11 (PDF p.15): Appendix A
        ("body", "A　開源程式碼與精簡重現說明", [
            ("rule",),
            ("p", f"本專題完整 Python 程式碼、數據輸出表（14 份 CSV）、300 DPI 圖表、Overleaf LaTeX 原始檔與互動模擬網頁（docs/index.html）皆開源託管於 GitHub：{REPO_URL}。專案根目錄同時提供主要相依清單（requirements.txt）與精確版本鎖定檔（requirements-lock.txt，記錄實際執行之 Python 3.14.6、Windows 11 環境與所有間接依賴；核心套件為 NumPy 2.3.5、Pillow 13.0.0、ReportLab 4.4.10、Matplotlib 3.11.2），完整檔案結構詳見 README.md。於虛擬環境安裝鎖定依賴後，執行下列指令即可重現本報告全部表格與圖表："),
            ("code", [
                "pip install -r requirements-lock.txt              # Install locked environment",
                "python main.py                                    # Reproduce CSVs, figs, PDF & LaTeX",
                "python simulate.py conditions --target-x 280 --target-z 0.65  # Interactive CLI",
                "python checks/verify_unit.py                      # Verify physics guards & outputs",
                "python checks/verify_boundaries.py                # Verify spherical RK4 cases",
            ]),
            ("qr_card",
             "開源專案與互動模擬工具（GitHub 倉庫）",
             [
                 f"掃描右側 QR Code 或開啟：{REPO_URL}",
                 "完整收錄 Python 光線追蹤與誤差分析程式、Overleaf LaTeX 原始檔、simulate.py 指令列試算工具，以及可直接在瀏覽器離線開啟的互動模擬網頁（docs/index.html）。",
             ],
             "fig_qr.png"),
        ]),
    ]


class TocEntry(Flowable):
    """Single Table-of-Contents row with optional dotted leader matching academic LaTeX style."""

    def __init__(self, level, label, page_label, width, body_font, heading_font):
        super().__init__()
        self.level = level
        self.label = label
        self.page_label = page_label
        self.width = width
        self.body_font = body_font
        self.heading_font = heading_font
        self.height = 19.5 if level == 0 else 15.8

    def wrap(self, availWidth, availHeight):
        return self.width, self.height

    def draw(self):
        c = self.canv
        ink = colors.HexColor("#111111")
        if self.level == 0:
            c.setFont(self.heading_font, 10.1)
            c.setFillColor(ink)
            c.drawString(0, 4.5, self.label)
            c.drawRightString(self.width, 4.5, self.page_label)
        else:
            c.setFont(self.body_font, 9.3)
            c.setFillColor(ink)
            x_start = 18
            c.drawString(x_start, 3.8, self.label)
            c.drawRightString(self.width, 3.8, self.page_label)
            lbl_w = pdfmetrics.stringWidth(self.label, self.body_font, 9.3)
            pg_w = pdfmetrics.stringWidth(self.page_label, self.body_font, 9.3)
            dot_start = x_start + lbl_w + 8
            dot_end = self.width - pg_w - 8
            if dot_end > dot_start + 8:
                c.setFillColor(colors.HexColor("#6B7785"))
                x = dot_end
                dots = []
                while x >= dot_start:
                    dots.append(x)
                    x -= 6.0
                for dx in dots:
                    c.drawCentredString(dx, 3.8, ".")


def _register_report_fonts():
    """Register serif body font, bold heading font, italic Latin font, and monospace font."""
    font_dir = Path(font_path()).parent
    pdfmetrics.registerFont(TTFont("HeadingBold", font_path(True)))
    mono_font = "Courier"
    consola = font_dir / "consola.ttf"
    if consola.exists():
        pdfmetrics.registerFont(TTFont("ReportMono", str(consola)))
        mono_font = "ReportMono"
    italic_font = "Times-Italic"
    timesi = font_dir / "timesi.ttf"
    if timesi.exists():
        pdfmetrics.registerFont(TTFont("ReportItalic", str(timesi)))
        italic_font = "ReportItalic"
    candidates = (
        ("ReportSerif", font_dir / "NotoSerifTC-VF.ttf", None, True),
        ("ReportSerif", font_dir / "mingliu.ttc", 1, False),
        ("ReportSerif", Path(font_path()), None, False),
    )
    for name, path, sub_idx, full_math in candidates:
        if path.exists():
            font = TTFont(name, str(path)) if sub_idx is None else TTFont(name, str(path), subfontIndex=sub_idx)
            pdfmetrics.registerFont(font)
            return name, "HeadingBold", italic_font, mono_font, full_math
    return "HeadingBold", "HeadingBold", italic_font, mono_font, False


def _render_eq_image(mathtext_expr, *, font_size=11.0, dpi=300, max_width=433):
    """Render a display equation in Computer Modern black ink matching standard LaTeX."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        from matplotlib import font_manager, mathtext
        matplotlib.rcParams["mathtext.fontset"] = "cm"
    except ImportError:
        return None
    buf = BytesIO()
    mathtext.math_to_image(
        f"${mathtext_expr}$", buf,
        prop=font_manager.FontProperties(size=font_size),
        dpi=dpi, format="png", color="#111111",
    )
    buf.seek(0)
    pw, ph = ImageReader(buf).getSize()
    w = pw * 72.0 / dpi
    h = ph * 72.0 / dpi
    if w > max_width:
        scale = max_width / w
        w *= scale
        h *= scale
    buf.seek(0)
    return Image(buf, width=w, height=h, hAlign="CENTER")


def report_pdf(path, pages, figures):
    body_font, heading_font, italic_font, mono_font, full_math = _register_report_fonts()
    ink = colors.HexColor("#111111")
    styles = {
        "title": ParagraphStyle("Title", fontName=heading_font, fontSize=18.5, leading=25, spaceAfter=6, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "center_title": ParagraphStyle("CenterTitle", fontName=heading_font, fontSize=16.0, leading=22, spaceAfter=14, alignment=TA_CENTER, wordWrap="CJK", textColor=ink),
        "p": ParagraphStyle("Body", fontName=body_font, fontSize=9.7, leading=14.8, spaceAfter=4.5, wordWrap="CJK", textColor=ink),
        "abs_p": ParagraphStyle("AbstractBody", fontName=body_font, fontSize=10.1, leading=17.0, firstLineIndent=20, spaceAfter=8, wordWrap="CJK", textColor=ink),
        "keywords": ParagraphStyle("Keywords", fontName=body_font, fontSize=9.8, leading=16.0, spaceBefore=6, wordWrap="CJK", textColor=ink),
        "h": ParagraphStyle("Heading", fontName=heading_font, fontSize=11.3, leading=16.0, spaceBefore=6, spaceAfter=3, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "h_lead": ParagraphStyle("LeadHeading", fontName=heading_font, fontSize=11.0, leading=15.0, spaceBefore=0, spaceAfter=3, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "h_lead_compact": ParagraphStyle("LeadHeadingCompact", fontName=heading_font, fontSize=11.0, leading=14.6, spaceBefore=0, spaceAfter=2, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "eq": ParagraphStyle("Equation", fontName=body_font, fontSize=10.3, leading=15.5, spaceBefore=2, spaceAfter=5, leftIndent=0, wordWrap="CJK", textColor=ink),
        "caption": ParagraphStyle("Caption", fontName=body_font, fontSize=8.4, leading=12.0, spaceBefore=2, spaceAfter=4.5, wordWrap="CJK", textColor=colors.HexColor(MUTED)),
        "ref": ParagraphStyle("Reference", fontName=body_font, fontSize=8.6, leading=12.6, spaceAfter=3, wordWrap="CJK", textColor=colors.HexColor(TEAL)),
        "code": ParagraphStyle("Code", fontName=mono_font, fontSize=7.8, leading=12.6, textColor=colors.HexColor("#1F2D3D")),
        "card_title": ParagraphStyle("CardTitle", fontName=heading_font, fontSize=10.4, leading=15.0, spaceAfter=4, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "card_body": ParagraphStyle("CardBody", fontName=body_font, fontSize=9.1, leading=14.2, spaceAfter=2, wordWrap="CJK", textColor=ink),
        "cov_school": ParagraphStyle("CovSchool", fontName=heading_font, fontSize=13.0, leading=19, alignment=TA_CENTER, spaceAfter=6, textColor=colors.HexColor(NAVY)),
        "cov_course": ParagraphStyle("CovCourse", fontName=body_font, fontSize=10.5, leading=16, alignment=TA_CENTER, textColor=colors.HexColor(MUTED)),
        "cov_title": ParagraphStyle("CovTitle", fontName=heading_font, fontSize=22.0, leading=30, alignment=TA_CENTER, spaceAfter=12, textColor=ink),
        "cov_sub": ParagraphStyle("CovSub", fontName=heading_font, fontSize=12.0, leading=18, alignment=TA_CENTER, spaceAfter=12, textColor=colors.HexColor(NAVY)),
        "cov_en": ParagraphStyle("CovEn", fontName=italic_font, fontSize=10.0, leading=14.5, alignment=TA_CENTER, textColor=colors.HexColor(MUTED)),
    }
    body = []
    width = 505

    sub_map = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₑₛₜₕᶜ", "0123456789aesthc")
    sup_map = str.maketrans("⁻¹²³⁴⁵⁶⁷⁸⁹⁰ᶻ", "-1234567890z")

    def markup(value, base_size=9.7):
        if not full_math:
            value = (
                value.replace("−", "-")
                .replace("≤", "≦")
                .replace("≥", "≧")
                .replace("≈", "≒")
                .replace("≫", " >> ")
            )
        urls = []

        def hold_url(match):
            url = match.group(0).rstrip("。，、；：）」』")
            trailing = match.group(0)[len(url):]
            idx = len(urls)
            urls.append(url)
            return f"\x00URL{idx}\x00{trailing}"

        sub_size = round(base_size * 0.68, 1)
        sub_open = f'<sub size="{sub_size}">'
        sup_open = f'<super size="{sub_size}">'

        value = re.sub(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", hold_url, value)
        value = escape(value)
        value = value.replace("hₑ,min", f"h{sub_open}e,min</sub>")
        value = value.replace("ntop", f"n{sub_open}top</sub>")
        value = value.replace("nbot", f"n{sub_open}bot</sub>")
        value = re.sub("βc", f"β{sub_open}c</sub>", value)
        value = re.sub("Dc", f"D{sub_open}c</sub>", value)
        value = re.sub("T∞", f"T{sub_open}∞</sub>", value)
        value = re.sub("[₀₁₂₃₄₅₆₇₈₉ₐₑₛₜₕᶜ]+", lambda m: f"{sub_open}{m[0].translate(sub_map)}</sub>", value)
        value = re.sub("[⁻¹²³⁴⁵⁶⁷⁸⁹⁰ᶻ]+", lambda m: f"{sup_open}{m[0].translate(sup_map)}</super>", value)
        for idx, url in enumerate(urls):
            value = value.replace(
                f"\x00URL{idx}\x00",
                f'<link href="{escape(url)}" color="{TEAL}">{escape(url)}</link>',
            )
        return value

    eq_num = 0
    eq_num_style = ParagraphStyle(
        "EqNum", fontName=body_font, fontSize=9.8, leading=12, alignment=TA_RIGHT, textColor=ink,
    )

    for page_idx, (tag, title, blocks) in enumerate(pages):
        if page_idx:
            body.append(PageBreak())
        if tag == "cover":
            info = blocks[0][1]
            body.append(Spacer(1, 56))
            body.append(Paragraph(escape(info["school"]), styles["cov_school"]))
            body.append(Paragraph(escape(info["course"]), styles["cov_course"]))
            body.append(Spacer(1, 68))
            top_rule = Table([[""]], colWidths=[width], rowHeights=[2])
            top_rule.setStyle(TableStyle([
                ("LINEABOVE", (0, 0), (-1, -1), 1.6, colors.HexColor(NAVY)),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]))
            body.extend((top_rule, Spacer(1, 30)))
            body.append(Paragraph(escape(info["title"]), styles["cov_title"]))
            body.append(Paragraph(escape(info["subtitle"]), styles["cov_sub"]))
            body.append(Paragraph(escape(info["en_subtitle"]).replace("\n", "<br/>"), styles["cov_en"]))
            bot_rule = Table([[""]], colWidths=[width], rowHeights=[2])
            bot_rule.setStyle(TableStyle([
                ("LINEBELOW", (0, 0), (-1, -1), 1.6, colors.HexColor(NAVY)),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
            ]))
            body.extend((Spacer(1, 30), bot_rule, Spacer(1, 210)))

            meta_lbl = ParagraphStyle("MetaLbl", fontName=heading_font, fontSize=10.0, leading=15, textColor=ink)
            meta_val = ParagraphStyle("MetaVal", fontName=body_font, fontSize=10.0, leading=15, textColor=ink)
            meta_rows = [
                [Paragraph("組員姓名／學號", meta_lbl),
                 Paragraph(f"{info['members'][0][0]}　學號：{info['members'][0][1]}", meta_val)],
                [Paragraph("", meta_lbl),
                 Paragraph(f"{info['members'][1][0]}　學號：{info['members'][1][1]}", meta_val)],
                [Paragraph("繳交日期", meta_lbl),
                 Paragraph(escape(info["date"]), meta_val)],
            ]
            meta_tbl = Table(meta_rows, colWidths=[116, 224], hAlign="CENTER")
            meta_tbl.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEABOVE", (0, 0), (-1, 0), 1.0, ink),
                ("LINEABOVE", (0, 2), (-1, 2), 0.55, ink),
                ("LINEBELOW", (0, 2), (-1, 2), 1.0, ink),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]))
            body.append(meta_tbl)
            continue

        if blocks and blocks[0][0] == "center_title":
            body.append(Spacer(1, 14))
        else:
            body.append(Paragraph(escape(title), styles["title"]))

        for block_idx, block in enumerate(blocks):
            kind = block[0]
            if kind == "toc":
                body.append(Spacer(1, 8))
                for lvl, lbl, pg in block[1]:
                    if lvl == 0:
                        body.append(Spacer(1, 5))
                    body.append(TocEntry(lvl, lbl, pg, width, body_font, heading_font))
                continue
            if kind == "rule":
                rule_tbl = Table([[""]], colWidths=[width], rowHeights=[2])
                rule_tbl.setStyle(TableStyle([
                    ("LINEBELOW", (0, 0), (-1, -1), 0.7, colors.HexColor(GRID)),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ]))
                body.extend((rule_tbl, Spacer(1, 10)))
                continue
            if kind == "code":
                lines_html = "<br/>".join(escape(line).replace(" ", "&nbsp;") for line in block[1])
                code_tbl = Table([[Paragraph(lines_html, styles["code"])]], colWidths=[width], hAlign="LEFT")
                code_tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F7FA")),
                    ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#D4DEE8")),
                    ("LEFTPADDING", (0, 0), (-1, -1), 10),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 8),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
                ]))
                body.extend((Spacer(1, 4), code_tbl, Spacer(1, 12)))
                continue
            if kind == "qr_card":
                card_title, card_lines, qr_name = block[1], block[2], block[3]
                left_content = [Paragraph(escape(card_title), styles["card_title"])]
                for ln in card_lines:
                    left_content.append(Paragraph(markup(ln, base_size=9.1), styles["card_body"]))
                qr_img = Image(str(figures / qr_name), width=76, height=76)
                card_tbl = Table([[left_content, qr_img]], colWidths=[width - 98, 98], hAlign="LEFT")
                card_tbl.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FAFBFC")),
                    ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#D4DEE8")),
                    ("ROUNDEDCORNERS", [6, 6, 6, 6]),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("ALIGN", (1, 0), (1, 0), "RIGHT"),
                    ("LEFTPADDING", (0, 0), (0, 0), 12),
                    ("RIGHTPADDING", (0, 0), (0, 0), 8),
                    ("LEFTPADDING", (1, 0), (1, 0), 4),
                    ("RIGHTPADDING", (1, 0), (1, 0), 10),
                    ("TOPPADDING", (0, 0), (-1, -1), 10),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
                ]))
                body.extend((card_tbl, Spacer(1, 6)))
                continue
            if kind == "eq":
                eq_num += 1
                eq_max_w = width - 72
                eq_img = _render_eq_image(
                    block[3] if len(block) >= 4 else block[1],
                    font_size=10.2 if tag == "compact_2fig" else (10.6 if tag in ("body_med", "compact_sens") else 11.0),
                    max_width=eq_max_w,
                )
                pre_gap = 2 if tag == "compact_2fig" else 3
                post_gap = 7 if tag == "compact_2fig" else 5
                if eq_img is not None:
                    eq_tbl = Table(
                        [["", eq_img, Paragraph(f"({eq_num})", eq_num_style)]],
                        colWidths=[36, eq_max_w, 36],
                        hAlign="LEFT",
                    )
                    eq_tbl.setStyle(TableStyle([
                        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                        ("ALIGN", (1, 0), (1, 0), "CENTER"),
                        ("ALIGN", (2, 0), (2, 0), "RIGHT"),
                        ("LEFTPADDING", (0, 0), (-1, -1), 0),
                        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                        ("TOPPADDING", (0, 0), (-1, -1), 0),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                    ]))
                    body.extend((Spacer(1, pre_gap), eq_tbl, Spacer(1, post_gap)))
                else:
                    body.append(Paragraph(markup(block[1], base_size=10.3), styles["eq"]))
                continue
            if kind == "fig":
                value = block[1]
                location = str(figures / value)
                pixelw, pixelh = ImageReader(location).getSize()
                if tag == "compact_2fig":
                    img_w = 294
                elif tag in ("body_med", "compact_sens"):
                    img_w = 428
                else:
                    img_w = 468
                image = Image(location, width=img_w, height=img_w * pixelh / pixelw)
                body.extend((image, Spacer(1, 2)))
                continue
            if kind == "table":
                value = block[1]
                count = len(value[0])
                sizing = block[2] if len(block) > 2 else {
                    3: (0.21, 0.33, 0.46),
                    4: (0.19, 0.21, 0.39, 0.21),
                    5: (0.20, 0.20, 0.20, 0.20, 0.20),
                    6: (0.16, 0.16, 0.18, 0.16, 0.16, 0.18),
                    7: (0.11, 0.16, 0.08, 0.13, 0.14, 0.16, 0.22),
                }[count]
                body_cells = []
                for row_idx, values in enumerate(value):
                    cells = []
                    for col_idx, cell in enumerate(values):
                        if tag == "nomenclature":
                            cell_size = 8.2
                            cell_lead = 11.4
                        elif tag == "compact_2fig" and count >= 6:
                            cell_size = 8.1
                            cell_lead = 10.5
                        elif count >= 6:
                            cell_size = 8.3
                            cell_lead = 11.8
                        else:
                            cell_size = 8.8
                            cell_lead = 11.8
                        cell_font = heading_font if (row_idx == 0 and tag == "nomenclature") else body_font
                        style = ParagraphStyle(
                            "Cell", fontName=cell_font,
                            fontSize=cell_size, leading=cell_lead, wordWrap="CJK", textColor=ink,
                        )
                        if count >= 4 and col_idx > 0 and tag not in ("front", "nomenclature"):
                            style.alignment = TA_RIGHT
                        cells.append(Paragraph(markup(cell, base_size=cell_size), style))
                    body_cells.append(cells)
                table = Table(body_cells, colWidths=[width * x for x in sizing], repeatRows=1, hAlign="LEFT")
                pad_v = 1.6 if tag == "compact_2fig" else (3.3 if tag == "nomenclature" else 3.6)
                table.setStyle(TableStyle([
                    ("VALIGN", (0, 0), (-1, -1), "TOP" if (count == 3 or tag == "nomenclature") else "MIDDLE"),
                    ("LINEABOVE", (0, 0), (-1, 0), 1.0, ink),
                    ("LINEBELOW", (0, 0), (-1, 0), 0.55, ink),
                    ("LINEBELOW", (0, -1), (-1, -1), 1.0, ink),
                    ("TOPPADDING", (0, 0), (-1, -1), pad_v),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
                    ("LEFTPADDING", (0, 0), (-1, -1), 3),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 3),
                ]))
                body.extend((table, Spacer(1, 4)))
                continue
            if kind == "ref":
                label, link = block[1]
                body.append(Paragraph(f'<link href="{link}">{escape(label)}</link>', styles[kind]))
                continue
            if kind == "keywords":
                body.append(Paragraph(f'<font name="{heading_font}">關鍵字：</font>{markup(block[1], base_size=9.8)}', styles["keywords"]))
                continue
            if tag == "abstract" and kind == "p":
                body.append(Paragraph(markup(block[1], base_size=10.1), styles["abs_p"]))
                continue
            if kind == "h" and block_idx == 0:
                lead_key = "h_lead_compact" if tag == "compact_2fig" else "h_lead"
                body.append(Paragraph(markup(block[1], base_size=styles[lead_key].fontSize), styles[lead_key]))
                continue
            body.append(Paragraph(markup(block[1], base_size=styles[kind].fontSize), styles[kind]))

    def draw_chrome(canvas, doc):
        if doc.page == 1:
            return
        # Subtle academic running header (matches reference MLB report).
        canvas.saveState()
        canvas.setFont(body_font, 8.0)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.drawString(45, A4[1] - 28, "熱路面上的下現海市蜃樓")
        canvas.drawRightString(A4[0] - 45, A4[1] - 28, "國立中興大學普通物理期末專題報告")
        canvas.setStrokeColor(colors.HexColor(GRID))
        canvas.setLineWidth(0.5)
        canvas.line(45, A4[1] - 33, A4[0] - 45, A4[1] - 33)
        # Bottom-right page number: Roman (i-iii) for front matter, Arabic (1-11) for body.
        canvas.setFillColor(ink)
        canvas.setFont(body_font, 9.5)
        label = ("i", "ii", "iii")[doc.page - 2] if doc.page <= 4 else str(doc.page - 4)
        canvas.drawRightString(A4[0] - 45, 22, label)
        canvas.restoreState()

    doc = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=45, rightMargin=45, topMargin=44, bottomMargin=38,
        title="熱路面上的下現海市蜃樓：作品說明書", author="林育賢 (4115064210), 董亮廷 (4115064232)",
    )
    doc.build(body, onFirstPage=draw_chrome, onLaterPages=draw_chrome)


def tex_report(report_dir, figures, pages):
    sup_chars = {"⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4", "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9", "⁻": "-", "ᶻ": "z"}
    sub_chars = {"₀": "0", "₁": "1", "₂": "2", "₃": "3", "₄": "4", "₅": "5", "₆": "6", "₇": "7", "₈": "8", "₉": "9", "ₐ": "a", "ₑ": "e", "ₛ": "s", "ₜ": "t", "ₕ": "h", "ᶜ": "c"}
    swaps = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_",
        "∞": r"$\infty$", "√": r"$\surd$",
        "∫": r"$\int$", "′": r"$'$", "″": r"$''$",
        "α": r"$\alpha$", "β": r"$\beta$", "θ": r"$\theta$",
        "δ": r"$\delta$", "Δ": r"$\Delta$", "φ": r"$\phi$",
        "π": r"$\pi$", "ρ": r"$\rho$", "∝": r"$\propto$",
        "−": r"$-$", "≤": r"$\leq$",
        "≥": r"$\geq$", "≈": r"$\approx$", "±": r"$\pm$",
        "×": r"$\times$", "→": r"$\rightarrow$",
        "°": r"$^{\circ}$", "≫": r"$\gg$",
    }
    math_tokens = (
        ("δDc ≈ −(Dc² / hₑ) δβ", r"$\delta D_{c} \approx -(D_{c}^{2} / h_{e})\,\delta\beta$"),
        ("hₑ,min", r"$h_{e,\min}$"),
        ("Rφ", r"$R\phi$"),
        ("ntop²", r"$n_{\mathrm{top}}^{2}$"),
        ("nbot²", r"$n_{\mathrm{bot}}^{2}$"),
        ("ntop", r"$n_{\mathrm{top}}$"),
        ("nbot", r"$n_{\mathrm{bot}}$"),
        ("Dc²", r"$D_{c}^{2}$"),
        ("T∞²", r"$T_{\infty}^{2}$"),
        ("n₀²", r"$n_{0}^{2}$"),
        ("δDc", r"$\delta D_{c}$"),
        ("βc", r"$\beta_{c}$"),
        ("Dc", r"$D_{c}$"),
        ("T∞", r"$T_{\infty}$"),
        ("hₑ", r"$h_{e}$"),
        ("xₛ", r"$x_{s}$"),
        ("xₜ", r"$x_{t}$"),
        ("zₜ", r"$z_{t}$"),
        ("zₛ", r"$z_{s}$"),
        ("P₀", r"$P_{0}$"),
        ("Rₐ", r"$R_{a}$"),
        ("δβ", r"$\delta\beta$"),
        ("ΔT", r"$\Delta T$"),
        ("Δn", r"$\Delta n$"),
        ("Δx", r"$\Delta x$"),
        ("Δz", r"$\Delta z$"),
        ("sin²", r"$\sin^{2}$"),
        ("n²", r"$n^{2}$"),
        ("q²", r"$q^{2}$"),
        ("u²", r"$u^{2}$"),
        ("z″", r"$z''$"),
        ("2⁴", r"$2^{4}$"),
    )

    def emit_tok(out, tok):
        if out and out[-1].endswith("$") and tok.startswith("$"):
            out[-1] = out[-1][:-1] + tok[1:]
        else:
            out.append(tok)

    def tex_plain(segment):
        out = []
        i = 0
        n = len(segment)
        while i < n:
            m_tan = re.match(r"hₑ / tan\(([0-9.]+)°\)", segment[i:])
            if m_tan:
                emit_tok(out, r"$h_{e} / \tan(" + m_tan.group(1) + r"^{\circ})$")
                i += m_tan.end()
                continue
            matched = False
            for src, dst in math_tokens:
                if segment.startswith(src, i):
                    emit_tok(out, dst)
                    i += len(src)
                    matched = True
                    break
            if matched:
                continue
            if segment.startswith("10", i) and i + 2 < n and segment[i + 2] in sup_chars:
                i += 2
                run = []
                while i < n and segment[i] in sup_chars:
                    run.append(sup_chars[segment[i]])
                    i += 1
                emit_tok(out, r"$10^{" + "".join(run) + r"}$")
            elif segment[i] in sup_chars:
                run = []
                while i < n and segment[i] in sup_chars:
                    run.append(sup_chars[segment[i]])
                    i += 1
                emit_tok(out, r"$^{" + "".join(run) + r"}$")
            elif segment[i] in sub_chars:
                run = []
                while i < n and segment[i] in sub_chars:
                    run.append(sub_chars[segment[i]])
                    i += 1
                emit_tok(out, r"$_{" + "".join(run) + r"}$")
            else:
                emit_tok(out, swaps.get(segment[i], segment[i]))
                i += 1
        return "".join(out)

    def tex(value):
        parts = []
        last = 0
        for match in re.finditer(r"https?://[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]+", value):
            url = match.group(0).rstrip("。，、；：）」』")
            trailing = match.group(0)[len(url):]
            if match.start() > last:
                parts.append(tex_plain(value[last:match.start()]))
            parts.append(r"\href{" + url + r"}{\url{" + url + "}}")
            if trailing:
                parts.append(tex_plain(trailing))
            last = match.end()
        if last < len(value):
            parts.append(tex_plain(value[last:]))
        return "".join(parts)

    def tex_code_line(line):
        escaped = "".join({
            "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#",
            "_": r"\_", "{": r"\{", "}": r"\}", " ": r"\ ",
        }.get(ch, ch) for ch in line)
        return escaped.replace("--", "-{}-")

    content = [r"""% !TEX program = xelatex
\documentclass[10pt,a4paper,fontset=none]{ctexart}
\usepackage[margin=1.55cm,top=1.65cm,bottom=1.55cm,headheight=13pt,headsep=8pt,footskip=16pt]{geometry}
\usepackage{booktabs,tabularx,array,graphicx,amsmath,amssymb,xcolor,hyperref,fancyhdr,tcolorbox}
\IfFontExistsTF{Noto Serif CJK TC}{\setCJKmainfont[AutoFakeBold=2.0]{Noto Serif CJK TC}}{%
  \IfFontExistsTF{Noto Serif CJK SC}{\setCJKmainfont[AutoFakeBold=2.0]{Noto Serif CJK SC}}{%
    \setCJKmainfont[AutoFakeBold=2.0]{FandolSong-Regular}}}
\IfFontExistsTF{Noto Sans CJK TC}{\setCJKsansfont[AutoFakeBold=2.0]{Noto Sans CJK TC}}{%
  \IfFontExistsTF{Noto Sans CJK SC}{\setCJKsansfont[AutoFakeBold=2.0]{Noto Sans CJK SC}}{%
    \setCJKsansfont[AutoFakeBold=2.0]{FandolHei-Regular}}}
\IfFontExistsTF{TeX Gyre Termes}{\setmainfont{TeX Gyre Termes}}{}
\IfFontExistsTF{DejaVu Sans Mono}{\setmonofont[Scale=0.84,Ligatures=ResetAll]{DejaVu Sans Mono}}{}
\definecolor{navy}{HTML}{1B2A4A}
\definecolor{teal}{HTML}{117571}
\definecolor{muted}{HTML}{4F5D70}
\definecolor{codebg}{HTML}{F4F7FA}
\definecolor{cardbg}{HTML}{FAFBFC}
\definecolor{bordergray}{HTML}{D4DEE8}
\definecolor{rulegray}{HTML}{D5DCDF}
\setlength{\parindent}{0pt}
\setlength{\parskip}{3pt}
\setlength{\emergencystretch}{2em}
\setlength{\tabcolsep}{4pt}
\setlength{\abovedisplayskip}{5pt}
\setlength{\belowdisplayskip}{5pt}
\pagestyle{fancy}
\fancyhf{}
\lhead{\footnotesize\color{muted}熱路面上的下現海市蜃樓}
\rhead{\footnotesize\color{muted}國立中興大學普通物理期末專題報告}
\rfoot{\thepage}
\renewcommand{\headrulewidth}{0.4pt}
\renewcommand{\headrule}{\hbox to\headwidth{\color{rulegray}\leaders\hrule height \headrulewidth\hfill}}
\renewcommand{\footrulewidth}{0pt}
\hypersetup{colorlinks=true,urlcolor=teal,linkcolor=navy}
\newcommand{\reporttitle}[1]{{\LARGE\sffamily\bfseries\color{navy}#1}\par\medskip}
\newcommand{\reportheading}[1]{\medskip{\large\sffamily\bfseries\color{navy}#1}\par\smallskip}
\newcommand{\reportsubheading}[1]{{\large\sffamily\bfseries\color{navy}#1}\par\smallskip}
\newcommand{\tocmain}[2]{\vspace{5pt}{\normalsize\sffamily\bfseries #1}\hfill{\normalsize\sffamily\bfseries #2}\par}
\newcommand{\tocsub}[2]{\hspace{1.4em}{\small #1}\ {\color{muted}\dotfill}\ {\small #2}\par}
\begin{document}"""]

    started_roman = False
    started_arabic = False
    for page_idx, (tag, title, blocks) in enumerate(pages):
        if tag == "cover":
            info = blocks[0][1]
            content.append(r"\thispagestyle{empty}")
            content.append(r"\vspace*{2.2cm}")
            content.append(r"{\centering{\large\sffamily\bfseries\color{navy} " + tex(info["school"]) + r"}\par\vspace{6pt}")
            content.append(r"{\normalsize\color{muted} " + tex(info["course"]) + r"}\par\vspace{2.2cm}")
            content.append(r"\textcolor{navy}{\rule{\linewidth}{1.6pt}}\par\vspace{1.0cm}")
            content.append(r"{\huge\sffamily\bfseries " + tex(info["title"]) + r"}\par\vspace{12pt}")
            content.append(r"{\large\sffamily\bfseries\color{navy} " + tex(info["subtitle"]) + r"}\par\vspace{12pt}")
            content.append(r"{\normalsize\textit{\color{muted}" + tex(info["en_subtitle"]).replace("\n", r"\\") + r"}}\par\vspace{1.0cm}")
            content.append(r"\textcolor{navy}{\rule{\linewidth}{1.6pt}}\par\vfill")
            content.append(r"\begin{tabular}{p{3.6cm}p{7.8cm}}\toprule")
            content.append(r"{\sffamily\bfseries 組員姓名／學號} & " + tex(info["members"][0][0]) + r"　學號：" + info["members"][0][1] + r" \\[6pt]")
            content.append(r" & " + tex(info["members"][1][0]) + r"　學號：" + info["members"][1][1] + r" \\ \midrule")
            content.append(r"{\sffamily\bfseries 繳交日期} & " + tex(info["date"]) + r" \\ \bottomrule")
            content.append(r"\end{tabular}\par}\vspace*{1.6cm}")
            continue

        if tag in ("abstract", "front", "nomenclature") and not started_roman:
            content.append(r"\clearpage\pagenumbering{roman}")
            started_roman = True
        elif tag not in ("cover", "abstract", "front", "nomenclature") and not started_arabic:
            content.append(r"\clearpage\pagenumbering{arabic}")
            started_arabic = True
        else:
            content.append(r"\clearpage")

        compact_page = tag in ("compact_2fig", "compact_sens")
        if tag == "compact_2fig":
            content.append(r"{\setlength{\parskip}{2pt}\renewcommand{\arraystretch}{0.92}\setlength{\tabcolsep}{3pt}")
        elif tag == "compact_sens":
            content.append(r"{\setlength{\parskip}{2.2pt}\renewcommand{\arraystretch}{0.94}\setlength{\tabcolsep}{3.5pt}")
        elif tag == "abstract":
            content.append(r"{\setlength{\parindent}{2em}\setlength{\parskip}{6pt}\linespread{1.22}\selectfont")
        elif tag == "nomenclature":
            content.append(r"{\renewcommand{\arraystretch}{1.04}")

        if not (blocks and blocks[0][0] == "center_title"):
            content.append(r"\reporttitle{" + tex(title) + "}")

        for block_idx, block in enumerate(blocks):
            kind = block[0]
            if kind == "center_title":
                content.append(r"\vspace*{8pt}{\centering\Large\sffamily\bfseries " + tex(block[1]) + r"\par}\medskip")
            elif kind == "toc":
                content.append(r"\vspace{4pt}")
                for lvl, lbl, pg in block[1]:
                    macro = r"\tocmain" if lvl == 0 else r"\tocsub"
                    content.append(macro + "{" + tex(lbl) + "}{" + tex(pg) + "}")
            elif kind == "rule":
                content.append(r"\vspace{-4pt}\textcolor{rulegray}{\rule{\linewidth}{0.6pt}}\par\medskip")
            elif kind == "code":
                body_lines = r" \\".join(tex_code_line(line) for line in block[1])
                content.append(
                    r"\begin{tcolorbox}[colback=codebg,colframe=bordergray,boxrule=0.6pt,arc=2pt,"
                    r"left=8pt,right=8pt,top=6pt,bottom=6pt,before skip=6pt,after skip=10pt]"
                    r"{\ttfamily\scriptsize\raggedright " + body_lines + r"}\end{tcolorbox}"
                )
            elif kind == "qr_card":
                card_title, card_lines, qr_name = block[1], block[2], block[3]
                left_tex = r"{\normalsize\sffamily\bfseries\color{navy}" + tex(card_title) + r"}\par\vspace{4pt}"
                left_tex += r"\par\vspace{2pt}".join(r"{\small " + tex(ln) + "}" for ln in card_lines)
                content.append(
                    r"\begin{tcolorbox}[colback=cardbg,colframe=bordergray,boxrule=0.8pt,arc=6pt,"
                    r"left=10pt,right=10pt,top=8pt,bottom=8pt,before skip=4pt,after skip=4pt]"
                    r"\begin{minipage}[c]{0.78\linewidth}" + left_tex + r"\end{minipage}\hfill"
                    r"\begin{minipage}[c]{0.20\linewidth}\raggedleft"
                    r"\includegraphics[width=2.3cm]{figures/" + qr_name + r"}\end{minipage}"
                    r"\end{tcolorbox}"
                )
            elif kind == "fig":
                if tag == "compact_2fig":
                    img_frac = ".59"
                    content.append(r"\vspace{3pt}\centerline{\includegraphics[width=" + img_frac + r"\linewidth]{figures/" + block[1] + "}}")
                elif tag == "compact_sens":
                    img_frac = ".75"
                    content.append(r"\centerline{\includegraphics[width=" + img_frac + r"\linewidth]{figures/" + block[1] + "}}")
                elif tag == "body_med":
                    img_frac = ".82"
                    content.append(r"\centerline{\includegraphics[width=" + img_frac + r"\linewidth]{figures/" + block[1] + "}}")
                else:
                    img_frac = ".88"
                    content.append(r"\centerline{\includegraphics[width=" + img_frac + r"\linewidth]{figures/" + block[1] + "}}")
            elif kind == "table":
                rows = block[1]
                columns = len(rows[0])
                if tag == "nomenclature":
                    environment = "tabularx"
                    specification = (
                        r"@{}>{\raggedright\arraybackslash}p{0.095\linewidth}"
                        r">{\raggedright\arraybackslash}p{0.195\linewidth}"
                        r">{\raggedright\arraybackslash}p{0.185\linewidth}"
                        r">{\raggedright\arraybackslash}p{0.122\linewidth}"
                        r">{\raggedright\arraybackslash}X@{}"
                    )
                    font_cmd = r"\footnotesize"
                    extra_sep = r"\setlength{\tabcolsep}{2.2pt}"
                elif columns == 3:
                    w0, w1 = (0.31, 0.25) if tag == "front" else (0.18, 0.34)
                    environment = "tabularx"
                    specification = (
                        r">{\raggedright\arraybackslash}p{" + f"{w0:.2f}" + r"\linewidth}"
                        r">{\raggedright\arraybackslash}p{" + f"{w1:.2f}" + r"\linewidth}"
                        r">{\raggedright\arraybackslash}X"
                    )
                    font_cmd = r"\footnotesize"
                    extra_sep = ""
                else:
                    environment = "tabular*"
                    spec = "l" + ("r" * (columns - 1))
                    specification = r"@{\extracolsep{\fill}}" + spec
                    font_cmd = r"\scriptsize" if (columns >= 7 or tag == "compact_2fig") else r"\footnotesize"
                    extra_sep = r"\setlength{\tabcolsep}{3pt}" if columns >= 6 else ""
                content.append(
                    "{" + font_cmd + extra_sep + r"\begin{" + environment + r"}{\linewidth}{" + specification + r"}\toprule"
                )
                for i, row in enumerate(rows):
                    if i == 0 and tag == "nomenclature":
                        cells = [r"{\sffamily\bfseries " + tex(cell) + "}" for cell in row]
                    else:
                        cells = [tex(cell) for cell in row]
                    content.append(" & ".join(cells) + r" \\" + (r" \midrule" if i == 0 else ""))
                content.append(r"\bottomrule\end{" + environment + r"}}\par\smallskip")
            elif kind == "ref":
                label, url = block[1]
                content.append(r"{\small\href{" + url + "}{" + tex(label) + r"}}\par")
            elif kind == "eq":
                latex_math = block[2] if len(block) >= 3 else tex(block[1])
                content.append("\\begin{equation}\n" + latex_math + "\n\\end{equation}")
            elif kind == "h":
                macro = r"\reportsubheading" if block_idx == 0 else r"\reportheading"
                content.append(macro + "{" + tex(block[1]) + "}")
            elif kind == "caption":
                content.append(r"{\footnotesize\color{muted}" + tex(block[1]) + r"}\par\smallskip")
            elif kind == "keywords":
                content.append(r"\vspace{6pt}\noindent{\sffamily\bfseries 關鍵字：}" + tex(block[1]) + r"\par")
            else:
                content.append(tex(block[1]) + r"\par")

        if compact_page or tag in ("abstract", "nomenclature"):
            content.append("}")

    content.append(r"\end{document}")
    source = report_dir / "main.tex"
    source.write_text("\n".join(content) + "\n", encoding="utf-8")
    with ZipFile(report_dir / "overleaf_upload.zip", "w", ZIP_DEFLATED) as bundle:
        bundle.write(source, "main.tex")
        for figure in sorted(figures.glob("fig*.png")):
            bundle.write(figure, "figures/" + figure.name)


def render_deliverables(
    root, profiles, scenarios, distances, images, layers, rk, flat_error, rk_turn_x,
    conv_orders, hydro_comp, vis_summary, sensitivity, scale_rows, sph_scan, risk_summary,
    *, latex=False, sources_only=False,
):
    report_dir = root / "docs" / "report"
    report_dir.mkdir(parents=True, exist_ok=True)
    figures = root / "figures"
    pages = report_pages(
        profiles, scenarios, distances, images, layers, rk, flat_error, rk_turn_x,
        conv_orders, hydro_comp, vis_summary, sensitivity, scale_rows, sph_scan, risk_summary,
    )
    pdf = report_dir / "海市蜃樓_作品說明書.pdf"
    tex_report(report_dir, figures, pages)
    if sources_only:
        return
    if not latex:
        report_pdf(pdf, pages, figures)
        return
    build = root / "build"
    build.mkdir(exist_ok=True)
    with TemporaryDirectory(dir=build, prefix="report-") as temporary:
        with ZipFile(report_dir / "overleaf_upload.zip") as archive:
            archive.extractall(temporary)
        subprocess.run(["tectonic", "--untrusted", "main.tex"], cwd=temporary, check=True)
        shutil.copyfile(Path(temporary) / "main.pdf", pdf)
