# 對話框左右留白：執行時量，不寫死

## 結論

對話框實際畫多寬由 Windows 與 MFC 決定，建置時的字型模型猜不準。409 (武將資訊浮動窗格)
在 150% 縮放下左留白 13 px、右只有 11 px 左右，模型卻算出左右各 15 px。所以：

- `tools/dialog_fit.py` 只負責「字放得下」：控制項太窄就加寬，必要時加寬對話框。
  `dialog_geometry.tsv` 一律由它產生，不手改。
- 左右對稱交給 DLL 在執行時量（`src/dll/san6cht.c` 的 dialog margins 一節）。

## DLL 怎麼做

1. 掛 `CreateDialogIndirectParamA`（MFC 4.2 的 modal 與 modeless 對話框、CDialogBar 都經過它），
   由 `FindResourceA`/`LoadResource` 記下的範本指標得知對話框 id，記下建立時的視窗大小。
2. 對話框收到 `WM_WINDOWPOSCHANGED`（經 `CallWindowProcA`/`DefWindowProcA`/`DefDlgProcA` 掛鉤看到）
   後，用 timer 等版面排完再量：
   - 可見區 = 對話框 client 與每一層父視窗 client 的交集。
   - 內容左 = 可見子控制項最小的 left，略過 x <= 1 的（如頭像）與伸到右緣的框；內容右 = 最大的 right。
   - 左留白 = 內容左 - 可見區左；右留白 = 可見區右 - 內容右。
3. 只對「我們的範本、是子視窗 (WS_CHILD)、右留白較窄」的對話框加寬，每個視窗一次，只加不減：
   改 CDialogBar 的 `m_sizeDefault`（物件 +0x78，由 exe 的 `CWnd::FromHandlePermanent` 0x6dd13e
   取得，呼叫前核對機器碼、`m_hWnd` 與建立時大小），再送 `WM_SIZE` 給外框讓 MFC `RecalcLayout`。
   浮動外框 (CMiniDockFrameWnd) 每次重排都依 `m_sizeDefault` 定寬，所以改這裡才持久。
4. 每種對話框的留白寫進 `result\san6cht.log`，數值變了才再寫，例如（數字為推算）：
   `dialog 409 in AfxControlBar42s: client 245 wide, shows 2..240, controls 11..235, margins 9/5; grows`

## 為什麼只動子視窗

modal 對話框的 client 就是範本大小，畫出來與範本一致。exe 可量的 136 個對話框中只有 8 個範本本身左右對稱，
57 個差 2 DLU 以上，是原設計；把它們硬改對稱會改掉官方版面。被裁掉右邊的是 MFC 浮動窗格的外框，
所以只修這種。log 會列出所有對話框，日後若別處也不對稱再擴大範圍。

## 待實機確認

- 409、410、422 的 log 是否出現 `grows`，之後再量一次是否左右相等。
- `WM_WINDOWPOSCHANGED` 確實經過被掛的函式（log 沒有任何 `dialog` 行就是沒有）。
- 加寬後外框只閃一下、拖曳停靠後仍保持寬度。
