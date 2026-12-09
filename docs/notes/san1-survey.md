# 三國志（Steam `San1`）繁中化調查

只讀分析，沒有修改 `original/San1` 的任何檔案。位址是載入後的虛擬位址（ImageBase 0x400000，沒有 ASLR，
DllCharacteristics 0、沒有 reloc）。程式碼位址取自 scratch 裡的解密副本，解密副本和分析腳本都只放在
scratch（`unstub.py`、`unpack.py`、`fdcodec.py`、`d88.py`、`fat.py`），不進 repo。

## 結論

- **San1.exe 是 PC-9801 模擬器**，不是原生 Win32 遊戲，也不是 DOS 程式本身。遊戲是 1987 年 PC-98 版
  三國志（MS-DOS 2.11、16 位元），兩片 2HD 磁碟映像加密壓縮後放在 exe 的資源 `BIN/FD`。模擬器的字型、
  BMP 字型表、D88 映像、`98E` 存檔格式和 Neko Project II 的做法一樣，推測是以它為基礎。
- **遊戲資料全在 exe 裡**：資源格式已完全解開（LZSS + 三段 XOR + CRC-32，金鑰是 `三國志` 的 Shift-JIS），
  Python 版編解碼器重新打包後，exe 自己的解碼函式能接受（已在模擬器內驗證）。所以可以由 DLL 攔資源 API，
  改讀子資料夾裡的 `FD`，exe 和 DRM 都不動。
- **畫字只有一個來源可控**：模擬器開機時把 JIS 每一列用 `CreateFontA("ＭＳ ゴシック")` + `TextOutA` 畫成
  2048×2048 的字型表，載入固定位址 0x65DDB8 的 font ROM。PC-98 遊戲寫進文字 VRAM 的 JIS 碼都從這裡取字形。
  DLL 掌握這張表就能讓任何 JIS 碼顯示任何中文字，比三國志Ⅴ、Ⅵ 更自由。另外遊戲在圖形畫面用自帶的
  KANJIF.DAT 點陣（約 316 字），這部分要重畫。
- **文字量很小**：PC-98 主程式約 441 個字串、4,843 個全形字，州說明 15 篇 1,464 字，武將 255 人，
  加起來不到三國志Ⅴ 的 5%。
- 代理 DLL 用 `winmm.dll`（遊戲匯入 21 個 midi/joy 函式），三國志Ⅵ 的轉送產生器可以照用；啟動器 101 個資源
  有 90 個和三國志Ⅵ 相同。
- 新增的工作和風險集中在 16 位元程式的原地改字串（不能變長）、KANJIF.DAT 的圖形字，以及存檔：
  模擬器把整片 B 碟存成檔案，並以原映像的 CRC 比對，中文版映像的 CRC 不同，日文存檔會被忽略，
  同名檔案還會被覆蓋，所以 DLL 要把存檔改名。

## 1. 檔案清單

`original/San1` 只有 5 個檔案，16.2 MB。

| 檔案 | 大小 | 內容 |
|---|---|---|
| San1.exe | 1,433,160 | PC-98 模擬器，PE32 i386，SteamStub（`.bind` 0x1F690）；`.rsrc` 含遊戲磁碟 |
| San1_Launcher.exe | 1,973,832 | 啟動器，MFC，SteamStub |
| san1.pdf | 14,793,341 | 日文說明書 |
| Readme.txt | 5,159 | Shift-JIS 說明（2016 年 12 月版） |
| installscript.vdf | 628 | 寫 `HKCU\Software\KoeiTecmo\35th\San1\Install`，並對 San1.exe 設相容旗標 `VISTARTM` |

### San1.exe

| 區段 | VA | 虛擬大小 | 熵 | 說明 |
|---|---|---|---|---|
| .text | 0x401000 | 0x3C100 | 8.0 | SteamStub 加密 |
| .rdata | 0x43E000 | 0x67BA | 6.0 | 明文，含 IAT |
| .data | 0x445000 | 0x3A535C | 4.2 | 檔案內只有 0x7000，其餘是 BSS（font ROM、模擬的 PC-98 記憶體） |
| .rsrc | 0x7EB000 | 0xF0EFC | 7.85 | 明文，`BIN/FD` 佔 767,860 bytes |
| .bind | 0x8DC000 | 0x1F690 | 8.0 | SteamStub（進入點 0x8DC310） |

匯入：WINMM 21（joyGetNumDevs、joyGetPos、midiIn*/midiOut*）、DDRAW 1（DirectDrawCreate）、DSOUND 1（序號 1）、
COMCTL32 1（_TrackMouseEvent）、KERNEL32 74、USER32 56、GDI32 12、SHELL32 3。GDI 只有 CreateFontA 和
TextOutA 兩個文字函式（各 1 個呼叫點：0x41A851、0x41A8A0），USER32 有 DrawTextA（設定對話框的按鍵名稱，
0x418E59 等 3 處）、MessageBoxA 4 處、CreateWindowExA 1 處、CreateDialogParamA 1 處、WINNLSEnableIME（0x43179A，
關掉 IME）。沒有 SetWindowTextA、GetWindowTextA。

**代理 DLL 候選**：WINMM、DDRAW、DSOUND 都不是 KnownDLL。建議用 `winmm.dll`，和三國志Ⅴ、Ⅵ 一樣，
`src/dll/gen_forwards.py` 產生的完整轉送表涵蓋這 21 個函式。`ddraw.dll` 只要轉 1 個函式，可作備案。
COMCTL32 走 SxS，不能用。

**DRM**：SteamStub 3.1，與三國志Ⅴ 相同。標頭在進入點前 0xF0（XOR 鏈，簽章 0xC0DEC0DF），flags 0，
原進入點 RVA 0x31DC9，`.text`（0x1000–0x3E000）用 AES-256-CBC 加密。`s5/unstub.py` 不用改就能解出，
OEP 反組譯是 `push 0x60; push 0x43e330; call 0x434ec0`（MSVC CRT `__SEH_prolog`），表示解得正確。
`.rdata`、`.data`、`.rsrc` 都是明文。

**PE 資源**（全部 1041 日文）：

| 資源 | 內容 |
|---|---|
| BIN/CFG（56 B） | 加密設定，解開 158 B，+4 是 `三國志`（Shift-JIS），複製到 0x44A500；這串字同時是 FD 和存檔的**解密金鑰**、視窗標題和存檔資料夾名 |
| BIN/FD（767,860 B） | 兩片磁碟映像 |
| MENU 102 | `画面モード(&S)`、`設定(&C)`、`タイトルに戻る(&T)`、`終了(&X)` |
| DIALOG 103 `設定` | 字型 `ＭＳ Ｐゴシック`；`サウンド(&S)`、`音質(&Q)`、`低`、`高`、`※タイトルに戻ると有効になります`、`テンキーの割り当て`、`リセット(&R)`、`※上のテンキーを選択して割り当てる／キーを押してください`、`OK`、`キャンセル` |
| ICON 1–4、GROUP_ICON 101、VERSION 1 | 版本資訊 `三國志`、`(C)1985-2016 コーエーテクモゲームス` |

### BIN 資源的格式

`0x4137A0` 讀資源：`u32 版本=1, u32 原長, u32 CRC, u8 salt`，0x0D 起是資料。

1. `0x42E950` 解密：種子 = `~(0xFF ^ key[0] ^ … ^ salt)`（沒有金鑰時是 `~salt`），再依序做三段：
   LCG 金鑰流 XOR（`e=((e<<12)+0x24D69) % 0xAE529`）、依前一個位元組 `(b>>2)&7` 的位元旋轉、和前一個密文位元組 XOR。
2. `0x42E660` 解壓：Okumura LZSS（4 KB 環、起點 0xFEE、長度 3–18）。
3. `0x42E830` 檢查：CRC-32，多項式 0x04C11DB7、MSB 先、初值和結尾取反。

CFG 不用金鑰，FD 用金鑰 `三國志`（0x4138A0、0x413C00）。Python 版（scratch `fdcodec.py`）解出的結果和在
unicorn 裡執行 exe 原函式的結果逐位元組相同；只用 literal 重新打包（2,884,441 B）後，exe 的原函式也能解開，
CRC 相符。

FD 解開 2,563,936 B，是兩片 D88（各 1,281,968 B，2HD，77 柱 × 2 面 × 8 磁區 × 1,024 B）：

| 磁碟 | 檔案（FAT12，NEC 2.00 BPB） |
|---|---|
| A ディスク | IO.SYS、MSDOS.SYS、COMMAND.COM（2,189，Y.S.A 的啟動殼）、**SANMAIN.EXE**（56,928）、SANGOKU.OVL（65,104）、PACKDATA.DAT（199,680）、USKCG.SYS（2,304）、CONFIG.SYS（`device = ramdisk.sys 90`）、RAMDISK.SYS、OPN.COM、SANMUS.COM、RAMCOPY.EXE、KANJIF.DAT（40,768）、**STRING.DAT**（8,704） |
| B ディスク（卷標 `三国志Ｂ`） | PICDATA.DAT（210,944）、**SAVEDATA**（293,940） |

D88 標頭的名字 `A ディスク`、`B ディスク` 會出現在模擬器的「ドライブ」選單（0x413B07 AppendMenuA）。

### 模擬器寫出的檔案

存檔資料夾是 `<文件>\KOEI\35th\三國志\`（0x40F886 SHGetSpecialFolderLocation(CSIDL_PERSONAL)、0x40F896
SHGetPathFromIDListA、0x40F923 CreateDirectoryA；`KOEI` 0x43FC2C、`35th` 0x43FC20、標題 0x44A500）。
裡面有 `セーブ(ディスク#%d).DAT`（0x43FBC0，整片磁碟，格式是 `98E\0` + 版本 1 + 0x48 處的原映像 CRC + 原長 +
CRC + salt + 加密 LZSS，0x413E90 讀）和 INI `設定.DAT`（0x43FCA0，鍵名 `ドライブ1`、`表示位置X`、`テンキー0` 等，
**鍵名不能翻**）。

## 2. 文字在哪裡

| 來源 | 數量 | 編碼和位置 |
|---|---|---|
| SANMAIN.EXE 的字串 | 441 個，4,843 全形字，日文漢字 532 種 | Shift-JIS、NUL 結尾，0x5872–0xDC53（MZ 映像只到 0x4AE0，後面是 overlay），153 個含 ESC 序列，56 個含 printf 格式 |
| STRING.DAT | 15 篇州說明，1,464 字 | Shift-JIS，0x400 起每篇 512 B，每行 18 字、6–7 行；6 篇用到外字 |
| SAVEDATA 的武將 | 255 人 × 5 個劇本 + 10 個存檔欄 | JIS 碼、小端 16 位元，3 字（6 B）+ 前面 8 B 半形片假名讀音，紀錄 34 B |
| SAVEDATA 的州名 | 14 州 | 同上 |
| KANJIF.DAT | 約 316 個字 | 0x3800 起 JIS 碼表（小端），0x4000 起 16×16 點陣；圖形畫面的「命令表、春夏秋冬、州地図、戦場、君主、放浪」和人名用字 |
| USKCG.SYS | 63 個外字 | `u16 數量` + 每字（`u16 JIS 碼` + 32 B 點陣），0x7621–0x765F |
| 模擬器 UI | 選單 4、對話框 12、`.rdata` 約 25 | 見上；`.rdata` 0x43FBA8–0x43FD68 |
| 啟動器 | 和三國志Ⅵ 相同的 90 個資源，加字串 128、4001、10002、10003、57344 | 標題 `三國志`、`三国志の起動環境設定` |
| 圖片 | PACKDATA.DAT、PICDATA.DAT | PC-98 點陣（PACKDATA 開頭是 320×200），格式未解，標題字樣可能在這裡 |
| SANGOKU.OVL | 沒有 Shift-JIS 字串 | 推測是戰鬥 overlay 的程式碼 |

合計約 **6,300 全形字**的文字加 255 個人名、14 個州名、約 316 個圖形字。

### SANMAIN.EXE 的字串

- 例：`\x1b=70RANDOM SEED を入力してください\x1bT`、`%s 様､捕虜 %s \nをどうしますか。\n1:頚を切る 2:逃す\n`、
  `ご命令を\n １：移動       ２：旗揚げ  ３：隠遁\n ４：様子を見る ５：中断`。
- 控制碼是 PC-98 主控台的跳脫序列：`ESC = 列 行`（列、行各加 0x20）299 次、`ESC T`、`ESC R`、`ESC ) 0`（漢字模式）、
  `ESC *`（清畫面）。換行是 `0A`，程式不自動換行。
- 每行的位元組數：0–9 的 310 行、10–19 的 292、20–29 的 190、30–39 的 29，最長 78（80 欄畫面）。
- 字串用近指標參照，所以中文要**原地取代、不超過原長**，短的補 NUL 或空白。中文通常比日文短。
- `%s` 代入人名（JIS 轉回 Shift-JIS 後輸出）和「%d 國」（遊戲共 58 國、14 州）。

### 武將和外字

- 255 個名字中 91 個用到外字碼 0x7620–0x766C，例如袁紹是 `[7620]紹`、公孫瓚是 `公孫[7622]`。USKCG.SYS 只定義
  0x7621–0x765F，0x7620 和 0x7660–0x766C 由哪裡載入還沒找到。
- 名字欄只有 3 個字。中文名都在 3 字以內，不受影響。
- SAVEDATA = 300 B 存檔標籤（10 × `KOEI.GAME   1987-04-20  13:00 `）+ 10 個存檔欄（各 22,904 B）+
  5 個劇本（各 12,920 B，0x37FDC 起）。存檔欄的初值是劇本的複本，一樣要翻。

## 3. 文字怎麼畫到畫面上

### 字型表（font ROM）

| 位址 | 做什麼 |
|---|---|
| 0x41A5F0 | 清 0x65DDB8–0x6DEB38，呼叫 0x41AE30（字型名 0x43FB68 `ＭＳ ゴシック`），再由 0x41B200 把 BMP 載入 font ROM |
| 0x41AE30 | 建 2048×2048 單色 BMP（`BM`、0x8003E B），第 0 列 ANK、第 1–0x5F 列 JIS 0x21–0x7F |
| 0x41A900 | 組一列 94 個 Shift-JIS（經 0x410E60 由 JIS 轉換）；0x4486B8 的表把 0x22–0x2D 列的空碼換成 `8140`，跳表 0x41AA58 把 0x2E、0x2F、0x74–0x78、0x7D–0x7F 整列換成空白，0x4F、0x7C 列部分空白 |
| 0x41A7A0 | `CreateFontA(h, w, 0,0, 400, 0,0,0, SHIFTJIS_CHARSET, 0,0, 3, 1, face)`，`TextOutA(dc, 0, 0, 一列, strlen)`（0x41A8A0），GetDIBits 取點陣 |
| 0x41B01A–0x41B1E0 | TextOutA 之後再用 0x41AAD0 改寫部分格子（0x44B8E8、0x44B8D0、0x44B894 三張表），和 0x4487F8 起內建的 ANK 圖形字 |
| 0x41B200 | BMP 轉 font ROM：漢字 0x65DDB8、ANK 8×8 0x6DDDB8、ANK 8×16 0x6DE5B8 |

- TextOutA 一次畫**整列 94 字**，每次啟動只呼叫 96 次，呼叫順序固定（第 n 次是 JIS 第 0x20+n 列）。
- PC-98 遊戲經 MS-DOS 主控台（Shift-JIS 轉 JIS）或直接寫文字 VRAM 輸出文字，模擬器畫文字層時從 font ROM 取
  16×16 點陣。遊戲用 I/O 埠寫 CG RAM 的外字（0x76、0x77 列）也存在這裡。所以除了 KANJIF.DAT 和圖片，
  **畫面上的漢字全部來自這張表**。
- 固定寬度：全形 16×16、半形 8×16，文字畫面 80×25。

### DLL 怎麼換字

建議 DLL 在字型表建好之後（例如第一次呼叫 DirectDrawCreate 或 PeekMessageA 時），直接把中文字形寫進 0x65DDB8 的
font ROM：

- cp932 有、Unicode 相同的字照原碼，只是改用細明體重畫；
- cp932 沒有的中文字（例如「說」，cp932 只有「説」）配到下表的空列。

可用的空碼位（模擬器畫成空白、不是 CG RAM、不會被後處理改寫的列）：

| JIS 列 | Shift-JIS | 個數 | 備註 |
|---|---|---|---|
| 0x2C | 86 9F–86 FC | 94 | |
| 0x2E、0x2F | 87 9F–87 FC、88 40–88 9E | 188 | |
| 0x74、0x75 | EA 9F–EA FC、EB 40–EB 9E | 188 | 0x7421–0x7426 是 JIS 1990 字，模擬器也畫成空白 |
| 0x78 | EC 9F–EC FC | 94 | |
| 0x7D、0x7E | EF 40–EF FC | 188 | |
| 合計 | | **752** | |

- 0x28–0x2B 列也是空白，但 PC-98 硬體把 0x29–0x2B 列當半形字，模擬器的後處理也可能改寫，spike 確認前不用。
- 0x76、0x77 列是 CG RAM，遊戲執行時會寫入，不能用。
- 0x22–0x27、0x2D、0x4F、0x7C 列還有零星空碼，再加上翻完後沒人用的假名和日文漢字格子，真的不夠時可以再挪用。
  三國志Ⅵ 全部翻完只用了 258 個自訂碼，這裡的文字量更小，752 個一定夠。
- 遊戲本身怎麼判斷前導位元組還沒看（16 位元程式碼），所以 spike 要在每一個候選列各放一個字。

### 圖形畫面的字（KANJIF.DAT）

圖形模式的地圖和戰場用 KANJIF.DAT 自帶的點陣，不經過 font ROM：0x3800 起的 JIS 碼表約 316 個，0x4000 起是
16×16 點陣（共 762 格 × 32 B）。人名改了碼以後，這張表要同步改碼、重畫字形；容量和查表方式還要讀 16 位元程式碼確認。

### 存檔路徑和 Shift-JIS

- 資料夾名 `三國志` 裡的「國」是 `9A A0`，`A0` 不是合法的 Big5 第二位元組，在繁中 Windows 上 CreateDirectoryA、
  CreateFileA 會失敗，和三國志Ⅵ 的問題一樣。`docs/notes/save-path.md` 的路徑掛鉤（解碼後改呼叫 W 函式）可以照用。
  這裡要掛的只有 CreateFileA（0x406AD1、0x406B23）、CreateDirectoryA、DeleteFileA、SHGetPathFromIDListA、
  GetModuleFileNameA、Get/WritePrivateProfileStringA（`設定.DAT` 在同一個資料夾）。
- **0x44A500 的 `三國志` 也是解密金鑰**，所以不能改 CFG，視窗標題只能在 CreateWindowExA 處理。
- 存檔是整片磁碟。0x413F34 比對檔頭 0x48 的 CRC 和目前映像的 CRC（0x4139B0 算的），中文版映像不同，
  日文存檔會被忽略，模擬器寫回時還會用同一個檔名覆蓋。DLL 要把 `セーブ(ディスク#N).DAT` 改到別的檔名或子資料夾。
- 沒有文字輸入：IME 被關掉，遊戲只讓輸入數字，所以不必處理 IME。

## 4. 沿用計畫

| 項目 | 沿用方式 |
|---|---|
| `src/dll`（winmm 代理、轉送表、IAT 掛鉤、log） | 直接用 |
| `src/dll/codec.c`、ADR 0002 的路徑掛鉤 | 直接用；reserve 的執行期碼改用 F0–F9（F0 以上 PC-98 遊戲碰不到） |
| `san6cht.c` / `san5cht.c` 的 CreateFontA、TextOutA 掛鉤 | **不用**：改成「建好 font ROM 後寫入字形」，新寫約 200 行 |
| 資源替換 | **新增**：掛 FindResourceA、LoadResource、SizeofResource、LockResource，`BIN/FD` 改讀 `san1cht\FD.bin` |
| `tools/codetable.py` | 要三國志Ⅰ版：內部編碼是 JIS（存檔、KANJIF）和 Shift-JIS（字串）兩種寫法，自訂碼範圍見上表 |
| `tools/ls11.py`、`msg.py`、`build_message.py` | 用不到（沒有 LS11、沒有 MESSAGE 檔） |
| `tools/extract_exe_strings.py`、`exe_tc` 流程 | 概念照用，改成處理 SANMAIN.EXE 的 16 位元資料（原地、不變長） |
| `tools/build_names.py` | 要三國志Ⅰ版：34 B 武將紀錄、JIS 小端、3 字欄，15 份 |
| `src/launcher` | 幾乎照用：90 個資源相同，另補字串 5 個、BITMAP 200、圖示 |
| 名字和用語 | `names_tc.tsv`、`proper_nouns.tsv`、`term_decisions.tsv` 照用；255 人大多在三國志Ⅵ 的表裡，91 個外字名要先認字 |
| 對話框、清單、MFC、rsrc 工具 | 模擬器的設定對話框和選單只有十幾個字串，用三國志Ⅵ 的 W 函式翻法處理 |

新寫的工具：`tools/san1_fd.py`（CFG/FD 編解碼、D88 拆合、FAT12 原地讀寫，以 scratch 的 `fdcodec.py`、`d88.py`、
`fat.py` 為基礎，加上 round-trip 測試）、PC-98 主程式字串抽取和寫回、KANJIF.DAT 編解碼、PC-98 圖片解碼。

### 工作順序

1. **`san1_fd.py`**：解開、改一個位元組、重包，確認 CRC 和大小，加上測試。
2. **spike**：winmm 代理 + 資源替換 + font ROM 寫字。先用原樣重包的 FD 確認能開機，再改 SANMAIN 一個字串，
   用 0x2C、0x2E、0x2F、0x74、0x75、0x78、0x7D、0x7E（再加 0x29）各放一個字，在 Parallels 確認畫得出來、
   沒有變半形、沒有被覆蓋；同時確認存檔改名和路徑掛鉤。
3. 三國志Ⅰ的字碼表、DLL 的 font ROM 繪製（細明體 16 px）。
4. 名字：SAVEDATA 的 5 個劇本、10 個存檔欄和 14 州，先認出 USKCG 的外字。
5. KANJIF.DAT：碼表加點陣重畫，讓地圖上的名字一致。
6. SANMAIN.EXE 的 441 個字串（原地、不變長）。
7. STRING.DAT 的 15 篇州說明（每行 18 字）。
8. 模擬器 UI（選單、設定對話框、MessageBox、ドライブ選單、D88 碟名、視窗標題）和啟動器。
9. PACKDATA.DAT、PICDATA.DAT 的圖片格式，找出標題等有字的圖再重畫。
10. 說明書 PDF（之後）。

### 風險與未知

- 16 位元程式裡的字串只能原地改，萬一中文比日文長（例如很短的選單項），要改排版或縮寫。
- 遊戲自己的前導位元組判斷、0x29–0x2B 列會不會變半形，要實機確認。
- 外字 0x7620、0x7660–0x766C 的來源，以及遊戲執行時會不會改寫其他 CG RAM 格子。
- KANJIF.DAT 的查表方式和容量。
- 圖片格式還沒解。
- 模擬器的 font ROM 位址是靜態推得的，spike 要用 log 印出幾格確認。
- 日文存檔不能沿用（CRC 不同，而且人名在中文版的碼表裡會變字）。

## 5. 待使用者決定

1. **存檔怎麼放**：中文版存成另一個檔名（例如 `<文件>\KOEI\35th\三國志\san1cht\セーブ(ディスク#2).DAT`），
   日文存檔留著但不能在中文版讀。建議：分開放，不做轉換。
2. **字型**：font ROM 全部用細明體 16 px 重畫（含 cp932 有的字），或只畫中文專用碼、其餘保留 MS ゴシック。
   建議：全部細明體，和三國志Ⅴ、Ⅵ 一致，也不會一頁裡混兩種字體。
3. **外字**：USKCG 的 KOEI 點陣外字（瓚、彧等）是否改成自訂碼、用細明體畫。建議：改，字形才一致。
4. **武將讀音**：紀錄裡的半形片假名讀音（ﾘｭｳﾋﾞ）若在畫面上出現，要清空、保留還是改成別的。
   建議：先保留（三國志Ⅵ 也保留讀音欄），實機看到再決定。
5. **「国」的譯法**：遊戲把天下分成 58 個「国」，歸屬 14 州。建議：照遊戲譯「國」，州名照史書。
6. **資源替換算不算「子資料夾」規則**：遊戲沒有資料檔，改的是 exe 資源。建議：算，DLL 從 `san1cht\FD.bin`
   讀，exe 不動。
7. **模擬器的介面**（選單、設定對話框、錯誤訊息、ドライブ選單的碟名）要不要翻。建議：翻，`設定.DAT` 的 INI 鍵名不動。
8. **圖片**：PC-98 圖片格式未解，是否接受第一版先只翻文字、圖片之後再做。建議：接受，先做文字。
