# 三國志Ⅳ PK（Steam `San4WPK`）繁中化調查

只讀分析，沒有修改 `original/San4WPK` 的任何檔案。位址是載入後的虛擬位址（ImageBase 0x400000）。
程式碼位址取自解密後的副本（見「DRM」），副本和分析腳本只放在 scratch，沒有進 repo。

## 結論

- **不是模擬器，也不是 16 位元程式**：San4WPK.exe 是原生 32 位元 PE（MSVC CRT），是 1990 年代 Windows 版的移植。
  資料都在外部 `.S4` 檔，exe 沒有內嵌遊戲資料（不像三國志Ⅰ、Ⅱ）。圖檔保留 PC-98 的 640×400、16 色格式。
- **文字引擎和三國志Ⅴ幾乎一樣**：一樣的 `CreateFontA(-16, 8, …, SHIFTJIS_CHARSET, FIXED_PITCH, "ＭＳ ゴシック")`，
  一樣每個字呼叫一次 TextOutA 畫進單色 DIB，一樣 SJIS→JIS 後遮成 7 位元，一樣 92 個外字（FONT.S4 和 FONT.S5
  逐位元組相同）。三國志Ⅴ的 DLL（`src/dll5`）大部分可以直接拿來用，可用的自訂碼位也是同樣的 840 個。
- **代理 DLL**：遊戲匯入 `WINMM.dll`（9 個函式）和 `DDRAW.dll`（DirectDrawCreate），兩個都不是 KnownDLL。
  建議沿用 `winmm.dll`。啟動器匯入 `WINSPOOL.DRV`，101 個資源中有 91 個和三國志Ⅴ、Ⅵ的啟動器相同。
- **和三國志Ⅴ不同的地方**：
  1. MESSAGE.S4 的格式比較舊：part 沒有筆數欄，文字前也沒有 `01 22`。`tools/msg.py` 需要做三國志Ⅳ版。
  2. exe 裡的 UI 字串比較多，約 1,500 個、9,200 字，都在 `.data`。
  3. 新武將的名字是用遊戲內的字盤輸入（漢字／ひら／カタ／英数／記号／第二），不是用 IME。
  4. 額外附了信長之野望（NBDATA.NOB）和水滸傳（NBDATA.SUI）的武將資料。
  5. 片頭影片有大段日文字幕。
- **規模**：訊息約 3,400 段、7.3 萬字（MESSAGE.S4 加上 PREMSG.S4），約是三國志Ⅴ的一半。另有 exe 字串約 9 千字，
  名字約 470 個（其中 378 個可以直接套三國志Ⅵ的表）。

## 1. 檔案清單

共 112 個檔案，590 MB。

| 檔案 | 內容 | 格式 | 有沒有文字 |
|---|---|---|---|
| San4WPK.exe | 遊戲本體 | PE32 i386，SteamStub（`.bind`） | **UI 字串、名字表** |
| San4WPK_Launcher.exe | 啟動器 | PE32 MFC，SteamStub | 字串表、選單、按鈕點陣圖 |
| MESSAGE.S4 | 主要訊息 | LS11，38 個 part | **主要文字** |
| PREMSG.S4 | 統一後的結局旁白（推測） | LS11，1 個 part，99 筆 | 有 |
| SNDATA.S4 | 10 個劇本 | 容器（同三國志Ⅴ） | 城市、武將、寶物名 |
| TAIKI.S4 | 各劇本的未登場武將 | 容器 | 武將名 |
| NBDATA.NOB、NBDATA.SUI | 信長之野望 117 人、水滸傳 112 人，可匯入的登錄武將 | 每筆有姓名和讀音 | **武將名** |
| NBDATA.S4、USERDAT.S4、SWAPFILE.S4 | 登錄武將樣板、使用者資料、暫存 | 全 0 或執行時寫入 | 執行時寫入 |
| SVDATA.S4 | 存檔樣板（推測） | 有 325 段 SJIS | exe 沒有參照，應該沒用到 |
| FONT.S4 | 92 個外字，16×16 | 1bpp，每字 32 bytes | 外字（和 FONT.S5 相同） |
| GRAPH、HEXGRP、HEXMAP、HIGRP、HKGRP、HKMAP、HUNIT、MAINCG、MONKAOP、NEWGRP、TOSHICG、TOSHIMAP | 圖片和地圖 | LS11（part 數依序 1/1/135/14/8/129/3/1/1/11/1/43） | 未確認 |
| HIBACK、IMBACK、PACKGRP、PACKGRP2、PACKGRP3、REVGRP、LOGO | 背景、PK 畫面、標誌 | `NPK016`／`NPK16`：640×400（LOGO 為 640×480）的畫面加 16 色 12 位元調色盤，再接壓縮的 4 平面資料 | **可能有字**，要先寫解碼器 |
| HEGRP、HWGRP、PREGRP、KAODATA、KAODATA2、KAODATAP、MONDATA、SMODE1/2、RYUANIME、HEXMP256、MMAP、TOSHI、FLAG、*PAL、KNNWGT、TNNWGT | 頭像、地圖、動畫、調色盤等 | 原始資料 | 未見文字 |
| SAN4SND.S4 | 只有資源的 PE DLL，13 個 WAVE | 由 `LoadLibraryA("SAN4SND.S4")` 載入（0x4CCF97） | 無 |
| bgm_01–11.wav 和 41 個音效 WAV | 音樂、音效 | WAV | 無 |
| San4_op.wmv | 片頭，338 秒，640×480 WMV3 | | **大段日文旁白字幕**和標題「三國志IV」 |
| San4_ed.wmv | 片尾，253 秒，640×480 WMV3 | | 未逐格看，可能有工作人員名單 |
| San4WPK.pdf | 日文說明書，11.9 MB | | 有 |
| Readme.txt | Shift-JIS 說明 | | 有 |
| installscript.vdf | Steam 安裝腳本：登錄機碼和相容性旗標 `~ 256COLOR DWM8And16BitMitigation` | | 無 |

exe 會用 `A:`、`B:`、`E:` 前綴開檔，例如 `B:MESSAGE.S4`（0x4EB918）。旗標 0x100 時直接去掉前綴，用相對路徑開檔
（0x42FC0F → 0x42FB24）。exe 還會開 ENDSTAFF、OPENDAT、MAINMAP、MUSIC、MUSIC86、PCM、LOG、TNNTEACH、KNNTEACH
這幾個 .S4，Steam 版都沒有附。

**容器格式**（SNDATA、TAIKI）和三國志Ⅴ相同：開頭是 u16 筆數 n，接著 n 筆（u32 位移、u16 長度），
位移從 2+6n 算起。兩個檔案的筆數都是 10，最後一筆的結尾剛好等於檔案大小。

### exe 的匯入與 DRM

- 匯入：DDRAW（1 個函式）、WINMM（9）、KERNEL32（73）、USER32（57）、GDI32（14）、SHELL32（3）。
  沒有 ADVAPI32，也沒有 IMM32。
- GDI 畫字只匯入 TextOutA（呼叫點 0x432A33、0x432BD3），沒有 DrawText、ExtTextOut 和 GetTextExtent。
  字型只有一個：CreateFontA（0x434A4F）。
- 其他 A 函式：MessageBoxA 4 處（0x433B31、0x4CC778、0x4CC7DB、0x4CC81D）、GetWindowTextA 1 處（0x433B16）、
  DialogBoxParamA 1 處（0x4CC9AC，版本對話框）、CreateWindowExA 標題 `三國志Ⅳ with パワーアップキット`（0x4F28B0）。
  錯誤框標題是 `三國志IV with ﾊﾟﾜｰｱｯﾌﾟｷｯﾄ 実行ｴﾗｰ`（0x4F28D8）。
- 檔案：CreateFileA 3 處都在 0x42FB24 裡；FindFirstFileA 在 0x430132，DeleteFileA 在 0x42FE02，CreateDirectoryA 有 7 處。
- 代理候選：`winmm.dll` 和 `ddraw.dll` 都可以。不過 ddraw.dll 常被 DDrawCompat、dgVoodoo 這類相容層佔用，
  所以建議用 winmm.dll，和三國志Ⅴ、Ⅵ一致。
- SteamStub 3.1：`.text` 的熵是 8.0，標頭簽章是 0xC0DEC0DF，原進入點 RVA 0xCE5ED，flags 0（有加密），`.text` 用
  AES-256-CBC 加密。`.rdata`、`.data`（熵 4.4）和 `.rsrc` 是明文，所以 DLL 在載入時就能改寫字串。
  解密用的是三國志Ⅴ那份腳本，原進入點反組譯出來是 MSVC 的 SEH prolog（`push ebp; mov ebp,esp; push -1; push 0x4d71f8 …`）。
  啟動器的原進入點是 RVA 0x18D89。
- 遊戲資源只有圖示、游標、`APPMENU`（`終了(X)`、`バージョン情報(A)`）、`APPVERSION` 對話框（`三國志Ⅳ with PK のバージョン情報`、
  字型 `System`）和版本資訊。
- 啟動器：101 個資源，和 San5WPK_Launcher.exe、San6WPK_Launcher.exe 比，有 91 個逐位元組相同。不同的是 BITMAP 200、
  ICON 1–4、STRING 9、251、626、3585，以及 VERSION，和三國志Ⅴ的差異一模一樣。

## 2. 文字在哪裡

| 來源 | 數量 | 備註 |
|---|---|---|
| MESSAGE.S4 | 1,710 筆 record，約 3,300 段有字，約 70,000 字 | 格式見下 |
| PREMSG.S4 | 99 筆，116 段，約 3,000 字 | 同格式 |
| exe `.data` 的 UI 字串 | 約 1,530 個，約 9,200 字 | 0x4DA174–0x4F50B2；約 430 個有 printf 格式 |
| exe `.data` 的武將表 | 182 筆 × 38 bytes | 0x4DC8A0–0x4DE3A4，有姓名和半形讀音 |
| SNDATA.S4、TAIKI.S4 | 武將名不重複約 465 個，城市 43 個，寶物約 30 個 | |
| NBDATA.NOB、NBDATA.SUI | 117 和 112 個名字 | 信長之野望和水滸傳的武將 |
| PE 資源（遊戲） | 選單 2 個，對話框 4 個 | |
| PE 資源（啟動器） | 和三國志Ⅴ相同的結構 | 三國志Ⅵ的譯文幾乎能直接用 |
| 圖片 | NPK 系列 7 個檔案待解 | 指令選單是 exe 字串，不是圖片 |
| 影片 | San4_op.wmv 有多段日文字幕 | 片尾未確認 |

### MESSAGE.S4 的格式

- LS11，38 個 part。`tools/ls11.py` 可以直接拆開；用 `ls11.pack` 重新壓縮後再解開，內容完全一致（大小是 107,881
  bytes，原檔 106,571，遊戲應該不在意）。
- **part 和三國志Ⅴ、Ⅵ不同**：沒有筆數欄，開頭直接是 u16 位移表，筆數 = 第一個位移 / 2。例如 part 0 的第一個位移是
  0xDA，所以有 109 筆。`msg.records()` 的 assert 會在這裡失敗。
- **record 沒有 `01 22`**：文字直接寫，是 Shift-JIS 加上半形假名（畫成平假名，`1B 4B`／`1B 48` 切換片假名），
  用 `0A` 換行。控制碼和三國志Ⅵ同一家：
  - `05 05 05` 分段
  - `01 49` 加運算式是條件（約 990 次），`01 4A` 是跳躍（420 次）
  - `01 53` 是選擇（479 次）
  - `01 43 u16` 是代入（約 1,550 次，123 種），目標大多是 p00 的自稱和語尾片段，例如 p00-r052 165 次、r054 131 次
  - `02 ss 64` 是名稱欄位：ss 01–05 是武將，0B 是城市，以此類推
  - 0x08–0x1B 的控制字元由 0x4271D5 的 switch 處理
- part 的分類（抽樣）：p00 自稱片段；p01–p04、p07–p12、p14、p15、p37 是臣下的對話；p05、p06 是系統提示；p13 是數值條件表；
  p16–p23、p35 是報告和事件；**p24–p33 是 454 篇列傳**（每篇 13 字 × 4 行，以「字は…」開頭）；p34 是 31 件寶物說明；
  p36 是 printf 樣板。
- 每行字數：大多 9–16 字，最多 2–4 行；列傳固定 13 字 × 4 行。有 1 行 34 字，要再看。
- 外字：EB9F–EBEC 之間約 37 個碼，用在列傳和名字（例如孫綝、劉繇）。

### 劇本資料

- SNDATA.S4 有 10 個劇本，都沒有壓縮。武將紀錄 38 bytes，**姓名合在一個欄位**（最多 8 bytes 加 NUL），+9 是半形讀音，
  和三國志Ⅴ一樣。各劇本的武將數依序是 182、222、222、235、208、181、179、198、210、400。
- 城市紀錄 37 bytes，第一個劇本從 +0x23F7 開始，共 43 城（襄平…永安、江州）。寶物紀錄約 22 bytes，從 +0x5A6 開始。
- TAIKI.S4 每筆 62 bytes，姓名在 +0x16。
- 465 個不重複的武將名中，378 個和 `names_tc.tsv`、`proper_nouns.tsv` 完全相符。約 50 個含外字，外字對應好就能比對。
  約 30 個是三國志Ⅵ沒有的：傅幹、党均、全懌、厳白虎、厳輿、呉鋼、喬瑁、土安、奚泥、孫冀、宗預、左賢王、師纂、張南、張象、
  李鵬、杜瓊、楊済、牽弘、王真、胡烈、董衡、蘆植（盧植的異寫）、裴秀、諸葛緒、関彜，以及南蛮族、山越族、烏丸族、羌族。
  TAIKI 另有孫亮、孫和、孫皓、曹奐、曹髦、司馬攸、張華、王戎、陶濬、沈瑩、岑昏、華覈、諸葛尚等晉初人物。

### 外字（FONT.S4）

92 個字，載入程式在 0x49A412：讀 `A:FONT.S4`（0xB80 bytes），依序交給 0x432A75 放進 JIS 0x7621–0x767C，
也就是 SJIS 的 EB9F–EBFA。**檔案和 FONT.S5 逐位元組相同**，所以三國志Ⅴ的外字表可以直接沿用。
JIS 0x7721–0x777E（SJIS EC40–EC9E）有第二張表 0x578E98，但沒有程式載入它，畫出來會是空白。

## 3. 文字怎麼畫到畫面上

| 位址 | 做什麼 |
|---|---|
| 0x4349F1 | `CreateFontA(-16, 8, 0,0,0,0,0,0, 0x80, 0,0,0, 1, "ＭＳ ゴシック")`（呼叫點 0x434A4F）；接著用 CreateDIBSection 建立 **16×16** 的 1bpp DIB（0x434AF9），bits 存在 0x577E88，DC 在 0x579A74，再 SetTextColor（0x434B77） |
| 0x426D16 | 文字輸出的主迴圈：0x426F5D 判斷前導位元組，是全形就經 0x4790DB 轉成 JIS，再交給 0x426B62 → 0x432802；半形和控制字元走 0x4271D5 |
| 0x479080 | 前導位元組判斷：0x81–0x9F、0xE0–0xFC |
| 0x4790DB | SJIS 轉 JIS，最後 `and dx, 0x7f7f`（0x47916E） |
| 0x432802 | JIS 0x7621–0x767E 從外字表 0x5782D8 取點陣，0x7721–0x777E 從 0x578E98 取；其他碼轉回 SJIS（0x432874）交給 0x432921 |
| 0x432921 | 再擋一次 EB9F–EBFC、EC40–EC7E、EC80–EC9E；0x8140 畫空白；其他碼 `PatBlt(BLACKNESS)` 後呼叫 `TextOutA(dc, 0, 0, 碼, 2)`（0x432A33），再逐列複製 16 列 |
| 0x432B80 | 半形字：`TextOutA(…, 1)`（0x432BD3），8×16 |
| 0x426B9E | 半形數字 0–9 不經過 TextOutA，用 exe 內建的點陣 0x4E96E0 |
| 0x4A5F74 | 第二條路徑：前導位元組不在 0x81–0xEF 時直接當成 JIS 0x2121（空白）。這條路徑由 0x4A616B 呼叫，畫的是 10 欄、每格 24 px 的字盤，也就是新武將命名用的字盤 |

- **固定寬度**：全形 16×16，半形 8×16。換行寫在訊息裡（`0A`），程式不會自己排版。
- **自訂碼**：把每個 SJIS 碼都照 0x4790DB → 0x432802 → 0x432874 → 0x432921 模擬一次，結果和三國志Ⅴ相同。
  下面這些範圍會原封不動交給 TextOutA，而且 cp932 沒有用到：

  | 範圍 | 個數 |
  |---|---|
  | 85 40 – 86 FC（不含 7F） | 376 |
  | EA A5 – EA FC | 88 |
  | EB 40 – EB 9E | 94 |
  | EC 9F – EC FC | 94 |
  | EF 40 – EF FC | 188 |
  | 合計 | **840** |

  F040–F09E 在主要路徑上可以用，但字盤路徑 0x4A5F74 會擋掉。F09F 以後會因為 7 位元遮罩變成別的碼，不能用。
  三國志Ⅵ全部翻完只用到 258 個自訂碼，所以夠用。

- **DIB 只有 16×16**（三國志Ⅴ是 40×32）。細明體 16 px 要剛好放進 16 列，掛鉤要用 TEXTMETRIC 對齊基線，這要看實機截圖。
- **存檔路徑**：0x498F3E 用 `SHGetSpecialFolderLocation(CSIDL_PERSONAL)` 加格式 `A:%s\Koei\35th\三國志Ⅳ with パワーアップキット\%s`
  （0x4EC288），再用 CreateDirectoryA 逐層建立 `\Koei`、`\Koei\35th`、`\…\三國志Ⅳ with パワーアップキット`（0x498FFC、
  0x499026、0x499050）。0x48A906 也有一份（0x4EB3FC）。「國」是 `9A A0`、「ワ」是 `83 8F`，問題和三國志Ⅵ一樣，
  `docs/notes/save-path.md` 的做法可以照用（A 函式的路徑用內部編碼解碼後，改呼叫 W 函式）。存檔是 SAVEDAT.S4，
  登錄武將是 NBDATA.S4，另有 USERDIR.S4。
- **新武將命名**：不經過 IME。字串 0x4ED5B0 是半形片假名字盤，0x4ED5FC 起是 `後退 次頁 中止 決定 漢字 ひら カタ 英数 記号 第二`，
  提示有 `名前を入力%s`、`ルビを入力%s`。漢字字盤看起來是照 JIS 第一、第二水準排列，要在實機確認。
- **資料檔轉向**：exe 去掉 `A:`／`B:` 前綴後，交給 CreateFileA 的是相對路徑，例如 `MESSAGE.S4`。三國志Ⅴ DLL 的
  `redirect()` 要能處理相對路徑（依 GetCurrentDirectory 或遊戲資料夾來判斷）。
- **DirectDraw**：畫面用 DirectDraw，Steam 設了 256COLOR 相容旗標。字是先畫在 GDI 的 DIB 再複製到遊戲自己的緩衝區，
  所以掛鉤不必碰 DirectDraw。

## 4. 沿用計畫

| 項目 | 沿用方式 |
|---|---|
| `tools/ls11.py` | 直接用，已在 MESSAGE.S4 驗證拆開和重壓 |
| `tools/msg.py` | 寫三國志Ⅳ版：part 不要求筆數欄、文字沒有 `01 22`、條件是 `01 49`。可讀格式和 placeholder 規則照舊 |
| `src/dll/codec.c` | 直接用；自訂碼範圍和三國志Ⅴ相同，路徑 reserve 用 F1–F9 |
| `tools/codetable5.py`、外字表 | 外字表直接用（FONT.S4 = FONT.S5），只換表檔名 |
| `src/dll5/san5cht.c` | 大部分照用：CreateFontA、TextOutA（DIB 改成 16×16）、路徑、MessageBoxA、CreateFileA 轉向（要支援相對路徑）、`.data` 字串改寫。建議先把三國志Ⅴ和Ⅳ共用的部分拆出來 |
| `src/launcher` | 幾乎直接用：91 個資源相同，另補 BITMAP 200、4 個字串、圖示和標題 |
| `tools/build_names.py` | 改成三國志Ⅳ版：容器格式相同；武將 38 bytes、城市 37 bytes、TAIKI 62 bytes；再加 exe 的 182 筆名字表和 NBDATA.NOB、NBDATA.SUI |
| `tools/extract_exe_strings.py`、`exe_tc` 流程 | 照用，但要確認能抓到 `.data` 的 1,500 個字串（三國志Ⅴ只抓到一部分） |
| 名字和用語 | `names_tc.tsv`、`proper_nouns.tsv`、`term_decisions.tsv`、`name_fixes.tsv` 照用；約 30 個新名字要查證並註明出處 |
| `docs/notes/message-parts.md` 的 p00 片段規則 | 照用 |
| 對話框、清單、rsrc 工具 | 用不到 |

**新的工作**：MESSAGE.S4 的解析器、NPK016 圖片的解碼和編碼器、名字字盤、兩份外傳武將資料、片頭影片字幕（如果要做）。

### 工作順序

1. **spike**：DLL 從三國志Ⅴ複製一份改成 san4（CreateFontA、TextOutA、路徑、CreateFileA 轉向），在 MESSAGE.S4 寫一則短訊息，
   放 85、EA、EB、EF 各一個自訂碼，在 Parallels 確認五件事：字畫得出來、16×16 DIB 裡的基線、半形字、存檔路徑、
   轉向後的 MESSAGE.S4 真的被讀到。
2. `msg4.py`（解析、可讀格式、組回）以及 part 分類表。
3. 名字：SNDATA、TAIKI、exe 名字表、NOB、SUI。實機確認 SNDATA 有沒有檢查碼。
4. exe UI 字串，約 1,500 個：抽出、翻譯、在記憶體中改寫（`.data` 是明文）。
5. MESSAGE.S4：先系統和報告（p05、p06、p16–p23、p36），再臣下對話，最後列傳（p24–p33）和寶物（p34）。PREMSG.S4 最後做。
6. 名字字盤：依待辦第 2 項的決定處理。
7. 寫 NPK016 解碼器，找出有字的圖（PACKGRP*、LOGO、REVGRP 優先）再重畫。
8. 啟動器。
9. 影片和說明書依待辦第 4 項處理。

### 風險與未知

- 16×16 DIB 能不能放下細明體 16 px 而不被切掉，要看截圖。必要時用 ExtTextOutW 加偏移，或換點陣字。
- NPK016 的壓縮格式還沒解，圖片裡有沒有字（包含標題畫面）要等解碼器。
- SNDATA.S4 有沒有檢查碼，靜態看不出來。
- 字盤路徑 0x4A5F74 會擋掉 F0 以後的碼，所以自訂碼一律放在 85–86、EA–EF。
- exe 字串改寫時，譯文長度不能超過原本的空間，不然要改指標。`.data` 字串之間大多只有 4 bytes 對齊的空隙。
- `ddraw.dll` 相容層（例如使用者自己放的 DDrawCompat）和我們的 winmm.dll 可以並存，不過要實測。

## 5. 待辦（請使用者一次回覆）

1. **武將讀音（半形片假名）**：每筆武將都有讀音，用在排序，命名時也要輸入「ルビ」。
   建議：資料裡的讀音保留不動，排序照舊；畫面上如果有顯示，再看要不要隱藏。
2. **新武將命名字盤**：原本是日文字盤（漢字照 JIS 排列）。
   建議：第一版保留原字盤，只把按鈕翻成中文（後退→刪除、漢字、平假、片假、英數、符號、第二），字形交給細明體畫。
   之後如果要「注音或部首查字」的中文字盤，另開一項做。
3. **信長之野望、水滸傳的附贈武將（NBDATA.NOB 117 人、NBDATA.SUI 112 人）**：
   建議：兩份都翻。水滸傳用通行的繁體寫法（例如盧俊義，原檔寫成「盧俊儀」）；戰國武將保留日本漢字的本名，只轉成繁體字形
   （織田信長、羽柴秀吉），讀音不動。
4. **片頭影片的日文字幕（San4_op.wmv）和片尾**：
   建議：第一版不動；之後和說明書一起處理，做法是重新編碼一份帶中文字幕的 WMV，由 DLL 轉向到子資料夾，原檔不動。
5. **外字的樣式**：FONT.S4 的 92 個字是 KOEI 自己的點陣。
   建議：和三國志Ⅴ一樣，譯文裡用到的這些字全部改成自訂碼，交給細明體畫，字形才會一致。
6. **標題和名稱**：
   建議：視窗標題、版本對話框和啟動器都寫「三國志Ⅳ 威力加強版」，和三國志Ⅵ的寫法一致。存檔資料夾名保持日文不動，
   這樣日文版的存檔可以互通。
7. **和三國志Ⅴ的先後**：
   建議：等三國志Ⅴ的 spike 1 在實機通過後，再把兩代共用的 DLL 部分拆出來，然後才開始三國志Ⅳ的 spike，
   避免兩份程式各自分岔。
