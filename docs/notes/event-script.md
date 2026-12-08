# 事件訊息的說話者

事件劇本不在任何 .S6 資料檔裡，而是寫死在 exe 的程式碼裡。`tools/event_speakers.py` 從解密後的記憶體映像 `work/dump/san6_dump.bin` 讀出每一句事件訊息是旁白還是對話、由誰來說，輸出到 `work/jp/event_speakers.tsv`。

## 格式

每個事件是一個函式，裡面用 switch 依步驟編號分派，每個 case 顯示一則訊息：

```
push <part*1000+record>        ; 訊息編號
mov  ecx,[ebp-4]
call 0x57DA8E                  ; 從 MESSAGE.S6 取出訊息
push eax
mov  ecx,[ebp+0Ch]
call 0x6DC83F                  ; 放進訊息視窗
mov  r,[ebp+10h]
mov  dword [r], <speaker>      ; 說話者寫進呼叫者給的指標
[call <setter>]                ; 只有臨時人物才有
jmp  <switch 結尾>
```

- 訊息編號是 `part*1000 + record`。`0x57CBE0` 用 `id / 1000` 選 part、`id % 1000` 選 record，所以 36028 就是 `p36-r028`。
- `speaker = -1` 是旁白，不畫頭像和名字。
- `0..549` 是 SNDATAxx.S6 武將表（0x17D04 起，每筆 650 bytes）的索引。550 個 id 在各劇本檔裡的名字都一樣。
- `650..665` 是臨時人物欄位。case 裡接著呼叫一個 setter，把姓、名和頭像編號填進這個欄位，例如 `push 0x29D; push 0; push "文官"; push 651; call SET_PERSON`。setter 可能是獨立的小函式，也可能直接寫在 case 裡。南華老仙、文官、兵士、使者等等都是這樣來的。`0x609B98` 起有一整排這種 setter。

## 怎麼證明的

1. exe 的檔名表 `0x774268` 指向 `MESSAGE.S6`，載入它的類別在 `0x619B60`。
2. 在 .text 裡搜尋 `push 36000..36293`，每一筆後面都接著 `call 0x57DA8E`，總共 308 個 case，涵蓋 part 36 的全部 294 筆 record。重複出現的 14 筆 record 在兩處給的說話者都一樣。
3. 用 capstone 反組譯這 308 個 case，指令形狀只有 8 種，都是上面那個模式。腳本用 byte pattern 比對，也剛好抓到 308 個。
4. 對照執行紀錄 `spike4/result/san6cht.log`：`p36-r026` 是旁白（沒有畫名字），`r028` 和 `r030` 畫的名字是「兵士」，`r029` 是「劉焉」，`r032` 到 `r033` 是劉備、張飛，跟腳本的輸出一致。腳本另外給出 `r015` 是張譲（officer 302），`r016` 是文官（欄位 651）。

## 其他 part

同一個模式也出現在 part 26–34、37–39、43、44、52、57–60、63、64，腳本會一併輸出。part 36–39、59、63、64 是全部涵蓋，其餘 part 只涵蓋一部分，剩下的 record 沒有用這個模式，還沒追。有 24 則對話的說話者是 `?`：它們用的臨時欄位是在別的地方設定的，或是 setter 把頭像編號放在區域變數裡，腳本認不出來。另外有 2 筆 record 被好幾個事件共用，說話者不同，標成 `conflict`。part 36 沒有上述任何一種情況。

說話者既然由程式碼決定，就不必再去 EVTANM.S6 或其他資料檔裡找劇本。EVTANM.S6 的內容沒有另外檢查。
