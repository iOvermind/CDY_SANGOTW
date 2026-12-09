# 遊戲內只有一種編碼，在 Windows 邊界轉換

遊戲內的每個位元組字串都是 Shift-JIS 加上**字碼表**的自訂碼，稱為內部編碼。非用這種編碼不可，因為遊戲的文字引擎照 Shift-JIS 判斷前導位元組，又把 0xA1–0xDF 當成單位元組片假名，Big5 的前導位元組會和它衝突。

文字離開遊戲、交給 Windows 的 A 函式時，DLL 把內部編碼解成 UTF-16，再改呼叫 W 函式；Windows 透過 A 函式把文字交回遊戲時，DLL 把 UTF-16 編回內部編碼。起因是製作新武將畫面的「敷嫣1 (184 ):」：exe 用 A 函式把 Shift-JIS 的「ｼﾅﾘｵ%d (%3d年) :」交給控制項，Windows 以 cp950 解讀，就變成亂碼。

- **字碼表**：cp932 有的字用 cp932 原本的碼，遊戲自己的**外字**沿用 F040–F0A1（`tools/data/gaiji.tsv`），其他字才分配自訂碼，先用 0x85–0x86，再用使用者定義區 F0A2–F9FC，共 2159 個。message.s6、字串資源、exe 字串和資料檔的專名（`tools/build_names.py`）都由 `tools/codetable.py` 統一產生字碼表，所以碼不會衝突。
- **送出文字**：畫字、視窗文字、對話框項目、下拉選單與清單項目、狀態列、清單檢視、標題列、頁籤、工具提示、選單、訊息框。
- **讀回文字**：GetWindowTextA、GetWindowTextLengthA、WM_GETTEXT、CB_GETLBTEXT、LB_GETTEXT、LVM_GETITEM(TEXT)、GetMenuStringA、LoadStringA。長度以位元組計算，一律以呼叫端緩衝區的大小為上限，不會切開一個字。內部編碼和字碼表都沒有的字，寫成「？」並記錄在 log 裡。
- **遊戲自己的視窗程序**：MFC 會把視窗子類別化。訊息送給遊戲自己的視窗程序時原樣傳遞，讓遊戲讀到自己的編碼；等遊戲把訊息轉交給 CallWindowProcA 或 DefWindowProcA 時才轉換。
- **ANSI 視窗**：系統控制項如果是用 A 函式建立的，會以系統字碼頁（台灣是 cp950）保存文字。由視窗本身保存文字的控制項（靜態文字、按鈕、框架、對話框），DLL 會再用 DefWindowProcW 存入完整的 Unicode。編輯框、下拉選單和清單方塊則會自己保存文字，因此仍受 Big5 限制，例如伷在這些控制項中會變成「？」。所以 `build_rsrc.py` 的 Big5 檢查保留為警告。
- **檔案路徑**：路徑也是遊戲文字。遊戲交給 A 檔案函式的路徑解碼後改呼叫 W 函式；Windows 交回的路徑（文件資料夾、目前目錄、模組檔名、完整路徑與短路徑、找到的檔名）編回內部編碼。cp932 和字碼表都沒有的字，在這次執行中從 EB、EC、EF 開頭的空碼位配碼，路徑才能原封不動地回到 Windows。起因是存檔資料夾「三國志Ⅵ with パワーアップキット」，見 `docs/notes/save-path.md`。
- **exe 內的字串**：`tools/data/exe_tc.tsv` 依 RVA 列出要翻譯的字串，DLL 在記憶體中改寫，寫入前會先核對原文的位元組。譯文用內部編碼，不能超出原本字串的空間。

## Considered Options

- **遊戲內改用 Big5**：不採用。文字引擎會把 Big5 的前導位元組誤判為片假名。
- **字碼表涵蓋所有中文字**（spike5 以前的做法）：不採用。cp932 已經有的字沒有必要另外配碼，碼位也會不夠用。
- **把對話框改成 Unicode 視窗**（用 CreateDialogIndirectParamW 建立）：這樣就沒有 Big5 限制，但會改變 MFC 子類別化的 A/W 行為。保留為備案。

## 未解決

- 編輯器中輸入的名字，如果有 cp932 和字碼表都沒有的字，目前只會變成「？」。執行時配碼目前只用在檔案路徑（`codec_reserve`）。
- 日文語系的 Windows 會以 cp932 保存 ANSI 視窗的文字，必須把視窗改成 Unicode 才能正確顯示中文，不在這次範圍內。
- 清單檢視和工具提示如果用 LPSTR_TEXTCALLBACK，文字會從 WM_NOTIFY 回傳，這次沒有轉換，只記錄在 log 裡。
- 檔案對話框（GetOpenFileNameA）的篩選字串沒有轉換。
