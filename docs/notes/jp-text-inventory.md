# 原版日文清點（2026-12-22）

儲存庫要公開，不能帶光榮原版的日文文字。這份清點列出 git 追蹤的檔案裡哪裡有原版日文、誰寫誰讀、現在怎麼處理。
做法：表格只留鍵（rva、資源 id、位移）與譯文，日文格換成雜湊記號；日文由 `tools/extract_jp.py` 從開發者自己的
Steam 原檔（`original/`）與解密執行檔（`work/dump/`）重新讀出，寫到不進版控的 `work/jp/strings.tsv`（設定見
`../DEVELOPER.md`「原版日文」）。

## 換成記號的表（`tools/jptable.py` 的 `TABLES`）

日文欄（表頭 `jp` 或 `jp_*`）每格存 `~` 加日文 UTF-8 的 SHA-1 前 12 位。工具用 `jptable.read()`／`open_()` 讀，
得到的內容和改之前的表逐位元組相同；寫表用 `jptable.write()`。

| 表 | 日文欄 | 列數 | 日文從哪裡讀回（extract_jp.py） | 誰寫 | 誰讀日文 |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `exe_tc.tsv` | jp | 1291 | `san6_dump.bin` 的 rva，NUL 結尾字串 | `exe_merge.py` | `exe_tc.py`（建 `exe_tc.h`，比對原字串、算槽位）、`check_choice_labels.py`、`exe_review_html.py` |
| `san3_exe_tc.tsv` | jp | 1474 | `san3_dump.bin` 的 rva | `san3_exe.py merge` | `san3_build.py`（經 `exe_tc.load`）、`san3_copies.py` |
| `san4_exe_tc.tsv` | jp | 1146 | `san4_dump.bin` 的 rva | `san5_exe.py merge`（`SANGOTW_GAME=san4`） | `san4_build.py`（經 `san5_exe.load`） |
| `san5_exe_tc.tsv` | jp | 499 | `san5_dump.bin` 的 rva | `san5_exe.py merge` | `san5_build.py` |
| `rsrc_tc.tsv` | jp | 2013 | `san6_dump.bin` 的 MENU／DIALOG／STRINGTABLE（`rsrc.py` 的鍵） | `rsrc_official.py --apply` | `build_rsrc.py`、`check_rsrc.py`、`codetable.py`、`rsrc_official.py` |
| `san3_rsrc_tc.tsv`、`san4_rsrc_tc.tsv`、`san5_rsrc_tc.tsv` | jp | 572、5、10 | 各代 dump 的資源 | 手寫 | `build_rsrc.py`、`san3_build.py` |
| `launcher_tc.tsv`、`launcher_san1_tc.tsv`…`launcher_san5_tc.tsv` | jp | 109、各 5 | 各代 `*_Launcher.exe` 的資源 | 手寫 | `src/launcher/build.sh` → `build_rsrc.py` |
| `san1_tc.tsv`、`san2_tc.tsv` | jp | 631、1072 | `SanN.exe` 的 BIN/FD 磁碟 A，主程式的字串（`pc98_text.strings`） | `pc98_text.py extract` | `pc98_text.py apply` |
| `san1_kanjif.tsv` | jp | 17 | 1 代磁碟 A 的 `SANMAIN.EXE` 位移（JIS，`pc98_names.decode`） | 手寫 | `pc98_kanjif.py` |
| `san2_open_tc.tsv` | jp | 7 | 2 代磁碟 A 的 `OPEN.EXE` 位移 | 手寫 | `san2_opening.py` |
| `names_tc.tsv` | jp（鍵） | 1241 | 6 代劇本、存檔、登錄武將的名字欄（`build_names.fields`） | `build_names.py extract` | `build_names.py`、`pc98_names.py known`、`san5_names.py known` |
| `names_officers.tsv` | jp_surname、jp_given、jp_courtesy | 532 | 6 代 `SNDATA*.S6` 武將欄（`extract_names.officers`） | `extract_names.py` | `san5_names.py`、`align_cd_strings.py`、`build_glossary.py` |
| `san1_names.tsv`、`san2_names.tsv` | jp（鍵） | 269、370 | 磁碟 A／B 的名字欄（`pc98_names.fields`） | `pc98_names.py extract` | `pc98_names.py apply` |
| `san3_names.tsv` | jp（鍵） | 611 | `san3_dump.bin` 的名字表（`san3_build.TABLES`） | 手寫 | `san3_build.py` |
| `san4_names.tsv`、`san4_names_manual.tsv` | jp（鍵） | 746、242 | `san4_names.records()`（資料檔與 dump） | `san4_names.py draft` | `san4_names.py`、`san4_build.py`、`msg_batch.py` |
| `san5_names.tsv` | jp（鍵） | 579 | `san5_names.records()`（資料檔與執行檔） | `san5_names.py draft` | `san5_names.py`、`san5_build.py`、`san4_names.py`、`msg_batch.py` |

名字表的日文本身就是鍵：記號當鍵，讀回時拿所有名字欄的雜湊去對。共 8080 個不同的日文字串，全部讀得回來（2026-12-22 實測）。

## 移出 git、只留在 `work/` 的表

不是建置的輸入，又帶繁中光碟版的官方文字，整份移到 `work/`（本機留著原檔，內容沒變）：

| 原路徑 | 新位置 | 內容 | 誰寫／讀 |
| :--- | :--- | :--- | :--- |
| `tools/data/exe_review.tsv`（2191 列） | `work/review/exe_review.tsv` | jp、official（光碟版）、決定、tc、note | `exe_merge.py` 寫；`exe_review_html.py` 讀 |
| `tools/data/rsrc_review.tsv`（2013 列） | `work/review/rsrc_review.tsv` | jp、official、ours_before、決定、tc、note | `rsrc_official.py` 寫讀；`rsrc_review_html.py` 讀 |
| `tools/data/proper_nouns.tsv`（1075 列） | `work/glossary/proper_nouns.tsv` | 專名表 jp、tc（光碟版名稱）、kind | `build_glossary.py` 寫；`msg_batch.py`（經 `games.py`）、`check_names.py`、`align_cd_strings.py`、`san5_names.py known` 讀 |
| `tools/data/names_misc.tsv`（1349 列） | `work/glossary/names_misc.tsv` | Steam／光碟版欄位配對 jp、tc、alternatives | `extract_pairs.py` 寫；`build_glossary.py` 讀 |

這四份要重做都要光碟版（`work/old_patch/`、`work/cd_san6/`），所以不放進抽取器；需要時用原來的工具在本機重做。

## 清掉日文欄的表

圖片上的字（日文是看圖抄下來的，原檔裡沒有可讀的字串），日文欄留空、表頭不變；工具只拿它印紀錄與預覽標籤：

| 表 | 列數 | 讀的工具 |
| :--- | ---: | :--- |
| `sprite_tc.tsv` | 93 | `sprite_images.py` |
| `san6_map_names.tsv` | 51 | `san6_map_names.py` |

## 留著的日文（短引用或執行時要比對的字）

| 位置 | 內容 | 為什麼留 |
| :--- | :--- | :--- |
| `term_decisions.tsv`（30 列） | 我們決定的術語，每列一個詞（夢 → 理想、兵糧 → 軍糧）加說明 | 單詞決定，不是原版文字 |
| `image_tc.tsv`（3 列） | 標題圖兩個標籤：パワーアップキット、歴史シミュレーションゲーム | `launcher_bitmaps.py` 用它當鍵；兩個標籤 |
| `gaiji.tsv` example、`san5_gaiji.tsv` note | 外字的例名（公孫瓚）與讀音（ｺｳｿﾝｻﾝ） | 史名與讀音，一字一例 |
| `name_fixes.tsv` | 光碟版名字的錯字（孔冑 → 孔伷），9 列 | 史名 |
| `message_tc/`、`san4_message_tc/`、`san5_message_tc/`、`san4_premsg_tc/` 的 notes | 譯者筆記引一兩個日文詞（おれ、わらわ）；共 212 列，tc 欄沒有日文 | 註解短引用；jsonl 沒有原文欄 |
| `docs/notes/*-translator-brief.md`、`*-survey.md`、`message-parts.md` | 譯法對照（申し上げます → 啟稟主公）、說明用的一兩句 | 文件裡的短引用 |
| 程式碼：`san6_toolbars.py`（工具列按鈕名約 45 個）、`san4_graph.py`、`san1_pictures.py`、`san3_exe.py` 的 `ESCAPED`（4 句）、`san5_names.py` 的 `MANUAL`（史名） | 標籤、執行時比對用的原字 | 一處幾個標籤或執行時必需 |

## 只留長度與雜湊的比對（DLL 不帶原字）

DLL 改字前要確認那裡還是原版的字，現在只比長度與 FNV-1a 32 位元雜湊（`src/dll/digest.h`，Python 版是
`tools/exe_tc.py` 的 `fnv1a`）：

| 位置 | 原本帶的 | 現在帶的 | 檢查 |
| :--- | :--- | :--- | :--- |
| 建出來的 `exe_tc.h`（3～6 代，`exe_tc.py`、`san3_build.py`、`san4_build.py`、`san5_build.py`、`san5_spike.py` 產生） | 每個被換字串、名字欄、San3 讀音欄的日文位元組 | 長度、雜湊（字串後面仍要是 NUL） | `src/dll/build.sh` 建完標頭就跑 `tools/check_digests.py header`，每個雜湊對 dump 驗過 |
| San3 的 `g_copy_sites`（編譯器內聯的複製） | 原指令位元組 `orig` | `orig` 的雜湊；`keep` 是 DLL 要執行的指令，照留 | 同上 |
| `src/dll98/san98cht.c` 的 `g_ui`（模擬器介面 19 句） | 日文 | UTF-16 字數與雜湊 | `src/dll98/build.sh` 跑 `check_digests.py ui`，對 `San1.exe`、`San2.exe` 驗過 |

沒改的：`CodePatch`、`g_san6_code` 這類比對幾個 x86 指令位元組的地方，不是文字。

`tools/release.sh` 打包前跑 `tools/scan_jp.py`：拿 `work/jp/strings.tsv` 全部日文與模擬器 19 句
（`check_digests.py labels` 從玩家的 `San1.exe`、`San2.exe` 讀出）去搜打包區裡我們自己的檔案
（`tools/data/derived.tsv` 沒列的），Shift-JIS 與 UTF-16LE 都搜；找到帶假名的就不出版。只有漢字的命中
（如 委任、三國志）可能就是我們的中文，列出不擋。改之前的建置有 2701 個帶假名的原字串，改後 0。
