# nova-g100d-LUTBoost

松下 LUMIX DC-G100D 的 NOVA 卡端应用修改版。保留 S9 中文菜单和胶片架，为外置 LUT 增加分类、中文介绍和 SD 卡预览缓存。

[下载 S9 UI2 预发行版（选择 lb-ui2-*）](https://github.com/Razewang/nova-g100d-LUTBoost/releases) · [构建记录](https://github.com/Razewang/nova-g100d-LUTBoost/actions/workflows/build.yml) · [文件头模板](docs/header.txt)

## V0.914 S9 UI2 · 已通过 G100D 实机测试

适用于已能运行 NOVA 的 **DC-G100D V1.5**。本次实测版本在关于页显示 `V0.914 S9 F175C LB UI2`。

- 常驻的 714 个字形使用无损压缩。相比 V0.913 UI2，映像区多出 **25 KiB**，编译后余量为 48,576 B。外置图标、菜单背景、175 条胶片记录和预览缓存容量保持不变。
- 支持 Fn2–Fn4、短按或长按呼出、直接进入胶片架。合入上游的电子取景器缩放、菜单交互和开机 JPEG 颗粒恢复更新。

### 升级与回退

下载 `nova-g100d-LUTBoost-UI2.zip`。等相机停止写卡后关机，先备份卡上的 NOVA 文件。只复制压缩包内 `SD` 目录的内容到卡根目录，无需重新刷写固件。

- **从配套 V0.913 LUTBoost UI2 升级**，原有 `NOVAUI.BIN` 和 `NOVALUTS.BIN` 与本包一致时，只需替换 `G100DLDR.BIN`。
- **从标准版或其他版本切换**，请同时更新 `G100DLDR.BIN`、`NOVALUTS.BIN` 和 `NOVAUI.BIN`。合并 `LUTS` 和 `LUTCACHE`，保留个人修改。
- 可继续使用原有 `NOVABG.BIN` 和配置文件。回退时关机还原此前备份的应用、资源和配置。

本次实测主程序 SHA-256 为 `57c95ec0b117f05748227abffc3c8427ddabe90ae4509fbb72d7255c3a5d3e62`。后续自动构建的测试状态以各自发布说明为准。

## 这版包含什么

- **胶片架**保留 96 个条目及 93 个变体。资源包从 326 条中按引用提取 175 条，移除其余 151 条，保留应用内部必要的 V-Log 辅助表。
- **Live LUT** 默认仅显示 11 张富士风格外置表，包括 ACROS、ASTIA/Soft、Classic Chrome、Classic Neg.、ETERNA BLEACH BYPASS、ETERNA/Cinema、PRO Neg.Std、PROVIA/Standard、REALA ACE、Velvia/Vivid 和 WDR。
- **菜单预览**最多在内存保留 16 组色卡和介绍。每个 SD 缓存约 2 KiB。按 DISP 进入取景时暂停隐藏色卡计算。相机实际应用 LUT 仍读取原始色表，预览缓存只用于菜单。
- **UI1 外置图标**把 S9 图标、经典菜单图标和胶卷标签字形放进 `NOVAUI.BIN`。两组资源轮流使用一个独立的 24 KiB 缓冲区。通用字体、中文缓存、LUT 预览和胶卷纹理缓存保留原容量。[内存、延迟测试与上机检查](docs/ui-bank.md)
- **UI2 可选菜单背景**从卡根目录的 `NOVABG.BIN` 读取低亮度背景，显示在 S9 菜单列表及子页。无文件时保留原有黑底。背景与胶卷绘制复用临时区。[下载可选彩色示例（3,708 B）](https://raw.githubusercontent.com/Razewang/nova-g100d-LUTBoost/ui1-sd-assets/examples/NOVABG.BIN) · [生成与测试方法](docs/background.md)

## SD 卡目录

适用于已能运行 NOVA 的 DC-G100D V1.5。首次安装 NOVA 请先阅读 [G100D 移植项目](https://github.com/SodaPromise/nova-on-g100d) 的机型、版本和安装说明。

```text
SD 卡根目录
├── G100DLDR.BIN
├── NOVAUI.BIN
├── NOVABG.BIN      （可选）
├── NOVALUTS.BIN
├── LUTS/
│   ├── VLGACROS.CUB
│   └── ...
└── LUTCACHE/
    ├── VLGACROS.NLP
    └── ...
```

## 添加自己的 LUT

每张 LUT 只需一个文件。用 UTF-8 文本编辑器把下面的注释放到原始 3D CUBE 文件最前面，保留原有的尺寸声明、定义域和全部 RGB 数据。每份表使用不同的 ID。修改 `NOVA_GROUP` 就能新增分类，无需重新打包 BIN。

```text
#NOVA_ID TRIP01
#NOVA_NAME 海边日落
#NOVA_GROUP 我的旅行
#NOVA_ORDER 10
#NOVA_BASE CAMERA
#NOVA_OPACITY 80
#NOVA_AUTHOR ""
#NOVA_VERSION v1.0
#NOVA_DESC 傍晚海边，保留天空的暖色。
```

### 强制识别规则

- 放到卡根目录的 `LUTS` 第一层，例如 `LUTS/TRIP01.CUB`。文件名限 1～8 个英文字母、数字、下划线或短横线，扩展名为 `.CUB`。扫描文件系统返回的前 128 个 CUB 候选文件。
- 使用纯文本 3D LUT。文件头必须有一行 `LUT_3D_SIZE N`，N 为 2～65 的整数，推荐 17 或 33。后面应有 N³ 行三列 RGB 数值。不支持 1D 或混合 1D/3D LUT。
- 元数据和尺寸声明要完整放进文件的前 2,048 字节，并位于第一行 RGB 数据之前。每行一个字段，每个字段只写一次。使用 UTF-8 单行文本。字节上限按 UTF-8 计算，常用汉字通常占 3 字节。不要使用表情符号。
- **不符合文件名或文件头规则的表不会自动加载**。缺少必填项、ID 重复、已知字段重复、字段超长、数值越界均会跳过。ID 忽略英文大小写，冲突的文件全部跳过。普通未标记的 CUB、原始 `.cube`、旧式 GX3 都不会自动进入列表。已有配置也无法恢复被过滤的项目。
- 开机只检查文件头及抽样数据。完整色表在首次转换时检查，数据截断等错误可能到此时才发现，此时不会用损坏的表替换当前效果。删除或修改文件后请重新载入 NOVA。

| 文件头字段 | 要求 | 作用 |
|---|---|---|
| `#NOVA_ID` | **必填**，1～20 个英文字母、数字、点、下划线或短横线 | 唯一标识，改名时保持不变 |
| `#NOVA_NAME` | **必填**，1～31 字节 | 菜单名称 |
| `#NOVA_GROUP` | **必填**，1～23 字节 | 分类名称 |
| `#NOVA_BASE` | **必填**，`CAMERA` 或 `VLOG` | 按 LUT 预期输入选择相机风格或 V-Log |
| `#NOVA_ORDER` | 可选，0～65535，默认 65535 | 分组内从小到大排列 |
| `#NOVA_OPACITY` | 可选，0～100 | 默认不透明度，省略时沿用当前强度 |
| `#NOVA_AUTHOR` | 可选，最多 31 字节 | 作者 |
| `#NOVA_VERSION` | 可选，最多 15 字节 | LUT 修订版本 |
| `#NOVA_DESC` | 可选，最多 95 字节 | 预览区中文介绍 |

可用 [lut_card.py](tools/lut_card.py) 检查未标记的原表，生成带文件头的副本。工具会检查行数，不会覆盖已有文件。

```sh
python tools/lut_card.py original.cube TRIP01.CUB --id TRIP01 --name "海边日落" --group "我的旅行" --base CAMERA --order 10 --opacity 80 --version v1.0 --desc "傍晚海边，保留天空的暖色。"
```

## 缓存管理

随包的 11 份缓存由实际编译出来的 ARM 程序在模拟环境中生成。新增 LUT 后首次浏览要等色卡显示，退出菜单后给相机留出写卡时间。后续浏览可以复用缓存。保留卡根目录的 `LUTCACHE` 文件夹，删除了整个目录需手动重建。

缓存检查原表长度、文件头、中段和末尾的样本。修改色表数值后建议更新 `#NOVA_VERSION` 或删除同名 `.NLP`，避免同长度的局部修改未被抽样检测到。损坏或缺失的缓存可重新生成。详情见 [分类及转换工具](docs/external-luts.md)。

## 自动构建

GitHub Actions 每天两次检查 [上游 S9 beta 分支](https://github.com/SodaPromise/nova-on-g100d/tree/beta)。推送到 UI2 分支 `ui1-sd-assets` 或手动运行也会触发检查。构建使用上游源码、与版本匹配的资源包和 [upstream.json](upstream.json) 固定的 NOVA 核心提交。补丁冲突、资源校验失败、胶片布局不兼容、内存越界或 ARM 测试失败时停止发布，保留上一版。

本地需要 Git、Python 3.11 以上和 GNU Arm Embedded 10-2020-q4-major（GCC 10.2.1），将 `arm-none-eabi-gcc` 等工具加入 PATH。使用干净的源仓库，默认复现已记录的基线。传入 `--commit` 和完整的上游提交号可构建其他兼容版本。

```sh
git clone --branch beta https://github.com/SodaPromise/nova-on-g100d.git .work/g100d
git clone https://github.com/frxncyyy/nova.git .work/nova-main
python -m pip install -r requirements.txt
python -B build.py
```

产物在 `out/`。上游差异在 [patches](patches)，外置 LUT、菜单缓存和胶片提取代码在 [extension](extension)。自动构建执行 ARM 字形逐像素校验、菜单画面对照、背景切换和 LUT 回归测试。

## 上游项目与致谢

| 项目 | 本项目使用或参考的内容 |
|---|---|
| [SodaPromise / nova-on-g100d](https://github.com/SodaPromise/nova-on-g100d) | G100D 插件移植、卡端应用、S9 菜单、编译框架及胶片资源包 |
| [frxncyyy / nova](https://github.com/frxncyyy/nova) | 原版 NOVA、菜单与图形、胶片数据库、3D LUT 转换和色彩处理 |
| [hoangphi01 / novax9](https://github.com/hoangphi01/novax9) | G100D 上游列出的跨机型移植参考，详见第三方声明 |

本项目是独立社区修改版，与 Panasonic、LUMIX、Fujifilm 及上游作者无官方关联。富士风格名称用于识别效果。预置外置表来自项目维护者提供的文件，源文件没有注明作者，保留其原始数值及可用信息。软件沿用上游 [LICENSE](LICENSE) 和 [第三方声明](THIRD_PARTY_NOTICES.md)，第三方素材权利归原权利人所有。
