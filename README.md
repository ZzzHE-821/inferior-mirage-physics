# 熱路面上的下現海市蜃樓（作品說明書版）

大一普通物理期末專題。聚焦於老師要求的必做與加分任務，並保留 **4 項貼合課程範圍、直接解釋物理成因與誤差收斂的延伸分析**；移除先前過度延伸的期刊論文級內容（如 14 頁簡報、海面經緯儀資料、有理式反推多解性與 12,000 次蒙地卡羅抽樣）。

## 交付檔案

- **書面作品說明書（9 頁 PDF）**：[docs/report/海市蜃樓_作品說明書.pdf](docs/report/海市蜃樓_作品說明書.pdf)
- **LaTeX 原始碼與 Overleaf 上傳包**：[docs/report/main.tex](docs/report/main.tex) · [docs/report/overleaf_upload.zip](docs/report/overleaf_upload.zip)
- **8 張 300 DPI 圖表**：`figures/fig1_profile.png` 至 `figures/fig8_layer_risk.png`

## 題目要求與延伸分析對照

| 項目 | 說明 | 對應圖表／數據 |
| --- | --- | --- |
| 任務 (I)：入射角與梯度對光路徑影響 | 推導 `n cos α = q` 與精確射線方程，掃描入射俯角、地面溫差與熱層尺度 `H` | 圖 2、圖 5、`ray_paths.csv`、`scale_scan.csv` |
| 任務 (II)：折射率剖面與成象條件 | 乾空氣近似 `n(z) = 1 + AP/T(z)`、臨界俯角、表觀近緣與 280 m 正倒雙像 | 圖 1、圖 3、`profile.csv`、`near_edge.csv`、`imaging_solutions.csv` |
| 延伸 1：可見性與雙像分區 | 比較眼高 0.50 m vs 1.50 m 在 60 × 59 格網中的無像盲區／僅正像／正倒雙像 | 圖 4、`visibility_map.csv` |
| 延伸 2：成因敏感度與尺度 `H` | 大一微積分對數全微分 + 單變數擾動表，並對照 `H` 對近緣 vs 轉向位置的影響 | 圖 5、`sensitivity.csv`、`scale_scan.csv` |
| 任務二 (III)（加分）：100 m、1 km、10 km | 平面等壓與球面靜力氣壓反推，含靜力壓差／所需熱層差定量比對 | 表 3、表 4、`distance.csv` |
| 延伸 3：球面幾何地平線上限 | 10 種眼高 × 3 距離之可行性曲線，標示 0.5 m 眼高地平線 2.524 km 與 10 km 下限 7.85 m | 圖 6、`spherical_scan.csv` |
| 任務三 (IV)（加分）：誤差分析與改善 | 均勻直線、線性 `n²` 拋物線四階 RK4 驗證；中點常值 vs 層內線性 `n²` 與 log-log 斜率 | 圖 7、`layer_convergence.csv`、`rk4_verification.csv` |
| 延伸 4：多角度分層漏判統計 | 16 角度 × 8 層數 × 2 方法（256 組），驗證粗層漏判歸零與 1280 層 P95 縮小 692 倍 | 圖 8、`layer_risk.csv`、`layer_risk_summary.csv` |

## 環境安裝與一鍵重現

已在 Windows Python 環境驗證。圖表與 PDF 使用微軟正黑體（可用 `MIRAGE_FONT_DIR` 指向含 `msjh.ttc`、`msjhbd.ttc` 的目錄）。

```powershell
python -m pip install -r requirements-lock.txt
python main.py
```

- `python main.py`：離線重建 14 份 CSV、8 張 300 DPI 圖表、`main.tex`、`overleaf_upload.zip` 與 9 頁 PDF 說明書。
- `python main.py --latex`：改以 Tectonic 編譯 LaTeX PDF（需先安裝 Tectonic）。
- `python main.py --sources-only`：只輸出 CSV、圖表與 LaTeX 上傳包。

## 互動式 CLI 試算與自動化驗證

```powershell
python simulate.py conditions --eye 0.5 --delta-t 20 --scale 0.02 --angle 0.28 --target-x 280 --target-z 0.65
python simulate.py distance --targets 100 1000 10000 --eye 0.5 --turn-height 0.005
python simulate.py error --layers 10 20 40 80 160 320 640 1280
python simulate.py scale-scan --scales 0.005 0.01 0.02 0.05 0.10 0.20

python checks/verify_unit.py
python checks/verify_boundaries.py
```

## 繳交前提醒

請在作品說明書第 1 頁（[src/deliverables.py](src/deliverables.py)）填入組員姓名與學號後重新執行 `python main.py`。
