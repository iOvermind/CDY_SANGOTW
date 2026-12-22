# 《三國志中文化》(CDY_SANGOTW) 三國志Ⅲ（san3）變更紀錄

本檔案記錄三國志Ⅲ中文化（產品代號 `san3`）所有值得使用者知道的變更。其他代的變更見 `docs/<產品代號>/CHANGELOG.md`。

格式依 [Keep a Changelog](https://keepachangelog.com/zh-TW/1.1.0/)，版本號依語意化版本
（見 `rules/VERSION_RULES.md`）。日期格式為 `YYYY-MM-DD`。

## [Unreleased]

---

## [0.2.0] - 2026-12-23

### Changed (變更)
- 改用安裝程式 cdy_sangotw_all_v<版本號>_setup.exe（一個安裝程式含一到六代，掃描後勾選要裝的遊戲），不再提供免安裝的 zip。安裝程式不附原版遊戲的內容，中文化的資料檔在安裝時從你電腦上的 Steam 版原檔做出來；檔案跟 Steam 版對不上的遊戲不能勾選，並列出對不上的檔名。
- README.txt 改放在中文化資料夾裡，說明安裝與移除。
- 授權改為 PolyForm Noncommercial License 1.0.0（只限非商業用途），寫在 README.txt。

---

## [0.1.0] - 2026-12-22

首次建立變更紀錄；之前的驗證版（spike）沒有回填，這一版列出目前已提供的主要功能。

### Added (新增)
- Steam 版三國志Ⅲ的畫面、選單、訊息與劇本資料改成繁體中文。
- 「畫面」選單可以放大 1～4 倍，預設照螢幕大小自動選。
- 「速度」選單可以把遊戲加快到 1、2、4、8、16 倍，選擇會記住。
- 新武將登錄只要填姓名，不必填讀音。
