# 熱路面上的下現海市蜃樓

普通物理期末專題。用 Python 寫梯度折射率光線追蹤程式，模擬夏天熱路面上的下現海市蜃樓，分析光路轉向條件、正倒像範圍、參數敏感度、100 m / 1 km / 10 km 遠距條件，以及數值分層誤差怎麼改善。

## 報告檔案

- **書面報告（9 頁 PDF）**：[docs/report/海市蜃樓_作品說明書.pdf](docs/report/海市蜃樓_作品說明書.pdf)
- **LaTeX 原始檔與 Overleaf 壓縮包**：[docs/report/main.tex](docs/report/main.tex) · [docs/report/overleaf_upload.zip](docs/report/overleaf_upload.zip)
- **圖表**：`figures/fig1_profile.png` 到 `figures/fig8_layer_risk.png`（皆為 300 DPI）

## 題目對應內容

| 題目項目 | 內容 | 圖表與資料 |
| --- | --- | --- |
| 任務 (I)：入射角與梯度對光路的影響 | 推導 `n cos α = q` 與射線微分方程，掃描俯角、溫差與熱層尺度 `H` | 圖 2、圖 5、`ray_paths.csv`、`scale_scan.csv` |
| 任務 (II)：折射率隨高度與溫度變化及成像條件 | 乾空氣近似 `n(z) = 1 + AP/T(z)`、臨界俯角、表觀近緣、280 m 正倒雙像 | 圖 1、圖 3、`profile.csv`、`near_edge.csv`、`imaging_solutions.csv` |
| 補充：不同眼高的成像區域 | 比較眼高 0.50 m 和 1.50 m 在 60 × 59 格點中的盲區、正像區與雙像區 | 圖 4、`visibility_map.csv` |
| 補充：參數敏感度與熱層尺度 | 對數全微分估算、單一參數微調表與 `H` 對轉向位置影響 | 圖 5、`sensitivity.csv`、`scale_scan.csv` |
| 任務二 (III)（加分）：100 m、1 km、10 km | 平面與球面靜力氣壓反推，並比較忽略重力氣壓的誤差 | 表 5、表 6、`distance.csv` |
| 補充：球面幾何地平線上限 | 畫出地平線弧長與所需溫差曲線（0.5 m 地平線 2.524 km，10 km 至少需 7.85 m） | 圖 6、`spherical_scan.csv` |
| 任務三 (IV)（加分）：計算誤差與改善證明 | 均勻直線、線性 `n²` 拋物線四階驗證；比較中點常值與層內線性 `n²` 分層 | 圖 7、`layer_convergence.csv`、`rk4_verification.csv` |
| 補充：多角度分層漏判統計 | 測試 16 個俯角 × 8 種層數 × 2 方法（共 256 組），比較漏判數與 P95 誤差 | 圖 8、`layer_risk.csv`、`layer_risk_summary.csv` |

## 怎麼跑程式

圖表和 PDF 用微軟正黑體（預設抓 Windows 字型資料夾；如果系統不同，可設環境變數 `MIRAGE_FONT_DIR` 指向含 `msjh.ttc`、`msjhbd.ttc` 的路徑）。

```powershell
python -m pip install -r requirements-lock.txt
python main.py
```

- `python main.py`：跑完所有計算，產生 14 份 CSV、8 張圖、`main.tex`、`overleaf_upload.zip` 和 9 頁 PDF。
- `python main.py --latex`：如果電腦有裝 Tectonic，可以改用 LaTeX 編譯 PDF。
- `python main.py --sources-only`：只更新數據、圖片與 LaTeX 檔，不重新輸出 PDF。

## 試算工具與檢查腳本

```powershell
python simulate.py conditions --eye 0.5 --delta-t 20 --scale 0.02 --angle 0.28 --target-x 280 --target-z 0.65
python simulate.py distance --targets 100 1000 10000 --eye 0.5 --turn-height 0.005
python simulate.py error --layers 10 20 40 80 160 320 640 1280
python simulate.py scale-scan --scales 0.005 0.01 0.02 0.05 0.10 0.20

python checks/verify_unit.py
python checks/verify_boundaries.py
```

## 繳交前記得

到 [src/deliverables.py](src/deliverables.py) 第 1 頁填上組員姓名和學號，再跑一次 `python main.py` 就會更新 PDF。
