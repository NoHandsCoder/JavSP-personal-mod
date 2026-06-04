# JavSP 自用增强版

这是基于 [Yuukiy/JavSP](https://github.com/Yuukiy/JavSP) 修改的个人维护版。原项目已经较长时间没有更新，本版本主要围绕“更稳定地整理本地媒体文件、优先获取高清封面、生成可被 Emby/Jellyfin/Kodi 识别的 NFO 元数据”进行调整。

本项目适合已经了解 JavSP 基本用法、希望继续维护抓取器和整理规则的用户。它不是全新的刮削器，而是在原 JavSP 的架构上补充了新的站点优先级、DMM 封面/简介支持、第三方翻译接口、整理日志和文件夹命名配置。

## 主要改动

- 新增 DMM/FANZA 抓取器，用于优先获取日文原标题、日文简介、发售日期、系列、高清 fanart。
- 新增 Netflav 封面抓取，可作为 DMM 封面的后备来源。
- 封面抓取和 NFO 抓取拆分：可以优先从 DMM/Netflav 获取图片，同时从 JavDB/JavBus/Jav321/AIRAV/Prestige 等站点补充文字信息。
- 普通影片默认抓取顺序调整为 `javdb -> javbus -> airav -> jav321 -> prestige`。
- FC2 默认抓取顺序调整为 `javdb -> fc2 -> fc2ppvdb`。
- 默认图片优先级为 `dmm -> netflav -> javbus -> javdb -> fc2 -> fc2ppvdb`。
- 支持 OpenAI 兼容接口的第三方中转站翻译标题和简介。
- 翻译失败、超时或模型返回拒绝说明时，自动退回日文原文，不再把错误提示写进 NFO。
- 控制台会输出更详细的整理过程，包括标题来源、简介来源、封面来源、翻译器和翻译结果。
- 整理结束后汇总错误，方便一次性整理大量文件后回头检查。
- 保留 `-C`、`-U`、`-cut` 等文件名后缀识别，避免剪辑版或特殊版本整理后丢失标记。
- 新增 `folder_name_mode`，可控制整理后的影片文件夹命名方式。
- NFO 默认写入标题、封面、演员、类型、简介、年份；导演、系列、发售日期等字段抓到就写，抓不到则跳过。
- 默认只写 genre，不写 tag，避免媒体库里出现过多无用标签。

## 使用方式

### 直接使用 EXE

1. 下载发布包并解压。
2. 双击 `JavSP.exe`。
3. 首次运行会在程序同目录生成 `config.ini`。
4. 打开 `config.ini`，按自己的媒体库路径、代理、翻译接口和命名规则修改配置。
5. 再次运行 `JavSP.exe`，选择要整理的文件夹。

建议把程序放在固定目录中使用，例如：

```text
JavSP/
  JavSP.exe
  config.ini
  JavSP.log
  FileMove.log
```

`JavSP.log` 是运行日志，`FileMove.log` 是文件移动记录。发布源码或反馈问题时请先检查日志里是否包含私人路径、Cookie、API Key 等敏感信息。

### 从源码运行

本版本主要在 Windows 上测试，Python 版本建议使用 3.12。

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python JavSP.py
```

如果需要指定输入和输出目录：

```powershell
.\.venv\Scripts\python JavSP.py --input "D:\待整理" --output "#整理完成"
```

查看命令行参数：

```powershell
.\.venv\Scripts\python JavSP.py -h
```

## 推荐配置

以下是本版本较推荐的核心配置，完整配置见程序生成的 `config.ini`。

### 抓取器顺序

```ini
[CrawlerSelect]
cover = dmm,netflav
normal = javdb,javbus,airav,jav321,prestige
fc2 = javdb,fc2,fc2ppvdb
```

`cover` 只负责优先找图片；`normal` 和 `fc2` 负责汇总 NFO 信息。这样即使 DMM 只适合抓图，也不会阻止 JavDB、JavBus 等站点补充标题、演员、类型、简介等字段。

### 图片优先级

```ini
[Crawler]
cover_order = dmm,netflav,javbus,javdb,fc2,fc2ppvdb
```

DMM 优先用于高清 fanart；Netflav 作为后备。poster 通常由 fanart 按比例裁切得到。

### 必要字段

```ini
[Crawler]
required_keys = cover,title
```

本版本只把封面和标题作为硬性成功条件。简介、演员、类型、年份、导演等字段抓不到时会尽量跳过，而不是直接让整部影片失败。

### 文件夹命名

```ini
[NamingRule]
folder_name_mode = num
```

`folder_name_mode` 控制整理后影片文件夹最后一层的名字，只影响放影片、NFO、fanart、poster 的那个文件夹。

可选值：

| 值 | 效果 | 示例 |
| --- | --- | --- |
| `template` | 沿用 `save_dir` 模板 | `[IPX-259] 中文标题` |
| `num` | 只用番号 | `IPX-259` |
| `num_attr` | 番号加后缀 | `IPX-259-C`、`IPX-259-U`、`IPX-259-C-cut` |
| `num_title` | 番号加中文翻译标题 | `IPX-259 中文标题` |
| `num_rawtitle` | 番号加日文原标题 | `IPX-259 日本語タイトル` |

如果你希望媒体库文件夹稳定、不随翻译结果变化，建议使用：

```ini
folder_name_mode = num
```

### 翻译配置

本版本推荐使用 OpenAI 兼容接口，也就是第三方中转站或自建兼容接口。

```ini
[Translate]
engine = openai_compatible
translate_title = yes
translate_plot = yes
openai_compatible_api_url = https://example.com/v1
openai_compatible_key = sk-xxxx
openai_compatible_model = your-model-name
```

说明：

- `openai_compatible_api_url` 可以填写以 `/v1` 结尾的地址，也可以填写完整的 `/v1/chat/completions` 地址。
- `openai_compatible_key` 不要提交到 GitHub。
- `openai_compatible_system_prompt` 是默认提示词，可在配置中自行修改。
- `openai_compatible_extra_prompt` 会追加在默认提示词后面，可写自己的翻译风格要求。
- 如果接口超时、失败、余额不足或模型返回拒绝说明，程序会保留日文原文并记录错误。
- 本版本不会自动回退到 Google 翻译。

## NFO 字段策略

默认尽量写入以下信息：

- `title`：标题，优先日文原文，再根据配置翻译。
- `plot`：简介，优先 DMM 日文简介，再根据配置翻译。
- `premiered` / `year`：发售日期和年份，抓到就写。
- `actor`：演员，抓到就写；没有则跳过。
- `genre`：类型，默认从 JavDB 优先获取。
- `set`：系列，优先 JavDB，其次 DMM；没有则跳过。
- `director`：导演，抓到就写；没有则跳过。
- `studio`：片商或厂牌，抓到就写。
- `thumb`：演员头像，能匹配到时写入。

默认不写过多 tag，避免媒体库标签污染。

## 站点说明

本版本保留或使用的主要抓取器：

- `dmm`：优先抓高清 fanart、日文标题、日文简介、发售日期、系列。
- `netflav`：补充高清封面/fanart。
- `javdb`：优先补充类型、演员、系列、番号校正等信息。
- `javbus`：补充标题、演员、类型、片商等信息。
- `jav321`：补充简介和部分基础字段。
- `airav`：补充简介等字段。
- `prestige`：补充 Prestige 相关影片字段。
- `fc2` / `fc2ppvdb`：FC2 影片信息来源。

部分站点可能存在区域限制、反爬、Cloudflare、证书错误或网络超时。程序会尽量跳过失败站点并继续尝试其他来源。

## 常见错误说明

### `Operation timed out`

网络请求超时。可能是站点慢、代理不稳定、目标站限制访问，或本机网络临时异常。

### `HTTP Error 521`

目标站服务器或其 Cloudflare 防护返回错误。通常不是本地程序逻辑问题。

### `无法绕开 JavLib 的反爬机制`

JavLib 反爬阻止了访问。本版本默认抓取顺序里已经不依赖 JavLib。

### `SSLEOFError` / `UNEXPECTED_EOF_WHILE_READING`

目标 CDN 或站点在 TLS 连接中途断开。常见于图片 CDN、代理不稳定或站点限制。

### 模型返回“无法协助翻译”

第三方翻译模型拒绝处理文本。本版本会识别这类返回，不会把拒绝说明写进 NFO，而是保留日文原文。

## 打包 EXE

Windows 打包使用 PyInstaller：

```powershell
.\.venv\Scripts\python -m PyInstaller --noconfirm --workpath build-pack --distpath dist-pack make\windows.spec
```

打包完成后，EXE 位于：

```text
dist-pack/JavSP.exe
```

发布 GitHub Release 时建议只上传压缩后的运行包，不要提交打包缓存：

```text
JavSP.exe
config.ini.example 或说明文档
LICENSE
README.md
```

## 准备发布到 GitHub

建议仓库只包含源码和文档，不包含以下内容：

- `.venv/`
- `build/`
- `dist/`
- `build-pack/`
- `dist-pack/`
- `__pycache__/`
- `JavSP.exe`
- `config.ini`
- `config.ini.bak`
- `JavSP.log`
- `FileMove.log`
- 包含 Cookie、API Key、私人路径的任何文件

如果你是从本地整理目录重新开仓库，可以这样做：

```powershell
git init
git add .
git commit -m "Initial custom JavSP release"
git branch -M main
git remote add origin https://github.com/<your-name>/<repo-name>.git
git push -u origin main
```

## 隐私和安全

- 不要提交自己的 `config.ini`，其中可能包含 API Key、Cookie、代理地址和私人目录。
- 不要提交 `JavSP.log` 和 `FileMove.log`，日志可能包含本地文件路径和抓取错误详情。
- 不要把包含个人媒体目录结构的截图直接放进公开仓库。
- 使用第三方翻译 API 时，请确认服务商的隐私政策和计费规则。

## 法律和使用限制

本项目仅用于学习 Python、网页解析、元数据整理和个人媒体库管理。使用者需要自行确认当地法律法规和目标站点服务条款。请勿将本项目用于商业用途、批量滥用、绕过付费限制或侵犯他人权益。

## 许可证

本项目继承原项目许可证。请保留原作者信息和仓库来源，并遵守仓库中的 `LICENSE`。

原项目：<https://github.com/Yuukiy/JavSP>
