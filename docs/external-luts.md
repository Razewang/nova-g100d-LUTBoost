# LUT 分类、预览和转换工具

必填字段、文件格式和缓存说明见 [README](../README.md)。

分类按名称排列，英文忽略大小写。机内手动修改的基底、不透明度优先于文件默认值，恢复至文件默认值可解除对应覆盖。设置仍由 NOVA 自动写到卡根目录的配置文件，程序不会改写 CUB。保留唯一 ID，改名或换分类后仍可找回选择。若删除所选文件且没有匹配项，则关闭该 LUT。

11 张表沿用旧菜单名称，顺序为 ACROS、ASTIA/Soft、Classic Chrome、Classic Neg.、ETERNA BLEACH BYPASS、ETERNA/Cinema、PRO Neg.Std、PROVIA/Standard、REALA ACE、Velvia/Vivid、WDR。默认输入为 VLOG，不透明度 100%。保留所有原始色彩数据。中文简介为本次补写的菜单说明，v1.0 是本次元数据版本，原文件未提供作者，保持空白。

## 容量与预览

只自动识别通过文件头检查的 .CUB。超出 CUB 上限时取文件系统先返回的 128 个。启动时读取文件头和样本，优先载入 16 项菜单预览，其他条目可从 LUTCACHE 中按需读取。预览更改和缓存维护详见[README](../README.md)。使用 V-Log 时应用阶段按原转换路径直接采样 33³ 原表。机内交给图像管线的表仍为 9³。

## 可选工具

也可在电脑上用 Python 3.10 以上版本和随附的 `lut_card.py`，从未加标签的文件创建新 CUB。它检查行数和字段长度，保留原表内容，拒绝覆盖已有输出。在 tools 目录运行示例。

```powershell
python -X utf8 lut_card.py original.cube TRIP01.CUB --id TRIP01 --name "海边日落" --group "我的旅行" --order 10 --base CAMERA --opacity 80 --version v1.0 --desc "傍晚海边，保留天空的暖色。"
```
