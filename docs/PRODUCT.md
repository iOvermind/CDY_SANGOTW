# Product

<!-- impeccable:product-schema 1 -->

## Platform

none

（安裝程式是原生 Win32 視窗，中文化跑在遊戲自己的畫面裡，都不是 web 技術。）

## Users

- **Steam 版《三國志》的玩家**：在 Steam 買了日文的一到六代，不懂日文，想用繁體中文玩。
- **擁有者**：在 Mac 上建置、在 Windows 實機測試，發佈新版的人。

## Product Purpose

《三國志中文化》(CDY_SANGOTW) 把光榮《三國志》一到六代 Steam 版改成繁體中文：畫面、選單、訊息、劇本資料都換成中文，取名改用注音選字，讀音不再出現。

成功＝玩家執行一次安裝程式、勾選遊戲，從 Steam 啟動就是繁體中文，而且隨時能還原成原版。

## Positioning

安裝程式與儲存庫都不含原版遊戲的內容：中文化的資料檔在玩家電腦上，從玩家自己的 Steam 原檔做出來，所以只對沒改過的 Steam 版有效。

## Capabilities and Constraints

- 一個安裝程式含一到六代，掃描 `steamapps\common` 後勾選要裝的遊戲。
- 被覆蓋的原檔先備份到 `sangotw_backup`，重裝不蓋掉第一次的備份。
- 不散布原版遊戲的內容：發佈的檔案與儲存庫都不得含原版的日文或資料。
- 只限非商業用途（PolyForm Noncommercial License 1.0.0）。

## Evidence on Hand

- 各代的翻譯表與建置工具（`tools/data/`、`tools/`）。
- 沒有：原版遊戲檔（只在擁有者本機的 `original/`，不進版控）。
