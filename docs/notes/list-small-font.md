# 列表欄位「可...」：欄寬量測字串的字碼

## 結論

都市武將情報等 10 種列表的欄寬不是寫死的像素，而是執行時量出來的：遊戲把欄寬表的字數 n
換成 n+1 個「驪」，以 `LVM_GETSTRINGWIDTHA` 請 list-view 量字串寬度，量到多少就設多寬。
「驪」在 exe 裡是 Shift-JIS `E9 8B`。在繁中 Windows 上 comctl32 用 CP950 把 A 字串轉成
Unicode，`8B` 不是合法的 Big5 第二位元組，量到的不是一個全形字，所以每欄都只有原本約 7 成寬，
兩個字的欄位畫不下兩個字，DrawText 的 `DT_END_ELLIPSIS` 就畫成「可...」。

字型與繪製程式都沒有錯。1999 年官方更新改的是這幾個量測字串：把 `E9 8B` 換成 Big5 的「茵」
(`AF F4`)，一、二字欄的字串開頭換成「朱」(`A6 B6`)。

## 三個 exe 的位址

| | Steam (dump) | 台灣 CD 1998-11 | 台灣更新 1999-10 |
|---|---|---|---|
| DrawItem (owner-draw 列表) | 0x55b311 | 0x54b06b | 0x551525 |
| 建欄位 (其一，共 10 份) | 0x553870 | 0x543bc0 | 0x549ff0 |
| GetStringWidth (`0x1011`) 包裝 | 0x417c00 | 0x417410 | 0x417680 |
| 量測字串 n=1 | 0x75cd04 `驪驪` | 0x73aac4 `E98B E98B` | 0x746d24 `朱茵` |
| n=2 | 0x75ccfc `驪驪驪` | 0x73aabc `E98B`×3 | 0x746d1c `朱茵茵` |
| n=4 | 0x75ccf0 `驪`×5 | 0x73aab0 `E98B`×5 | 0x746d10 `茵`×5 |
| 其他 n：重複 n+1 次 | 0x75ccec `驪` | 0x73aaac `E98B` | 0x746d0c `茵` |

三份 exe 的 10 個建欄位函式都 push 這四個字串 (Steam 0x417627 … 0x67cd67)。

## 怎麼確認的

- DrawItem：CD 與 1999 正規化位址後逐指令相同，Steam 也只差 MFC vtable 位移
  (DrawText 在 `+0x70` 對 `+0x68`)。字型就是 DC 裡 comctl32 選入的 list-view 字型，
  函式本身不建立、不選字型；文字矩形 = 欄位矩形左右各縮 2 px，格式 `DT_SINGLELINE |
  DT_VCENTER | DT_END_ELLIPSIS`，對齊取自 LVCOLUMN.fmt (`0x8026` = 靠右)。
- 字型相關 API (CreateFontIndirectA、SystemParametersInfoA、GetStockObject、GetObjectA、
  WM_SETFONT) 在 CD 與 1999 的呼叫點數量與前後指令都一樣；對話框樣板字型都是 新細明體 9pt
  (Steam 為 ＭＳ Ｐ明朝 9pt，rsrc 已換成 新細明體)。
- 建欄位函式在 CD 與 1999 之間只有被 push 的字串內容不同。
- spike7 截圖：兩字欄約 26 px，四字欄約 45 px，換算每個「驪」約 8.7 px；12 px 的字兩個加
  左右各 2 px 要 28 px，所以全部變成「…」。量對時兩字欄應為 3×12 = 36 px。
- 「IE 小字補丁」與 IE 的關係只是推測：較新的 comctl32 先把 A 字串轉成 Unicode 再量寬度，
  非法的 Big5 字因而變窄，與名稱相符，但沒有 1998 年的執行環境可以驗證。

## 修正

`src/dll/san6cht.c` 的訊息表多一列：`LVM_GETSTRINGWIDTHA` 視為遊戲文字輸入，用 codec
解成 Unicode 後改送 `LVM_GETSTRINGWIDTHW`。「驪」被量成一個全形字，欄寬回到 KOEI 設計的
(n+1) 個全形字，與 1999 年換成「茵」的效果相同，不必改 exe。

## 待實機確認

都市武將情報的兩字欄應約 36 px 寬、不再出現「…」；san6cht.log 會出現
`SendMessageA msg=1011 ... path=W 驪驪驪` 之類的行。
