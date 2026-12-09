# 三國志Ⅴ PK（Steam `San5WPK`）繁中化調查

只讀分析，沒有修改 `original/San5WPK` 的任何檔案。位址是載入後的虛擬位址（ImageBase 0x400000）。
程式碼位址取自解密後的副本（見「DRM」），沒有在遊戲資料夾留下任何東西。

## 結論

- 和三國志Ⅵ一樣可以用代理 `winmm.dll`，exe 不動。遊戲匯入 `WINMM.dll`（timeGetTime、mciSendCommandA），
  啟動器匯入 `WINSPOOL.DRV`，兩個代理的做法都能直接沿用。
- 遊戲只有一條畫字路徑：每個字各呼叫一次 TextOutA，畫進 40×32 的單色 DIB，再用 GetDIBits 取出 16×16 點陣。
  字型只有一個：`CreateFontA(-16, 8, …, SHIFTJIS_CHARSET, FIXED_PITCH, "ＭＳ ゴシック")`。掛 CreateFontA 和
  TextOutA 就能涵蓋所有遊戲內文字。
- 文字引擎內部用 JIS 碼，而且會把碼遮成 7 位元，所以自訂碼只能放在前導位元組 0x81–0xEF。三國志Ⅵ的
  F0A2–F9FC 在這裡不能用，可用的空碼位共 840 個。三國志Ⅵ全部翻完也只用到 258 個自訂碼，所以夠用。
- MESSAGE.S5 的格式和 MESSAGE.S6 相同，`tools/msg.py` 不用改就能解析，56 個 part 拆開再組回去，位元組完全一致。
- 對話框、MFC、清單檢視都沒有。三國志Ⅵ為對話框寫的整套東西（dialog_fit、list-small-font、dialog margins、
  大部分 rsrc 工具）在這裡用不到。
- 新增的工作是圖片文字：BTNGRP.S5 裡約 110 個指令按鈕是 32×16 的點陣圖（內政、軍事、計略……），要重畫。

## 1. 檔案清單

共 114 個檔案，692 MB。

| 檔案 | 內容 | 格式 | 有沒有文字 |
|---|---|---|---|
| San5WPK.exe | 遊戲本體 | PE32，SteamStub（`.bind`） | UI 字串、名字表 |
| San5WPK_Launcher.exe | 啟動器 | PE32，SteamStub | 字串表、選單、按鈕點陣圖 |
| San5WPK_gdf.dll | Game Explorer 縮圖和 XML | 只有資源 | 無 |
| GameuxInstallHelper.dll | Game Explorer 安裝輔助 | PE32 | 無 |
| MESSAGE.S5 | 所有訊息 | LS11，56 個 part | **主要文字** |
| SNDATA.S5 | 12 個劇本 | 容器（見下） | 城市、武將、寶物名 |
| TAIKI.S5 | 12 份未登場武將（推測） | 容器 | 武將名 |
| FONT.S5 | 92 個外字點陣，16×16 | 原始 1bpp，每字 32 bytes | 外字 |
| BTNGRP.S5 | 指令按鈕 | 4 平面點陣（每 8 點 4 bytes） | **按鈕上的字** |
| CALC.S5 | 數字鍵盤（0–9、BS、MAX） | 4 平面 | 拉丁字母，不用改 |
| GRAPH、HENV、HUNIT、IKKI1/2、IKKIHAI、HANIME、CANMA/B/D、MAPANM | 人像、天候、部隊、一騎討、動畫 | 4 平面或容器 | 未見文字 |
| MAINWIN、IMODE、LOGO、MAINMAP、FMAP、MAP256、PAL256、PRE_END、ITEM、KAODATA、KAODATAP、KAOEX | 視窗框、地圖、調色盤、片尾、寶物圖、頭像 | 格式未解 | **未確認**，地圖和 PRE_END 可能有字 |
| ESTL.S5 | 事件靜態圖（推測） | LS11，34 個 part | 未確認 |
| HEXMAP.S5、HEXGRP.S5 | 戰場地圖 | LS11，141 個和 1 個 part | 無 |
| NBDATA、NIDATA、IMDATA、SAVEDATA、SWAPFILE | 登錄武將、登錄寶物、存檔樣板、暫存 | 全為 0 的樣板 | 執行時寫入 |
| BGM01–21.wav 和 45 個音效 | 音樂、音效（共 66 個 WAV） | WAV | 無 |
| OPEN.WMV | 片頭，124 秒，640×480 WMV3 | | 日文「歴史シミュレーションゲーム」，標題「三國志Ⅴ」 |
| END.AVI | 片尾，231 秒，320×240 Cinepak | | 直排漢文詩 |
| San5WPK.pdf | 日文說明書，22 MB | | 有 |
| ReadMe.txt | Shift-JIS 說明 | | 有 |

exe 還會開啟 MUSIC.S5、MUSIC21.S5、PCM.S5、ENDDATA.S5 和說明檔 S5PKWIN.HLP，這些檔案 Steam 版都沒有附。
選單有兩組：`APPMENU`（有說明）和 `APPMENU_SAN_30TH`（只有「終了」「バージョン情報」），Steam 版應該用後者。

**容器格式**（SNDATA、TAIKI、CANMA、CANMB、CANMD）：開頭是 u16 筆數 n，接著 n 筆（u32 位移、u16 長度），
位移從表頭結尾（2+6n）算起。這五個檔案用這個格式算出來的結尾都剛好等於檔案大小。

### exe 的匯入與 DRM

- 匯入：WINMM（2 個函式）、KERNEL32（73）、USER32（43）、GDI32（25）、ADVAPI32（4）、SHELL32（2）。
  不是 KnownDLL 的只有 WINMM，所以代理只能用 `winmm.dll`，三國志Ⅵ也是用它。
- GDI 畫字只匯入 TextOutA，沒有 DrawText、ExtTextOut 和 GetTextExtent。USER32 沒有 SetDlgItemText，
  也沒有 GetWindowText 和 IMM，是不用 MFC 的純 Win32 程式。
- SteamStub 3.1：`.text` 的熵是 8.0。標頭在進入點前 0xF0，簽章 0xC0DEC0DF。原進入點 RVA 0xA059A，
  flags 0（有加密），AppId 欄位 0x7F616，`.text` 用 AES-256-CBC 加密。`.rdata`、`.data` 和 `.rsrc` 是明文，
  所以 DLL 在載入時就能改寫字串，不必等殼解密。
- 分析時在 scratch 裡做了一份解密副本：XOR 解開標頭，再用 openssl 解 `.text`。原進入點的反組譯是
  `call 0x4a4180; jmp 0x4a03ba`，是 MSVC CRT 的形狀，表示解得正確。遊戲檔案沒有動過。

啟動器的 101 個資源中，有 91 個和 San6WPK_Launcher.exe 逐位元組相同。不同的是 BITMAP 200、圖示、
字串 9、251、626、3585 和版本資訊。

## 2. 文字在哪裡

| 來源 | 數量 | 備註 |
|---|---|---|
| MESSAGE.S5 | 3,578 筆 record，5,569 則會印字，約 143,700 字 | 格式同 MESSAGE.S6 |
| exe `.rdata`、`.data` 的 UI 字串 | 約 626 個，約 4,000 字 | 其中 114 個有 printf 格式 |
| exe `.data` 的名字表 | 約 330 個字串和 472 個讀音 | 城市 0x4C5800 起、武將 0x4B9400 和 0x4C7F90 附近、寶物 0x4C0180 |
| SNDATA.S5 和 TAIKI.S5 | 539 種名字欄位 | 12 個劇本 |
| PE 資源（遊戲） | 13 個字串 | 選單 8 個，版本對話框 5 個，字型 `System` |
| PE 資源（啟動器） | 342 個欄位，約 2,175 字 | 和三國志Ⅵ幾乎相同 |
| BTNGRP.S5 | 約 110 個按鈕 | 32×16，兩個字 |
| 影片 | OPEN.WMV 有一行日文 | END.AVI 是漢文 |

### MESSAGE.S5

- LS11，56 個 part。part 的格式是 u16 筆數加上 u16 位移表。`msg.load`、`msg.join` 拆開再組回，56 個 part
  都和原檔一致。
- record 的語法和三國志Ⅵ相同：`05 05 05` 分段、`05 05 04` 條件、`01 53` 選擇、`01 22` 文字、
  `01 43` 代入、`02 ss aa` 欄位名稱。
- 欄位名稱的種類幾乎都是 `c8`：`{01:c8}` 421 次、`{02:c8}` 349 次、`{14:c8}` 230 次、`{03:c8}` 115 次、
  `{04:c8}` 95 次。三國志Ⅵ是 65、66、BF，差別在於三國志Ⅴ的姓名只有一個欄位。
- 代入：p00 有 288 則，合計被代入 2,444 次，共 59 個目標，例如 p00-r045 205 次、r000 193 次。這和三國志Ⅵ一樣
  是自稱、語尾這類片段，`docs/notes/message-parts.md` 的兩種處理方式可以照用。
- 新的控制碼 `1A 57` 出現 99 次，多半在句尾，推測是等待按鍵。exe 裡還有 `1A 41 30`、`1B 4B`。
- 外字：139 則訊息用到 EB9F–EBE2 的 40 個碼，共 176 次，例如蒯越 `EBA3`、繇 `EBAC`。
- 每行最多字數：列傳 p01–p10（500 人）是 18 字 × 4 行；其他 part 大多 13–23 字 × 3 行；p22 是 32 字。
  p26 有一行 153 字，要再看。

### 劇本資料

- SNDATA.S5 的每個劇本都沒有壓縮。城市紀錄 32 bytes，名字欄 5 bytes，讀音欄 7 bytes；第一個劇本的第一個城市名在劇本開頭 +0x95D。
  武將紀錄 38 bytes，**姓名合在一個欄位**（最多 4 個字加 NUL），後面接半形讀音。第一個劇本有 148 筆以上。
- 539 種名字中，有 443 種和三國志Ⅵ的 `names_tc.tsv`、`proper_nouns.tsv` 完全相符。約 60 種含外字，
  外字對應好就能比對。約 35 種是三國志Ⅵ沒有的，例如喬瑁、厳白虎、司馬徽、南華老仙、于吉、管輅、許子将、
  華佗、左慈、喬玄、王子服、張達、范疆、左賢王、胡烈、裴秀、師纂、牽弘、党均、楊済、張象，以及代県、弘農、
  上庸、予章、下弁、雲南、廬陵。
- 載入程式 0x48F966 依筆數一段一段讀（0x241、47 個城市……），沒看到檢查碼。三國志Ⅵ有網站檢查字，
  這裡要等實機測試才能確定。
- exe `.data` 有另一份城市、武將、寶物表。外字在那裡變成「・」，例如「・艾」。還不知道畫面會不會用到。

### FONT.S5 的外字

92 個字（`0x5C`）在 0x491470 依序載入 JIS 0x7621–0x767C，也就是 SJIS 的 EB9F–EBFA，字形都認得出來：
瓚、昱、彧、郃、蒯、傕、鄧、兗、龐、繇、邈、騭、闞、顗、禕、譙、琬、郝、伷、褚、酈、邳、琦、翟、肜、磾、
毌、祜、靚、琰、龔、嵇、豨、甯、蹋、榮……。三國志Ⅵ是 F040–F0A1 的 57 個，兩邊要各有一份表。

## 3. 文字怎麼畫到畫面上

| 位址 | 做什麼 |
|---|---|
| 0x41E906 | `CreateFontA(-16, 8, 0,0,0,0,0,0, 0x80, 0,0,0, 1, "ＭＳ ゴシック")`，呼叫點 0x41E91F；接著建立 40×32 的 1bpp DIB，GetTextMetricsA 存到 0x4E0840 |
| 0x49F14E | 畫一個字：高位元組交給 0x49C83B 判斷前導位元組（81–9F、E0–FC），是全形就經 0x49C869 轉成 JIS，再交給 0x41ED10；半形交給 0x41DF20 |
| 0x49C869 | SJIS 轉 JIS，最後 `and eax, 0x7f7f` |
| 0x41ED10 | 依 JIS 碼取點陣：0x7621–0x767E 從外字表 0x4D0E88 取，0x7721–0x777E 從 0x4D1A48 取；其他碼轉回 SJIS 交給 0x41DD50 |
| 0x41DD50 | 再擋一次 EB9F–EBFC 和 EC40–EC9E，0x8140 畫空白；其他碼呼叫 `TextOutA(dc, 0, 0, 碼, 2)`（0x41DE39），再用 GetDIBits 取 16 列 |
| 0x41DF20 | 半形字：`TextOutA(…, 1)`（0x41DF88） |
| 0x4114A3 | 全形數字 824F–8258 和半形 0–9 不經過 TextOutA，用 exe 內建的點陣（0x4C1898、0x4C17F8） |
| 0x493DB0 | 另一條路徑：前導位元組不在 0x81–0xEF 時直接畫空白（0x2121） |
| 0x49F1F2 | 類似終端機的逐字輸出，處理 `1B 42`、`1B 43`、`1B 4D` 等跳脫序列 |

- **固定寬度**：全形 16×16，半形 8×16。換行寫在訊息裡（`0A`），程式不會自己排版。
- **自訂碼的限制**：0x49C869 把列號遮成 7 位元，所以 F1 以後的前導位元組會變成第 1 列。F040–F09E
  在主要路徑上可以用，但 0x493DB0 會擋掉。EB9F–EBFC 和 EC40–EC9E 會被外字表攔下來，畫不到 TextOutA；
  EC 那張表沒有載入任何字，所以會是空白。可用的空碼位如下：

  | 範圍 | 個數 |
  |---|---|
  | 85 40 – 86 FC（不含 7F） | 376 |
  | EA A5 – EA FC | 88 |
  | EB 40 – EB 9E | 94 |
  | EC 9F – EC FC | 94 |
  | EF 40 – EF FC | 188 |
  | 合計 | **840** |

  如果還不夠，可以再拿 cp932 的 ED、EE 兩列（IBM 擴充漢字，376 個），前提是譯文用不到那些字。
- **外字的樣式**：遊戲的外字是 KOEI 自己的 16 px 點陣，不經過 DLL。建議把譯文中的這些字改用自訂碼，
  交給 DLL 用細明體畫，字形才會一致。
- **存檔路徑**：0x48505E 的 `A:%s\Koei\35th\三國志Ⅴ with パワーアップキット\%s`，經
  SHGetSpecialFolderLocation（0x48503B）、SHGetPathFromIDListA（0x48504B）和 CreateDirectoryA（0x485080）。
  國（`9A A0`）、ワ（`83 8F`）的問題和三國志Ⅵ一樣，`docs/notes/save-path.md` 的掛鉤可以照用。
  不過 codec_reserve 配給路徑的碼（EB、EC、EF）和上面的可用碼位重疊，三國志Ⅴ要改用 F1–F9，
  路徑不會經過文字引擎，所以沒問題。存檔只有一個 SAVEDATA.S5，另外有 NBDATA.S5 和 NIDATA.S5。
- **輸入**：視窗程序在 0x41EFD8–0x41F317，處理 WM_KEYDOWN 和 WM_CHAR（0x41F216），沒有處理任何 IME 訊息。
  在繁中 Windows 上，新武將名字如果用 IME 輸入，ANSI 視窗會收到 Big5 位元組。要在 RegisterClassA
  （0x49C270）包一層視窗程序來轉換。這一點還沒有在實機上確認。
- **其他 A 函式**：MessageBoxA 有 4 處，CreateWindowExA（標題）1 處，WinHelpA 5 處（沒有說明檔），
  DialogBoxParamA 1 處（版本對話框），選單由視窗類別載入。CRT 會用 GetACP 建 mbctype，遊戲自己判斷前導位元組，
  畫字不受影響。

## 4. 沿用計畫

| 項目 | 沿用方式 |
|---|---|
| `tools/ls11.py`、`tools/msg.py` | 直接用，已在 MESSAGE.S5 驗證 |
| `src/dll/codec.c` | 直接用，只換表檔和 reserve 的前導位元組 |
| `tools/codetable.py` | 需要三國志Ⅴ版：自訂碼範圍、外字表（92 字）、表檔名 |
| `src/dll/san6cht.c` | 拆出共用部分（字型、畫字、路徑、訊息框、記錄 log），留下三國志Ⅴ需要的掛鉤；MFC、對話框、清單檢視、dialog margins 都不用 |
| `src/launcher` | 幾乎直接用：91 個資源相同，另補 BITMAP 200、4 個字串、標題 |
| `tools/build_names.py` | 需要三國志Ⅴ版：容器格式、姓名合一的 38 bytes 武將紀錄、32 bytes 城市紀錄，再加 TAIKI.S5 和 exe 的名字表 |
| `tools/build_message.py`、`msg_batch.py`、`message_parts.tsv` | 需要三國志Ⅴ版的 part 分類；p00 片段的處理規則照用 |
| `tools/extract_exe_strings.py` | 在三國志Ⅴ只抓到 277 個有參照的字串，漏了大部分，要調整 |
| exe 字串在記憶體中改寫（exe_tc.tsv） | 照用，而且 `.rdata` 和 `.data` 是明文，載入時就能改 |
| 名字和用語 | `names_tc.tsv`、`proper_nouns.tsv`、`term_decisions.tsv`、`name_fixes.tsv` 照用；新的約 35 個名字要查證並註明出處 |
| 對話框、清單、rsrc 工具 | 用不到 |

### 工作順序

1. **字碼 spike**：在 85、EA、EB、EF 各放一個自訂碼，寫進 MESSAGE.S5 一則短訊息，用最小的 DLL
   （CreateFontA、TextOutA）在 Parallels 確認四件事：字畫得出來、細明體在 16 px 的上下位置
   （0x41DE63 用 TEXTMETRIC 算位移）、半形字、存檔路徑。
2. 三國志Ⅴ的 codetable 和外字表，以及 DLL 的 san5 變體（路徑、MessageBoxA、標題、選單和版本對話框、
   名字輸入）。
3. 名字：SNDATA.S5、TAIKI.S5 和 exe 的名字表。實機確認沒有檢查碼。
4. exe UI 字串，約 700 個：抽出、翻譯、在記憶體中改寫。
5. MESSAGE.S5，5,569 則：先系統和報告，再戰爭和一騎討，最後事件和列傳。
6. BTNGRP.S5 的約 110 個按鈕：寫 4 平面點陣的編碼和解碼工具，再畫中文。
7. 啟動器。
8. 確認其他圖片（MAINWIN、IMODE、ESTL、PRE_END、MAP256、MAINMAP）有沒有字；影片和說明書視需要處理。

### 風險與未知

- 0x493DB0 那條路徑用在哪裡還不知道。自訂碼的範圍已經避開它，但 spike 要確認。
- SNDATA.S5 有沒有檢查碼，靜態看不出來。
- 名字輸入（IME）只有靜態推論。
- 細明體 16 px 在 40×32 單色 DIB 裡的基線，要看實機截圖。
- 改過的 .S5 怎麼交付：直接覆蓋，Steam 驗證檔案時會被換回；或由 DLL 攔 CreateFileA 改讀子資料夾裡的版本。
  exe 有 3 處呼叫 CreateFileA。
