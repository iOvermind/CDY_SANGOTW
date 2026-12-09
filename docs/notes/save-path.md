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

## 沒有處理

GetPrivateProfileStringA/WritePrivateProfileStringA、LoadLibraryA、GetDriveTypeA、SHGetFileInfoA、
Get/SetFileSecurityA、檔案對話框和 DragQueryFileA 沒有翻譯。只有遊戲安裝在含非 ASCII 字的資料夾時，
這些函式才會受影響。

log 的 `path` 行記錄前 300 次路徑轉換。
