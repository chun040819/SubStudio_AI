# Apple HIG 設計規範

本專案只使用 Apple Human Interface Guidelines。不引入 Material、Fluent、Carbon 的元件、命名或版面。

## 一眼認得出來的特徵

- 灰底（`--apple-grouped-background`）上浮著白色圓角群組清單，沒有卡片陰影，靠底色分層。
- 34px 粗體大標題，主要文字 17px。
- 膠囊形按鈕、分段控制、浮動標籤列。
- 所有表面都是實色。本專案不使用 Liquid Glass：WebGL 折射與背景模糊會拖慢影片播放時的合成（見 `docs/adr/0018`）。

## 版面

| 尺寸類別 | 寬度 | 結構 |
| --- | --- | --- |
| compact | 小於 744px | 單欄。底部浮動標籤列。點清單列後推入明細，左上角是返回 |
| regular | 744px 起 | 清單＋明細兩欄。標籤列移到上方 |
| wide | 1024px 起 | 側邊欄＋清單＋明細三欄 |
| inspector | 1280px 起 | 再加一欄助理 |

- 依可用寬度選結構，不依裝置名稱。
- 內容避開安全區域與浮動標籤列：底部留 `--apple-space-96`，並設定 `scroll-padding`。
- 明細欄寬度上限 `--apple-readable`。

## 元件

- **群組清單**（`.ap-group`＋`.ap-row`）：預設容器。設定、明細、表單、選單都先考慮它，而不是卡片格線或表格。分隔線從文字起點開始，最後一列沒有線。群組標題在外側上方，說明文字在外側下方。
- **按鈕**（`.ap-button`）：一個畫面一個 prominent（`data-variant="primary"`）。其他用灰底。用樣式區分輕重，不用大小。
- **工具列**：大標題在左，動作在右，圖示鈕用灰底圓鈕（`.ap-icon-button`）。
- **分段控制**（`.ap-segmented`）：切換同一份內容的檢視。手機最多 5 段，寬螢幕最多 7 段，每段字數相近。
- **標籤列**（`.ap-tab-bar`）：只做導覽，不放動作。
- **對話框**（`.ap-sheet`）：取消在左、完成在右、標題置中。手機從底部升起。
- **開關**：只用在清單列尾端，立即生效，不需要儲存鍵。
- **勾選**：圓形勾選，不用方框。

## 工作區導覽

- 五個分頁：字幕、AI 工具、樣式、剪輯、匯出。網址是 `#/p/<專案>/<分頁>`，可重新整理、可用上一頁。
- 影片舞台永遠可見；分頁只換清單欄。助理是檢閱欄，不是分頁。
- AI 動作放在清單列，不放進頂端列。頂端列只留返回、專案名稱、儲存狀態、復原、重做、語言、助理。
- 進階控制項在用到時才出現：選取的字幕才展開編輯欄，選了範圍才出現時間軸編輯列。

## 色彩與材質

- 藍色 `--apple-tint` 代表「可以點」，不拿來當裝飾。
- 狀態用有色文字表示，不加底色標籤。同時要有文字，不能只靠顏色。
- 深色模式底色是純黑，群組是 `#1c1c1e`，越上層越亮。
- 不用 `backdrop-filter`。浮動標籤列靠實色底與 `--apple-shadow-nav` 分層。
- 影片舞台固定用 `--apple-stage`（黑），不隨主題改變。

## 字體

- 用系統字體。SF 字體的授權不允許當網頁字型提供，非 Apple 裝置會顯示該系統的字體。
- 只用 Regular、Medium、Semibold、Bold。最小 11px。
- 標題與按鈕用一般大小寫，不用全大寫。

## 不要做

- 卡片加陰影、彩色狀態標籤、FAB、底線頁籤、直角按鈕、漢堡選單。
- 同一畫面兩個 prominent 按鈕。

## 官方值與自訂值

- **官方**：系統色 RGB、字級與行高、44pt 點擊範圍、對比 4.5:1、大標題與各文字樣式、分段數量、對話框按鈕位置。
- **刻意選擇**：藍、綠、橘、紅與次要文字採官方「提高對比」那一組。預設的 `#0088ff` 配白字達不到 4.5:1。
- **自訂**：HIG 沒有公布網頁用的間距刻度、圓角、側邊欄寬度、斷點數值與陰影。這些依 8pt 慣例與系統外觀訂出，改動時不必顧慮官方文件。底色、分隔線與填色採 UIKit 常見值，未在本次擷取的頁面中列出。
- **圖示**：示範頁用自繪線條圖示。SF Symbols 只授權用在 Apple 平台的 app，網站請另選圖示。

## Token

<!-- tokens:start（由 tokens.mjs build 產生，勿手改） -->

### 色彩

| Token | 淺色 | 深色 | 用途 |
| --- | --- | --- | --- |
| `--apple-grouped-background` | `#f2f2f7` | `#000000` | 頁面底色（systemGroupedBackground） |
| `--apple-content-background` | `#ffffff` | `#1c1c1e` | 內嵌群組清單的列、對話框 |
| `--apple-tertiary-background` | `#f2f2f7` | `#2c2c2e` | 群組內再下一層，例如輸入框 |
| `--apple-label` | `#000000` | `#ffffff` | 主要文字 |
| `--apple-secondary-label` | `#6c6c70` | `#aeaeb2` | 次要文字；採 systemGray 的高對比值 |
| `--apple-separator` | `#c6c6c8` | `#38383a` | 清單列之間的髮絲線 |
| `--apple-tint` | `#1e6ef4` | `#5cb8ff` | 可點擊文字與圖示；採 systemBlue 的高對比值 |
| `--apple-tint-fill` | `#1e6ef4` | `#1e6ef4` | prominent 按鈕底色 |
| `--apple-on-tint` | `#ffffff` | `#ffffff` | prominent 按鈕文字 |
| `--apple-green` | `#008932` | `#4ad968` | 完成；開關開啟 |
| `--apple-orange` | `#c55300` | `#ffa056` | 等待 |
| `--apple-red` | `#e9152d` | `#ff6165` | 逾期、錯誤、破壞性動作 |
| `--apple-fill` | `#7676801f` | `#7676803d` | 分段控制底、灰色按鈕、選取中的側邊欄項目 |
| `--apple-segment-selected` | `#ffffff` | `#636366` | 分段控制的選取段 |
| `--apple-control-knob` | `#ffffff` | `#ffffff` | 開關圓鈕 |
| `--apple-scrim` | `#00000033` | `#0000007a` | 對話框遮罩 |
| `--apple-stage` | `#000000` | `#000000` | 影片舞台底色，兩種模式都是黑 |
| `--apple-on-stage` | `#ffffff` | `#ffffff` | 舞台上的文字 |
| `--apple-cue` | `#1e6ef459` | `#5cb8ff59` | 時間軸上的選取範圍 |
| `--apple-cut` | `#e9152d47` | `#ff616552` | 時間軸上的切除區間 |
| `--apple-cue-solid` | `#c3d8fc` | `#21425c` | 時間軸字幕塊底色（不透明，文字才清楚） |

### 字體

| Token | 字級／行高 | 字重 | 用途 |
| --- | --- | --- | --- |
| `--apple-large-title` | 34/41px | 700 | 頁面標題（h1） |
| `--apple-title-1` | 28/34px | 700 | 單窗格明細標題 |
| `--apple-title-2` | 22/28px | 700 | 明細標題（h2） |
| `--apple-title-3` | 20/25px | 600 | 對話框標題 |
| `--apple-headline` | 17/22px | 600 | 清單列標題、按鈕 |
| `--apple-body` | 17/22px | 400 | 內文、清單列、輸入框 |
| `--apple-callout` | 16/21px | 400 | 說明文字 |
| `--apple-subhead` | 15/20px | 400 | 清單列副標 |
| `--apple-subhead-emphasized` | 15/20px | 600 | 側邊欄選取項、分段控制 |
| `--apple-footnote` | 13/18px | 400 | 群組標題與註腳 |
| `--apple-caption-1` | 12/16px | 400 | 時間戳記 |
| `--apple-caption-2` | 11/13px | 600 | 標籤列文字；最小字級 |

- `--apple-font-text`：`-apple-system, BlinkMacSystemFont, system-ui, "PingFang TC", "Noto Sans TC", sans-serif`

### 間距

| Token | px | 用途 |
| --- | --- | --- |
| `--apple-space-2` | 2 | 分段控制的內縫 |
| `--apple-space-4` | 4 | 圖示與文字 |
| `--apple-space-8` | 8 | 同列元素 |
| `--apple-space-12` | 12 | 列的上下內距；控制項之間 |
| `--apple-space-16` | 16 | 列的左右內距；手機外邊距 |
| `--apple-space-20` | 20 | 平板外邊距 |
| `--apple-space-24` | 24 | 群組之間 |
| `--apple-space-32` | 32 | 區塊之間 |
| `--apple-space-44` | 44 | 頁尾留白 |
| `--apple-space-96` | 96 | 避開浮動標籤列 |

### 斷點與柵格

| 斷點 | 最小寬度 | 欄數 | Gutter | 外邊距 | 版面 |
| --- | --- | --- | --- | --- | --- |
| `compact` | 320px（20rem） | 4 | 16 | 16 | 單欄，底部浮動標籤列 |
| `regular` | 744px（46.5rem） | 8 | 20 | 20 | 清單＋明細，頂部浮動標籤列 |
| `wide` | 1024px（64rem） | 12 | 24 | 24 | 側邊欄＋清單＋明細 |
| `inspector` | 1280px（80rem） | 12 | 24 | 24 | wide 之外再加助理檢閱欄 |

### 圓角

| Token | px | 用途 |
| --- | --- | --- |
| `--apple-radius-small` | 8 | 圖示底板 |
| `--apple-radius-control` | 12 | 輸入框 |
| `--apple-radius-group` | 26 | 內嵌群組清單、側邊欄 |
| `--apple-radius-sheet` | 34 | 對話框 |
| `--apple-radius-capsule` | 9999 | 按鈕、分段控制、標籤列 |

### 陰影

| Token | 淺色 | 用途 |
| --- | --- | --- |
| `--apple-shadow-nav` | `0 8px 32px #0000001f` | 浮動標籤列 |
| `--apple-shadow-segment` | `0 1px 4px #0000001f` | 分段控制選取段、開關圓鈕 |
| `--apple-shadow-sheet` | `0 16px 64px #00000033` | 對話框 |

### 組件尺寸

| Token | 滑鼠（px） | 觸控（px） | 用途 |
| --- | --- | --- | --- |
| `--apple-control` | 36 | 44 | 按鈕、分段控制、輸入框 |
| `--apple-row` | 44 | 52 | 清單列最小高度 |
| `--apple-sidebar-row` | 36 | 44 | 側邊欄項目 |
| `--apple-tab-bar` | 62 | 62 | 手機浮動標籤列 |
| `--apple-sidebar` | 200 | 200 | 側邊欄寬度（影音工作區需要較寬的舞台） |
| `--apple-icon` | 22 | 22 | 圖示 |
| `--apple-readable` | 640 | 640 | 可讀寬度上限 |
| `--apple-sheet` | 480 | 480 | 對話框寬度 |
| `--apple-panel` | 360 | 360 | 工作區清單欄與助理欄寬度 |
| `--apple-sheet-wide` | 736 | 736 | 比對與校正等審閱對話框 |

### 動態

| Token | 值 | 用途 |
| --- | --- | --- |
| `--apple-motion` | `250ms cubic-bezier(0.32, 0.72, 0, 1)` | 狀態切換 |

<!-- tokens:end -->
