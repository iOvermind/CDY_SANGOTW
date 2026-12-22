# 《三國志中文化》(CDY_SANGOTW) 開發說明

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

本儲存庫只發佈一個安裝程式（產品代號 `all`），內含一到六代，玩家掃描後勾選要裝的遊戲。各代仍各自記錄變更與版本，
寫進該遊戲中文資料夾的 `README.txt`；發佈的版本號、tag 與產物檔名取自 `all`：

| 產品代號 | 產品 | 遊戲資料夾 | 變更紀錄 |
| :--- | :--- | :--- | :--- |
| `san12` | 三國志、三國志Ⅱ | `San1`、`San2` | [san12/CHANGELOG.md](san12/CHANGELOG.md) |
| `san3` | 三國志Ⅲ | `San3` | [san3/CHANGELOG.md](san3/CHANGELOG.md) |
| `san4` | 三國志Ⅳ | `San4WPK` | [san4/CHANGELOG.md](san4/CHANGELOG.md) |
| `san5` | 三國志Ⅴ | `San5WPK` | [san5/CHANGELOG.md](san5/CHANGELOG.md) |
| `san6` | 三國志Ⅵ | `San6WPK` | [san6/CHANGELOG.md](san6/CHANGELOG.md) |
| `all` | 安裝程式（一到六代全部，唯一發佈的產物） | 上面全部 | [all/CHANGELOG.md](all/CHANGELOG.md) |

**建置**

建置要用本機 `original/` 的原版檔，原版檔不進版控，所以不在 GitHub Actions 建置，一律在本機打包：

```bash
tools/release.sh <輸出資料夾>            # 打包並產生校驗碼
tools/release.sh <輸出資料夾> --publish  # 再打 tag、推 tag、建 GitHub Release、上傳後複驗
```

**產物**

| 產物 | 用途 |
| :--- | :--- |
| `cdy_sangotw_all_v<版本號>_setup.exe` | 安裝程式：選 `steamapps\common`，列出一到六代和各自的狀態，打勾的就裝；被覆蓋的檔先備份到各遊戲資料夾的 `sangotw_backup` |
| `cdy_sangotw_all_v<版本號>_sha256sums.txt` | 校驗碼清單 |

不出 `portable`（`rules/RELEASE_RULES.md` §2.2 的主要產物）：免安裝版只能把做好的資料檔整個附上，等於散布原版內容，
所以這個專案出不了 portable，只出安裝程式。

安裝程式不附原版內容（`notes/no-original-plan.md`）。附加資料是我們自己的檔（DLL、啟動器、`.tbl`、`zy.txt`、`README.txt`）
加上每款遊戲一份補丁 `<遊戲資料夾>.sgp`：`tools/data/derived.tsv` 列出的每個輸出檔，安裝時從玩家的 Steam 原檔做出來
（`tools/patch_build.py` 建補丁，`src/setup/patch.c` 套用）。`tools/release.sh` 依序做：

1. `tools/spike.sh` 建好每一代的遊戲資料夾；
2. `tools/patch_build.py build` 產生補丁、`check` 再套一次並稽核（補丁裡我們的資料不可有 16 位元組以上和原版相同）；
3. `tools/setup_pack.py pack` 把自有檔和補丁接在安裝程式後面。不在 `derived.tsv`、也不是自有檔的檔案一律中止建置，
   原版檔不會混進去。新增從原版改來的圖時，跑 `tools/patch_build.py pictures <建好的資料夾>` 重寫 `derived.tsv` 的圖片列。

`README.txt` 由 `docs/<產品代號>/README.txt`（安裝與移除、資料來源）加上 CHANGELOG 的該版區塊組成，存成 UTF-8（含 BOM）、CRLF，
安裝到各遊戲的中文資料夾（例 `San6WPK\san6cht\README.txt`）。每款遊戲用它所屬產品的 `README.txt` 與版本。

檢查發佈的安裝程式（在 Mac 上，不用 Windows）：

```bash
tools/spike.sh <產品代號> <資料夾>                       # 重新建一份遊戲資料夾當基準（不含 README.txt）
src/setup/check_setup.sh <setup.exe> <資料夾>            # 拆開附加資料：自有檔逐檔比對，補丁用 patch.c 套在 original/ 比對 SHA-256
```

Release 標題 `CDY_SANGOTW all v<版本號> Release`（1.0.0 前或預發佈版為 `Pre-release`）；內文第一行是「《三國志中文化》(CDY_SANGOTW)」，接著是 `all` CHANGELOG 的該版區塊。

### 版本號

| 位置 | 欄位 | 方式 |
| :--- | :--- | :--- |
| `docs/<產品代號>/CHANGELOG.md` | `[Unreleased]` 下的第一個版本標題 | 手動（單一來源） |
| git tag、產物檔名、Release 標題、`README.txt` | — | 自動（`tools/release.sh` 從 CHANGELOG 取） |
