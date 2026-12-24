# 成果展示：怎麼做出來的

網站：<https://lecture.drpwchen.com/>（內容就是這裡的 [`site/`](site/)，純靜態檔）

三支開放授權的超音波教學影片，用 v0.14.0 從頭跑一次。這一頁寫下設定、花的時間、
哪些是程式做的、哪些是 AI 或人寫的。

## 影片與授權

| 頁面 | 影片 | 授權 |
|---|---|---|
| [`shoulder/`](site/shoulder/) | [Live Shoulder Ultrasound Workshop](https://www.youtube.com/watch?v=1Eu3AciqStw)，Dr Ankit Shah／Indian Radiologist，25:50 | CC BY 4.0（YouTube 標示「創用 CC 姓名標示授權（允許再利用）」） |
| [`median-nerve/`](site/median-nerve/) | [Imaging the Median Nerve on Ultrasound](https://www.youtube.com/watch?v=JC0zgRAqA5o)，Dr Ashwin Lawande／Indian Radiologist，7:57 | 同上 |
| [`shoulder-quick/`](site/shoulder-quick/) | [A Stepwise Guide to Performing Shoulder Ultrasound](https://pmc.ncbi.nlm.nih.gov/articles/PMC8553233/) 的 Video 1，Selame 等，Cureus 2021;13(9):e18354，6:37 | CC BY（文章授權頁） |

- 授權於 2026-12-24 查核。前兩支由 YouTube 內嵌播放，第三支由 PubMed Central 的公開資料庫播放；
  這裡只放靜態截圖，以及首頁三段共約 24 秒、取自第三支影片的無聲片段。
- 超音波畫面全部取自原影片，沒有生成、沒有修圖。
- 講者、頻道與期刊沒有參與製作，也沒有背書。
- 這個資料夾裡的筆記與翻譯是上述 CC BY 作品的改作，請依 CC BY 標示原作者；
  程式碼的授權見 repo 根目錄的 `LICENSE`。

## 做法

測試機：Windows 11、NVIDIA RTX 3070 Ti 8 GB、Python 3.12，沒有 `config.yaml`（也就是全部用預設值）。
沒有裝 Surya，所以 OCR 走 RapidOCR。

```bash
python scripts/transcribe_video.py talk.mp4 --output-dir out --model large-v3 --lang en --word-timestamps
python scripts/extract_slides.py talk.mp4 --output-dir out --interval 15
python scripts/quick_ocr.py out
python scripts/dedup_semantic.py out
python scripts/ocr_surya.py out
python scripts/vlm_signals.py out
python scripts/ground_slides.py out
python scripts/flag_asr_suspects.py --dir out
python scripts/captions.py prepare out
# … 這裡由 AI 寫 plan.json、L3/、cues_zh.json、cue_fixes.json、frames.json（都在 src/<頁面>/）…
python tools/build_showcase.py --work <各 out 的上層資料夾> --videos <影片資料夾>
```

各階段實際花的時間（秒；同一台機器上還有其他工作在跑，所以只能當作量級）：

| 階段 | 肩部 25:50 | 正中神經 7:57 | 快速流程 6:37 |
|---|---:|---:|---:|
| 轉錄（GPU，含載入模型） | 224 | 82 | 169 |
| 抽畫面 | 59 | 81 | 59 |
| 快速 OCR | 61 | 49 | 46 |
| 去重 | 3 | 3 | 17 |
| OCR（RapidOCR） | 51 | 57 | 54 |
| 看圖模型（minicpm-v:8b） | 52 | 40 | 33 |
| 對齊與可疑字 | 1 | 2 | 1 |

寫筆記、翻譯、選圖和查核是另外的時間，沒有計時，所以不寫。

## 誰做了什麼

- **程式**：轉錄、抽畫面、切字幕、擷取指定秒數的畫面、組網頁。
- **AI（Claude）**：分段、整理稿、字幕翻譯、選圖與圖說，再由沒有參與寫作的 AI 逐條對回原影片。
- **辨識更正**：逐字列在各頁的 `src/<頁面>/cue_fixes.json`，每一筆都有原字、改成什麼、理由；辨識器在片尾音樂裡編出來的一句也從這裡刪掉。原始逐字稿不動。
- **講者口誤**：原文照留，字幕用〔應為…〕標出，整理稿另有說明。
- 沒有在產生後手改網頁；要改就改 `src/` 或工具，再重建。

## 部署

`.github/workflows/pages.yml` 會把 `site/` 原樣發佈。第一次要先到 repo 的
Settings → Pages，把 Source 選成「GitHub Actions」。

自訂網域 `lecture.drpwchen.com`：先在 Settings → Pages 的 Custom domain 填入並儲存，再到 DNS 加一筆
CNAME，`lecture` 指到 `drpwchen.github.io`（後面不接 repo 名稱）。憑證好了之後勾 Enforce HTTPS。
`site/` 裡不放 `CNAME` 檔：用 Actions 發佈時 GitHub 會忽略它，網域只看 Settings
（[GitHub 文件](https://docs.github.com/en/pages/configuring-a-custom-domain-for-your-github-pages-site/managing-a-custom-domain-for-your-github-pages-site)）。
換網址時，`showcase.json` 的 `site_url` 要一起改並重建，因為 LINE 與 Facebook 的預覽圖需要完整網址。

### 每次發佈前

1. 檢視頁改版時（`scripts/export_web.py` 或 `scripts/layout2/` 有改），示範頁要一起重做：用上面的
   `tools/build_showcase.py` 重建三份筆記和首頁，和程式放在同一次發佈。
2. 跑 `python -m pytest -q tests` 和 `python tools/scan_release.py`。
3. 用手機寬度和桌機寬度各看一次首頁和一份筆記頁。
