# 存檔資料夾：「登録武将データ」存在しません

## 結論

遊戲把使用者資料（登錄武將 NBDATA.S6、登錄寶物、存檔 SAVEDA%02d.S6）存在
`<文件>\KOEI\35th\三國志Ⅵ with パワーアップキット\`。exe 裡的資料夾名是 Shift-JIS，
在繁中 Windows 上 A 檔案函式會用 CP950 解讀：「國」(`9A A0`)、「ワ」(`83 8F`) 的第二位元組
不是合法的 Big5，路徑轉不成正確的 Unicode，建不了資料夾也開不了檔案，所以進入遊戲時出現
「登録武将データ」存在しません。

DLL 現在把路徑當成遊戲文字處理（ADR 0002）：遊戲交給 A 檔案函式的路徑以內部編碼解碼後改呼叫
W 函式，Windows 交回的路徑再編回內部編碼。解出來的資料夾名和日文 Windows 用 cp932 解出的
完全相同，所以從日文系統搬來的資料可以直接使用。

## 遊戲怎麼找到資料夾

| 位址 | 做什麼 |
|---|---|
| 0x46b750 等 9 處 | `SHGetSpecialFolderLocation(CSIDL_PERSONAL)` + `SHGetPathFromIDListA`，再 sprintf 格式字串 (例如 0x75f0fc) |
| 0x46550e (從 0x5b4321 呼叫) | `_access(資料夾)` 失敗時以 `system()` 執行 `mkdir "<文件>\KOEI\35th\三國志Ⅵ with パワーアップキット\"` |
| 0x68a86c | `_mkdir` 只建最後一層 |
| 0x46b508 | 先以模式 3 開檔，再以模式 7 建檔；錯誤碼 4 是「存在しません」(0x46d716) |

`system()` 透過 cmd.exe 的 mkdir 一次建立中間各層，所以 DLL 只需要翻譯 `CreateProcessA` 的命令列，
不必自己建資料夾。

## 攔截的函式

- 送出路徑：CreateFileA、CreateDirectoryA、GetFileAttributesA、DeleteFileA、MoveFileA、
  GetDiskFreeSpaceA、GetVolumeInformationA、FindFirstFileA、GetFullPathNameA、GetShortPathNameA、
  GetTempFileNameA、CreateProcessA。
- 讀回路徑：SHGetPathFromIDListA、GetCurrentDirectoryA、GetModuleFileNameA、GetFullPathNameA、
  GetShortPathNameA、GetTempFileNameA、FindFirstFileA。

讀回的路徑如果有 cp932 和字碼表都沒有的字（例如使用者名稱裡的注音），`codec_reserve` 會在這次執行
中從 EB、EC、EF 開頭的空碼位配一個碼（共 462 個，第二位元組不用 `5C`），解碼時還原成原字，
所以路徑原封不動地回到 Windows。沒有選用 8.3 短檔名，因為非系統磁碟常常關閉短檔名。

## 安裝資料夾

DLL 自己的檔案（字碼表、`sanNcht.ini`、`sanNcht/` 的圖檔與字型、注音表、`result/` 的 log）也用寬字元路徑開啟，
`g_dir` 來自 `GetModuleFileNameW`。以前用 A 函式，系統字碼頁沒有的字會變成 `?`，裝在「三国志游戏」這種資料夾時
DLL 找不到自己的檔案，三到六代的中文就缺字或退回日文。啟動器的 `winspool.drv` 也一樣改過。

三國志Ⅵ 的音效指令是 `open "<安裝資料夾>\SE\SE%02d.wav"`，路徑是內部編碼，所以 `mciSendStringA` 和
`mciSendCommandA` 的 `MCI_OPEN` 解碼後改呼叫 W 函式。以前只要資料夾名含中文就回 275（找不到檔案）。
三、四、五代的音效和影片用相對檔名，不受影響。

## 三國志、三國志Ⅱ：存檔綁定磁片

模擬器的存檔 `セーブ(ディスク#n)_cht.DAT` 是一個 D88 映像，只含玩過之後有變動的磁軌，每條磁軌都是完整內容，
不是和原片的差異。標頭 0x48 是原片的 CRC，和 `FD.bin` 裡第 n 片不符時，模擬器當作沒有存檔，下次存檔就蓋掉它。
三國志的存檔磁片（第 2 片）也放武將名，所以只要改一個人名，舊存檔就會失效。

DLL 在遊戲開啟存檔前先比對（`carry_save_over`，磁片 CRC 由 `disks.h` 從 `FD.bin` 算出）。不符時把舊檔複製成
`…_cht_<舊 CRC>.DAT`，再把 0x48 改成現在的 CRC。舊存檔裡的磁軌照原樣使用，所以那個進度裡的人名仍是存檔當時的寫法。

這個做法的前提是各版 `FD.bin` 的檔案位置不變。如果以後改動磁片上 SAVEDATA 的位置或大小，就不能沿用舊存檔，
要先改 `carry_save_over`。

## 沒有處理

遊戲自己呼叫的 GetPrivateProfileStringA/WritePrivateProfileStringA、LoadLibraryA、GetDriveTypeA、SHGetFileInfoA、
Get/SetFileSecurityA、檔案對話框和 DragQueryFileA 沒有翻譯。只有遊戲安裝在含非 ASCII 字的資料夾時，
這些函式才會受影響。

log 的 `path` 行記錄前 300 次路徑轉換。
