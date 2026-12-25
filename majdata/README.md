# MajdataPlay 离屏帧库

本机工程引用 [TeamMajdata/MajdataPlay 的 6d25b0b 版本](https://github.com/TeamMajdata/MajdataPlay/tree/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b)。[上游清单](upstream/SOURCE.json)记录了 44 个文件的来源和摘要，含上游 [GPL 第三版许可](upstream/LICENSE)。以下接入工作完成于 2026 年 12 月 20 日。

## 哪些代码真正参与制片

1. [项目文件](MajdataFrames.csproj)将路径翻译、参数曲线、箭头生成、预置判定表、传感器枚举和位置元数据直接交给 C# 编译器。单段调用 `SimaiSlideTranslator` 和 `SlideCodeParser`，连接段按上游 Classic 接点排布。`SlideTables.FindTableBySlideCode` 匹配旋转、镜像后的形状，未命中才用动态表。
2. [bind.py](bind.py) 校验快照后，从依赖 Unity 的类中提取完整方法及初始化语句，保留原语句和行号。具体起止行写入 `Generated/methods.json`。包括 [TAP](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TapDrop.cs)、[HOLD](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/HoldDrop.cs)、[TOUCH](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TouchDrop.cs)、[触摸长按](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/TouchHoldDrop.cs)、同押弧线、滑条淡入、[引导星](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/SingleSlideBase.cs)和[扇形](upstream/Assets/Scripts/Scenes/Game/NoteBehaviours/WifiDrop.cs)。
3. [Scene.cs](Scene.cs)、[Notes.cs](Notes.cs)、[Tables.cs](Tables.cs) 和 [Slides.cs](Slides.cs)提供离屏所需的时间、二维变换、可见性、队列与缓冲区。顺序播放与跳转都由输出时钟驱动。跳转时补齐经过的判定区，防止遗漏某一组消失的箭头。TAP 旋转采用已过时长，避免首次跳转丢失之前的旋转量。音符只模拟自动演奏所需的状态。
4. [Exports.cs](Exports.cs) 暴露 C 接口。Python 通过 [studio/majdata.py](../studio/majdata.py) 读取原生计算结果。Wi-Fi 扇形 11 张贴图的本地锚点、镜像取自上游 [Slide_Wifi 场景](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Prefabs/Game/Slides/Slide_Wifi.prefab)。[皮肤合成器](../studio/skin.py) 依照上游 [CustomSkin](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/Misc/Notes/Skins/CustomSkin.cs) 的 100 像素每单位、中心锚点、HOLD 上下各 58 像素分片绘制。

整个播放器的 Unity 场景、硬件输入、成绩判定、UI、后处理与粒子运行时均未打包。Simai 时间解析、按采样点混音、原曲及封面合成、反馈光圈与烟花、节奏底栏由本工程负责。音频事件参考 [NoteAudioManager](https://github.com/TeamMajdata/MajdataPlay/blob/6d25b0b2f13987bea4e2ce6fc6172880ff687c4b/Assets/Scripts/Scenes/Game/NoteControllers/NoteAudioManager.cs)，直接读取用户提供的 WAV。皮肤与 SFX 来自用户提供的 StreamingAssets ZIP，素材权利归各自权利人。上游代码许可不代替素材授权。

## 重新编译

公开源码不附带预编译库。推荐先在仓库根目录运行 `bash 准备环境.command`，完成依赖安装、两份原生库、测试及应用构建。以下是已安装匹配 SDK 时的单独重建步骤。当前验证环境为 Apple Silicon、.NET SDK 10.0.405 和 Apple Command Line Tools，启用 NativeAOT。请在工程根目录执行。

```sh
.venv/bin/python majdata/build.py
.venv/bin/python studio/native/tempo/build.py
.venv/bin/python -m unittest discover -s tests -q
bash mac/build.sh
```

首次构建需要 NuGet 还原。已还原后可以使用 `python3 majdata/build.py --no-restore`。本地生成文件位于 `majdata/Generated`、`majdata/obj` 和 `majdata/bin`。运行成片工具无需 Unity、浏览器、Node.js 或 .NET 运行时。本机库附带 [.NET 许可](../studio/native/DOTNET-LICENSE.txt) 和[第三方声明](../studio/native/DOTNET-NOTICES.txt)。

## Source build notes

The public tree contains a byte-for-byte snapshot of the upstream files listed in SOURCE.json. On 2026-12-20 the project added an offline C# adapter to replace Unity scene state, expose a C ABI, and support seeking. The build script checks upstream hashes before generating source blocks. Run the repository bootstrap first, or build with the exact .NET SDK selected by global.json. The default restore uses the NuGet lock file. The C++ tempo adapter is built separately with `python3 studio/native/tempo/build.py`. See the [development guide](../CONTRIBUTING.md) for both steps. The user-supplied skins and sound effects discussed above are not included in this source release.
