# NOVA G100D · Multi M1 N9

为 LUMIX DC-G100D V1.5 的 NOVA V0.914 S9 UI2 增加外置 LUT 防断层拟合，沿用 Multi M1 多画幅、中文菜单、胶片架与预览缓存。**当前为预发行版，已在电脑模拟验证，仍待实拍确认。**

[下载 N9](https://github.com/Razewang/nova-g100d-LUTBoost/releases/tag/v0.914-m1-n9) · [安装与九个文字字段](studio/使用说明.txt) · [模拟结果与限制](n9/README.md) · [多画幅说明](docs/multi-m1.md)

## 选择下载

| 附件 | 用途 |
| --- | --- |
| [G100D-UI2-0914-Multi-M1-N9.zip](https://github.com/Razewang/nova-g100d-LUTBoost/releases/download/v0.914-m1-n9/G100D-UI2-0914-Multi-M1-N9.zip) | M1 升级包。含卡端程序、11 张富士风格 LUT 和预览缓存 |
| [NOVA-LUT-Studio-Win64.zip](https://github.com/Razewang/nova-g100d-LUTBoost/releases/download/v0.914-m1-n9/NOVA-LUT-Studio-Win64.zip) | Windows 64 位离线转换器，包含源码和使用说明 |
| [NOVA-FUJIFILM-11-N9.zip](https://github.com/Razewang/nova-g100d-LUTBoost/releases/download/v0.914-m1-n9/NOVA-FUJIFILM-11-N9.zip) | 单独的 11 张示例，升级包里已有相同文件 |

## 安装与回退

适用于已经能运行 **V0.914 S9 F175C LB UI2 Multi M1** 的 DC-G100D V1.5。升级包依赖已有的 `NOVAUI.BIN` 和 `NOVALUTS.BIN`，完整资源见 [V0.914 UI2 基线](https://github.com/Razewang/nova-g100d-LUTBoost/releases/tag/lb-ui2-4c8bf19ae9dd-91a476001b49)。

1. 等待相机写卡结束，关机。将卡上 NOVA 应用、资源、配置、`LUTS` 和 `LUTCACHE` 备份到电脑。
2. 将相机升级包内 `SD/` 的内容合并到卡根目录。保留原配置与个人背景。同名 LUT 如有自定义修改，先用转换器处理自己的原件。避免在卡上放入两份相同 ID 的 LUT。
3. 安全弹出，按原有方式重新加载 NOVA。关于页显示 **Multi M1 N9**。实时 LUT 中按 SET 应用，列表的 **N9** 标志表示两张拟合表已通过校验并使用当前基底对应的表。普通转换显示 **ON**。
4. 建议先拍短片和渐变色照片查看效果。回退时完全关机，恢复升级前的应用、LUT 和预览缓存。无需刷写机身 Flash。

## NOVA LUT Studio

![NOVA LUT Studio 中文编辑窗口](docs/studio.png)

完整解压电脑包，保留 `_internal` 目录，运行 `NOVA LUT Studio.exe`。拖入 .cube、.cub 或 .vlt 文件，核对 CAMERA / VLOG 基底、短文件名和 ID。可以批量转换、编辑原有的九个 NOVA 字段、预览合成色阶。默认开启拟合。取消勾选可导出普通 NOVA CUB。每个文件包含原色表和双基底优化数据，旧版可以忽略新增注释。请在软件中编辑后重新导出，手工改动会使整文件校验失效。

[原始 11 张样表](presets/LUTS) 保留为测试输入。为适配 M1 模拟 V-Log 的黑位抬升，N9 单独拟合第二张硬件表。内置 175 条胶片记录保持不变。实拍仍受 9³、每通道 6 位硬件限制，改善幅度因 LUT 和画面内容而异。

## 从源码构建

电脑程序使用 Python 3.13 x64。在 Windows 的仓库根目录运行以下命令，可在 `studio/out/NOVA LUT Studio/` 找到自检后的软件。

```powershell
python -m pip install -r studio/requirements.txt
python -B -m unittest discover -s studio -p test_studio.py
python -B studio/build_windows.py
```

相机程序使用 [upstream.json](upstream.json) 固定的 G100D 和 NOVA 提交。需要 Git、Python 3.13 和 GNU Arm Embedded 10-2020-q4-major。请将 arm-none-eabi 工具加入 PATH。

```powershell
git clone --branch beta https://github.com/SodaPromise/nova-on-g100d.git .work/g100d
git clone https://github.com/frxncyyy/nova.git .work/nova-main
python -m pip install -r requirements.txt
python -B build.py
```

先应用原 UI2 补丁和外置资源，再叠加 [多画幅及 N9 补丁](n9/multi-m1-n9.patch)。构建流程先用普通表跑兼容测试，再从原表生成 11 张 N9 表，在 ARM 模拟器核对双表数据、中文信息、冷热预览与主程序摘要。构建输出的 `out/nova-g100d-LUTBoost.zip` 为包含两份 UI2 资源的完整包。Release 的 M1 升级包只提供需要更新的文件。

## 致谢与许可

- [hhhjames / Gate on G100D](https://github.com/hhhjames/gate-on-g100d/tree/d6a355730f5b24d2c4a228ad74943bc6739c9b44) 的 9³ 色彩拟合器、统计数据和灰轴约束。见 [Gate 许可](studio/Gate-LICENSE.txt) 与 [第三方声明](studio/Gate-NOTICES.md)。
- [SodaPromise / nova-on-g100d](https://github.com/SodaPromise/nova-on-g100d) 的 G100D 移植与 UI 框架，[frxncyyy / nova](https://github.com/frxncyyy/nova) 的核心、菜单及影像处理。原 UI2 说明见 [基线文档](https://github.com/Razewang/nova-g100d-LUTBoost/blob/91a476001b494da532caf54965f6e1dedb3470a6/README.md)。
- 社区项目，与 Panasonic、LUMIX、Fujifilm 无官方关联。富士风格名称用于识别示例效果，第三方素材权利归原权利人。保留 [MIT 与 Commons Clause](LICENSE) 及 [第三方声明](THIRD_PARTY_NOTICES.md)，不得销售。
