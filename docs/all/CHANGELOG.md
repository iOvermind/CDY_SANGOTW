# 《三國志中文化》(CDY_SANGOTW) 安裝程式（all）變更紀錄

本檔案記錄一次安裝全部遊戲中文化的安裝程式（產品代號 `all`）所有值得使用者知道的變更。各代中文化本身的變更見 `docs/<產品代號>/CHANGELOG.md`。

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依語意化版本
（見 `rules/VERSION_RULES.md`）。日期格式為 `YYYY-MM-DD`。

## [Unreleased]

---

## [0.1.0] - 2026-12-22

### Added (新增)
- 選 Steam 的 steamapps\common 資料夾，自動找出底下的三國志一到六代，打勾的遊戲一次裝好中文化。
- 預設帶入這台電腦 Steam 的位置；選到 Steam 資料夾本身也會自動往下找到 steamapps\common。
- 被覆蓋的原檔先備份到各遊戲資料夾的 sangotw_backup，重裝也不會蓋掉第一次的備份。
- 內含各代中文化：三國志、三國志Ⅱ v0.1.0，三國志Ⅲ v0.1.0，三國志Ⅳ v0.1.0，三國志Ⅴ v0.1.0，三國志Ⅵ v0.1.0。
