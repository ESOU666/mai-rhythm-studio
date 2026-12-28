# MajdataPlay 离屏帧库

本项目使用 [TeamMajdata/MajdataPlay 的 6d25b0b 版本](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b)。[上游清单](upstream/SOURCE.json)记录了 45 个文件的来源和摘要，含上游 [GPL 第三版许可](upstream/LICENSE)。

## 音符和滑条的渲染方式

1. [项目文件](MajdataFrames.csproj)将路径翻译、参数曲线、箭头生成、预置判定表、传感器枚举和位置元数据直接交给 C# 编译器。单段调用 `SimaiSlideTranslator` 和 `SlideCodeParser`，连接段按上游 Classic 接点排布。`SlideTables.FindTableBySlideCode` 匹配旋转、镜像后的形状，未命中才用动态表。
2. [bind.py](bind.py) 校验快照后，从依赖 Unity 的类中提取完整方法及初始化语句，保留原语句和行号。具体起止行写入 `Generated/methods.json`。包括 [TAP](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TapDrop.cs)、[HOLD](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/HoldDrop.cs)、[TOUCH](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TouchDrop.cs)、[触摸长按](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TouchHoldDrop.cs)、同押弧线、滑条淡入、[引导星](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/SingleSlideBase.cs)和[扇形](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/WifiDrop.cs)。
3. [Scene.cs](Scene.cs)、[Notes.cs](Notes.cs)、[Tables.cs](Tables.cs) 和 [Slides.cs](Slides.cs)提供离屏所需的时间、二维变换、可见性、队列与缓冲区。顺序播放与跳转都由输出时钟驱动。跳转时补齐经过的判定区，防止遗漏某一组消失的箭头。TAP 旋转采用已过时长，避免首次跳转丢失之前的旋转量。音符只模拟自动演奏所需的状态。
4. [Exports.cs](Exports.cs) 暴露 C 接口。Python 通过 [studio/majdata.py](../studio/majdata.py) 读取原生计算结果。Wi-Fi 扇形 11 张贴图的本地锚点、镜像取自上游 [Slide_Wifi 场景](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Prefabs/Game/Slides/Slide_Wifi.prefab)。[皮肤合成器](../studio/skin.py) 依照上游 [CustomSkin](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/Misc/Notes/Skins/CustomSkin.cs) 的 100 像素每单位、中心锚点、HOLD 上下各 58 像素分片绘制。

整个播放器的 Unity 场景、硬件输入、成绩判定、UI、后处理与粒子运行时均未打包。Simai 时间解析、按采样点混音、原曲及封面合成、反馈光圈与烟花、节奏底栏由本工程负责。音频事件参考 [NoteAudioManager](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/NoteControllers/NoteAudioManager.cs)，直接读取用户提供的 WAV。皮肤和音效需要[单独配置](../RESOURCES.md)，素材授权与代码许可分开。

## 变速与星星流速

开启「保持谱面流速」时，使用上游 [SimaiProcessExtensions.Scale](upstream/Assets/Scripts/Misc/Extensions/SimaiProcessExtensions.cs#L12-L26) 换算音符时刻、BPM、长按和滑条时长。每个渲染进程只在倍速变化时生成一份临时谱面，拍击和触摸仍用原来的流速。关闭后直接按歌曲进度绘制。两种模式共用原谱时间轴，选段、分音和键音位置不变。

星星流速使用[落雪的 21 档亮轨时机](../THIRD_PARTY.md)，按拍击音符从出现到命中的时长换算。默认 +0 提前 11/21，−1.0 提前整个时长，+1.0 提前 1/21。换算结果传给 MajdataPlay 的滑条淡入逻辑，普通滑条和扇形都生效。

## 重新编译

公开源码不附带预编译库。推荐在仓库根目录运行 `bash 准备环境.command`，安装依赖、编译原生库、运行测试并生成应用。已安装匹配的 SDK 时，也可以在仓库根目录单独编译。当前验证环境为 Apple Silicon、.NET SDK 10.0.405 和 Apple Command Line Tools，启用 NativeAOT。

```sh
.venv/bin/python majdata/build.py
.venv/bin/python studio/native/build.py
.venv/bin/python -m unittest discover -s tests -q
bash mac/build.sh
```

`MajdataFrames` 计算音符运动，`MaiTempo` 处理变速，`MaiRaster` 负责把二倍分辨率的谱面图层合成到画面上。合成前会用 Skia 校准采样位置。如果采样不匹配，程序会继续用 Skia 绘制。

首次构建需要 NuGet 还原。已还原后可以使用 `python3 majdata/build.py --no-restore`。本地生成文件位于 `majdata/Generated`、`majdata/obj` 和 `majdata/bin`。运行成片工具无需 Unity、浏览器、Node.js 或 .NET 运行时。本机库附带 [.NET 许可](../studio/native/DOTNET-LICENSE.txt) 和[第三方声明](../studio/native/DOTNET-NOTICES.txt)。
