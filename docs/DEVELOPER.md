# 《三國志中文化》(CDY_SANGOTW) 開發者文件

## 6. 原版日文：設定開發環境

儲存庫不帶光榮原版的日文（清點見 `notes/jp-text-inventory.md`）。`tools/data` 的翻譯表只留鍵和譯文，日文欄每格是
`~` 加 12 位雜湊（`tools/jptable.py`）；建置要的日文從你自己的原版檔讀回來，放在不進版控的 `work/jp/`。

1. 把 Steam 版的六個遊戲資料夾放進 `original/`：`San1`、`San2`、`San3`、`San4WPK`、`San5WPK`、`San6WPK`（原樣複製，不改）。
2. 把 3～6 代解密後的執行檔記憶體映像放進 `work/dump/`：`san3_dump.bin`、`san4_dump.bin`、`san5_dump.bin`、`san6_dump.bin`
   （SteamStub 解開後的映像，RVA 等於檔案位移；DLL 在遊戲資料夾有 `result\want_dump` 時會寫出這個映像）。
3. 讀回日文：

```bash
.venv/bin/python -I tools/extract_jp.py original work/jp      # 寫 work/jp/strings.tsv
python3 -I tools/jptable.py check                              # 確認追蹤的表沒有日文
```

抽取器照每列的鍵（rva、資源 id、PC-98 磁碟位移；名字表用名字欄本身）去讀，讀到的字要和記號的雜湊相同，
版本不同的原檔會在這裡失敗，不會建出錯的東西。沒跑抽取器就建置，讀表的工具會停下來提示要先跑。

工具讀表用 `jptable.read(path)`（或 `jptable.open_(path)`），得到日文填回去的完整內容；寫表用
`jptable.write(path, text)`，日文進 `work/jp/strings.tsv`、表裡只寫記號。審閱紀錄（`work/review/`）和譯者用的
專名表（`work/glossary/`）帶有繁中光碟版的官方文字，也只留在 `work/`。

## 7. 建置與產物

本儲存庫只有一個產品、一個版本號、一個發佈：一個安裝程式，內含一到六代，玩家掃描後勾選要裝的遊戲。
變更紀錄只有 `CHANGELOG.md` 一份，條目以主題（安裝程式、授權、各代）分群，主題清單在它的檔頭。

| 遊戲資料夾 | 遊戲 | `tools/spike.sh` 的代號 | `README.txt` 的來源 |
| :--- | :--- | :--- | :--- |
| `San1`、`San2` | 三國志、三國志Ⅱ | `san12` | `readme/san12.txt` |
| `San3` | 三國志Ⅲ | `san3` | `readme/san3.txt` |
| `San4WPK` | 三國志Ⅳ 威力加強版 | `san4` | `readme/san4.txt` |
| `San5WPK` | 三國志Ⅴ 威力加強版 | `san5` | `readme/san5.txt` |
| `San6WPK` | 三國志Ⅵ 威力加強版 | `san6` | `readme/san6.txt` |

**建置**

建置要用本機 `original/` 的原版檔，原版檔不進版控，所以不在 GitHub Actions 建置，一律在本機打包：

```bash
tools/release.sh <輸出資料夾>            # 打包並產生校驗碼
tools/release.sh <輸出資料夾> --publish  # 再打 tag、推 tag、建 GitHub Release、上傳後複驗
```

**產物**

| 產物 | 用途 |
| :--- | :--- |
| `cdy_sangotw_v<版本號>.exe` | 安裝程式：選 `steamapps\common`，列出一到六代和各自的狀態，打勾的就裝；被覆蓋的檔先備份到各遊戲資料夾的 `sangotw_backup` |
| `cdy_sangotw_v<版本號>_sha256sums.txt` | 校驗碼清單 |

不出 `portable`（`rules/RELEASE_RULES.md` §2.2 的主要產物）：免安裝版只能把做好的資料檔整個附上，等於散布原版內容，
所以這個專案出不了 portable，只出安裝程式；只有一種產物，檔名照 `rules/RELEASE_RULES.md` §2.1 省略形式欄。

安裝程式不附原版內容（`notes/no-original-plan.md`）。附加資料是我們自己的檔（DLL、啟動器、`.tbl`、`zy.txt`、`README.txt`）
加上每款遊戲一份補丁 `<遊戲資料夾>.sgp`：`tools/data/derived.tsv` 列出的每個輸出檔，安裝時從玩家的 Steam 原檔做出來
（`tools/patch_build.py` 建補丁，`src/setup/patch.c` 套用）。`tools/release.sh` 依序做：

1. `tools/spike.sh` 建好每一代的遊戲資料夾；
2. `tools/patch_build.py build` 產生補丁、`check` 再套一次並稽核（補丁裡我們的資料不可有 16 位元組以上和原版相同）；
3. `tools/setup_pack.py pack` 把自有檔和補丁接在安裝程式後面。不在 `derived.tsv`、也不是自有檔的檔案一律中止建置，
   原版檔不會混進去。新增從原版改來的圖時，跑 `tools/patch_build.py pictures <建好的資料夾>` 重寫 `derived.tsv` 的圖片列。

`README.txt` 由 `docs/readme/<代號>.txt`（安裝與移除、資料來源，`{version}` 換成版本號）加上「【這一版】」組成：
`CHANGELOG.md` 該版區塊裡主題是這款遊戲、「安裝程式」或「授權」的條目。存成 UTF-8（含 BOM）、CRLF，
安裝到各遊戲的中文資料夾（例 `San6WPK\san6cht\README.txt`）。該版有條目沒寫主題、或主題不在清單上，`tools/release.sh` 會停下來。

檢查發佈的安裝程式（在 Mac 上，不用 Windows）：

```bash
tools/spike.sh <代號> <資料夾>                           # 重新建一份遊戲資料夾當基準（不含 README.txt）
src/setup/check_setup.sh <安裝程式> <資料夾>                 # 拆開附加資料：自有檔逐檔比對，補丁用 patch.c 套在 original/ 比對 SHA-256
```

tag 是 `v<版本號>`；Release 標題 `CDY_SANGOTW v<版本號> Release`（1.0.0 前或預發佈版為 `Pre-release`）；內文第一行是「《三國志中文化》(CDY_SANGOTW)」，接著是 `CHANGELOG.md` 的該版區塊。

### 版本號

單一來源：`docs/CHANGELOG.md` 裡 `[Unreleased]` 下的第一個版本標題。

| 位置 | 欄位 | 方式 |
| :--- | :--- | :--- |
| `docs/CHANGELOG.md` | `[Unreleased]` 下的第一個版本標題 | 手動（單一來源） |
| 安裝程式視窗的版本字樣 | `src/setup/setup.c` 的 `VERSION`（`src/setup/build.sh <版本號>` 帶入） | 自動 |
| 各遊戲的 `README.txt` | 第一行與「【這一版】」 | 自動 |
| 產物檔名、git tag、Release 標題 | — | 自動 |

以上「自動」的都由 `tools/release.sh` 從單一來源取得，不要手改。
