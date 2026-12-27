"""Generate the 9-page written report (PDF, LaTeX source, and Overleaf upload bundle)."""

from collections import Counter
from math import acos, cos, degrees, radians, tan
from pathlib import Path
import re
import shutil
import subprocess
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from src.analysis import BASE, EYE
from src.physics_core import EARTH_RADIUS
from src.plotting import GRID, MUTED, NAVY, TEAL, font_path


PAPER_URL = "https://siebrenvanderwerf.nl/docs/2011_AsphaltMirage_AO.pdf"
NIST_URL = "https://emtoolbox.nist.gov/wavelength/documentation.asp"
EARTH_URL = "https://nssdc.gsfc.nasa.gov/planetary/factsheet/sunfact.html"
AIR_URL = "https://www.grc.nasa.gov/www/k-12/airplane/atmosmet.html"
ALT_URL = "https://doi.org/10.1007/s11434-011-4347-9"


def _sci(value, digits=2):
    if value == 0:
        return "0"
    from math import floor, log10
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


def report_pages(
    profiles, distances, images, layers, rk, flat_error, rk_turn_x,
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
    midpoint, linear = layers[-2:]
    rk_turn_diff = abs(rk_turn_x - linear[8])

    mid_orders = conv_orders["midpoint_n"]
    lin_orders = conv_orders["linear_n2"]
    mid_10 = risk_summary[0]
    mid_1280 = risk_summary[7]
    lin_1280 = risk_summary[15]
    p95_ratio = round(mid_1280[6] / lin_1280[6])

    sph_counts = Counter((r[0], r[5]) for r in sph_scan)
    dt_sens = next(r for r in sensitivity if "ΔT" in r[0])
    h_sens = next(r for r in sensitivity if "H" in r[0])

    return [
        ("熱路面上的下現海市蜃樓", [
            ("subtitle", "程式模擬作品說明書｜梯度折射率光線追跡、成因分析與誤差改善"),
            ("p", "課程：普通物理期末專題　｜　組員／學號：＿＿＿＿＿＿＿＿（繳交前填寫）　｜　2026 年 12 月 27 日"),
            ("h", "摘要"),
            ("p", f"本文以公開熱路面研究的參數建立乾空氣折射率剖面，由觀測者反向追跡光線。背景 30 °C、地面空氣高 20 K、熱層尺度 2 cm、眼高 0.5 m 時，基準臨界俯角為 {degrees(beta):.3f}°，表觀近緣為 {edge:.1f} m。距離 280 m、高度 0.65 m 的物點同時形成正像與下方倒像。延伸分析顯示：眼高由 0.5 m 升至 1.5 m 時，雙像格數由 {vis_summary[0.5]['double_image']:,} 減為 {vis_summary[1.5]['double_image']:,}；表觀近緣主要由眼高與地面溫差主導，熱層尺度 H 幾乎不影響近緣但會改變轉向高度。球面模型中，0.5 m 眼高的幾何地平線約 {horizon_05_km:.3f} km，10 km 處平面模型省略的靜力氣壓差達所需熱層折射率差的 {hydro_comp[-1]['hydro_over_req']:.1f} 倍。多角度分層實驗中，層內線性 n² 法將 10 層漏判由 {mid_10[2]}/14 降至 0/14，並將 1280 層 P95 轉向距離誤差從 {mid_1280[6]:.2f} m 降至 {lin_1280[6]*1000:.2f} mm（改善 {p95_ratio} 倍）。"),
            ("h", "研究問題與作業任務對照"),
            ("table", [
                ("任務項目", "本說明書對應章節", "核心成果"),
                ("任務 (I)：入射角與梯度", "第 3 頁（圖 2）＋第 5 頁", "司乃耳定律不變量與 RK4 光路；俯角、溫差與熱層尺度 H 對光路影響"),
                ("任務 (II)：折射率與成像條件", "第 2–4 頁（圖 1, 3, 4）", "乾空氣 n(z) 剖面、臨界俯角、正倒雙像與眼高可見分區"),
                ("任務二 (III)：100 m、1 km、10 km", "第 6–7 頁（表 1, 圖 6）", "平面與球面靜力反推、靜力壓差定量比對與地平線幾何上限"),
                ("任務三 (IV)：誤差分析與改善", "第 8–9 頁（圖 7, 8）", "中點常值 vs 層內線性 n²、多角度漏判、log-log 斜率與 RK4 四階驗證"),
            ], (0.29, 0.25, 0.46)),
            ("h", "座標與三種距離定義"),
            ("p", "觀測者位於 (0, hₑ)，x 水平朝遠景，z 垂直向上，平面路面為 z = 0。光線仰角 α 由水平線起算，向上為正；俯角 β = −α。本文嚴格區分三個距離：物點所在的實際水平距離 xₛ（物距）、光線彎曲最低點的水平位置 xₜ（轉向距離），以及眼睛沿初始視線向後直線延長至路面的第一交點 D（表觀距離）。球面模型中則以地表弧長 Rφ 計算。"),
            ("p", "本專題採用文獻參數與理想化水平分層模型重現射線幾何；實際路面的閃爍、亮度與色散另受風、湍流、濕度與地形起伏影響。"),
        ]),
        ("一、空氣溫度與折射率剖面（任務 II）", [
            ("p", "夏日炎熱的柏油路將貼近地面的空氣加熱，形成「下熱上冷」的薄層。熱空氣密度較低，光速略快、折射率較小，使下方光線往折射率較大的上方彎折。van der Werf 的熱路面研究採用指數溫度剖面重現公路蜃景，本文沿用其量級並選定 30 °C 與標準氣壓作為比較基準。[1,2,5]"),
            ("eq", "T(z) = T∞ + ΔT exp(−z / H)"),
            ("eq", "n(z) = 1 + AP / T(z)，　dn/dz = APΔT exp(−z / H) / (H T²)"),
            ("table", [
                ("符號／物理量", "數值或定義", "來源與適用條件"),
                ("A", "7.872 × 10⁻⁷ K/Pa", "[1] 式 1，乾空氣可見光近似（Pa 單位）"),
                ("P₀、T∞", "101,325 Pa、303.15 K", "標準大氣壓與選定背景氣溫 30 °C"),
                ("ΔT、H、hₑ", "20 K、0.02 m、0.50 m", "[1] 式 5 與圖 3 模擬設定（貼地空氣 50 °C）"),
                ("R、g、Rₐ", "6,371 km、9.80665 m/s²、287.05 J/(kg·K)", "[3,4] 地球平均半徑、標準重力、乾空氣氣體常數"),
            ], (0.21, 0.34, 0.45)),
            ("fig", "fig1_profile.png"),
            ("caption", "圖 1　基準剖面近地 10 cm 內的氣溫與折射度 (n − 1) × 10⁶。貼地空氣折射率明顯低於上方冷空氣。"),
            ("p", f"基準條件下，z = 0、2、10 cm 的折射率分別為 {profiles[0][2]:.9f}、{profiles[3][2]:.9f}、{profiles[6][2]:.9f}，對應氣溫為 {profiles[0][1]:.2f}、{profiles[3][1]:.2f}、{profiles[6][1]:.2f} °C。由於相近高度的折射率差異僅約 10⁻⁵，程式計算 n(z上) − n(z下) 時改用無相消溫差公式與 expm1，避免浮點數有效數字流失。"),
            ("p", f"與公開案例核對：van der Werf [1] 照片中估計眼高約 1 m 時的近緣約 160 m（路面具正弦起伏）；相同眼高代入本文平路基準得到 {edge_10:.1f} m，量級一致，差距主要來自路面起伏與實際氣溫分布。"),
        ]),
        ("二、光線路徑、臨界條件與正倒雙像（任務 I、II）", [
            ("p", "當折射率僅隨高度 z 變化時，將司乃耳定律 n sin θ = 常數 改寫為水平仰角 α（θ = 90° − α），即得光線不變量 q = n(z) cos α。搭配幾何關係 dz/dx = tan α，對 x 微分可得無小角近似的精確射線微分方程；光線在最低點變水平（α = 0），故轉向條件為 q = n(zₜ)。"),
            ("eq", "dz/dx = tan α，　dα/dx = (1/n) (dn/dz)"),
            ("eq", "βc = arccos[n(0)/n(hₑ)] = 2 arcsin√[(n(hₑ) − n(0))/(2 n(hₑ))]，　Dc = hₑ / tan βc"),
            ("p", f"當 0 < β < βc 時，下行射線在撞地前即可轉向形成蜃景；β > βc 則直接觸地。基準眼高 0.3、0.5、1.5 m 的表觀近緣分別約 {edge_03:.1f}、{edge:.1f}、{edge_15:.1f} m。"),
            ("fig", "fig2_rays.png"),
            ("caption", "圖 2　固定眼高 0.5 m、H = 0.02 m。左圖固定 ΔT = 20 K 改變俯角（0.38° 觸地）；右圖固定俯角 0.28° 改變溫差（10 K 觸地）。"),
            ("fig", "fig3_images.png"),
            ("caption", "圖 3　左圖展示物距 280 m、物高 0.65 m 處的直達與轉向兩條光路，紅虛線為倒像視線延長至路面；右圖為物高對觀測仰角的關係曲線。"),
            ("p", f"對物距 280 m、物高 0.65 m 的代表物點，程式求得兩條可行光路：直達正像仰角 {(-direct[3]):.5f}°（局部斜率 {direct[4]:.2f} m/°），轉向倒像仰角 {(-inverse[3]):.5f}°（局部斜率 {inverse[4]:.2f} m/°）。由於物點升高時轉向光線需往更低仰角觀看，故呈上下顛倒影像；該倒像最低點高度 {inverse[5]*1000:.2f} mm，表觀路面位置約 {near:.1f} m。"),
        ]),
        ("三、延伸分析 1：眼高與物點的可見性分區", [
            ("p", "單一代表物點只能說明「存在」雙像；若要理解日常生活中「為何蹲低比較容易看見海市蜃樓」以及「為何遠處貼地景物有時整段消失」，必須掃描整片物距 × 物高空間。本文以向量化四階 Runge–Kutta 射線族，對眼高 0.50 m 與 1.50 m 各掃描 60 個物距（60–650 m）與 59 個物高（0.05–1.50 m），共 7,080 個幾何條件。"),
            ("fig", "fig4_visibility.png"),
            ("caption", "圖 4　眼高 0.50 m（左）與 1.50 m（右）的可見性分區圖。灰：無像盲區；藍：僅正像；綠：正倒雙像；紅點為 280 m、0.65 m 代表物點。"),
            ("table", [
                ("眼高 hₑ", "無像盲區", "僅正像", "正倒雙像", "格數合計"),
                ("0.50 m", f"{vis_summary[0.5]['no_image']:,}", f"{vis_summary[0.5]['upright_only']:,}", f"{vis_summary[0.5]['double_image']:,}", f"{vis_summary[0.5]['total']:,}"),
                ("1.50 m", f"{vis_summary[1.5]['no_image']:,}", f"{vis_summary[1.5]['upright_only']:,}", f"{vis_summary[1.5]['double_image']:,}", f"{vis_summary[1.5]['total']:,}"),
            ], (0.18, 0.20, 0.20, 0.22, 0.20)),
            ("caption", "表 1　兩個眼高在 60 × 59 幾何格網中的成像分類統計（依射線到達物平面之交點數與斜率符號判定）。"),
            ("h", "物理成因解讀"),
            ("p", "一、近物距區（僅正像）：光線尚未經過足夠水平距離累積偏折，來不及在觸地前彎向上方，因此只能看見直達正像。"),
            ("p", "二、遠物距低高度區（無像盲區）：向下俯看的光線在到達物平面前不是撞到柏油路，就是在貼地熱層被折彎反彈後高度已超過物點，造成貼地物體「憑空消失」，這正是遠處路面像是斷開或浮起的原因。"),
            ("p", "三、為何蹲低較明顯：比較兩幅分區圖，眼高從 1.50 m 降到 0.50 m 時，觀測者能以更淺的俯角長距離掠過近地熱層，雙像區面積增加約 68%（由 1,451 格增至 2,434 格），且近緣大幅拉近。"),
            ("p", "註：本圖判定的是幾何光路是否連通；實際肉眼可見度仍取決於目標物與背景天空的對比度、相機解析度與空氣湍流模糊。"),
        ]),
        ("四、延伸分析 2：成因敏感度與熱層尺度 H", [
            ("p", "物理上影響表觀近緣 Dc 的參數包含眼高 hₑ、地面溫差 ΔT、熱層尺度 H、背景氣溫 T∞ 與大氣壓力 P₀。在基準條件 hₑ ≫ H（0.50 m 為 0.02 m 的 25 倍）且小角近似下，可將表觀近緣近似為 Dc ≈ hₑ / √(2Δn/n)。利用大一微積分對數全微分可得："),
            ("eq", "δDc / Dc ≈ δhₑ / hₑ − (1/2) δ(ΔT) / ΔT"),
            ("p", "此式直接揭示一個重要且直覺的成因規律：近緣距離與眼高成正比，對地面溫差則呈現 −1/2 次方敏感度；當溫差增加 10% 時，近緣約縮短 5%。相對之下，只要 H 遠小於 hₑ，眼高處空氣已接近背景溫度，兩端折射率差 Δn 幾乎不變。"),
            ("table", [
                ("參數", "基準值", "單變數擾動", "近緣下界 (m)", "近緣上界 (m)", "變化寬度 (m)"),
                *((r[0], r[1], r[2], f"{r[3]:.3f}", f"{r[5]:.3f}", f"{r[6]:.3f}" if r[6] >= 0.001 else "< 0.001")
                  for r in sensitivity),
            ], (0.17, 0.16, 0.22, 0.15, 0.15, 0.15)),
            ("caption", "表 2　固定其餘參數，對基準近緣 Dc = 87.624 m 進行單變數擾動之結果。地面溫差 ±2 K 造成的偏移最大。"),
            ("fig", "fig5_sensitivity.png"),
            ("caption", "圖 5　左：各參數單獨擾動下的近緣變化範圍；右：固定 ΔT = 20 K、俯角 0.28° 時，改變熱層尺度 H 對轉向高度 zₜ 與距離 xₜ 的影響。"),
            ("table", [
                ("熱層尺度 H (m)", "dn/dz(0) (m⁻¹)", "臨界俯角 (°)", "表觀近緣 (m)", "轉向高度 zₜ (mm)", "轉向距離 xₜ (m)"),
                *((f"{r[0]:.4f}", _sci(r[1], 2), f"{r[2]:.5f}", f"{r[3]:.2f}", f"{r[4]:.4f}", f"{r[5]:.3f}")
                  for r in scale_rows),
            ], (0.16, 0.19, 0.15, 0.16, 0.17, 0.17)),
            ("p", f"綜合表 2 與圖 5 右圖可見一個關鍵的反直覺現象：在合理範圍內改變 H（例如 ±20%），表觀近緣變化寬度不到 {max(h_sens[6], 0.0005):.3f} m；但將 H 從 0.005 m 拉厚至 0.20 m 時，0.28° 射線的轉向高度會由 {scale_rows[0][4]:.2f} mm 升至 {scale_rows[-1][4]:.2f} mm，轉向距離由 {scale_rows[0][5]:.1f} m 推遠至 {scale_rows[-1][5]:.1f} m，進而明顯影響遠方物體能否呈現倒像。"),
        ]),
        ("五、100 公尺、1 公里、10 公里的條件（任務二 III）", [
            ("p", "固定背景 30 °C、P₀ = 101,325 Pa、H = 0.02 m，以表觀路面交點 D 反推所需地面溫差 ΔT。擦地條件 zₜ = 0 為理論極限，另列 zₜ = 5 mm 作為穩定在地面上方轉向的示範。平面模型設 β = arctan(hₑ/D) 解 n(zₜ) = n(hₑ) cos β；球面模型設 φ = D/R、r = R + z，引入靜力氣壓與歸一化球面折射率 Q(z) = n(z)(1 + z/R) 守恆量 Q cos α = q："),
            ("eq", "P(z) = P₀ exp[−(g / Rₐ) ∫₀ᶻ dz′ / T(z′)]，　tan β = [hₑ + R(1 − cos φ)] / (R sin φ)"),
            ("table", table_distance(distances), (0.10, 0.15, 0.09, 0.14, 0.15, 0.16, 0.21)),
            ("caption", "表 3　平面與球面模型的距離反推結果（共 14 組）。右側 turn_distance 為光路最低點位置，左側為視線延長的表觀位置 D。"),
            ("h", "為何遠距必須考慮重力靜力氣壓？定量比較"),
            ("p", "在平面等壓模型中，隨距離從 100 m 拉長到 10 km，所需俯角 β 縮小一百倍，因此所需熱層折射率差 Δn_req ≈ 2 n sin²(β/2) 劇減一萬倍。此時不能再假設氣壓隨高度恆定，下表比較平面所需 Δn_req 與被忽略的 0.5 m 重力靜力氣壓降所造成的折射率差 Δn_hydro（負值，會讓光線略微向下彎，與蜃景相反）："),
            ("table", [
                ("目標距離 D", "平面俯角 β", "所需熱層 Δn_req", "省略靜力 |Δn_h|", "靜力／所需比值"),
                *((f"{r['distance_m']:,.0f} m", f"{r['flat_beta_deg']:.5f}°", _sci(r["dn_req"], 2), _sci(abs(r["dn_hydro"]), 2),
                   f"{r['hydro_over_req']:.4f} ({r['hydro_over_req']*100:.2f}%)")
                  for r in hydro_comp),
            ], (0.15, 0.17, 0.22, 0.22, 0.24)),
            ("caption", "表 4　眼高 0.5 m 時，平面等壓模型忽略的重力靜力折射率差與所需熱層差比較。"),
            ("p", f"在 100 m 時靜力影響僅佔 {hydro_comp[0]['hydro_over_req']*100:.2f}%，平面等壓近似非常準確；但到了 1 km 已佔 {hydro_comp[1]['hydro_over_req']*100:.1f}%，到了 10 km 靜力氣壓差甚至比熱層所需值大 {hydro_comp[2]['hydro_over_req']:.1f} 倍且方向相反。這直接證明遠距模擬必須採用球面靜力大氣模型。"),
        ]),
        ("六、延伸分析 3：球面幾何地平線與可行區", [
            ("p", f"除了大氣氣壓，地球曲率更決定了「視線到底看不看得到那麼遠的路面」。在平均半徑 R = 6,371 km 的理想球面上，直線視線與地表第一交點必須滿足 D ≤ R arccos[R/(R + hₑ)] ≈ √(2 R hₑ)。固定 hₑ = 0.5 m 時，幾何地平線僅約 {horizon_05_km:.3f} km，因此 10 km 處的柏油路已被地球彎曲擋住，無論地面多燙都無法構成第一交點。"),
            ("fig", "fig6_distance.png"),
            ("caption", "圖 6　左：幾何地平線弧長隨眼高變化與 10 km 目標線；右：固定 H = 0.02 m、轉向高度 5 mm 時，可行眼高對應的地面溫差 ΔT。"),
            ("table", [
                ("目標距離 D", "可行解 (0–70 K)", "超過幾何地平線", "超出 0–70 K 窗"),
                *((f"{d:,.0f} m", f"{sph_counts[d, 'feasible']} / 10", f"{sph_counts[d, 'beyond_geometric_horizon']} / 10",
                   f"{sph_counts[d, 'outside_0_to_70_K']} / 10")
                  for d in (100, 1000, 10000)),
            ], (0.22, 0.26, 0.26, 0.26)),
            ("caption", "表 5　10 種眼高（0.2–20 m）在 H = 0.02 m、5 mm 轉向條件下的球面可行性分類。"),
            ("p", f"反算 10 km 目標的幾何切線眼高下限為 hₑ,min = R[sec(D/R) − 1] ≈ {min_eye_10km:.2f} m。因此表 3 示例採用眼高 20 m（地平線約 {horizon_20_km:.2f} km），此時於離地 5 mm 轉向僅需 ΔT ≈ {dt_10km_20m:.2f} K 地面溫差即可達成 10 km 表觀交點。"),
            ("p", "物理判讀與限制：在距離 100 m 時，眼高過高（如 ≥ 1 m）所需的溫差反而超過 70 K（真實柏油路少見）；而在公里尺度，雖然所需 ΔT 只需數度，但必須維持數公里範圍內水平均勻、無風且無地形遮蔽，現實中極易被局部起伏與湍流破壞。"),
        ]),
        ("七、分層誤差分析、改善與多角度證明（任務三 IV）", [
            ("p", f"固定眼高 0.50 m、俯角 0.28°、ΔT = 20 K，將高度 0–0.50 m 均分為 N = 10–1280 層比較兩種分層法。標準參考解由 q = n(zₜ) 直接求出最低點，再做變數代換 z = zₜ + u² 消去轉向點平方根奇異性，以 8192 格 Simpson 積分得 zₜ = {linear[7]*1000:.6f} mm、xₜ = {linear[8]:.6f} m（對半 4096 格差小於 10⁻⁸ m）。"),
            ("p", "中點常值法將每層視為均勻空氣，轉向被量化至層界面，且粗網格（層厚大於熱層 H）容易漏判轉向。層內線性 n² 法改對各層端點 n² 做線性插值，使轉向能發生在層內並獲得該層精確解析積分："),
            ("eq", "Δx = 2 q Δz / [√(n上² − q²) + √(n下² − q²)]"),
            ("fig", "fig7_error.png"),
            ("caption", "圖 7　單條 0.28° 射線之轉向高度與距離絕對誤差（log-log）。中點常值法於 10、20 層漏判轉向，故圖上無對應點。"),
            ("table", [
                ("1280 層（層厚 0.391 mm）", "轉向高度誤差", "轉向距離誤差", "z log-log 斜率", "x log-log 斜率"),
                ("中點常值法 (n)", f"{midpoint[5]*1000:.5f} mm", f"{midpoint[6]:.5f} m",
                 f"{mid_orders['slope_z']:.3f}", f"{mid_orders['slope_x']:.3f}"),
                ("層內線性法 (n²)", f"{linear[5]*1000:.5f} mm", f"{linear[6]*1000:.4f} mm",
                 f"{lin_orders['slope_z']:.3f}", f"{lin_orders['slope_x']:.3f}"),
            ], (0.28, 0.18, 0.18, 0.18, 0.18)),
            ("p", "註：單射線線性法在 640 層至 1280 層時距離誤差由 1.48 mm 微幅波動至 1.94 mm，係轉向點相對於層邊界的相位位置變化所致，但整體高度收斂斜率由 0.86 階大幅提升至 1.97 階（趨近二階收斂）。"),
            ("fig", "fig8_layer_risk.png"),
            ("caption", "圖 8　多角度 256 組分層實驗（14 條轉向射線 + 2 條觸地對照 × 8 層數 × 2 方法）。左：漏判轉向數；右：成功追跡案例之距離誤差 P95。"),
            ("table", [
                ("層數 N", "常值漏判", "常值中位 (m)", "常值 P95 (m)", "線性漏判", "線性中位 (m)", "線性 P95 (m)"),
                *((str(a[1]), f"{a[2]}/14", f"{a[5]:.4g}", f"{a[6]:.4g}", f"{b[2]}/14", f"{b[5]:.4g}", f"{b[6]:.4g}")
                  for a, b in zip(risk_summary[:8], risk_summary[8:])),
            ], (0.12, 0.13, 0.16, 0.15, 0.13, 0.16, 0.15)),
            ("caption", f"表 6　多角度分層統計摘要（2 種方法皆無誤判觸地對照為轉向）。1280 層時兩法分母皆為 14，P95 誤差縮小約 {p95_ratio} 倍。"),
        ]),
        ("八、數值驗證、結論與參考文獻", [
            ("h", "積分器解析基準驗證"),
            ("p", f"一、均勻空氣直線測試：令 n = 1.00026（常數，dn/dz = 0），RK4 終點與直線解析解高度差僅 {_sci(flat_error, 2)} m。"),
            ("p", f"二、完整溫度剖面交叉驗證：對 0.28° 基準射線獨立以 RK4 定位 α = 0，轉向距離與 Simpson 參考解相差 {_sci(rk_turn_diff, 2)} m。"),
            ("p", "三、非零梯度拋物線解析基準：設 n²(z) = n₀² + k(z − hₑ)，由 q 守恆得 z″ = k/(2q²) 為常數，故精確軌跡為拋物線。將步長減半時誤差約縮小 16 倍，證實 RK4 達四階收斂："),
            ("table", [("RK4 步數", "步長 Δx (m)", "終點高度絕對誤差 (m)", "觀察收斂階數")] + [
                (str(row[0]), f"{row[1]:.6g}", _sci(row[4], 2), "—" if row[5] is None else f"{row[5]:.3f}")
                for row in rk
            ], (0.18, 0.20, 0.39, 0.23)),
            ("p", "此外，表 3 全部平面與球面反推皆通過折射不變量殘差檢核（最大低於 5 × 10⁻¹⁴），且 6 組球面可行解全數通過獨立球面 RK4 交叉驗證（誤差 < 10⁻³ m）。"),
            ("h", "結論與研究限制"),
            ("p", "本研究完整建立平面與球面下現海市蜃樓模型並驗證其數值精度：貼地熱空氣造成正的折射率梯度使淺角射線轉向，形成表觀積水近緣與正倒雙像；可見性分區說明了低眼高擴大雙像區與遠處貼地盲區的成因；敏感度分析顯示近緣主要受眼高與溫差控制，而熱層尺度 H 影響轉向位置與成像結構；公里尺度則必須納入重力靜力氣壓與地球曲率地平線限制；層內線性 n² 分層法在多角度測試下徹底消除粗層漏判並將 P95 誤差縮小數百倍。"),
            ("p", "限制：模型假設平坦路面、水平均勻乾空氣且忽略風場與湍流閃爍；真實道路上的景物可辨識度亦取決於路面起伏、背景亮度、空氣濕度與波長色散。[1,2,5]"),
            ("h", "資料與程式重現"),
            ("p", "於專案根目錄執行 python main.py 可一鍵重建全部 14 份 CSV、8 張 300 DPI 圖表、LaTeX 原始碼與本 PDF 說明書（加 --latex 可改用 Tectonic 編譯）。另提供 simulate.py CLI 工具供即時試算，以及 checks/verify_unit.py 與 checks/verify_boundaries.py 執行自動化驗算。"),
            ("h", "參考文獻"),
            ("ref", ("[1] van der Werf, S. Y. (2011). Noninverted images in inferior mirages. Applied Optics 50, F12–F15.", PAPER_URL)),
            ("ref", ("[2] NIST. Index of Refraction of Air. Engineering Metrology Toolbox.", NIST_URL)),
            ("ref", ("[3] NASA NSSDC. Sun Fact Sheet, Earth comparison column.", EARTH_URL)),
            ("ref", ("[4] NASA Glenn Research Center. Earth Atmosphere Model, Metric Units.", AIR_URL)),
            ("ref", ("[5] Zhou, H. et al. (2011). Road surface mirage: A bunch of hot air? Chin. Sci. Bull. 56, 962–968.", ALT_URL)),
        ]),
    ]


def report_pdf(path, pages, figures):
    pdfmetrics.registerFont(TTFont("JhengHei", font_path()))
    pdfmetrics.registerFont(TTFont("JhengHeiBold", font_path(True)))
    styles = {
        "title": ParagraphStyle("Title", fontName="JhengHeiBold", fontSize=20.5, leading=26.5, spaceAfter=7, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "subtitle": ParagraphStyle("Subtitle", fontName="JhengHei", fontSize=12.5, leading=17.5, spaceAfter=5, wordWrap="CJK", textColor=colors.HexColor(TEAL)),
        "p": ParagraphStyle("Body", fontName="JhengHei", fontSize=9.7, leading=14.4, spaceAfter=5, wordWrap="CJK"),
        "h": ParagraphStyle("Heading", fontName="JhengHeiBold", fontSize=11.8, leading=16.5, spaceBefore=5, spaceAfter=3, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "eq": ParagraphStyle("Equation", fontName="JhengHei", fontSize=10.6, leading=15.5, spaceBefore=1, spaceAfter=5, leftIndent=14, wordWrap="CJK", textColor=colors.HexColor(NAVY)),
        "caption": ParagraphStyle("Caption", fontName="JhengHei", fontSize=8.4, leading=12.0, spaceAfter=5, wordWrap="CJK", textColor=colors.HexColor(MUTED)),
        "ref": ParagraphStyle("Reference", fontName="JhengHei", fontSize=8.5, leading=12.2, spaceAfter=3, wordWrap="CJK", textColor=colors.HexColor(TEAL)),
    }
    body = []
    width = 505

    sub_map = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₐₑₛₜₕᶜ", "0123456789aesthc")
    sup_map = str.maketrans("⁻¹²³⁴⁵⁶⁷⁸⁹⁰ᶻ", "-1234567890z")

    def markup(value):
        value = (
            value.replace("−", "-")
            .replace("≤", "≦")
            .replace("≥", "≧")
            .replace("≈", "≒")
            .replace("≫", " ≫ ")
        )
        # Microsoft JhengHei lacks U+226B (≫); use ASCII >> so it never renders as a tofu box.
        value = value.replace(" ≫ ", " >> ")
        value = escape(value)
        value = re.sub("[₀₁₂₃₄₅₆₇₈₉ₐₑₛₜₕᶜ]+", lambda m: f"<sub>{m[0].translate(sub_map)}</sub>", value)
        value = re.sub("[⁻¹²³⁴⁵⁶⁷⁸⁹⁰ᶻ]+", lambda m: f"<super>{m[0].translate(sup_map)}</super>", value)
        return value

    for page_idx, (title, blocks) in enumerate(pages):
        if page_idx:
            body.append(PageBreak())
        body.append(Paragraph(escape(title), styles["title"]))
        for block in blocks:
            kind = block[0]
            if kind == "fig":
                value = block[1]
                location = str(figures / value)
                pixelw, pixelh = ImageReader(location).getSize()
                img_w = 378 if page_idx == 7 else 472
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
                        style = ParagraphStyle(
                            "Cell", fontName="JhengHeiBold" if row_idx == 0 else "JhengHei",
                            fontSize=8.3 if count >= 6 else 8.7, leading=11.5, wordWrap="CJK",
                            textColor=colors.HexColor(NAVY),
                        )
                        if count >= 4 and col_idx > 0 and page_idx != 0:
                            style.alignment = TA_RIGHT
                        cells.append(Paragraph(markup(cell), style))
                    body_cells.append(cells)
                table = Table(body_cells, colWidths=[width * x for x in sizing], repeatRows=1, hAlign="LEFT")
                pad_v = 2.1 if page_idx == 7 else 3.4
                table.setStyle(TableStyle([
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EAF0F1")),
                    ("ROWBACKGROUNDS", (0, 1), (-1, -1), (colors.white, colors.HexColor("#F7F8F8"))),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("LINEBELOW", (0, -1), (-1, -1), 0.4, colors.HexColor(GRID)),
                    ("TOPPADDING", (0, 0), (-1, -1), pad_v),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), pad_v),
                    ("LEFTPADDING", (0, 0), (-1, -1), 4),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ]))
                body.extend((table, Spacer(1, 5)))
                continue
            if kind == "ref":
                label, link = block[1]
                body.append(Paragraph(f'<link href="{link}">{escape(label)}</link>', styles[kind]))
                continue
            body.append(Paragraph(markup(block[1]), styles[kind]))

    def footer(canvas, doc):
        canvas.setStrokeColor(colors.HexColor(GRID))
        canvas.line(45, 36, A4[0] - 45, 36)
        canvas.setFillColor(colors.HexColor(MUTED))
        canvas.setFont("JhengHei", 8.5)
        canvas.drawString(45, 21, "普通物理期末專題｜熱路面上的下現海市蜃樓")
        canvas.drawRightString(A4[0] - 45, 21, f"{doc.page} / {len(pages)}")

    doc = SimpleDocTemplate(
        str(path), pagesize=A4, leftMargin=45, rightMargin=45, topMargin=34, bottomMargin=48,
        title="熱路面上的下現海市蜃樓：作品說明書", author="普通物理期末專題",
    )
    doc.build(body, onFirstPage=footer, onLaterPages=footer)


def tex_report(report_dir, figures, pages):
    def tex(value):
        swaps = {
            "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "#": r"\#", "_": r"\_",
            "⁰": r"\textsuperscript{0}", "¹": r"\textsuperscript{1}", "²": r"\textsuperscript{2}",
            "³": r"\textsuperscript{3}", "⁴": r"\textsuperscript{4}", "⁵": r"\textsuperscript{5}",
            "⁶": r"\textsuperscript{6}", "⁷": r"\textsuperscript{7}", "⁸": r"\textsuperscript{8}",
            "⁹": r"\textsuperscript{9}", "⁻": r"\textsuperscript{\ensuremath{-}}", "ᶻ": r"\textsuperscript{z}",
            "₀": r"\textsubscript{0}", "₁": r"\textsubscript{1}", "₂": r"\textsubscript{2}",
            "₃": r"\textsubscript{3}", "₄": r"\textsubscript{4}", "₅": r"\textsubscript{5}",
            "₆": r"\textsubscript{6}", "₇": r"\textsubscript{7}", "₈": r"\textsubscript{8}",
            "₉": r"\textsubscript{9}", "ₐ": r"\textsubscript{a}", "ₑ": r"\textsubscript{e}",
            "ₛ": r"\textsubscript{s}", "ₜ": r"\textsubscript{t}", "ₕ": r"\textsubscript{h}",
            "ᶜ": r"\textsubscript{c}", "∞": r"\ensuremath{\infty}", "√": r"\ensuremath{\surd}",
            "∫": r"\ensuremath{\int}", "′": r"\ensuremath{\prime}", "″": r"\ensuremath{\prime\prime}",
            "α": r"\ensuremath{\alpha}", "β": r"\ensuremath{\beta}", "δ": r"\ensuremath{\delta}",
            "Δ": r"\ensuremath{\Delta}", "φ": r"\ensuremath{\phi}", "π": r"\ensuremath{\pi}",
            "−": r"\ensuremath{-}", "≤": r"\ensuremath{\leq}", "≥": r"\ensuremath{\geq}",
            "≈": r"\ensuremath{\approx}", "±": r"\ensuremath{\pm}", "×": r"\ensuremath{\times}",
            "→": r"\ensuremath{\rightarrow}", "°": r"\ensuremath{{}^{\circ}}", "≫": r"\ensuremath{\gg}",
        }
        return "".join(swaps.get(char, char) for char in value)

    content = [r"""\documentclass[10.5pt,a4paper,fontset=none]{ctexart}
\usepackage[margin=1.55cm,top=1.3cm,bottom=1.55cm]{geometry}
\usepackage{booktabs,tabularx,graphicx,amsmath,xcolor,hyperref}
\IfFontExistsTF{Noto Serif CJK TC}{\setCJKmainfont{Noto Serif CJK TC}}{%
  \IfFontExistsTF{Microsoft JhengHei}{\setCJKmainfont{Microsoft JhengHei}}{\setCJKmainfont{FandolSong-Regular}}}
\setlength{\parindent}{0pt}
\setlength{\parskip}{3.5pt}
\setlength{\emergencystretch}{2em}
\definecolor{navy}{HTML}{1B2A4A}
\hypersetup{colorlinks=true,urlcolor=navy}
\begin{document}"""]
    for page_idx, (title, blocks) in enumerate(pages):
        if page_idx:
            content.append(r"\clearpage")
        content.append(r"{\LARGE\bfseries\color{navy} " + tex(title) + r"}\par\medskip")
        for block in blocks:
            kind = block[0]
            if kind == "fig":
                content.append(r"\centerline{\includegraphics[width=.91\linewidth]{figures/" + block[1] + "}}")
            elif kind == "table":
                rows = block[1]
                columns = len(rows[0])
                if columns == 3:
                    environment, specification = "tabularx", "lXX"
                else:
                    environment = "tabular*"
                    spec = "l" + ("r" * (columns - 1))
                    specification = r"@{\extracolsep{\fill}}" + spec
                content.append(r"{\footnotesize\begin{" + environment + r"}{\linewidth}{" + specification + r"}\toprule")
                for i, row in enumerate(rows):
                    content.append(" & ".join(tex(cell) for cell in row) + r" \\" + (r" \midrule" if i == 0 else ""))
                content.append(r"\bottomrule\end{" + environment + r"}}\par")
            elif kind == "ref":
                label, url = block[1]
                content.append(r"{\small\href{" + url + "}{" + tex(label) + r"}}\par")
            else:
                style = {"subtitle": r"\large", "h": r"\large\bfseries", "caption": r"\footnotesize", "eq": r"\color{navy}"}.get(kind, "")
                content.append("{" + style + " " + tex(block[1]) + r"}\par")
    content.append(r"\end{document}")
    source = report_dir / "main.tex"
    source.write_text("\n".join(content) + "\n", encoding="utf-8")
    with ZipFile(report_dir / "overleaf_upload.zip", "w", ZIP_DEFLATED) as bundle:
        bundle.write(source, "main.tex")
        for figure in sorted(figures.glob("fig*.png")):
            bundle.write(figure, "figures/" + figure.name)


def render_deliverables(
    root, profiles, distances, images, layers, rk, flat_error, rk_turn_x,
    conv_orders, hydro_comp, vis_summary, sensitivity, scale_rows, sph_scan, risk_summary,
    *, latex=False, sources_only=False,
):
    report_dir = root / "docs" / "report"
    report_dir.mkdir(parents=True, exist_ok=True)
    figures = root / "figures"
    pages = report_pages(
        profiles, distances, images, layers, rk, flat_error, rk_turn_x,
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
