# 《三國志中文化》(CDY_SANGOTW) 開發說明

## 7. 建置與產物

本儲存庫發佈六個產品（`rules/RELEASE_RULES.md` §2.5），各自進版、各自發佈：

| 產品代號 | 產品 | 遊戲資料夾 | 變更紀錄 |
| :--- | :--- | :--- | :--- |
| `san12` | 三國志、三國志Ⅱ | `San1`、`San2` | [san12/CHANGELOG.md](san12/CHANGELOG.md) |
| `san3` | 三國志Ⅲ | `San3` | [san3/CHANGELOG.md](san3/CHANGELOG.md) |
| `san4` | 三國志Ⅳ | `San4WPK` | [san4/CHANGELOG.md](san4/CHANGELOG.md) |
| `san5` | 三國志Ⅴ | `San5WPK` | [san5/CHANGELOG.md](san5/CHANGELOG.md) |
| `san6` | 三國志Ⅵ | `San6WPK` | [san6/CHANGELOG.md](san6/CHANGELOG.md) |
| `all` | 安裝程式（一到六代全部） | 上面全部 | [all/CHANGELOG.md](all/CHANGELOG.md) |

**建置**

建置要用本機 `original/` 的原版檔，原版檔不進版控，所以不在 GitHub Actions 建置，一律在本機打包：

```bash
tools/release.sh <產品代號> <輸出資料夾>            # 打包並產生校驗碼
tools/release.sh <產品代號> <輸出資料夾> --publish  # 再打 tag、推 tag、建 GitHub Release、上傳後複驗
```

**產物**

| 產物 | 用途 |
| :--- | :--- |
| `cdy_sangotw_<產品代號>_v<版本號>_portable.zip` | 免安裝版：遊戲資料夾（直接蓋進 Steam 的遊戲資料夾）+ `README.txt` |
| `cdy_sangotw_all_v<版本號>_setup.exe` | 安裝程式：選 `steamapps\common`，找出底下六個遊戲資料夾，打勾的就裝；被覆蓋的檔先備份到各遊戲資料夾的 `sangotw_backup` |
| `cdy_sangotw_<產品代號>_v<版本號>_sha256sums.txt` | 校驗碼清單 |

`README.txt` 由 `docs/<產品代號>/README.txt`（安裝與移除）加上 CHANGELOG 的該版區塊組成，存成 UTF-8（含 BOM）、CRLF。

Release 標題 `CDY_SANGOTW <產品代號> v<版本號> Release`（1.0.0 前或預發佈版為 `Pre-release`）；內文第一行是「《三國志中文化》(CDY_SANGOTW)」，接著是該產品 CHANGELOG 的該版區塊。

### 版本號

| 位置 | 欄位 | 方式 |
| :--- | :--- | :--- |
| `docs/<產品代號>/CHANGELOG.md` | `[Unreleased]` 下的第一個版本標題 | 手動（單一來源） |
| git tag、產物檔名、Release 標題、`README.txt` | — | 自動（`tools/release.sh` 從 CHANGELOG 取） |
