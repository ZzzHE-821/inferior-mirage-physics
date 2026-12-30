# 熱路面上的下現海市蜃樓

普通物理期末專題。用 Python 寫梯度折射率光線追蹤程式，模擬夏天熱路面上的下現海市蜃樓，依題目順序分析光路轉向條件、折射率剖面與正倒雙像、100 m / 1 km / 10 km 遠距條件，以及數值分層誤差改善與 RK4 驗證，並附上眼高可見分區與參數敏感度兩頁補充討論。

組員：林育賢（4115064210）、董亮廷（4115064232）

## 報告檔案

- **書面報告（15 頁 PDF：封面 + `i–iii` 前置頁 + 正文 `1–11`，頁碼在右下角）**：[docs/report/海市蜃樓_作品說明書.pdf](docs/report/海市蜃樓_作品說明書.pdf)
- **LaTeX 原始檔與 Overleaf 壓縮包**：[docs/report/main.tex](docs/report/main.tex) · [docs/report/overleaf_upload.zip](docs/report/overleaf_upload.zip)（上傳 `docs/report/overleaf_upload.zip`，於 Overleaf 左上角 **Menu → Compiler** 選擇 **XeLaTeX** 即可編譯）
- **互動模擬網頁（離線開啟）**：[docs/index.html](docs/index.html)（可直接以瀏覽器開啟；若想部署成公開網址，可於 GitHub **Settings → Pages** 選 `main` / `/docs`）
- **圖表**：`figures/fig1_profile.png` 到 `figures/fig8_layer_risk.png`（皆為 300 DPI；圖號依說明書出現順序編為 圖 1–圖 8）及 `figures/fig_qr.png`

## 說明書結構與題目對應

| 頁碼 | 題目項目 | 圖表與資料 |
| --- | --- | --- |
| 封面 | 國立中興大學電機資訊學院學士班封面 | 標題、副標、組員名單與繳交日期 |
| `i` | 摘要、關鍵字、作業對應與座標說明 | 任務 I–IV 對應表與三個距離定義 |
| `ii` | 目錄（含點線導引） | 全篇 1–6 節與附錄 A 頁碼索引 |
| `iii` | 符號與物理常數總表（Nomenclature） | 表 1（16 項核心符號與 SI 單位） |
| 正文 1 | 任務 (I)：光線模型、入射角與梯度影響 | 式 (1)、圖 1（`fig2_rays.png`）、`ray_paths.csv` |
| 正文 2–3 | 任務 (II)：折射率剖面、形成條件對照與正倒雙像 | 式 (2)–(4)、表 2–3、圖 2–3、`profile.csv`、`near_edge.csv`、`imaging_solutions.csv` |
| 正文 4–5 | 任務二 (III)（加分）：100 m、1 km、10 km 條件與地平線上限 | 式 (5)、表 4–6、圖 4、`distance.csv`、`spherical_scan.csv` |
| 正文 6–7 | 任務三 (IV)（加分）：分層誤差、256 組漏判統計與 RK4 驗證 | 式 (6)、圖 5–6、表 7–9、`layer_convergence.csv`、`layer_risk_summary.csv`、`rk4_verification.csv` |
| 正文 8 | 補充討論（一）：不同眼高（0.50 m vs. 1.50 m）可見性分區 | 圖 7（`fig4_visibility.png`）、表 10、`visibility_map.csv` |
| 正文 9 | 補充討論（二）：參數敏感度與熱層尺度 H | 式 (7)、表 11–12、圖 8、`sensitivity.csv`、`scale_scan.csv` |
| 正文 10 | 結論、模型限制與參考資料 | 總結各項模擬結果、模型假設限制與參考文獻 |
| 正文 11 | 附錄 A：開源程式碼、精簡重現指令與 GitHub 倉庫 QR Code | GitHub 倉庫連結、鎖定環境指令與 `figures/fig_qr.png` |

## 怎麼跑程式

PDF 內文優先使用 `NotoSerifTC-VF.ttf`（搭配粗體微軟正黑體標題）；若系統沒有安裝對應字型，可設環境變數 `MIRAGE_FONT_DIR` 指向字型資料夾。

```powershell
python -m pip install -r requirements-lock.txt
python main.py
```

- `python main.py`：跑完所有計算，產生 14 份 CSV、8 張圖 + QR Code、`main.tex`、`overleaf_upload.zip` 和 15 頁 PDF。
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
