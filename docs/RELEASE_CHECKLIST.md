# GitHub 发布清单

发布前建议按下面顺序检查。

## 源码仓库

- 确认仓库中没有 `.venv/`、`build/`、`dist/`、`build-pack/`、`dist-pack/`。
- 确认仓库中没有 `JavSP.exe`。
- 确认仓库中没有运行时生成的 `config.ini`、`config.ini.bak`。
- 确认仓库中没有 `JavSP.log`、`FileMove.log`。
- 确认没有提交 Cookie、API Key、代理账号、私人目录路径。
- 确认 `README.md`、`CHANGELOG.md`、`LICENSE` 存在。

## 运行包

建议单独做一个压缩包用于 GitHub Release，例如：

```text
JavSP-custom-windows.zip
  JavSP.exe
  README.md
  LICENSE
```

不建议把自己的 `config.ini` 放进公开 release 包。如果需要提供配置示例，请先确认里面没有 API Key、Cookie 和私人路径。

## 发布说明可复制内容

```markdown
## JavSP 自用增强版

本版本基于 Yuukiy/JavSP 修改，重点增强 DMM 高清封面、Netflav 图片后备、OpenAI 兼容翻译接口、详细日志、最终错误汇总和可配置文件夹命名。

### 主要变化

- DMM 优先抓取 fanart、日文标题、日文简介、发售日期和系列。
- Netflav 作为封面后备来源。
- NFO 信息和封面来源拆分，可从不同站点组合。
- 支持第三方 OpenAI 兼容 API 翻译标题和简介。
- 翻译失败或模型拒绝时保留日文原文。
- 新增 `folder_name_mode` 控制整理后影片文件夹命名。
- 保留 `-C`、`-U`、`-cut` 后缀。
- 整理结束后汇总所有错误。

### 注意

请不要上传自己的 `config.ini`、日志文件、Cookie 或 API Key。
```
