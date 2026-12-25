# Changelog · 更新记录

## v1.0.0

首个正式版，面向 Apple Silicon Mac。提供应用、项目源码、视频编码工具源码和 SHA-256 校验清单。支持 Simai 分音分析、圆盘预览、分段练习和变速 MP4 导出。歌曲、曲绘、游戏皮肤和音效由用户自行提供。

First stable release for Apple Silicon Macs. Includes a prebuilt app, project source, codec sources and SHA-256 checksums. Analyze Simai rhythm, preview the playfield, loop a passage and export MP4 video at a chosen speed. Supply your own songs, jackets, skins and samples.

## v1.0.0-beta.1

首个公开源码候选版本，面向 Apple Silicon Mac。First source beta for Apple Silicon Macs.

- 支持 Simai 文本、单曲 ADX / ZIP、两种布局、分段循环、变速预览和整曲或片段 MP4 导出。
- 增加首次使用向导与中英文下载说明，应用外置曲库、皮肤和击打音效。没有媒体时仍可读取谱面和生成分析表。
- 修复外部音效仍依赖内置目录、兼容提示干扰 JSON 和部分难度自动选择问题。
- 优化密集引导线绘制和刷新回调抖动，音频时钟及逐帧导出保持独立。
- 增加按版本锁定的原生库构建、临时测试素材、macOS 工作流和公开源码检查。

### English

- Import Simai text and single-song ADX or ZIP files, switch layouts, loop a passage and export all or part of a chart at a chosen speed.
- Configure an external library on first launch and analyze charts before supplying media.
- Fixed external-sample lookup, warning output mixed into JSON, and automatic difficulty selection after retry.
- Reduced blending of transparent guide pixels in dense patterns and filtered isolated display callback jitter.
- Added a repeatable native build, asset-independent tests, macOS CI and a source archive audit.
