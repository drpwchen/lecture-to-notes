# lecture-to-notes

[![CI](https://github.com/drpwchen/lecture-to-notes/actions/workflows/secret-scan.yml/badge.svg)](https://github.com/drpwchen/lecture-to-notes/actions/workflows/secret-scan.yml)

[English](README.md) · **繁體中文**

把演講錄影、錄音、講義變成點得回影片的筆記。**先看你是哪一種人：**

| 你的情況 | 走這條 |
|---|---|
| 有 Windows 或 Mac 電腦，也有付費的 Claude（Pro 以上） | [照步驟安裝](#第一次使用沒寫過程式也可以)。沒寫過程式也可以，約 30 分鐘 |
| 只有手機或平板，**或** AI 都用免費帳號，**或**電腦不能裝東西 | [免安裝的做法](#免安裝用-gemini-notebook-或-gemini)。這個工具不能裝在手機和平板上 |
| 有 ChatGPT 或 Gemini 訂閱，沒有付費的 Claude | 先走[免安裝的做法](#免安裝用-gemini-notebook-或-gemini)。安裝步驟只用 Claude Code 走完過；ChatGPT 的 Codex 試過一次，沒能啟動；Google 的 Antigravity 沒測過 |
| 錄音或投影片裡有病人資料 | 兩條都不要用，內容會送到外面的 AI 公司 |

![lecture-to-notes — 把影片、錄音、投影片、照片變成結構化、可回溯的筆記](docs/assets/hero.zh.png)

把演講／研討會錄影變成有投影片、可回溯的結構化筆記，並輸出招牌的
**同步 HTML 檢視頁**：影片、逐字稿、總整理在同一頁呈現——影片播到哪，
對應筆記自動高亮捲動；點筆記上的 `(Vn MM:SS)` 時間戳，影片直接跳到那一刻。

預設情況下，重的階段全部在本機跑：Whisper 轉錄、抽幀、OCR、本地視覺模型判讀投影片語意。
LLM 只在最後一步負責寫，而且只能根據前面產生的證據寫。
例外全部列在[什麼會離開你的電腦](#什麼會離開你的電腦)。

設計目標不是「摘要一支影片」，而是**可回溯**：筆記裡每一句話都應該能指回逐字稿
的某個時間點，以及當下螢幕上的那張投影片。這裡大部分的機制都是為了讓這條連結
「可信」而不只是「看起來合理」。

## 成果展示

**<https://lecture.drpwchen.com/>**：三支開放授權的超音波教學影片，用這個工具整理成中文筆記。
點一條筆記或一張截圖，影片就跳到那一秒；英文講解附中文字幕，中英文都搜得到。

[![成果展示：肩部超音波、正中神經、肩痛五步快速掃描](docs/assets/showcase.jpg)](https://lecture.drpwchen.com/)

怎麼做的、花多久、改了哪些字，都在 [`showcase/`](showcase/README.md)。

## 第一次使用（沒寫過程式也可以）

照順序做，大約 30 分鐘，大部分在等下載。不能安裝的人直接看[免安裝的做法](#免安裝用-gemini-notebook-或-gemini)。

**開始前先知道**

| | |
|---|---|
| 需要什麼電腦 | Windows 10／11 或 Mac。**ARM 版 Windows（多數 Snapdragon 筆電）目前裝不起來**，有個必要套件沒有 ARM 版。查法：設定 → 系統 → 關於，「系統類型」寫 ARM 就是 |
| 要下載多少 | 程式與套件約 1 GB，加上語音模型 0.5 GB（有 NVIDIA 顯示卡的電腦是 3.1 GB）。硬碟留 5 GB。都只下載一次 |
| 要花多少錢 | 工具免費。寫筆記要用 AI，這裡用 [Claude Code](https://claude.com/claude-code)，需要付費的 Claude 方案（Pro 以上）。這份步驟不能用 Claude 免費帳號或 ChatGPT 訂閱來做 |
| 一小時的課要等多久 | 有 NVIDIA 顯示卡：幾分鐘到十幾分鐘。沒有（多數筆電、所有 Mac）：約 30 到 90 分鐘；用 Groq 會快很多，但[有額度](#中文課電腦沒有-nvidia-顯示卡)。寫筆記另計 |
| 什麼會離開電腦 | 錄音和影片留在你的電腦，除非你自己選 Groq（[見這裡](#中文課電腦沒有-nvidia-顯示卡)）。寫筆記時，**逐字稿和投影片會送給 Claude**。所以有病人資料的錄音不要用 |

### 步驟 1　裝五個程式

用 Mac 的人點開下面 Mac 那一段（照各家官方文件寫，只有自動測試，沒有在真人的 Mac 上從頭走過）。

Python、Git、FFmpeg、Pandoc，加上 Claude Code。已經裝過的那一行可以跳過，但 Python 一定要有 3.12 版。

<details open><summary><b>Windows</b></summary>

按「開始」，輸入 `PowerShell`，打開它。一行一行貼上，每行按 Enter，等它跑完再貼下一行。
問你同不同意條款，按 `Y` 再按 Enter；跳出「是否允許變更」的視窗，按「是」。

```powershell
winget install Python.Python.3.12
winget install Git.Git
winget install Gyan.FFmpeg
winget install JohnMacFarlane.Pandoc
irm https://claude.ai/install.ps1 | iex
```

最後一行是 Claude Code，下載時畫面不會動。裝完它會用英文提醒 `is not in your PATH`：電腦還不知道去哪裡找 `claude`。
把下面兩行一起貼上，按 Enter，沒有出現任何字就是成功：

```powershell
$currentPath = [Environment]::GetEnvironmentVariable('PATH', 'User')
[Environment]::SetEnvironmentVariable('PATH', ("$currentPath;$env:USERPROFILE\.local\bin" -replace ';+', ';').TrimStart(';'), 'User')
```

做完**把視窗關掉，重開一個 PowerShell**，不然它找不到剛裝好的程式。輸入 `claude --version`，看到版本號就可以往下。
</details>

<details><summary><b>Mac，Apple 晶片</b>（M1 以後，macOS 15 以上）</summary>

不確定是哪一種：左上角蘋果選單 → 「關於這台 Mac」。寫 M 開頭，而且 macOS 是 15 以上，照這段；寫 Intel，或 macOS 14 以前，看下一段。

按 Command＋空白鍵，輸入「終端機」，打開它。一行一行貼，每行等它跑完。先輸入 `brew --version`：沒有出現版本號，就是還沒裝 Homebrew，貼這一行。它會問電腦密碼（打字時畫面不會動，是正常的），再按 Return 繼續：

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

裝完往上找 `Next steps`，把它下面 `echo`、`eval` 開頭的那幾行也貼上。然後一行一行貼：

```bash
brew install python@3.12 git ffmpeg pandoc
curl -fsSL https://claude.ai/install.sh | bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
```

第二行裝 Claude Code，第三行讓電腦找得到它。做完**關掉終端機，重開一個**，輸入 `claude --version`，看到版本號就可以往下。
</details>

<details><summary><b>Mac，Intel</b>（或 macOS 14 以前的 Mac）</summary>

Homebrew 從 2026 年 9 月起不再提供 Intel 的現成套件，照上一段裝會變成在你的電腦上編譯，要好幾個小時。改用 MacPorts：

1. 打開「終端機」，執行 `xcode-select --install`，在跳出的視窗按「安裝」，等它裝完。Git 也在裡面。
2. 到 <https://www.macports.org/install.php> 下載符合你 macOS 版本的 `.pkg`，點兩下安裝。
3. 關掉終端機，重開一個，一行一行貼（會問你的電腦密碼，輸入時不會顯示）：

```bash
sudo port install python312 ffmpeg pandoc
curl -fsSL https://claude.ai/install.sh | bash
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc
```

第二行裝 Claude Code（要 macOS 13 以上），第三行讓電腦找得到它。再**關掉終端機，重開一個**，輸入 `claude --version`，看到版本號就可以往下。
</details>

### 步驟 2　下載這個工具

在剛才重開的視窗，一行一行貼：

<details open><summary><b>Windows</b></summary>

```powershell
cd ~
git clone https://github.com/drpwchen/lecture-to-notes
cd lecture-to-notes
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt -r requirements-optional.txt
.venv\Scripts\python scripts/check_setup.py
```
</details>

<details><summary><b>Mac</b></summary>

```bash
cd ~
git clone https://github.com/drpwchen/lecture-to-notes
cd lecture-to-notes
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-optional.txt
.venv/bin/python scripts/check_setup.py
```
</details>

安裝套件那行要等幾分鐘。最後一行會檢查電腦：看到「可以開始了」就成功；有 `[!!]` 就照它寫的指令做，再檢查一次。
（最後若出現 `new release of pip` 的提示，不用理它。）

現在你的使用者資料夾裡多了一個 `lecture-to-notes`，這就是「工具資料夾」。
**之後每次重開視窗，都要先輸入 `cd ~/lecture-to-notes` 回到這裡**，再做別的事。

### 步驟 3　先用附的影片練習一次

`examples/first-run/` 裡有一支 91 秒的英文超音波教學。在同一個視窗輸入這兩行，打開 Claude Code：

```text
cd ~/lecture-to-notes
claude
```

第一次會打開瀏覽器，用你付費的 Claude 帳號登入；回到視窗後問你信不信任這個資料夾，選 Yes。
看到可以打字的輸入框，把下面整段貼進去，按 Enter：

```text
請讀 SKILL.md，把 examples/first-run 裡的課程整理成筆記網頁。講者說英文，這是工具附的公開教學影片。筆記用繁體中文。先跑 scripts/check_setup.py 和 scripts/route_inputs.py，照印出來的順序做，不用存進筆記軟體（vault）。做完核對一遍筆記和投影片，再告訴我網頁檔在哪裡。
```

它執行指令前會用英文問你，看過之後選 Yes。第一次會下載 0.5 GB 的語音模型。

成品是 `影片筆記整合.html`。打開放它的資料夾，點兩下，點任何一條筆記，影片會跳到那一秒：

- **Windows**：打開檔案總管，在上方的網址列貼上 `%USERPROFILE%\lecture-to-notes\examples\first-run\_lecture`，按 Enter。
- **Mac**：在 Finder 按 Shift＋Command＋G，貼上 `~/lecture-to-notes/examples/first-run/_lecture`，按 Return。

### 步驟 4　換成你自己的課

中文課，電腦又沒有 NVIDIA 顯示卡：先看[下一段](#中文課電腦沒有-nvidia-顯示卡)再開始。

1. 在桌面開一個新資料夾，例如「我的課」，把同一堂課的檔案都放進去：影片、錄音、講義 PDF、投影片照片都可以。PowerPoint 要先另存成 PDF。
2. 複製這個資料夾的完整位置。
   - **Windows 11**：對資料夾按右鍵 →「複製路徑」（英文是 Copy as path）。**Windows 10**：按住 Shift 再按右鍵，才會出現這一項。
   - **Mac**：對資料夾按右鍵，按住 Option 鍵，選「拷貝⋯⋯作為路徑名稱」。
3. 把下面這段貼到記事本（Mac 是「文字編輯」），三個【】連括號一起換成你的內容：

```text
請讀 SKILL.md，把這個資料夾裡的課程整理成筆記網頁：【貼上資料夾的完整位置】。講者說【中文、英文或中英夾雜，選一個】。病人資料：【自己確認過，才填「我確認過，沒有病人資料」】。錄音留在這台電腦轉錄，不要上傳。筆記用繁體中文。先跑 scripts/check_setup.py 和 scripts/route_inputs.py，照印出來的順序做，不用存進筆記軟體（vault）。做完核對一遍筆記和投影片，再告訴我網頁檔在哪裡。
```

4. 打開 PowerShell（Mac 是終端機），輸入 `cd ~/lecture-to-notes`，再輸入 `claude`，把填好的整段貼進去。用 Groq 的人，輸入 `claude` 之前要先輸入金鑰。Claude Code 還開著的話，直接貼就好。

- **語言選錯，逐字稿會整份不能用。**
- **病人資料那一格只有你能填。** 錄音、畫面、投影片都要確認：姓名、病歷號、臉、可以認出是誰的病例。有，或不確定，就不要用這個工具。

（選做）想先看它打算做什麼，或想自己一步一步跑，在工具資料夾輸入：

```powershell
.venv\Scripts\python scripts/route_inputs.py "你的資料夾"
```

（Mac 把開頭換成 `.venv/bin/python`。）它只印出計畫和指令，不會執行。轉錄到整理投影片可以自己跑，寫筆記那兩步要 AI。

### 中文課、電腦沒有 NVIDIA 顯示卡

不知道有沒有：Windows 打開工作管理員 →「效能」，左邊的 GPU 名稱有 NVIDIA 才算有。Mac 都沒有。

這種電腦預設用小的語音模型，英文夠用，**中文錯字會很多**。兩個選擇：

- **自己確認過沒有病人資料**：用 Groq（免費），錄音會上傳到 Groq，又快又準。
  1. 到 <https://console.groq.com/keys> 申請金鑰（`gsk_` 開頭的一串字）。
  2. 還在 Claude Code 裡的話，先輸入 `/exit` 離開。
  3. 在 PowerShell 輸入 `$env:GROQ_API_KEY = "你的金鑰"`（Mac：`export GROQ_API_KEY="你的金鑰"`），再於同一個視窗輸入 `claude`。金鑰不要貼進 AI 對話。
  4. 貼步驟 4 那段話時，把「錄音留在這台電腦轉錄，不要上傳」換成「錄音可以上傳到 Groq 轉錄，route_inputs.py 加 --asr groq」。想確認金鑰有沒有生效，跑 `check_setup.py`（[卡住時](#卡住時)最後一列有寫法），會看到「已設定 Groq 金鑰」。
  - 金鑰只在這個視窗有效，**關掉視窗就要重新輸入**。存在別的程式、檔案或密碼保險箱裡的金鑰，這個工具讀不到，也要這樣再輸入一次。
  - **有金鑰不會自動上傳。** 要加 `--asr groq` 才會；你自己在視窗裡跑 `route_inputs.py` 時，它會先說錄音傳到哪、多大，再問你一次，直接按 Enter 就是不傳。以前把 `GROQ_API_KEY` 存成環境變數的電腦（用過 `setx`，或寫進 Mac 的 `~/.zshrc`）也一樣。
  - 官方列的基本額度是[每小時 30 分鐘錄音、每天 2 小時](https://console.groq.com/docs/rate-limits)（2026-12-25 查），你的帳號以[額度頁](https://console.groq.com/settings/limits)為準。超過時它會先等，等太久會停下，過一陣子再請 Claude 接著做。
- **錄音要留在電腦裡**：貼步驟 4 那段話時，最後加一句「轉錄用 --model medium」。多下載 1.5 GB，慢約三倍，比小模型準，仍要自己核對。

### 卡住時

| 看到什麼 | 怎麼辦 |
|---|---|
| `winget`、`git`、`py`、`ffmpeg`、`brew`、`port` 找不到（`not recognized`、`command not found`） | 關掉視窗重開一個。還是不行就重跑步驟 1 那一行 |
| `claude` 找不到 | 重做步驟 1 裡有 `PATH` 的那幾行（Windows 兩行、Mac 一行），關掉視窗重開，`cd ~/lecture-to-notes` 再輸入 `claude`。還是不行，重跑安裝 Claude Code 那一行 |
| 找不到 `SKILL.md`、`scripts/…` 或 `.venv` | 視窗不在工具資料夾。輸入 `cd ~/lecture-to-notes` 再試 |
| `No matching distribution found for rapidocr-onnxruntime` | Python 不是 3.12。刪掉 `.venv` 資料夾，從步驟 2 有 `venv` 的那一行重做，開頭要用 `py -3.12`（Mac 是 `python3.12`） |
| `Failed building wheel for pyclipper`、`Microsoft Visual C++ 14.0 or greater is required` | 多半是 ARM 版 Windows，目前裝不起來，改走[免安裝的做法](#免安裝用-gemini-notebook-或-gemini) |
| `video=0/1 clips`、`moved in` | 正常訊息，你的原始影片沒有被動到 |
| `找不到套件`、`No module named …` | 指令開頭要用 `.venv\Scripts\python`（Mac：`.venv/bin/python`） |
| 模型下載失敗 | 醫院網路常會擋，改用手機熱點再跑一次，會接著下載 |
| 看起來停住了 | 轉錄時每 20 秒左右會印一次進度。沒有顯示卡時，一小時的課要跑一小時上下 |
| 其他 | 在工具資料夾輸入 `.venv\Scripts\python scripts/check_setup.py`（Mac：`.venv/bin/python scripts/check_setup.py`），把畫面整段貼給 Claude，請它幫你修 |

### 免安裝：用 Gemini Notebook 或 Gemini

不用這個工具，用 Google 的網頁做。做得出筆記，做不出能點回影片的同步網頁。檔案會上傳到 Google，**有病人資料就不要用**。
請用個人的 Google 帳號，學校或醫院的帳號可能被管理員關掉這些功能。
我們只用電腦和付費的 Google 帳號試過，**手機和免費帳號沒有實測**；Google 的說明寫免費帳號也能用。

| 手上有什麼 | 用什麼 | 要注意 |
|---|---|---|
| YouTube 公開影片，或講義 PDF | [Gemini Notebook](https://notebook.google.com)（以前叫 NotebookLM）：新增筆記本，貼上網址或上傳檔案，再貼第一段話 | 它讀的是 YouTube 字幕，不看畫面 |
| 自己的錄音，10 分鐘以內 | [Gemini](https://gemini.google.com)：上傳錄音（我們試的是 MP3），再貼第二段話 | 免費版一次最多 10 分鐘錄音，付費版 3 小時 |
| 更長的錄音 | Gemini Notebook：新增筆記本，上傳錄音（MP3、M4A、WAV 都可以，一個檔最大 200 MB），再貼第一段話 | 筆記沒有時間點，只能點出處看它聽到的文字 |

iPhone「語音備忘錄」裡的錄音：點那則錄音 → 更多（⋯）→ 分享 →「儲存到檔案」，上傳時再從「檔案」裡選它（照 [Apple 的說明](https://support.apple.com/zh-tw/guide/iphone/iph831c37815/ios)寫，沒有實測）。

第一段話，給 Gemini Notebook，貼在筆記本的對話框：

```text
用我放進來的來源，整理一份「【主題】」的繁體中文筆記：先一句話重點，再分段整理，每一條都附出處。來源沒講的就寫「沒有提到」。最後出三題考我，先不要給答案。
```

第二段話，給 Gemini：

```text
這是一段【幾分鐘】的【語言】【主題】錄音。請照順序整理成繁體中文步驟筆記，每一步寫：開始時間（分:秒）、做什麼、講者的原句。聽不清楚就寫「不確定」，不要猜。最後列出我該回錄音核對的三個地方。
```

**數字一定要自己核對。** 我們用意思相同、字句略有不同的話各試一次，都有錯：

- 一支 YouTube 影片，它把 3.5 到 4 寫成 3.4。那支影片的自動字幕是亂的，它照著讀。點筆記上的出處數字，就能看到它讀了什麼。
- 一段 91 秒的錄音，10 個步驟都對，但它說某一段是靜音，其實有人在講話。

額度是 2026-12-25 查 [Google](https://support.google.com/gemini/answer/14903178?hl=en) [官方頁](https://support.google.com/notebooklm/answer/16215270?hl=en)的。

## 什麼會離開你的電腦

| 內容 | 什麼時候 | 送到哪 | 預設 |
|---|---|---|---|
| 音訊；有給 `--initial-prompt`／`--initial-prompt-file` 的話，那段文字也會送 | 你選了 Groq：`route_inputs.py --asr groq`（或它問你時答 y）、`transcribe_video.py --engine groq`、`groq_asr.py` | Groq | 不送，設了金鑰也不送 |
| 音訊 | `gemini_asr.py`／`asr_gemini_primary.py` | Google | 不送 |
| 投影片圖片 | Stage D 加了 `--allow-remote-ollama`，而且 `OLLAMA_URL` 指到別台主機，或選了 ollama 代管的 `-cloud` 模型 | 那台主機／ollama | 不送：沒加這個選項就停下；用本機 ollama，或加 `--vlm-engine none` 不跑模型 |
| 投影片圖片和讀出來的文字 | 逐頁對投影片，你同意之後：agent 交給模型看 | 你的 agent 所用的 LLM | 不送：先在本機查病人資料、印出花費就停下 |
| 逐字稿、投影片文字、它打開來看的投影片圖 | Stage F 寫筆記 | 你的 agent 所用的 LLM | **會送**，除非那個 LLM 在本機 |

設 `LECTURE_LOCAL_ONLY=1`（或 `config.yaml` 的 `privacy.local_only: true`），前四項會在送出前停下。
它擋不了 Stage F：那是你的 agent，不是這裡的腳本。任何階段都不會自行從本機退回雲端。
安裝套件與下載模型會連網，但不會送出你的教材。

## 投影片逐頁對

投影片上的字是程式讀的（OCR，或 PDF 自帶的文字層），可能讀錯。這一步把每張投影片和讀出的字放在一起：便宜模型每張看一眼，只重抄有錯的那幾張。由你的 AI agent 幫你跑。

- **先在你的電腦上查病人資料**（投影片、講義、自己掃描的檔案一律查），只顯示頁碼和種類，不顯示內容。**一定會漏**（手寫、臉、沒有標題的名字、OCR 沒讀到的字），不是保證。
- **然後問你一次**，附預估花費。你同意之前，沒有任何一張交給模型；同意的只是投影片圖，不包括錄音。
- 不同意或沒有網路：其他步驟照常跑完，筆記和網頁上會寫沒有人對過原頁。
- **準不準：用 30 張演講投影片考過一次**（2026 年 12 月；Claude Haiku 看、Claude Sonnet 重抄）。**有錯的 48 張抓到 45 張（94%）**：辨識程式真的讀錯的 18 張抓到 15 張；在正確文字裡植入一個錯（數字、否定詞、方向、漏行、表格格子）的 30 張全抓到。**漏掉的 3 張都是字放錯位置**（兩欄交錯讀在一起，或旁邊螢幕的字插進句子），這一類不要指望它。文字沒錯的 30 張有 4 張被判要重抄。
- **重抄之後：** 345 題答案卷的錯題從 35 降到 16。16 題裡 5 題在漏掉的那 3 張；其餘 11 題是圖內標籤、頁尾和布條，重抄本來就不抄。有 2 張標為「仍有疑問」，筆記上會寫。
- **這次考試的限制：** 樣本小（一張約 2 個百分點）、只考一次，答案卷是 AI 看圖做的，不是人做的。這 30 張看和重抄照 API 牌價花 US$0.44，約是程式估價的 1.4 倍。

## 起心動念

從以前就覺得復健科的課程很難做筆記——特別是徒手治療、超音波影像這種，知識
藏在「動作」裡，要有影片才學得起來。所以很多復健科的課，現場都是滿滿的腳架，
大家錄回去打算配飯複習。但實際上，幾小時的影片根本不會回去看完。

有了 AI 之後，原本的思路是教它精準截圖，把影片塞回傳統「文字＋圖片」的筆記
形式。後來想通了：筆記不必拘泥於那個形狀。直接做成一個網頁，把影片跟逐字稿
對上，想看哪段就跳到哪段——畢竟真正想知道的，是動態下到底怎麼操作！於是變成
現在的形式：總整理拿來讀、逐字稿拿來驗證、影片永遠在一鍵之外。

## 熟悉命令列的人

想先用非機密的短講錄音或投影片 PDF 看一次對位筆記的實際輸出，再決定要不要配本機 Python、`ffmpeg` 與顯卡環境，可以先[在瀏覽器上傳錄音或投影片試跑 Lecture to Notes](https://socialistic.ai/zh-Hant/skill/lecture-to-notes-a85f6a?utm_source=github&utm_medium=readme&utm_campaign=20261209-audio-transcription&utm_content=hyperlink)（含臨床個資／機密內容或完整多小時課程，請直接跑下方的本機管線）。

```bash
python scripts/route_inputs.py /path/to/素材資料夾          # 只印計畫；--why 附上每一步的理由
```

它會照這台電腦決定怎麼跑：沒有可用的 NVIDIA 顯示卡就改用處理器、不跑看圖模型。設了 `GROQ_API_KEY` 也不會自動上傳：有人在鍵盤前就先問，沒有就留在本機，並印一行怎麼改用 Groq。
`--gpu`、`--no-gpu`、`--asr groq|cpu` 可以自己指定。設定檔不是必要的；要改預設值再 `cp config.example.yaml config.yaml`。
有顯示卡的話可以加裝 [ollama](https://ollama.com) 並 `ollama pull minicpm-v:8b`，讓本機模型先看過投影片。

給 agent／workflow 引擎用的話加 `--json`：每一步都附 argv 陣列（不經 shell 解析），
以及 `network`、`gpu`、`reads`／`writes`，和需要人先填的 `<LANG>` 這類
`placeholders`——填完才算 `runnable`。

照印出來的指令跑。轉錄一定要給 `--lang`，沒有預設值——語言猜錯的話 Whisper
會把有口音的英文幻覺成流暢的中文，而且要等你讀了逐字稿才會發現。

> 🧋 省了你時間的話，[請我喝杯飲料](https://drpwchen.com/support/)。

**相關工具：** [textbook-to-note](https://github.com/drpwchen/textbook-to-note)（同一套思路，對象是教科書）· [ask-your-library](https://github.com/drpwchen/ask-your-library)（搜尋做好的筆記）· [note-supplement](https://github.com/drpwchen/note-supplement)（把新素材補進既有筆記）

## 手上有什麼就帶什麼來

真實的課程從來不會只有一支乾淨的錄影：有的講題你錄了影、有的只錄到音、
有的只用手機拍了投影片，會後主辦單位又補發一份 PDF 講義。這條管線把資料夾
**原樣**吃進去：`route_inputs.py` 判斷每個檔案扮演什麼角色，對齊階段再把所有
來源接上**同一條時間軸**——就算某張投影片從頭到尾沒出現在影片畫面裡，
筆記引用到它的那一刻仍然指得回正確的時間點。

## 同步 HTML 檢視頁：影片、逐字稿、總整理同一頁

招牌輸出。`export_web.py` 為每門課產生**單一自包含 HTML 頁**，三樣東西雙向同步：

- **影片 → 筆記**：影片播放時，對應的筆記條目自動高亮並捲動到可見位置。
- **筆記 → 影片**：每條筆記都帶 `(Vn MM:SS)` 時間戳，點下去影片直接跳轉。
- **筆記與逐字稿兩個分頁**（「更多」裡可以改成一起看）——總整理層（策展過、
  按臨床流程排）和逐字稿層（逐字、按時間排）是同一條時間軸的兩章，
  由上而下讀、由下而上驗證，不用離開頁面。
- **一打開就知道從哪開始**：第一個按鈕是「從第 1 段開始看」，下次打開變成「繼續看」；
  每段結尾有「下一段」，按標題打開段落清單，也可以「只看截圖」快速複習。
- **離線可分享**：一個 `.html` 加一個素材資料夾（瀏覽器可播的影片、
  友善命名的投影片、markdown 副本）。不用架伺服器，把資料夾傳給
  對方，點兩下就能看。`--compress` 可產生較小的 H.264 分享包。
- **筆記內容一律當資料，不當網頁碼**：逐字稿、投影片 OCR、整理稿的文字都先過
  HTML 白名單（逐字稿裡講到 `<script>`，頁面上就顯示這幾個字）；內嵌的時間軸 JSON
  無法提前結束 `<script>`；Content-Security-Policy 只放行這頁唯一一段內嵌腳本
  （以雜湊值鎖定），而且不准任何網路連線。以一份惡意內容的測試課程在真實瀏覽器裡
  驗證（`tests/test_viewer_hostile.py`）。

實際輸出（[成果展示](#成果展示)的肩部超音波工作坊；影片：Dr Ankit Shah／Indian Radiologist，CC BY 4.0）：

![同步檢視——左邊影片與雙語字幕，右邊筆記與截圖，亮起的條目跟著影片走](docs/assets/viewer-sync.jpg)

| 課程首頁——一個開始按鈕，每段一張圖與一句話重點 | 手機——筆記全寬，播放鈕在拇指下 |
|---|---|
| ![課程首頁](docs/assets/viewer-home.jpg) | ![手機畫面](docs/assets/viewer-phone.jpg) |

- **外語影片有中文字幕**：`captions.py` 把逐字稿切成一句一句，翻譯後顯示在影片下方，
  逐字稿也變成中文與原文對照。
- **可以放上網**：`export_web.py --publish` 產生只有筆記和截圖的網頁，影片由原站
  （YouTube 或公開的影片網址）播放，頁面會標出作者與授權。
- **鍵盤與深色模式**：`/` 搜尋、空白鍵播放、`n`／`p` 跳到下一條或上一條筆記。

檢視頁的 UI 在 `scripts/layout2/`（`viewer.css`、`viewer.js`）；
`export_web.py` 只負責產生時間軸 manifest 和同步筆記 HTML——改 UI 是改資產檔，
不是改產生器。

## Markdown 輸出：放進你的筆記庫

HTML 檢視頁是閱讀介面；**markdown 才是儲存格式**，所有內容也會以純文字落地：

- `finalize_to_vault.py` 把完成的筆記連同引用的投影片圖，直接歸檔進
  Obsidian 式筆記庫（附件資料夾與收件匣位置都是可設定的 flag，
  任何放 markdown 的資料夾都行）。
- 檢視頁的素材資料夾裡有 `markdown/`，收錄每段逐字稿與總整理的副本，
  wikilink 都改寫好了——**整個資料夾直接當 Obsidian vault 打開**，
  跟網頁同一份內容，在你平常的筆記流程裡可讀可搜。

所以同一堂課有兩種耐放的形態：同步網頁拿來研讀、markdown 進知識庫。

## 讓演講可以被搜尋（選用）

預設關閉。不需要搜尋就跳過這一節，管線其他部分完全不受影響。

給人讀的筆記不適合直接拿去建檢索索引（一個長檔、frontmatter、callout、嵌入的投影片）。
`scripts/export_corpus.py` 把一門課完成的筆記轉成**演講語料資料夾**：一個主題一個純 Markdown 檔，
開頭是 H1 加一行 `Source:`。全部照規則轉，不呼叫模型、不需要 API key，同樣的筆記進去，
出來的位元組也一樣。

```bash
python scripts/export_corpus.py "<vault>/00Inbox/20250301_範例醫師_肩關節超音波入門.md" \
    --corpus-root ~/lecture-corpus --course-dir 20250301_範例醫師_肩關節超音波入門
```

```
~/lecture-corpus/
├── corpus.json        {"format": "t2n-corpus/1", "kind": "lecture"}
└── 20250301_範例醫師_肩關節超音波入門/
    ├── _meta.md       講者、錄影代號（c01、c02…）、筆記 → 條目對照、縮寫表
    ├── 01_二頭肌溝定位.md
    └── 02_….md
```

```markdown
# 二頭肌溝定位

Source: 2025-03-01 範例醫師《肩關節超音波入門》· 20250301_範例醫師_肩關節超音波入門 · c01

- 探頭短軸放在二頭肌溝上開始掃 [c01 03:21]
```

- `# 總整理` 底下每個 `##` 一個條目（太短的合併、太長的在 `###` 切開）；逐投影片筆記接在後面，
  總整理已經有的句子不重複。只要總整理就加 `--summary-only`。
- 時間碼轉成 `[cNN MM:SS]`，`cNN` 是 `_meta.md` 列出的錄影代號。筆記裡沒標時間的句子就不標，
  不會自己編。
- 同一門課的多份筆記（第一天、第二天、不同講者）一次給；每份的 `Source:` 保留自己的日期與講者。
- 同一門課重跑要加 `--replace`；`--dry-run` 只印計畫。

想讓每次跑完都自動輸出，就在 `config.yaml` 設 `rag.corpus_root`（或環境變數
`LECTURE_CORPUS_ROOT`）；兩個都沒設時，腳本印出「RAG export is off」、什麼都不寫。

**建索引不在這個 repo。** 資料夾格式是
[`t2n-corpus/1`](https://github.com/drpwchen/ask-your-library/blob/main/docs/corpus-format.md)，
[ask-your-library](https://github.com/drpwchen/ask-your-library)（舊名 vault-search）一行指令就能建索引：

```bash
python <ask-your-library>/server/corpus.py check ~/lecture-corpus
python <ask-your-library>/server/corpus.py add   ~/lecture-corpus
```

規則式轉換做不到的事：把內容重新歸成新的主題、在正文裡展開縮寫（縮寫表放在 `_meta.md`）、
把 ASR 殘留的簡體字轉繁體、補上筆記原本沒有的時間碼。講者與課名取自筆記的 frontmatter
與標題行；筆記沒有這些資訊時，用 `--speaker`／`--title`／`--date` 指定。

## 管線做了什麼

Stage A–E 是純 Python、零 LLM token：轉錄（faster-whisper）、抽幀＋感知去重、
OCR 兩階段（RapidOCR 快篩 → Surya 精讀）、本地 VLM 判讀投影片語意、
最後把投影片跟「講到它的那段話」綁定，產出 `slides_grounded.json`。
就算不跑最後的合成，你也已經拿到逐字稿、去重後的投影片集、和兩者的對應表。

素材入口是 `python scripts/route_inputs.py <素材資料夾>`——它判斷你手上有
什麼（影片／錄音／PDF／照片的任意組合）、印出該走哪條路線的完整指令、
列出需要人先回答的問題。它只規劃、不執行、不寫檔。

## 多來源對齊：拍攝時間是假設，交叉相關是證據

一場演講如果同時有主錄影、手機側錄和照片，需要一條共同時間軸。直覺做法是相信
每個檔案的拍攝時間戳——但手機時鐘會漂、有些檔案只剩 mtime、中途停過再開的錄影
會謊報自己的起點。

所以這裡把兩件事分開：`media_capture_index.py` 只產生「宣稱」（附 `reliable`
旗標，不可靠的來源不准拿來對齊），`xcorr_media_offsets.py` 用重疊音訊的逐字稿
交叉相關「量測」實際偏移。兩者差超過 5 秒就標 `"conflict": true` 交給人判斷，
絕不自動修正。這擋掉的是那種 44 分鐘錯位、但輸出看起來完全正常的災難。

## 環境需求

- Windows 11 實測（NVIDIA RTX 3070 Ti 8GB，以及關掉顯示卡只用處理器）。另有一套自動測試，在 Windows、macOS（Apple 晶片與 Intel）與 Linux 上安裝並跑練習影片，目前哪幾種通過請看[最新結果](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)。macOS 與 Linux 除此之外沒有其他測試，也還沒有人在實機上長期使用。
- Python 3.12（不要用 3.13 以上：OCR 套件 `rapidocr-onnxruntime` 不支援）、`ffmpeg` 與 `ffprobe` 必須在 PATH。
- **NVIDIA GPU（8GB 以上）是快速路徑，不是硬需求。**Windows 上還要 `pip install -r requirements-nvidia.txt`
  （CUDA 運算元件，約 600 MB），少了它會自動改用處理器並告訴你。沒有顯示卡的話：
  - **CPU fallback 內建**——轉錄自動降到 CPU int8，開跑前先誠實印出預估時間
    （用小模型，一小時的課約 30 到 90 分鐘）。OCR 快篩階段本來就對 CPU 友善。
  - **2–4 GB 的小顯卡等同沒有顯卡。**`large-v3` 級的模型要 ~4.5 GB；GPU 預檢會
    回報 `GPU_TOO_SMALL` 然後放行走 CPU 路徑。要跑得動請換小模型——
    `transcribe_video.py ... --device cpu --model small`（或 `medium`）——或改用
    下面的 `--engine groq`。這種機器請跳過 Stage D（`minicpm-v:8b`）與 Surya OCR；
    RapidOCR 本來就只用 CPU。
  - **轉錄外包給雲端 Whisper**——`scripts/groq_asr.py` 把壓縮後的音訊送
    Groq 的 `whisper-large-v3-turbo`（免費層可用；25 MB 上限自動分段），
    回傳格式與本機路徑完全相容。先讀它的 docstring：雲端版對中英混講的
    防崩潰參數全都沒有，而且音訊會離開你的電腦——機密錄音別走這條。
    `--engine groq` 的行為（不會在你不知道的情況下改走別條路）：
    - **沒設 `GROQ_API_KEY` 就直接停下**（exit 2），在上傳、解碼之前，並說明去哪拿金鑰；
      不會改用本機轉錄。
    - **Groq 呼叫失敗**（網路、額度、請求錯誤）一樣停下並講原因；要退回本機轉錄請明確加
      `--groq-fallback local`（沒有顯示卡會很慢）。
    - **結果先存檔、再檢查。**重複偵測器懷疑有崩潰時，逐字稿照 Groq 回傳的內容保留，
      可疑時段寫進 `transcript.collapses.json` 並印在畫面，請你自己聽那幾段；
      不會整份丟掉、也不會改在本機重跑。
  - **沒有 NVIDIA 顯卡、也沒有 ollama**（例如學員的筆電）是支援的設定，不需要任何金鑰。
    `python scripts/route_inputs.py <資料夾>` 會照順序印出整套指令，一路到 HTML 檢視頁：
    轉錄用 CPU 小模型（同意上傳錄音的話，加 `--asr groq` 改用 Groq）；投影片那一步用 `vlm_signals.py <out_dir> --vlm-engine none`——
    不跑任何看圖模型，每張投影片記錄為「未分析」（`skip_reason: vlm_not_run`），筆記只用投影片
    本身的 OCR／PDF 文字，圖表與示意圖不會有描述。計畫裡會寫明這個選項；自己跑又沒加的話，
    沒有 ollama 的機器會在 Stage D 停下並列出選項。錄音只涵蓋部分投影片時，建投影片用
    `build_slides_from_pdf.py <out_dir> --audio <錄音檔> --slides-covered 1-6`，其餘頁不會被塞假時間。
  - **轉錄外包給 Gemini**——`scripts/asr_gemini_primary.py` 以 Gemini 為主文字，
    本機 breeze25 只負責時間軸、兼當核對人名數字的第二來源（Gemini 是 LLM，會換人名、
    偶爾和投影片矛盾）。15 段課程片段 Gemini 命中 97–100 % 參考術語，最好的本機模型
    64–85 %（依類別）；遠場會場錄音 82 % 對 54–60 %。這些數字是用 Gemini 3.8 Flash 量的。兩條路線由 `gemini_asr.py --via` 決定：
    - `api`（預設）——用 `GEMINI_API_KEY` 打 REST API，費用記在那把 key。
    - `agy`——Antigravity CLI 的 headless 模式（僅限 Windows＋WSL Ubuntu），用登入那個 Google 帳號的額度。
      `agy` 已不提供 3.8 Flash，這條路線現在用 Gemini Neon (Medium)，準確度沒有量過。
      **先讀 `gemini_asr.py` 裡的服務條款說明。**依 Google AI Developers Forum
      （2026-10-16）轉述的官方 FAQ：consumer 方案（含 Pro）在第三方 coding agent 裡
      跑 headless `agy` 不受支援，即使是以本機子程序呼叫官方 binary 也一樣，可能被停權；
      直接寫的 script 與 CI 則被描述為可以。AI agent 啟動的 script 算不算「直接」
      沒有定論。請自行確認最新 FAQ；有疑慮就用 `api`。
    兩條路線音訊都會離開你的電腦——機密錄音別走。設 `LECTURE_LOCAL_ONLY=1`（或
    `config.yaml` 的 `privacy.local_only: true`），Groq 與 Gemini 路線會在上傳前就結束。
  - **逐字稿從別處來**——MLX Whisper、雲端 STT、創作者字幕、人工逐字稿：
    `scripts/import_transcript.py` 把 SRT、WebVTT 或 whisper 格式的 JSON 轉成管線的
    `transcript.json`（[規格](docs/transcript-contract.md)），Stage 0 直接跳過。
  - **Mac（Apple 晶片與 Intel）** 都用處理器跑（faster-whisper 不支援 Apple 的 GPU），
    也可以用上面的方式匯入 MLX Whisper 的輸出（未實測）。歡迎回報。
- 選配：ollama + `minicpm-v:8b`（Stage D）、獨立 venv 的 Surya（高品質 OCR）。
- 要產出 HTML 檢視頁或 PDF 就需要 `pandoc`；之前的階段不需要。
- 8GB 顯卡上 GPU 階段必須序列化：Whisper 和 VLM 不能同時跑，抽幀也不能和轉錄
  搶卡。轉錄直接用預設值（只給 `--lang`）：n=15 實測 `--beam-size 10` 召回率反而下降、
  時間 1.7 倍；加大 beam／batch 只用在防崩潰重跑。
- **費用：**照預設值，Stage 0–E 在本機跑，只花電費。最後寫筆記的 Stage F 會透過你自己的 agent 或 API 用到 LLM。雲端轉錄（Groq、Gemini）是選用，費用記在你的 key。

## 更新

GitHub 上有新版時，`route_inputs.py` 和 `transcribe_video.py` 跑完會多印一行提醒。檢查一天最多一次，只向 GitHub
查版本號，不送任何你的資料；`LTN_UPDATE_CHECK=0` 可以關掉。

要更新就對 Claude 說 **「幫我更新 lecture-to-notes」**。它該做的是：在這個資料夾 `git pull`，用 `.venv` 裡的 Python 重裝
`requirements.txt` 和 `requirements-optional.txt`，再讀 [`CHANGELOG.md`](CHANGELOG.md) 告訴你改了什麼。

## 限制

- 主要在 Windows 11 上使用；macOS 與 Linux 只有自動測試（[最新結果](https://github.com/drpwchen/lecture-to-notes/actions/workflows/tests.yml)）。
- 沒有顯示卡時用小模型，中文錯字明顯偏多（見[第一次使用](#中文課電腦沒有-nvidia-顯示卡)）。
- 只有錄音加 PDF 時，頁面的時間是用講到的字推算的，講者跳頁或沒唸到頁面上的字就會不準；有影片就把影片一起放進去。
- 8 GB 顯卡上 GPU 階段要一個一個跑（Whisper 與 VLM 不能同時）。
- 逐字稿不會被自動修正，只標記可疑字詞；人名與數字仍要人工核對。
- 雲端轉錄（Groq、Gemini）只適合非機密錄音：音訊會[離開你的電腦](#什麼會離開你的電腦)。
- 預設值仍看得出出身（中文 Zoom UI 字典、繁中筆記標題、偏醫學字表），這些是 config 不是 code。

## 要先知道的設計

- **逐字稿永不自動修正**。可疑詞只會被「標記」到 `asr_suspects.txt`，逐字稿本身
  一個 byte 都不動。兩版自動修正都做過、量測過、然後撤掉了
  （`reference/decisions.md`）。
- **VLM 不做 OCR**。Stage D 只問視覺模型語意訊號，文字一律來自 OCR 階段。
- **選配套件缺了要吵**。缺套件就關掉該功能並講清楚少了什麼，絕不偷偷換一個比較
  差的方法——「輸出變錯」比「輸出變少」貴太多，細節見 `docs/AUDIT_SUMMARY.md`。
- **每個產物都記得自己怎麼來的**。各階段把工具、引擎、模型、參數、有沒有連網、
  輸入的雜湊寫進產物旁的 `provenance.json`；`python scripts/provenance.py verify <dir>`
  會指出寫出後被改過、或輸入在那之後變了的檔案。
- **資料檔裡的名字不會變成路徑**。slug、`attachment_name`、嵌圖目標都來自 JSON 或
  LLM 寫的筆記，一律檢查是否留在你在指令列給的資料夾內（會追 symlink），越界就拒絕，
  不會偷偷改成別的名字。

## 這是 skill 還是一堆腳本？

兩者都是。目錄結構是 Claude Code skill（`SKILL.md` 是給 agent 讀的地圖，
`reference/` 是細節），丟進 `~/.claude/skills/` 就能讓 agent 全程驅動。

當成純 CLI 用的話，Stage 0–E 都能單獨跑，會給你逐字稿、去重後的投影片、OCR
文字、VLM 訊號，以及兩者的對應表——這是大部分的價值。但 **Stage F 合成是
prompt 驅動的規格（`reference/note-spec.md`），不是可執行腳本**，沒有
`synthesize.py`。不用 agent 的話，請把 `slides_grounded.json` 當交接點，自己接
想用的模型；規格說明產物要滿足什麼條件，`audit_note.py` 會機械化檢查。
不綁任何供應商的版本在 [`docs/stage-f-contract.md`](docs/stage-f-contract.md)：
輸入、輸出檔與欄位、之後由哪支腳本檢查什麼。

## 出身

這是從一套個人筆記管線（復健科演講）抽出來的，預設值還看得出來歷：dedup 的
UI 雜訊字典針對中文 Zoom、筆記模板用繁中標題、字表偏醫學。這些全都是 config
不是 code，見 `config.example.yaml` 與 `reference/note-spec.md`。

## 🌱 AI agent 新手起點

這套管線是我個人 AI 工作流的一部分。想從零開始學怎麼用 Claude Code 這類 AI
agent（不需要程式背景），可以從我的入門系列開始：

1. [從零開始：安裝、看懂 GitHub、跑起你的第一個工具](https://drpwchen.com/posts/getting-started/)
2. [怎麼跟 AI agent 講話：心法、元技能與規則檔](https://drpwchen.com/posts/talking-to-agents/)
3. [自動化流程不是設計出來的，是長出來的](https://drpwchen.com/posts/growing-your-workflow/)

這個工具本身的來龍去脈 →
[演講影片變成筆記：本機 GPU 轉錄 + 投影片對位](https://drpwchen.com/posts/lecture-to-notes/)

所有工具與文章的全貌 → [drpwchen.com/map](https://drpwchen.com/map/)

授權 MIT — 見 [LICENSE](LICENSE)。

## Support 支持

覺得這個工具有幫助嗎？歡迎[請我喝飲料](https://drpwchen.com/support/) 🧋
If this tool helped you, you can [buy me a drink](https://drpwchen.com/en/support/).
