# tools/ —— 硬字幕检测与中文化工具链

把**画面上烧录的日文字幕**变成**中文字幕 SRT**。每步单独可跑：

```
detect_subtitle.py   ┐  找字幕时间段 + 切图
detect_overlay.py    ┘  （两种版式，见 §1 / §2）
        ↓
gemini_batch.ps1    →  把 PNG 贴给你自己浏览器里的 Gemini，取回复
        ↓
parse_gemini.py     →  Gemini 回复 → translations.json
        ↓
label_merge.py      →  segments.json + translations.json → 带标签的字幕数据
        ↓
build_srt.py        →  字幕数据 → SRT
        ↓
validate_srt.py     →  自检
```

翻译**只走 Gemini**，不调任何 API、不写提示词：图片直接作为附件发过去，
回复点「复制」按钮从剪贴板里取回来。

---

## 0. 前置

| 需要 | 位置 |
|---|---|
| Python | `asr\.venv\Scripts\python.exe`（工具链直接借用它，不另装环境） |
| ffmpeg | `asr\.venv\Lib\site-packages\imageio_ffmpeg\binaries\ffmpeg-win-x86_64-v7.1.exe` |
| 浏览器 | 自己登录着 Gemini 的那个浏览器（Chrome / QQ 浏览器都行，脚本按**窗口标题**认） |

Gemini 会话用「日语音乐字幕翻译对照」那个，模型保持**你在会话里手动选的那个**
（每支片子可能不一样，脚本不碰模型下拉框）。
**一次最多 10 张图**，脚本按 10 张一批分批发送。

跑 `.ps1` 必须带 `-STA`（剪贴板要用）和 `-WindowStyle Hidden`（否则子控制台
抢焦点，粘贴和刷新全发给控制台，浏览器什么都没收到）：

```powershell
powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File .\tools\gemini_batch.ps1 ...
```

> `.ps1` 文件里全是 ASCII。Windows PowerShell 5.1 按 ANSI 读 `.ps1`，
> 里面只要有一个非 ASCII 字节，解析器就会报 “The string is missing the
> terminator”。中文路径、中文窗口标题一律从命令行传进去。

---

## 1. detect_subtitle.py —— 找字幕的时间段

```powershell
.\asr\.venv\Scripts\python.exe .\tools\detect_subtitle.py `
    --video "D:\视频.mp4" --band 486,541 --prefix w3 --fps 25
```

产出 `<work>/segments.json` 和 `<work>/crops/<prefix>_001.png` …

### 怎么找的

1. ffmpeg 自述里解析分辨率 / fps / 时长（不依赖 ffprobe）
2. 取一条水平带（`--band y0,y1`，不给就按亮像素行直方图猜）
3. 逐帧做「近中性白」掩码，剔掉带颜色的东西（视频2 的青蓝 stem 柱就是这样被排除的）
4. 连通域取**真实像素**（不是外框填充，否则笔画会糊成实心竖条）
5. 按**基线**分行，同一行里按水平间隙切链 → 一条链 = 一段文字
6. 逐链跟踪：比的是**单个字符的位置**（曼哈顿距离 ≤ 4px），
   不是包围盒——相邻两段字幕的框几乎一样，只有字符位置不同
7. 一行文字只要**起止**就是切点；标签行跨切点不变没关系，
   它下面的正文行会切开

### 关键参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--band` | 自动 | `y0,y1`，原图像素。**每支片子基本都要手调** |
| `--fps` | 10 | 采样帧率，越高切点越准越慢 |
| `--bright` / `--neutral` | 235 / 26 | 白像素阈值 / 允许的最大色差 |
| `--min-h` `--max-h` | 6 / 70 | 字形高度范围（大字幕要调大 `--max-h`） |
| `--max-h-mul` | 2.2 | 额外按「中位字高 × 该系数」卡一刀，滤掉画面里的高亮块 |
| `--match-th` | 0.55 | 两条链多像才算同一段文字 |
| `--min-line-dur` / `--min-cov` | 1.0 / 0.60 | 一行字至少要有多长、多稳 |
| `--ctr-lo` `--ctr-hi` | 0.10 / 0.90 | 链的中点必须落在画面中间这个比例区间 |
| `--cuts` | — | 手工指定切点：`0-6.44,6.76-11.98` |
| `--eval-srt` | — | 拿已有 SRT 当标准答案自评（打印 hits / extra / missing） |
| `--render-mode` | neutral | 切图时保留哪些像素：`neutral`（近中性白）或 `bright`（按亮度阈值） |

### 自评

```powershell
.\asr\.venv\Scripts\python.exe .\tools\detect_subtitle.py `
    --video "D:\视频.mp4" --band 486,541 --fps 25 `
    --eval-srt "D:\视频_识别字幕.srt"
```

实测：

| 片子 | 真切点命中 | 备注 |
|---|---|---|
| 【DTM】Electro Garage（480×854 竖屏） | **15/15**，误差全 0.00s | 另有 8 个多余切点，落在真字幕段内部，`build_srt.py` 的合并步骤会并回去 |
| 21分アニソン（1920×1080） | **199/211**（94.3%） | 误差 ≤0.2s（5fps 采样量化）；12 个切点漏检，两条字幕被并成一段 |

> 那 12 个漏检**不是字高上限造成的**：把 `--max-h` 从 70 提到 120 重跑，
> 结果一模一样（还是 199/211、同样那 12 个漏检）。补法是手工 `--cuts`
> 指定缺失的那几条，或把 `--fps` 从 5 提到 10 再试。

> 多余切点不致命：同一段字幕被切开的几块，Gemini 会给出同样的译文，
> `build_srt.py` 会把它们并回一条。漏检才是真问题——被并成一段的两条字幕，
> 切图只会截到其中一条。

---

## 2. detect_overlay.py —— 版式不固定时的检测器

`detect_subtitle.py` 假设字幕**固定在一条水平带**上。遇到「左上角章节徽章 +
底部跳位字幕」这种版式（字幕会上下跳、徽章独立于字幕），换这个检测器：

```powershell
.\asr\.venv\Scripts\python.exe .\tools\detect_overlay.py `
    --video "D:\视频.mp4" --out ".\work" --prefix w4 --fps 5 `
    --exclude 0,0,900,300 --label-crop
```

| 参数 | 说明 |
|---|---|
| `--exclude x0,y0,x1,y1` | 画面里的固定 UI 区（这里是左上角徽章），**要排除** |
| `--label-crop` | 切图时把徽章和字幕**纵向拼成一张**（白字黑底），让 Gemini 一次读到两边 |
| `--max-vgap` | 两个块之间允许的最大垂直间距（默认 170），超过就不算同一个片段 |
| `--prefix` | 切图文件名前缀，**必须和 Gemini 回复里的 `### 名字` 对得上** |

它复用 `detect_subtitle.py` 的函数（`find_ffmpeg` / `iter_frames` / `white_mask` /
`glyph_components` / `chain_groups` / `track_lines`），另外补了
`body_boxes` / `badge_boxes` / `group_tracks`（按时间重叠 + 垂直间距做并查集分组）。

实测：**【DTM】小倉唯さんが歌ってそうな曲の作り方**（1920×1080 / 29.97fps / 214.04s）
→ **51 段**，覆盖 0.00→214.00，只有 166.80→169.60 一处 2.8s 空档。

---

## 3. render_crops.py —— 改完渲染逻辑后重切图

`detect_overlay.py` 自带切图，但它的 `render_block()` 只认**近中性白**
（`white_mask(frame,235,26)`）——彩色字（橙/黄/粉）被判成「非墨迹」直接涂黑，
Gemini 只能回你一串 `［〇〇］` 占位符。改完渲染逻辑要重切时用这个脚本：

```powershell
.\asr\.venv\Scripts\python.exe .\tools\render_crops.py `
    --video "D:\视频.mp4" --segments ".\work\segments.json" `
    --out ".\work\crops_v5" --prefix w4 --exclude 0,0,900,300 --fps 5
```

比默认切图多做三件事：

1. **彩色像素照原样保留**：先按白字逻辑把整块刷白，再把彩色像素叠回去。
   彩色判据是 `mx>=140 & (mx-mn)>=40`（`sat_bright` / `sat_delta`），
   **不能用** `mn>=sat_min`——纯黄的 `mn=7`、纯青的 `mn=0` 会被误杀。
   彩色搜索必须覆盖**行带全宽**（橙色字在白字左侧，只搜白字 bbox 会漏）
2. **细横条不丢**：`「ー」`、`「一」` 只有 9~12px 高，默认 `--min-h 28` 会丢掉它们，
   行首于是被切成独立 chain，再被 `--min-comps 2` 整段丢掉 → 裁图缺行首字。
   `thin_bars()` 专门把它们捞回来，`build_rows()` 重新分行
3. **行尾大字不丢**：`--max-h 95` 会丢掉 h=96~104 的大字 → 行尾截断
   （`Uplifter（山口朗彦さんの流` ← 少了「派）」）。重渲时放宽 `--max-h`

> ⚠️ **改完 `render_crops.py` 必须重渲全部 51 张**。踩过一次：把新代码渲到了
> `crops_v4` 目录，但改代码那一步没保存，`crops_v4` 其实是**旧代码的产物**，
> 而 `segments_v4.json` 已经指向它——Gemini 看到的还是缺字的旧图。
> 校验办法：`Get-Item tools\render_crops.py` 的 LastWriteTime 必须**比**
> 裁图目录里的文件新。

---

## 4. gemini_batch.ps1 —— 把图发给 Gemini

```powershell
powershell.exe -NoProfile -STA -ExecutionPolicy Bypass -File .\tools\gemini_batch.ps1 `
    -InDir ".\work\crops" -Prefix w3 -Out ".\work\gemini_raw.txt"
```

每批做的事：

1. **贴之前先验文件**：`check_pngs.py` 逐张 cv2 解码，坏图直接 exit 1
   （「上传的图没有内容」就是坏图进了附件栏，必须提前挡住）
2. `ui.ps1 setfiles` 把这批 PNG 放进剪贴板（`Clipboard.SetFileDropList`，
   **不要手写 CF_HDROP**，见下面「常见坑」）
3. `ui.ps1 focus` 把浏览器拉到前台 → 点输入框 → `paste`
4. **贴完再验附件**：数 composer 里的图块，坏图（红色 (!) 徽标）一律先删掉重贴；
   等箭头变彩色 = 上传完成，才点发送
5. **发完确认真的发出去**：输入框被清空 = 发出去了；没清空就重发
6. 等回复（轮询：滚到底 → 截图 → 找「复制」按钮）→ 点击 → `ui.ps1 clip` 取回文本
7. **回复必须含本批所有文件名**，否则说明抓到的是上一批的旧回复，重新抓
8. 每批的回复写进 `-Out` 指定的文件（**每批都落盘**，中途失败也不丢已得的）

按钮位置不是写死的：先 `ui.ps1 rect` 读窗口矩形，输入框/发送键/聊天区
按窗口尺寸的比例算出来。

参数：`-InDir` `-Prefix` `-Out` `-Title`（窗口标题）`-MaxImages`（默认 10）、
`-WaitSec` `-PollSec` `-MaxPolls` `-WorkDir` `-SkipBatches` `-MaxBatches`、
`-CaptureOnly` `-DryRun`（只列批次不发送）、`-SendOnly` `-PreAttached`
（跳过粘贴，直接发当前已贴好的图）。

**图片文件名就是 Gemini 回复里的标题名**（`w3_001.png` → `### w3_001`），
所以 `--prefix` 要和切图时的 `--prefix` 一致。

---

## 5. parse_gemini.py —— 解析回复

```powershell
.\asr\.venv\Scripts\python.exe .\tools\parse_gemini.py `
    ".\work\gemini_raw.txt" -o ".\work\translations.json" --report
```

输出 `{name: {rec, conc, orig}}`：

| 字段 | 认的标签 |
|---|---|
| `rec` | 推荐翻译 / 推荐译法 / 翻译 / 译文 |
| `conc` | 精炼版 / 精简版 / 简洁版 / 简洁翻译 |
| `orig` | 还原原文 / 原文 / 画面文字 / 原文字幕 |

同一个标题里写了多个名字（`### w2_141 / w2_142 / w2_143`）时共用一份译文——
Gemini 遇到连续几张画面文字一样时会这么写。

---

## 6. label_merge.py —— 合并「标签」

画面上除了字幕还有**独立的章节标签**（本片是左上角徽章「ドラム」「サビのコード」）。
字幕格式要求 `标签中文（原文）：译文`，这一步就是把两者对上：

```powershell
.\asr\.venv\Scripts\python.exe .\tools\label_merge.py `
    --segments ".\work\segments.json" --trans ".\work\translations.json" `
    --out-segments ".\work\seg_labeled.json" --out-trans ".\work\trans_labeled.json" --report
```

两个要解决的问题：

1. **徽章有几行？** 每张裁图是「徽章块 + 字幕块」纵向拼接，两个块各有 6px 内边距、
   中间 8px 堆叠间隙 → 徽章块和字幕块之间**恒定 20px 空隙**，块内行距是
   27~60px。所以「第一个 ~20px 的空隙」之前有几行，徽章就有几行。
2. **中文标签怎么切？** Gemini 回的是 `【鼓组】...`，方括号里是徽章的中文，
   后面是译文。徽章的日文原文取「还原原文」块的第一行。

规则：

- 徽章被画面边缘截断（如 `1.メ［ロ］`）→ 丢掉，不当标签用
- 中文标签自带括号（`副歌和弦（前半）`）→ 日文徽章并进同一个括号，
  写成 `副歌和弦（前半 / サビのコード）`，不出现两层括号
- 章节卡片（标题是 `**1. 旋律部分**` + 下面若干条）→ 标题当标签，其余用 ` / ` 连接
- 多行译文用 ` / ` 连接

产出：`seg_labeled.json`（带 `label_cn` / `label_ja` / `text`）和
`trans_labeled.json`（`rec` 已剥掉 `【标签】` 前缀），两个都喂给 `build_srt.py`。

---

## 7. build_srt.py —— 拼 SRT

```powershell
.\asr\.venv\Scripts\python.exe .\tools\build_srt.py `
    --segments ".\work\seg_labeled.json" --trans ".\work\trans_labeled.json" `
    -o ".\视频_识别字幕.srt"
```

组句规则：

- 有独立标签 → `标签中文（原文）：译文`
- 纯字幕行 → 只出中文译文
- 译文优先取「推荐翻译」，没有就退回「精炼版」
- 同屏多个元素用句号「。」分隔
- 相邻两条译文相同（difflib ≥0.90）且间隔 ≤1.2s → 合并成一条
- 每条的结束时间裁到下一条起点前 0.1s
- 默认 UTF-8 **带 BOM**（`--no-bom` 可关），字幕编辑器认这个

---

## 8. validate_srt.py —— 自检

```powershell
.\asr\.venv\Scripts\python.exe .\tools\validate_srt.py ".\视频_识别字幕.srt"
```

查：编号连续、时间码格式 / 单调 / 不重叠、空文本、括号配平（（）()【】[]《》「」）、
覆盖率、残留假名。有问题返回码 1。

> 「残留假名」是**警告不是错误**：本片的日文标签（ドラム / シンセベース / サビのコード）
> 是有意保留的，出现在 `标签中文（原文）` 的括号里。

---

## 9. 辅助工具

### ui.ps1 —— Win32 界面自动化

用户自己的浏览器（Chrome / QQ 浏览器）登录着 Gemini，那个 profile 没法用
MCP 浏览器驱动，所以直接驱动真实窗口。

```powershell
powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File .\tools\ui.ps1 -Action list
```

动作：`list` `focus` `maximize` `restore` `rect` `notop` `shot` `shotw`
`click` `move` `paste` `copyall` `keys` `scrollend` `setfiles` `settext` `clip` `getclipfiles`

参数：`-Title` `-Path` `-Out` `-X` `-Y` `-Count` `-Keys` `-WaitMs`。

坑：置前要用 `keybd_event(VK_MENU)` 解锁，否则 `SetForegroundWindow` 会被系统拒绝；
`ShowWindow(h, 9)` 对已最大化的窗口会把窗口还原成小窗，所以要先 `IsIconic` 判断。

### check_pngs.py —— 切图体检

```powershell
.\asr\.venv\Scripts\python.exe .\tools\check_pngs.py .\work\crops\w4_001.png ...
# -> OK path WxH / BROKEN path ...
```

`gemini_batch.ps1` 贴图前会先跑它，坏图直接 exit 1。

### merge_trans.py —— 把补译的译文并回全集

改完裁图后，只有**受影响的段**需要重送 Gemini（其余段旧图本来就是对的，
全量重发是浪费也是风险）。补译完用这个工具合并：

```powershell
.\asr\.venv\Scripts\python.exe .\tools\merge_trans.py `
    --base ".\work\trans_all.json" --patch ".\work\trans_fix.json" `
    --out ".\work\trans_all_merged.json" --report
```

`--patch` 里有 `--base` 不存在的段名会直接报错退出（防段名写错还照样合并）。
`--report` 会打印每条补译的正文，并标出还残留 `［〇〇］` 占位符的段。

### chip_state.py —— 看 composer 里的附件

```powershell
.\asr\.venv\Scripts\python.exe .\tools\chip_state.py shot.png --rect=-8,-8,1928,1040
# -> {"count":6,"broken_count":0,"clipped":true,"arrow_colored":true,"send":[1406,942], ...}
```

| 字段 | 含义 |
|---|---|
| `count` / `broken_count` | 可见图块数 / 坏图数（红色 (!) 徽标 = 文件读不出来） |
| `clipped` | 附件条被右边裁掉了 → 右边还有看不见的图块 |
| `arrow_colored` | 发送箭头变彩色 = 上传完成，可以发了 |
| `send` | 发送按钮的屏幕坐标 |
| `chips[].x_btn` | 每个图块右上角 × 按钮的屏幕坐标 |

> `--rect` 的值以 `-` 开头，**必须写 `--rect=-8,-8,1928,1040`**，
> 写成 `--rect -8,...` 会被 argparse 当成选项，报 “expected one argument”。

### clear_chips.ps1 —— 清空 composer 的附件

```powershell
powershell.exe -NoProfile -STA -WindowStyle Hidden -ExecutionPolicy Bypass -File .\tools\clear_chips.ps1 -Title "日语音乐字幕翻译对照"
```

Gemini 会跨刷新、跨新标签页**恢复 composer 草稿**（`^F5`、`^l`+URL+回车都清不掉），
只能逐个点图块右上角的 ×。点**缩略图本体**会弹出全屏预览遮罩（整片变暗，
看着像附件没了），按 ESC 关掉。

### findcopy.py —— 找「复制」按钮

```powershell
.\asr\.venv\Scripts\python.exe .\tools\findcopy.py shot.png
# -> screen_x screen_y score w h
```

多尺度模板匹配（SCALES = 1.0/1.25/1.5/1.75/2.0），默认最低分 0.62，
同一帧里取 **y 最大**的那个命中（聊天里最靠下那条回复的按钮）。

### make_template.py —— 维护按钮模板

```powershell
.\asr\.venv\Scripts\python.exe .\tools\make_template.py build  <截图> <x> <y> <w> <h>
.\asr\.venv\Scripts\python.exe .\tools\make_template.py test   <截图>
.\asr\.venv\Scripts\python.exe .\tools\make_template.py refine <截图>
```

`copybtn_tpl.png`（32×32）是从存档截图里裁的，已经在**另一张**独立截图上
交叉验证过：得分 1.0000，坐标 (535,407) 与预期完全一致。

---

## 常见坑

| 现象 | 原因 | 怎么办 |
|---|---|---|
| ffmpeg 输出的帧高比预期少 1 行 | `crop` 默认 `exact=0`，高度会向下对齐到色度偶数 | 一律加 `exact=1`（脚本里已经加了） |
| 切点整体偏移、越往后越偏 | 帧几何错位，时间轴被压缩 | 检查 `crop` 的 `exact=1` |
| `.ps1` 报 “The string is missing the terminator” | 文件里有非 ASCII 字节 | `.ps1` 保持纯 ASCII，中文从命令行传 |
| 粘贴没反应、消息发不出去 | 子 powershell 控制台抢了焦点 | 所有 `ui.ps1` 调用加 `-WindowStyle Hidden` |
| **附件缩略图是红色的 (!)、文件名乱码、点发送没反应** | `setfiles` 手写 CF_HDROP 时每个路径后只补了 1 个零字节（UTF-16 终止符要 2 个），浏览器按错位解析 → 读到空文件 | 用 `[System.Windows.Forms.Clipboard]::SetFileDropList([string[]]$files)`（`ui.ps1` 已经改好） |
| 贴了 10 张只看到 6 个图块 | 附件条一行最多显示约 6 个，其余在右侧滚动区外 | 用 `chip_state.py` 的 `clipped` 判断，别拿「图块数 == 批大小」当校验 |
| 贴完图块数不降 | 上一批的粘贴还在后台一个个加进来 | 贴完等一会儿再数；以「回复里有没有本批文件名」为权威判据 |
| 抓到的是上一批的旧回复 | Gemini 回复区的复制按钮有多个，`y` 小的那个是旧回复 | 抓到的回复必须含**本批所有文件名**，否则重抓 |
| 点缩略图后整片变暗 | 点到了缩略图本体，弹出全屏预览遮罩 | 按 ESC 关闭；删附件要点**右上角的 ×** |
| `^F5` / 换标签页清不掉附件 | Gemini 会恢复 composer 草稿 | 只能逐个点 ×（`clear_chips.ps1`） |
| 按钮点不到 | 窗口尺寸变了，比例算出的坐标偏了 | `ui.ps1 rect` 看实际矩形，必要时手调 `gemini_batch.ps1` 里的比例常量 |
| Gemini 一次只回一张 | 该会话没开多图 | 一次最多 10 张，脚本已按 10 张分批 |
| 译文里带日文假名 | Gemini 漏译 | `validate_srt.py` 会报出来（标签里的日文是故意的，只警告） |
| 裁图里明明有字，Gemini 却回 `［〇〇］` | 彩色字（橙/黄/粉）被渲染层当成「非墨迹」直接涂黑 | 用 `render_crops.py` 重渲，别用 `detect_overlay.py` 的默认切图 |
| 裁图缺行首或行尾的字 | `--min-h 28` 丢了 `「ー」`/`「一」` 这类细横条；`--max-h 95` 丢了 h=96~104 的大字 | `render_crops.py` 的 `thin_bars()` 补细横条，重渲时放宽 `--max-h` |
| 坏图判据把正常附件说成坏图 | 画面里本来就有红色的**色条**（和弦行的配色） | `chip_state.py` 现在要求「浅灰底 + 红色**字形**（≥7px 高）」两个信号同时成立才算坏图 |
| 重渲后 Gemini 看到的还是旧图 | 新代码没保存就渲染了，或者 `segments_vN.json` 还指着旧目录 | 比对 `render_crops.py` 的 LastWriteTime 和裁图目录的文件时间 |
