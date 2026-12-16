# 三國志Ⅱ（Steam `San2`）繁中化調查

只讀分析，沒有修改 `original/San2` 的任何檔案。位址是 San2.exe 載入後的虛擬位址（ImageBase 0x400000）。
程式碼位址取自解密後的副本；解密副本、解出的磁碟映像和分析腳本都放在 scratch，沒有進 repo。

## 結論

- **San2.exe 是 KOEI 自製的 PC-9801 模擬器**，遊戲本體是原版 PC-98「三国志Ⅱ ver 2.01 rel 3」（1990）。
  三張 2HD 軟碟的 D88 映像壓縮加密後放在 PE 資源 `BIN/FD`，exe 裡沒有任何遊戲文字。San1.exe 也是同一個
  模擬器（同樣有 `BIN/CFG`、`BIN/FD`），兩代的工具可以共用。
- 遊戲文字全在軟碟 A 的 `MAIN.EXE`（16 位元 MZ）資料段：約 1,200 段、約 9,500 個全形字，是三國志Ⅴ的 7%。
  另有 6 個劇本檔和 TAIKI.DAT 的武將名（約 250 種）、OPEN.EXE 9 行。沒有 LS11，沒有 MESSAGE 格式。
- **畫字只有一條路徑**：模擬器啟動時用 `CreateFontA("ＭＳ ゴシック")` 加 TextOutA，把 JIS 第 0x21–0x7F 列
  每列 94 字一次畫進 DIB，做成一份假的 PC-98 漢字 ROM。PC-98 程式之後只拿 JIS 碼查這份 ROM。
  掛 CreateFontA、TextOutA，依字碼表把每一格換成細明體的繁中字，就能涵蓋所有遊戲內文字。
- 可以用代理 `winmm.dll`（遊戲匯入 21 個 MIDI 函式），exe 不動。改過的磁碟映像由 DLL 攔
  `FindResourceA/SizeofResource/LoadResource/LockResource` 從子資料夾供應，取代「攔檔案開啟」。
- 自訂碼可以用 ROM 裡模擬器留白的列，約 466 個，不夠時再加 NEC 選定 IBM 擴充列，最多約 840 個。
- 主要新工作是解包和重包磁碟映像（解密、LZSS、CRC、D88、FAT12），以及 16 位元資料段的字串原地改寫。

## 1. 檔案清單

| 檔案 | 大小 | 內容 | 有沒有文字 |
|---|---|---|---|
| San2.exe | 2,207,304 | PC-98 模擬器，PE32，MSVC，時間戳 2003-10，SteamStub（`.bind`） | 模擬器 UI 約 40 個；遊戲文字在內嵌映像裡 |
| San2_Launcher.exe | 1,973,832 | 啟動器，MFC，SteamStub | 101 個資源，90 個和三國志Ⅴ、Ⅵ啟動器逐位元組相同 |
| San2.pdf | 27 MB | 日文說明書 | 有 |
| Readme.txt | | Shift-JIS 說明 | 有 |
| installscript.vdf | | 登錄 `HKCU\Software\KoeiTecmo\35th\San2`，相容層 `VISTARTM` | 無 |

### San2.exe 的資源

| 資源 | 大小 | 內容 |
|---|---|---|
| `BIN/CFG` | 64 | 設定：標題「三國志 II」（`8E4F 9AA0 8E75 2049 49`）、記憶體大小、磁碟機數等，解開 158 bytes |
| `BIN/FD` | 1,548,560 | 三張軟碟，解開 3,845,904 bytes |
| MENU 102 | | 「画面モード(&S)」「設定(&C)」「終了(&X)」 |
| DIALOG 103 | | 設定對話框：サウンド、音質、低、高、テンキーの割り当て、リセット、OK、キャンセル等約 14 個字串，字型 `ＭＳ Ｐゴシック` |
| BITMAP 1–4、ICON、VERSION | | 無文字 |

`BIN` 資源的格式（載入程式 0x413070）：`u32 1, u32 解開長度, u32 CRC, u8 金鑰位元組`，後面是資料。

1. 種子：`seed = ~(0xFF ^ 金鑰字串各位元組 XOR ^ 金鑰位元組)`。CFG 沒有金鑰字串；FD 的金鑰字串是 CFG 裡的
   標題「三國志 II」（0x4131A9 複製到 0x448150）。CFG 的種子是 50，FD 的是 91。
2. 0x42E4B0 解密三層：LCG（`s = (s<<12 + 0x24D69) mod 0xAE529`）串流 XOR、依前一位元組循環左移、
   和前一位元組 XOR。
3. 0x42E1C0 標準 LZSS（4 KB 環、起點 0xFEE、長度 +3）。
4. 0x42E390 檢查 CRC-32（MSB-first，多項式 0x04C11DB7，即 BZIP2 版），解開後與表頭相符。

重包是上面的反向，演算法都已確認，自己能寫出 exe 會接受的 `BIN/FD`。

### 內嵌的磁碟映像

`BIN/FD` 解開後是三個串接的 D88（各 1,281,968 bytes，2HD，77×2×8 個 1024 bytes 磁區），檔案系統是
FAT12（PC-98 格式：保留 1、FAT 2×2、根目錄 192 筆、資料從磁區 11 起、每叢集 1 磁區）。

| 磁碟 | 防寫 | 檔案 |
|---|---|---|
| A | 是 | DOS.SYS（KOEI Disk Operating System 4.00）、**MAIN.EXE 275,365**、OPEN.EXE 26,817、END.EXE 23,027、HEXDATA.DAT、MAPDATA.DAT、GRPDATA.DAT 32,339、**TAIKI.DAT 19,326**、**FONT.DAT 3,744**、KOEI.COM、FMDRV.COM、SHELL.SYS、VERSION |
| B | 是 | PACKDATA.DAT 172,780、KAODATA1–3.DAT（頭像）、**SNDATA1–6.CIM 各 13,231**、OPENNING.DAT 172,387、ENDING.DAT 190,927 |
| D | 否 | SANGOKU2.SAV 305,990（存檔，預先配置） |

VERSION 的內容是「ＰＣ－９８０１版『三国志Ⅱ』ver 2.01 rel 3 D type」。

### 匯入、代理 DLL、DRM

- 匯入：COMCTL32（1 個函式）、**WINMM（21 個，全是 MIDI 和 joy）**、**DDRAW（DirectDrawCreate）**、
  **DSOUND（序號 1）**、KERNEL32（72）、USER32（53）、GDI32（12）、SHELL32（3）。
- 不是 KnownDLL 的有 WINMM、DDRAW、DSOUND。建議沿用 `winmm.dll`：三國志Ⅴ、Ⅵ已經驗證過，
  `src/dll/gen_forwards.py` 能轉發 21 個 MIDI 函式。ddraw 和 dsound 留作備案。COMCTL32 走 side-by-side，不要用。
- GDI 畫字只有 TextOutA（1 處）和 CreateFontA（1 處）。USER32 有 DrawTextA 3 處（設定對話框的
  owner-draw）、MessageBoxA 4 處、AppendMenuA、InsertMenuA、CreateDialogParamA、WINNLSEnableIME。
- 啟動器匯入 `WINSPOOL.DRV`，和三國志Ⅴ、Ⅵ一樣，`src/launcher` 的代理可以直接用。
- SteamStub 3.1：兩個 exe 的 `.text` 熵都是 8.0，標頭在進入點前 0xF0，簽章 0xC0DEC0DF，flags 0，
  `.text` 用 AES-256-CBC 加密。原進入點 San2.exe 是 RVA 0x31C49（`push 0x60; push 0x43C310; call __SEH_prolog`，
  MSVC CRT 的形狀），啟動器是 RVA 0x18D89。`.rdata`、`.data`、`.rsrc` 是明文。
  三國志Ⅴ的 unstub 腳本不用改就能解。
- installscript 把 San2.exe 設成 `VISTARTM` 相容層。shim 也會改 IAT，DLL 掛 IAT 的時機要在 spike 裡確認。

## 2. 文字在哪裡

| 來源 | 數量 | 備註 |
|---|---|---|
| MAIN.EXE 資料段（映像位移 0x34000–0x3D7A5，檔案位移再加 0x5C00） | 約 1,200 段，約 9,500 全形字，約 900 種字 | 所有對話、選單、報告 |
| MAIN.EXE 資料段 0x304D4–0x34000 | 約 100 筆 | 預設武將、州名（冀青幽……）、寶物（孟徳新書、青竜の剣、赤兎馬、的盧、華陀の医学書、玉璽） |
| SNDATA1–6.CIM | 每個劇本 150–214 筆武將（43 bytes），從 0x32 起 | 未壓縮 |
| TAIKI.DAT | 418 筆（46 bytes），從 0x25 起 | 未登場武將 |
| OPEN.EXE | 9 行，約 200 字 | 劉備、董卓、袁紹、孫堅、曹操的介紹，「ＫＯＥＩ ＰＲＥＳＥＮＴＳ」「歴史シミュレーションゲーム」 |
| END.EXE、DOS.SYS | 各 1 個錯誤訊息 | 結局只有圖 |
| 模擬器 exe | 約 12 個 Shift-JIS 字串和 MENU、DIALOG 約 17 個 | 見下 |
| 啟動器 | 和三國志Ⅴ只差 5 個字串（128、4001、10002、10003、57344）、BITMAP 200、圖示 | |

### MAIN.EXE 的字串格式

- 以 NUL 結尾的 Shift-JIS 字串，由 C 程式的資料段裡的近指標參照。同一段裡的子字串用 `01` 分隔（應該是
  選項清單），換行是 `0A`。
- 控制碼是 K-OS 主控台的 ESC 序列：`ESC C n` 顏色（194 次）、`ESC = r c` 游標位置（42 次，行列加 0x20）、
  `ESC W n`（14 次）、`ESC M n`（3 次）、`ESC B n`、`ESC R`。
- printf：`%s` 32 次、`%2d` 11 次、`%3d` 7 次、`%d` 6 次、`%l…` 5 次、`%-6s` 和 `%6s` 各 2 次、`%u` 1 次。
  另有自訂的 `%W`（年號或年份）。
- 沒有三國志Ⅴ、Ⅵ那種代入片段和 `02 ss aa` 欄位名稱；名字一律用 `%s` 帶入。
- 每行最寬 40 半形欄（20 個全形字），大多在 28 欄以內。PC-98 文字畫面是 80×25，視窗和換行都寫死在字串裡，
  程式不會自己排版。
- 字串不能搬家：16 位元程式用近指標參照，譯文必須原地放下，長度不能超過原文（含 NUL）。中文通常比日文短，
  多出來的位元組補 NUL 即可。

### 武將和劇本

- 武將紀錄（SNDATA 43 bytes，TAIKI 46 bytes）的姓名欄是 7 bytes，也就是最多 3 個全形字加 NUL，後面是
  半形片假名讀音（例：劉備 `97AB 94F5 00 00 00`、`ﾘｭｳﾋﾞ`）。原作已經把四字名縮短，例如「金環結」（金環三結）。
- 約 207 種不重複的名字。有 154 種和三國志Ⅵ的 `names_tc.tsv`、`proper_nouns.tsv`、`names_officers.tsv` 相符，
  約 25 種要新查：雷同、辛毘、董衡、陳群、呂覇、沙摩可、毋丘倹、諸葛謹、尚寵、朶思王、金環結、董荼奴、華陀等，
  另有州名和寶物名。注意原作的誤字，例如諸葛謹（諸葛瑾）、尚寵（向寵）、華陀（華佗）。
- 另有 134 筆名字用到外字（EB、EC 開頭），解開外字後才能比對。

### FONT.DAT 的外字

117 個 16×16 的 1bpp 點陣（每字 32 bytes，列優先、高位元在左），由遊戲寫進 PC-98 的使用者定義字
（JIS 0x7621 起，SJIS EB9F–EBFC、EC40–EC9E）。字形是 KOEI 的點陣，例如丕、傕。對照表要一字一字看圖建立。

### 模擬器 exe 的字串

- `.rdata`：`ＭＳ ゴシック`（0x43DAB8）、`ドライブ&%d`、`セーブ(ディスク#%d).DAT`、
  `DirectDrawを初期化できません…`、`内部エラーが発生しました…`、`エラー`、`ゲームを終了します`、
  `タイトルに戻ります`、`確認`、`設定.DAT`，以及 INI 鍵名（サウンド、再生周波数、テンキー0–9、表示位置X/Y、
  ドライブ1/2）。INI 鍵名不能翻，否則讀不到舊設定。
- 視窗標題和存檔資料夾名都來自 CFG 的標題「三國志 II」。

### 圖片裡的字

OPENNING.DAT、ENDING.DAT、GRPDATA.DAT、PACKDATA.DAT 的格式還沒解，靜態看不出有沒有字。片頭的標題
「三國志Ⅱ」和結局畫面最可能有字，要用實機截圖確認。KAODATA1–3 是頭像。

## 3. 文字怎麼畫到畫面上

| 位址 | 做什麼 |
|---|---|
| 0x419FB3 | 啟動時 `push "ＭＳ ゴシック"; call 0x41A7B0`，建立整份漢字 ROM（0x80000 bytes 的 1bpp 點陣） |
| 0x41A7B0 | 第 0 列是 ANK（0x20–0x7E、0xA1–0xDF，半形 8×16）；接著 edi 1–0x5F，每列呼叫 0x41A280 |
| 0x41A280 | 把 JIS 列號 r 的 94 格經 0x4109F0 轉成 SJIS 排成一個字串；未定義格填 `8140`（空白，表 0x41A3D8 和 0x446310）；0x419FE0、0x41A030 用 0x4463D8 的表做 JIS78/83 對調（鰺↔鯵 等 22 組，堯槇遙瑤） |
| 0x41A120 | 建 1bpp DIBSection；`CreateFontA(16, 8, 0,0, 400, 0,0,0, SHIFTJIS_CHARSET, 0,0, NONANTIALIASED_QUALITY, FIXED_PITCH, face)`（0x41A1D1）；`TextOutA(dc, 0, 0, 整列字串, strlen)`（0x41A220），複製點陣 |
| PC-98 端 | 遊戲把 SJIS 交給 K-OS 主控台，轉成 JIS 寫進文字 VRAM；模擬器顯示時查上面的 ROM。外字由遊戲寫進 CG RAM，蓋過 0x76、0x77 兩列 |

- **前導位元組**：DOS.SYS 0x1334 只認 81–9F、E0–EF；MAIN.EXE 0x229A 認 0x81–0xEF。F0 以後不能用。
- **字型**：只建立一次、只有一種大小。全形 16×16，半形 8×16，等寬，模擬器再放大到視窗。
- **ROM 裡的空列**（模擬器整列填空白）：

  | JIS 列 | SJIS | 個數 | 能不能用 |
  |---|---|---|---|
  | 0x74（第 5 格以後） | EAA3–EAFC | 約 90 | 可以 |
  | 0x75 | EB40–EB9E | 94 | 可以 |
  | 0x76–0x77 | EB9F–EC9E | 188 | 不行，外字 CG RAM |
  | 0x78 | EC9F–ECFC | 94 | 可以 |
  | 0x7D–0x7E | EF40–EFFC | 188 | 可以 |
  | 0x79–0x7C | ED40–EEFC | 376 | MS ゴシック 畫的 NEC 選定 IBM 擴充字；原文沒用到就能拿來用 |
  | 0x29–0x2F | 8540–889E | | 不要用：PC-98 文字 VRAM 把 0x29–0x2B 當半形 |

  安全的自訂碼約 **466 個**，加上 IBM 擴充列約 840 個。這和三國志Ⅴ的 840 個幾乎一樣，不夠的機率很低：
  譯文估計約 1,500 種字，JIS X 0208 沒有的通常只有一兩百個。
- **實際的自訂碼**（`pc98_text.rom_slots`）：遊戲畫字只走 MAIN.EXE `01B4:091C`（檔案 0x805C），JIS 碼小於
  0x4F60 經 `0000:0264` 從 ROM 讀（A1、A3 埠），其餘查 FONT.DAT 的 117 個外字，查不到畫 ☆；旗標 `DS:34A6`
  只有那裡讀、沒有地方寫，永遠是 0。所以自訂碼都在 0x4F60 以下，用的是遊戲不會顯示的格：
  - 第一水準裡 Big5 沒有的漢字（国、説、虚……）和平假名，譯文與注音選字最早的 527 個碼。
  - 注音選字另加 386 格：第 0x26–0x28 列（希臘字母、俄文字母、框線）整列，以及第 0x22–0x25 列和 0x4F 列
    （0x4F60 以下）JIS 沒定義的格。原版和中文版 A、B 碟、存檔碟的每個檔案裡，文字都沒用到這些格
    （命中的只有程式碼、圖片和字表的位元組）；程式碼裡 0x83xx、0x84xx 的常數都是字串位址。SJIS 轉 JIS
    （`01B4:074E`）只看前導位元組，NP2kai 從 font.bmp 讀 JIS 0x21–0x4F 列，0x22–0x28 和漢字一樣分左右兩半
    （0x29–0x2F 不是，不能用）；DLL 重畫 ROM 時每一格先查自訂碼表，不分列。
  - 片假名列 0x25 原版字串有用到，只用它沒定義的 8 格。
  - 每個碼一旦給了某個字就不再變（存檔裡的名字照碼顯示），建置只會增加碼；譯文要是用到注音選字的碼，建置直接失敗。
- **畫字的掛鉤**：TextOutA 收到的是整列 94 格的 SJIS 字串，DLL 依格位（列號加位置）查字碼表，改用
  `ExtTextOutW` 和細明體逐格畫、每格固定 16 px。cp932 有的字也一律改用細明體畫，字形才統一。
  不經過模擬器自己的 JIS78 對調，因為 DLL 依格位畫。外字列不用管，遊戲之後會用 FONT.DAT 蓋過去。
- **存檔路徑**：0x40F446 `SHGetSpecialFolderLocation(CSIDL_PERSONAL)`、0x40F456 `SHGetPathFromIDListA`，
  再接 `Koei`、`35th`、標題「三國志 II」，0x40F4F5、0x40F56E 經 ebp 呼叫 CreateDirectoryA。存檔是
  `セーブ(ディスク#%d).DAT`（整張 D 磁碟），設定是 `設定.DAT`，用 GetPrivateProfile*/WritePrivateProfileStringA
  讀寫。「國」`9A A0` 在 CP950 下不合法，和三國志Ⅵ是同一個問題，`docs/notes/save-path.md` 的做法照用。
  新增的是 INI 的 A 函式（GetPrivateProfileStringA 1 處、GetPrivateProfileIntA 3 處、
  WritePrivateProfileStringA 1 處）。檔名和鍵名都是 Shift-JIS，要轉成 W 版。
  `codec_reserve` 配給路徑的碼（EB、EC、EF）和上面的自訂碼重疊；路徑不經過 ROM，所以改用 F0–F9 即可。
- **名字輸入**：新君主名用遊戲內的假名讀音加漢字候選選字（「カナで読みを入力して下さい」「漢字候補」）。
  候選字推測是依 JIS 第一水準的讀音順序取出，所以畫面上會顯示繁中字形。Windows IME 被 WINNLSEnableIME 關掉，
  不會有 Big5 輸入的問題。
  已改成注音選字（docs/adr/0003，tools/san2_zhuyin.py、src/pc98/san2_name.asm）：MAIN.EXE 0A47 段的
  命名程序（0704）和假名選字盤換成新程式，照標準注音鍵盤打讀音、打聲調後從 A 碟新增的 ZHUYIN.DAT 列出
  候選字；接著問的假名讀音（0062）不再問，讀音欄清空。被換掉的程序裡的 MZ 重定位移除，新的遠呼叫補上。
- **其他 A 函式**：MessageBoxA 4 處（0x40EC67、0x40EF40、0x40F412、0x40F840）、CreateWindowExA 1 處（標題）、
  AppendMenuA、InsertMenuA（動態選單 `ドライブ&%d`）、CreateDialogParamA 1 處（設定對話框，Unicode 資源，
  可以在記憶體裡等長改寫，也可以掛 CreateDialogParamA 換範本）。

## 4. 沿用計畫

| 項目 | 沿用方式 |
|---|---|
| `src/dll/codec.c` | 直接用，換表檔；reserve 改用 F0–F9 |
| `src/dll5/san5cht.c` | 骨架照用：IAT 掛鉤、路徑轉換（CreateFileA、CreateDirectoryA、DeleteFileA、SHGetPathFromIDListA）、MessageBoxA、記錄 log。TextOutA 改成逐格畫整列，另加 INI 的 A 函式和資源掛鉤 |
| `src/dll/gen_forwards.py`、winmm.def | 重新產生 21 個 MIDI 函式的轉發 |
| `tools/codetable.py`、`codetable5.py` | 需要三國志Ⅱ版：自訂碼範圍（上表）、外字表（117 字）。三國志Ⅰ可以共用 |
| `tools/ls11.py`、`tools/msg.py`、`build_message.py`、`msg_batch.py`、`message_parts.tsv` | 用不到。改寫一個小工具抽出和原地寫回 MAIN.EXE 的字串（含 `01` 分段、ESC、printf 檢查和長度上限） |
| `tools/build_names.py` | 需要三國志Ⅱ版：43 和 46 bytes 的紀錄，姓名 7 bytes，讀音另外處理 |
| `tools/extract_exe_strings.py`、exe_tc.tsv 的做法 | 只用在模擬器的十幾個字串 |
| `src/launcher` | 幾乎直接用：補 5 個字串、BITMAP 200、標題 |
| 名字和用語 | `names_tc.tsv`、`proper_nouns.tsv`、`term_decisions.tsv`、`name_fixes.tsv` 照用；新名字約 25 個加州名和寶物名，要查證並註明出處 |
| 對話框、清單、rsrc 工具、BTNGRP | 用不到 |

**新的工具**（都是純 Python）：
1. `san2_bin.py`：`BIN` 資源的解包和重包（金鑰、三層加解密、LZSS、CRC-32/BZIP2）。重包時 LZSS 全用字面值也可以。
2. `d88.py`、`fat12.py`：拆開和組回三張軟碟。檔案大小不變，只要覆寫磁區。
3. `san2_strings.py`：MAIN.EXE 資料段的字串表（位移、原文、上限長度），寫回時檢查長度和控制碼。

**交付方式**：DLL 攔 `FindResourceA(hMod, "FD", "BIN")`，改從子資料夾的檔案（或 DLL 自己的資源）取出重包好的
`BIN/FD`，SizeofResource、LoadResource、LockResource 也一併轉到這份資料。exe 和 Steam 檔案都不動。
CFG 不要改，因為它的標題是 FD 的金鑰，也決定存檔資料夾名。

### 工作順序

1. **spike**：DLL 掛 CreateFontA 和 TextOutA，把 ROM 全部改成細明體，再把 EB40 一格換成一個繁中字；
   用最小的改動重包 `BIN/FD`（MAIN.EXE 裡一個字串改用 EB40）。在 Parallels 確認四件事：資源掛鉤有效、
   CRC 通過、繁中字畫得出來、存檔和 `設定.DAT` 在「國」路徑下能讀寫。順便確認 VISTARTM shim 和 IAT 掛鉤的先後。
2. 工具：`san2_bin.py`、d88、fat12，要能逐位元組重現原本的映像（解開再組回，CRC 相同）。
3. 字碼表和外字表（117 字），DLL 的 san2 變體（ROM、路徑、INI、MessageBoxA、標題、選單、設定對話框）。
4. 名字：SNDATA1–6、TAIKI、MAIN.EXE 的預設表，約 250 種名字和州名、寶物。
5. MAIN.EXE 約 1,200 段、9,500 字的翻譯和原地寫回，以及 OPEN.EXE 的 9 行。
6. 啟動器。
7. 實機截圖確認 OPENNING、ENDING、GRPDATA、PACKDATA 有沒有字；有字就要解圖片格式再重畫。說明書之後再做。

### 風險與未知

- 原地改寫的長度上限：大部分譯文比較短，但少數短字串（例如兩個假名）譯成中文可能變長，要改寫或縮寫。
- 新君主選字依 JIS 讀音順序排列；換成繁中字形以後，讀音仍是日文音讀。
- 舊的日文存檔裡的名字仍是日文 SJIS，用繁中 ROM 畫時大多正常（共用字），自訂碼不會出現在舊存檔裡。
- 遊戲會不會檢查 MAIN.EXE 或劇本的檢查碼，靜態沒看到，要實機確認。
- 圖片格式還沒解。
- VISTARTM 相容層和 IAT 掛鉤的互動。

## 5. 待使用者決定

1. **自訂碼範圍**：只用模擬器留白的列（約 466 個），還是連 NEC 選定 IBM 擴充列（ED、EE，另 376 個）一起用？
   建議先只用留白的列，不夠再開 ED、EE。
2. **字型**：ROM 全部改用細明體，還是只有自訂碼用細明體、其他維持 MS ゴシック？
   建議全部改用細明體，字形才統一；半形 ANK 列維持原樣。
3. **讀音欄**（武將的半形片假名）：保留、清空，還是改成注音或拼音？半形 ANK 沒有注音，改要另外做字。
   建議保留：只用在內部排序和選字，畫面上幾乎看不到。
4. **新君主命名**：維持日文假名讀音加漢字候選，還是重做中文輸入？建議維持原機制，只翻提示文字；
   在說明裡寫明要用日文音讀輸入。
5. **外字**：FONT.DAT 的 117 個 KOEI 點陣字要保留，還是在譯文中改用自訂碼、由細明體畫？
   建議改用自訂碼，和三國志Ⅴ的決定一致，字形統一；FONT.DAT 不動。
6. **原作誤字**（諸葛謹、尚寵、華陀、沙摩可、金環結這類三字截斷）：依史書改正，還是照原作？
   建議依史書改正並註明出處；超過 3 字的名字（例如金環三結）因為欄位上限維持 3 字縮寫。
7. **模擬器 UI**（選單、設定對話框、錯誤訊息）要不要翻？建議翻，INI 鍵名和存檔檔名不動。
8. **存檔資料夾**：維持「三國志 II」（和日文版共用存檔），還是另開資料夾？建議維持，用路徑轉換解決「國」，
   和三國志Ⅵ一致。
