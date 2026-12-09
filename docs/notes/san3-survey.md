# 三國志Ⅲ（Steam `San3`）繁中化調查

只讀分析，沒有修改 `original/San3` 的任何檔案。位址是載入後的虛擬位址（ImageBase 0x400000）。
程式碼位址取自解密後的副本（見「DRM」），副本和腳本只放在 scratch，沒有進 repo。

## 結論

- `San3.exe` 不是模擬器，也不是 16 位元或 DOS 程式。它是 Windows 版三國志Ⅲ用 VS2005（linker 8.0）
  重新編譯的原生 Win32 MFC 程式，類別有 CSan3App、CSan3Dlg、CSan3View、CSan3Doc。架構和三國志Ⅵ幾乎相同：
  對話框、GDI 的 A 函式、SHIFTJIS_CHARSET 字型。三國志Ⅴ那種逐字點陣引擎這裡沒有。
- 和 San1、San2 不同，資料檔是分開的（6 個劇本、BMP、WAV、AVI）。不過**所有訊息和 UI 字串都在 exe 的
  `.rdata` 裡**，城市、寶物、戰場名在 `.data` 裡，只有武將名在 `SCEDATA*.S3`。
- 代理 DLL 用 `winmm.dll`，exe 不動。遊戲匯入 WINMM（sndPlaySoundA、mciSendCommandA、timeGetTime），
  啟動器匯入 `WINSPOOL.DRV`，三國志Ⅵ的兩個代理都能沿用。`src/dll/san6cht.c` 的掛鉤幾乎都用得上，
  另外要補 GetDlgItemTextA。
- 外字是 EUDC TrueType 字型 `S3GAIJI.TTE`。遊戲每次啟動都把它寫進 `HKCU\EUDC\932`，再呼叫 EnableEUDC。
  F040–F0A0 是光榮共用的外字集，和三國志Ⅵ同碼同字。遊戲用到其中 45 個，有 8 個 `gaiji.tsv` 還沒收。
  三國志Ⅵ的字碼表碼段（85/86 列和 F0A2–F9FC）可以照用。
- 文字量很小：exe 約 1,550 個字串、約 14,700 字，對話框 221 種字串，名字約 610 個。
  大約是三國志Ⅴ的十分之一。

## 1. 檔案清單

共 176 個檔案，555 MB，其中 21 首 BGM（WAV）約 508 MB。

| 檔案 | 內容 | 格式 | 有沒有文字 |
|---|---|---|---|
| San3.exe | 遊戲本體，2.0 MB | PE32 MFC，SteamStub（`.bind`） | **全部訊息、UI 字串、城市、寶物、戰場名**；54 個對話框 |
| San3_Launcher.exe | 啟動器 | PE32，SteamStub | 字串表、選單、28 個按鈕點陣圖 |
| SCEDATA1–6.S3 | 6 個劇本，各 69,864 bytes | 未壓縮的結構化資料 | 武將名和讀音 |
| HEXDATA.S3、HEXMASK.S3 | 戰場六角格地圖 | 二進位 | 無 |
| S3GAIJI.TTE | 外字字型 | TrueType EUDC，1,882 個字形，對應 U+E000–E757 | 163 個非空字形 |
| SAN3.HLP、SAN3.CNT | WinHelp 說明檔，1.7 MB，目錄 85 行 | HLP（壓縮）、CNT 是 Shift-JIS 文字 | 有 |
| FACES、EVENTS、HAIKEI、GAIKOU、IKKIBG、IKKISTL1/2、ITEMS、FRAMES、SHOKI、四季、MAP00–67、MMAP 等 | 頭像、事件圖、背景、地圖 | 8 位元 BMP | 只有 **HEXINF.BMP** 有日文 |
| APPLOGO1/2、KOEILOGO、COPYRGHT | 標題、版權 | BMP | 「三國志Ⅲ」本來就是繁體，版權是英文，不用改 |
| NUMBERS.BMP | 地圖上的城市編號 | BMP | 只有阿拉伯數字 |
| OP.AVI（17 秒）、ED.AVI（91 秒）、KOEI.AVI、TESTAVI.AVI | 片頭、片尾 | 320×240 Cinepak | 只有「三國志Ⅲ」和「終」，不用改 |
| bgm01–21.wav、SE*.WAV（29 個）、TESTWAVE.WAV | 音樂、音效 | WAV | 無 |
| KOEICDA.DLL、KOEIDSND.DLL | 光榮的 CD 音軌和 WAVE 函式庫 | PE32 DLL，本身也匯入 WINMM | 無 |
| UNKOEI.EXE、RMKOEI.BIN | 解除安裝程式（RMKOEI.BIN 是 MZ 執行檔） | PE32 | 不處理 |
| San3.pdf | 日文說明書，12.6 MB | | 有，之後再處理 |
| Readme.txt、installscript.vdf | Shift-JIS 說明、Steam 登錄檔 | | 不處理 |

exe 讀寫的檔名表在 `.data` 0x4DF700–0x4DF7E0：`SceData%d.s3`、`SVData%d.s3`（存檔）、`NBData.s3`
（登錄武將）、`HexData.s3`、`HexMask.s3`、`S3gaiji.tte`，以及 0x4BD7C4 起的 BMP 和 AVI 檔名。
存檔和 NBData 在「文件」資料夾，不在遊戲資料夾。

### exe 的匯入與代理

| DLL | 函式數 | 備註 |
|---|---|---|
| WINMM | 3 | sndPlaySoundA、mciSendCommandA、timeGetTime。**代理用這個**，`src/dll/winmm.def` 已經轉發全部函式 |
| koeicda.dll、koeidsnd.dll | 9、6 | 遊戲資料夾裡的原檔。換掉就等於覆蓋原檔，所以不用 |
| KERNEL32、USER32、GDI32 | 140、163、59 | GDI 有 TextOutA、ExtTextOutA、CreateFontIndirectA、GetTextExtentPoint32A、**EnableEUDC**；USER32 有 DrawTextA、DrawTextExA、TabbedTextOutA、GrayStringA、SetWindowTextA、SetDlgItemTextA、GetDlgItemTextA、CreateDialogIndirectParamA、MessageBoxA、WinHelpA |
| WINSPOOL.DRV | 3 | MFC 的列印功能，遊戲用不到。也可以當代理，但 winmm 已經夠用 |
| comdlg32、ADVAPI32、SHELL32、COMCTL32、SHLWAPI、OLEAUT32 | 1、14、7、2、4、3 | SHELL32 有 SHGetSpecialFolderLocation 和 SHGetPathFromIDListA（存檔路徑） |

沒有匯入 version.dll。啟動器匯入 KERNEL32、USER32、GDI32、WINSPOOL.DRV、ADVAPI32、SHELL32、SHLWAPI、
OLEAUT32，所以和三國志Ⅵ一樣用 `winspool.drv` 代理（`src/launcher`）。

### DRM

- 兩個 exe 都是 SteamStub 3.1：標頭在進入點前 0xF0（San3.exe 的檔案位移 0x1DC220），簽章 0xC0DEC0DF，
  AppId 521710，flags 0（有加密）。`.text` 用 AES-256-CBC 加密，熵 8.0；`.rdata`、`.data`、`.rsrc` 是明文。
- 原進入點：遊戲 RVA 0x9835E，啟動器 RVA 0x18D89。解密副本在原進入點反組譯出 `call 0x4a49ae;
  jmp 0x49817e`，是 MSVC CRT 的形狀，表示解得正確。解法和三國志Ⅴ相同（`s5/unstub.py`）。
- 啟動器的 101 個資源有 90 個和 San6WPK_Launcher.exe 逐位元組相同。不同的是 BITMAP 200（標題圖）、
  4 個圖示、字串 9、251、626、3585、加速鍵和版本資訊。

## 2. 文字在哪裡

| 來源 | 數量 | 備註 |
|---|---|---|
| exe `.rdata` 0x4B4998–0x4CCE13 | 1,552 個字串，約 14,650 字 | 句子 822 個（約 12,000 字），標籤 730 個（約 2,600 字） |
| exe `.data` 名字表 | 600 個武將欄位、46 城、13 寶物、22 戰場 | 見下 |
| SCEDATA1–6.S3 | 531 個武將欄位 | 劇本一 531 人，劇本六 205 人 |
| 對話框（RT_DIALOG） | 54 個，465 個字串，221 種，約 1,000 字 | 另有 MFC 對話框 3 個、16 個字串 |
| 字串表（RT_STRING） | 89 個，約 1,700 字 | 全是 MFC 內建訊息（列印、檔案錯誤），平常看不到 |
| 選單 | 1 個 | MFC 預設的「ﾌｧｲﾙ／新規作成」，畫面上不顯示 |
| 啟動器 | 109 個字串，約 2,000 字 | `launcher_tc.tsv` 有 110 列，幾乎全部能沿用 |
| 圖片 | HEXINF.BMP 有 6 種標籤；RT_BITMAP 1661–1664 有 4 個毛筆字 | 見下 |
| 說明檔 | SAN3.HLP，85 個目錄項 | 見待決問題 |

### exe 的訊息字串

- 格式就是 C 字串，換行用 `\n`（340 個字串有換行）。1,212 個只有一行，339 個兩行，1 個三行。
  每行最多 29 字，大多在 20 字以內。
- printf 參數：`%s` 290 個、`%d` 66 個、`%lu` 5 個、`%u` 5 個、`%2d`、`%ld` 各 1 個。名字靠 `%s` 代入，
  沒有三國志Ⅴ、Ⅵ那種 MESSAGE 檔和 part 代入。
- 控制碼只有 `ESC C n`（顏色），共 4 個字串，例如 0x4B7858 `1.承知する 2.拒否する \x1bC%d3.条件提示…`。
  0x4205E0 有一個 `%` 範本展開器，用 0x4DE104 的表代入名字，0x420580 計算長度時會跳過 `ESC xx`。
  `tools/extract_exe_strings.py` 會排除含控制字元的字串，這 4 個要另外補。
- 參照：pointer 1,002、push 487、mov-imm 214，**refused 58**。refused 多半是編譯器把字面字串展開成
  dword 複製，例如 0x441E82 用 4 個 mov 把「よろしいですか？」接到緩衝區。這種只能原地改，長度不能超過原文。
- 主要的訊息函式是 0x40D840、0x40D8A0、0x40D900（wvsprintfA 寫進 0x104 bytes 的堆疊緩衝區，再交給
  0x40D720），以及 0x441DB0、0x46F2B0 等外層包裝。**譯文展開後不能超過 255 bytes**。

### 名字

- **SCEDATA*.S3**：第一個武將名在檔案位移 0x49C，之後每 62 bytes 一筆，共 531 筆。名字欄 7 bytes
  （最多 3 個全形字加 NUL），後面是 8 bytes 的半形讀音。武將編號在 6 個劇本裡固定，所以 531 種名字就是
  全部。檔頭第一個位元組是版本號，0x4530C0 檢查它是不是 5；不符就顯示「このデータは使用できません」。
  **沒有看到檢查碼**。
- 載入程式 0x452FBB–0x453189：`fopen(…, "rb")`，fread 0x11968 bytes，再把資料拆進 `.data` 的表。
  存檔 `SVData%d.s3` 走同一段程式。
- **exe `.data` 的表**（`.data` 沒有加密，DLL 載入時就能改）：

  | 表 | 位址 | 筆數 × 大小 | 名字位置 |
  |---|---|---|---|
  | 武將 | 0x4E0980–0x4EBBA0 | 600 × 0x4C | +0x3B 名字 7 bytes，+0x42 讀音 8 bytes |
  | 寶物 | 0x4EBBA0–0x4EBCD8 | 13 × 0x18 | +0x09，最長「孫子の兵法書」「遁甲天書三巻」12 bytes |
  | 城市 | 0x4EBCD8–0x4ED040 | 46 × 0x6C | +0x5D 名字 7 bytes，後面接讀音 |
  | 戰場 | 0x4ED040–0x4ED2A8 | 22 × 0x1C | +0x0B（白狼山、官渡、五丈原…陽平関） |
  | 勢力 | 0x4EE850–0x4EED3C | 21 × 0x3C | 沒有名字 |

  城市、寶物、戰場名**只在 exe 裡**，劇本檔和存檔都沒有。武將表會被劇本或存檔蓋掉，但改它也不花什麼工夫。
- 和三國志Ⅵ的表比對：531 個武將名中，有 365 個直接對上 `names_officers.tsv` 或 `proper_nouns.tsv`，
  166 個對不上。對不上的有兩種：一是新字形或外字，例如毋丘倹和毌丘倹、`F045` 瑁（蔡瑁）；
  二是三國志Ⅵ沒有的人，例如喬瑁、厳白虎、車胄、韓胤、麹義、牛輔、胡赤児、伍瓊、宋忠、王子服、呉子蘭、
  張達、范疆、沙摩可、金環結、董荼奴、朶思王、孫冀等。
- 名字欄只有 3 個字：KOEI 已經把金環三結截成「金環結」、朵思大王截成「朶思王」。
- 讀音是半形片假名：武將 8 bytes、城市約 7 bytes。對話框 163 的「ﾅﾏｴ」、156 的「ﾄｼ」標籤會顯示讀音。

### 外字（S3GAIJI.TTE）

- 有字形的是 F040–F0A0（96 個漢字）和 F0CC–F151（67 個符號：圓圈數字 21–70、箭頭、○、企、特、計）。
  F040–F0A0 和三國志Ⅵ是同一套光榮外字，同一個碼對到同一個字（瓚、昱、彧、郃、蒯、傕、邕、汜……犍）。
- 遊戲實際用到 45 個碼，都在 F040–F07C：SCEDATA 42 個，exe `.data` 另外有 F060 邳（下邳）、
  F069 釭（青釭の剣）、F06A 涪（涪城）。符號區在 exe 字串、對話框和劇本裡都沒有出現。
- `tools/data/gaiji.tsv` 還沒收的 8 個：F045 蔡（蔡瑁、蔡和、蔡中、蔡勲、蔡陽、蔡邕）、F053 顗（張顗）、
  F065 璝（劉璝）、F071 莒（韓莒子）、F074 惲（荀惲）、F076 琪（秦琪）、F079 蕤（橋蕤），
  以及 F07C（劉□，字形像「晙」，**待查證**）。

### 對話框

- 54 個對話框，其中 50 個用 `ＭＳ Ｐゴシック` 9pt，4 個 MFC 對話框用 `MS Shell Dlg`。
  `tools/rsrc.py` 的 FONTS 已經涵蓋這兩種。
- 控制項：Static 387、Button 246、自訂類別 `VOCtrl` 101（遊戲自己畫的區域，裡面的文字像「武将顔」
  「勢力地図」大概只是佔位字）、Edit 20、up-down 15、**SysListView32 7**、trackbar 2、tab 1、ListBox 1。
  和三國志Ⅵ一樣有 list view，`docs/notes/list-small-font.md` 的處理方式適用。
- 有些字串是執行時才替換的版面樣板，例如「○○○様、○○○にご命令を」「２９９年　冬　１２月」「夏侯惇」。
- 劇本名在對話框 145：霊帝没し董卓の暴政極まる 189年……姜維、亡き孔明の志を継ぐ 235年，共 6 個。

### 圖片裡的字

- **HEXINF.BMP**（108×400，戰場資訊框）：対、守、攻（4 組）、総兵士数、軍資金、兵糧。
- exe RT_BITMAP **1661 君主、1662 軍師、1663 太守、1664 放浪君主**，是毛筆字標籤。前三個已經是正體字，
  只有 1664 要看用詞決定。exe 另外 214 個點陣圖是部隊、旗、箭頭、一騎討動畫，沒有字。
- 啟動器的 28 個按鈕點陣圖和三國志Ⅵ逐位元組相同，可以直接套三國志Ⅵ已經畫好的圖。BITMAP 200 是標題圖，
  只有「三國志Ⅲ」和英文版權，不用改。

## 3. 文字怎麼畫到畫面上

| 位址 | 做什麼 |
|---|---|
| 0x448ED0 | 建立全域字型：LOGFONTA 高度 -11、-12、-14，粗細 400，`lfCharSet=0x80`（SHIFTJIS），`lfPitchAndFamily=0x32`，字型名取自指標表 0x4DF708（ＭＳ Ｐゴシック）和 0x4DF710（ＭＳ Ｐ明朝）。初始化程式在 0x4B2C60–0x4B2D10 |
| 0x5060E0、0x5060D4 | 實際用到的只有 Ｐゴシック -14（15 處）和 -12（3 處）。-11 和明朝的 3 個字型只有建構和解構 |
| 0x440DE0 → 0x449D10 | 訊息視窗：以對話框範本 134 建立 modal 對話框 |
| 0x440CF1–0x440D25 | 訊息視窗的 OnPaint：選入 0x5060E0，`DrawTextA(dc, s, -1, rect, 0x804)`；換行全靠字串裡的 `\n` |
| 0x45C8FD、0x44ADDA、0x45B7F3 | 其他 DrawTextA（0x45B540 是在矩形裡畫字的函式，0x41E0C1 和 0x44DF01 會呼叫它） |
| 0x4854E5、0x485501、0x485526、0x48555E | MFC CDC 的 TextOut、ExtTextOut、TabbedTextOut、DrawTextEx 包裝（都是虛擬函式，經 vtable 呼叫） |
| 0x484F5E、0x484FAD、0x4850D3 | MFC 的 GetDlgItemText、SetDlgItemText、SetWindowText |
| 0x479EC4 | `EnableEUDC(FALSE)`；`RegCreateKeyExA(HKCU, "EUDC\\932")`；`RegSetValueExA("SystemDefaultEUDCFont", <遊戲資料夾>\S3gaiji.tte)`；`EnableEUDC(TRUE)`。路徑在 0x4486F8 組成 |

- **畫字只走 GDI**：除了 NUMBERS.BMP 的城市編號和 HEXINF.BMP 的標籤，遊戲沒有自己的點陣字。
  三國志Ⅵ的 CreateFontIndirectA、DrawTextA、ExtTextOutA、TextOutA、TabbedTextOutA、GrayStringA、
  GetTextExtentPoint32A 掛鉤可以直接涵蓋所有文字。
- **字型**：全部是比例字型。Ｐゴシック 換成 PMingLiU（新細明體），和三國志Ⅵ一樣。
- **前導位元組判斷**：遊戲自己只有兩處。
  - 0x43E360：判斷 81–9F 或 E0–FC，只在 0x449884 被呼叫，用來比對視窗文字並去掉結尾的 `\n`。
    自訂碼的前導位元組 85、86、F0–F9 都在範圍內，所以沒問題。
  - 0x420580：用 `movsx` 做有號比較，看起來把 0x80 以上的位元組當單位元組。只在 0x42066A
    （`%` 範本）被呼叫，影響範圍要在 spike 裡確認。
  - 另外，CRT 會用 GetACP（0x49FFC8）建 `_mbctype`。在繁中 Windows（ACP 950）上，A1–DF 的半形片假名會被
    當成前導位元組，所以譯文裡不要留半形假名，讀音也一樣（見待決問題 1）。
- **可用的自訂碼**：遊戲畫字全經過 DLL，只要碼是兩個位元組、前導位元組在 81–9F 或 E0–FC 就行。
  三國志Ⅵ的碼段（85、86 列加上 F0A2–F9FC，`tools/codetable.py`）可以照用。F0CC–F151 雖然在 TTE 裡有字形，
  遊戲沒有用到，經 DLL 畫字時也不會用到 EUDC 字型。外字 F040–F0A1 照三國志Ⅵ的作法，對到真正的 Unicode 字。
- **固定寬度與行數**：沒有固定寬度。訊息視窗不會自己換行，行寬由字串裡的 `\n` 決定。原文每行最多 29 字，
  而 -14 px 的新細明體和Ｐゴシック的全形字寬差不多，所以譯文照原文斷行就可以，不用另外排版。
  Static 控制項會自己換行，用 dialog_fit 處理。
- **存檔路徑與 Shift-JIS**：0x452856 呼叫 `SHGetSpecialFolderLocation(0, CSIDL_PERSONAL)`，0x452866 呼叫
  SHGetPathFromIDListA，再用 sprintf 套 0x4C0A9C 的 `%s\Koei\35th\三國志Ⅲ\%s`，接著以 CreateDirectoryA
  逐層建立資料夾（0x4528B5、0x4528DB、0x452901）。「國」是 `9A A0`，A0 不是合法的 Big5 第二位元組；
  「Ⅲ」是 `87 56`，在 cp950 會變成造字區的字。所以在繁中 Windows 上，資料夾名會變成亂碼，或根本建不起來，
  和三國志Ⅵ是同一個問題。`docs/notes/save-path.md` 的路徑掛鉤可以照用（CreateFileA、CreateDirectoryA、
  GetFileAttributesA、DeleteFileA、MoveFileA、FindFirstFileA、GetTempFileNameA、SHGetPathFromIDListA，
  exe 都有匯入）。三國志Ⅲ自己用 CreateDirectoryA 建資料夾，不走 `system("mkdir")`。
- **資料檔改向**：劇本用 CRT fopen 開，BMP 等檔案用 MFC CFile 開，兩條路最後都呼叫 exe 匯入的 CreateFileA
  （0x4A6D9F、0x4894B6）。所以三國志Ⅴ的「改讀 `<game>\san3cht\`」掛鉤可以涵蓋 SCEDATA 和 HEXINF.BMP。
  exe 裡的點陣圖用 FindResourceA 和 LoadResource 載入（9 處），三國志Ⅵ從 DLL 自己的資源提供替換的作法可以照用。
- **輸入**：新武將登錄（對話框 143、144）的姓名和讀音是 ANSI Edit。讀取走 MFC 的 GetDlgItemTextA（0x484F5E），
  **三國志Ⅵ的 DLL 沒有掛這個函式**，要補上，否則 IME 打的字會以 cp950 位元組進到遊戲。
- **其他 A 函式**：MessageBoxA 1 處（0x47F826）、CreateWindowExA 1 處、WinHelpA 4 處、InsertMenuItemA 1 處、
  ModifyMenuA 1 處、CharUpperA 1 處（MFC 比對路徑），都在 MFC 裡。

## 4. 沿用計畫

| 項目 | 沿用方式 |
|---|---|
| `src/dll/san6cht.c`、`codec.c`、`winmm.def`、`forwards.S` | 主體照用：比照 `src/dll5` 另開 `src/dll3`，共用 codec.c。要補 GetDlgItemTextA、資料檔改向（從 san5cht.c 搬）和 exe `.data` 名字表的改寫 |
| `tools/codetable.py`、`gaiji.tsv` | 碼段照用；外字表補 8 個字；輸出 san3cht.tbl |
| `tools/extract_exe_strings.py`、exe_tc／exe_refs 流程 | 照用（在解密副本上抓到 8,910 個候選字串，2,699 個有參照）；另外補 4 個含 ESC 的字串和 58 個只能原地改的字串 |
| `tools/rsrc.py`、`extract_rsrc.py`、`build_rsrc.py`、`check_rsrc.py`、dialog_fit、dialog margins、list-small-font | 照用。三國志Ⅲ和三國志Ⅵ一樣是 MFC 對話框程式 |
| `src/launcher`、`launcher_tc.tsv`、`launcher_bitmaps.py` | 照用：90 個資源相同，只要補 4 個字串和版本資訊 |
| `tools/ls11.py`、`msg.py`、`build_message.py`、`message_parts.tsv` | **用不到**：沒有 LS11，也沒有 MESSAGE 檔 |
| `tools/build_names.py` | 要寫三國志Ⅲ版：SCEDATA 的 62 bytes 紀錄（名字 7 bytes、讀音 8 bytes），加上 exe `.data` 的 4 張表 |
| 名字和用語 | `names_tc.tsv`、`proper_nouns.tsv`、`term_decisions.tsv`、`name_fixes.tsv` 照用；新的約 170 個名字要查證並註明出處 |
| `tools/gaiji_sheet.py` | 照用，已經用它畫出 S3GAIJI.TTE 的字表 |
| 圖片工具 | 新做：HEXINF.BMP（8 位元 BMP）和 RT_BITMAP 1664 |

### 工作順序

1. **spike**：從 san6cht.c 做出 `san3cht`（winmm 代理）。先只放字碼表、字型替換、畫字掛鉤、路徑掛鉤和
   log，在 Parallels 確認五件事：主選單（對話框 139）和訊息視窗的中文、外字名（公孫瓚）、存檔資料夾
   `文件\Koei\35th\三國志Ⅲ` 的存讀、SCEDATA 改向後能載入、0x420580 那條 `%` 範本路徑的長度計算。
2. 字碼表 san3cht.tbl 和外字表補 8 個字（F07C 要先查證）。
3. 名字：SCEDATA1–6 的 531 人、exe `.data` 的 46 城、13 寶物、22 戰場，以及讀音的處理（待決問題 1）。
4. exe 字串約 1,550 個：抽出、翻譯、在記憶體中改寫。
5. 對話框 54 個（221 種字串）、MFC 字串表 89 個；跑 dialog_fit。
6. 啟動器：套三國志Ⅵ的譯文和按鈕圖，補 4 個字串。
7. 圖片：HEXINF.BMP 和 BITMAP 1664。
8. 說明檔和 PDF 說明書之後再處理。

### 風險與未知

- `_mbctype` 跟著 ACP：在繁中 Windows 上，留下的半形假名會被 CRT 和 MFC 的多位元組函式拆錯。
  三國志Ⅵ也是這樣，譯完就沒有半形假名，只剩讀音要處理。
- 0x104 bytes 的格式化緩衝區：譯文代入名字後超過 255 bytes 會溢位。檢查工具要算最長展開長度。
- 58 個 refused 參照只能原地改，譯文不能比原文長。
- 名字欄只有 3 個字（7 bytes），寶物名 12 bytes。
- 讀音有沒有拿來排序武將清單，靜態看不出來。
- VOCtrl 自繪區的文字矩形是固定的，要看實機截圖。
- 遊戲每次啟動都會寫 `HKCU\EUDC\932\SystemDefaultEUDCFont`，原版就這樣。在繁中系統上只影響 cp932 的
  EUDC，DLL 不必處理。
- WinHelp：Windows 10、11 沒有 WinHlp32，原版的「ヘルプ」和「？」按鈕本來就打不開說明。

## 5. 待決問題

1. **讀音欄**（武將 8 bytes、城市約 7 bytes，半形片假名，對話框的「ﾅﾏｴ」「ﾄｼ」會顯示）怎麼處理？
   建議：清空讀音，把這兩個標籤也改成空白。實機如果發現清單靠讀音排序，再改填拼音縮寫（ASCII，7 字以內）。
   不建議用注音：注音是全形字，8 bytes 只放得下 4 個符號。
2. **3 字名字欄**：「金環結」「朶思王」這類 KOEI 截短的名字，要照截短的寫法，還是改成三國志Ⅵ的全名？
   建議：照截短的寫法，只轉成正體字（朶→朵）。欄位放不下第 4 個字，要放就得動到存檔格式。
3. **新用語**：放浪君主（RT_BITMAP 1664 和對話框）、陸指／水指、史実／仮想（模式）、旗揚げ、民忠、
   以及對話框把「走舸」誤寫成「走苛」的兩處。建議：放浪君主→流浪君主、陸指→陸戰、水指→水戰、
   史実→史實、仮想→虛構、旗揚げ→起兵、民忠照用，走苛一律改成走舸。結果記進 `term_decisions.tsv`。
4. **說明檔 SAN3.HLP**（85 個目錄項，現代 Windows 打不開）要不要翻？建議：不翻。按鈕維持原樣；
   之後如果做中文 PDF 說明書，再考慮讓 DLL 把 WinHelpA 導向它。
5. **MFC 內建字串**（字串表 89 個、3 個 MFC 對話框，都是列印和檔案錯誤訊息，平常看不到）要不要翻？
   建議：翻，但歸到最低優先度。量小（約 1,800 字），而且一旦出錯，玩家看到的就是這些訊息。
