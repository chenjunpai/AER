# AER-NC 5.0.1

2026-12-17 · [中文规范](docs/AER-NC-4.0-CN.md) · [English specification](docs/AER-NC-4.0-EN.md) · [README](README.md)

## 本版变化

5.0.1 延续 4.0.0 的二进制修订 4。已有归档可直接打开。升级时请重新构建原生库，保证使用本版的候选搜索实现。`auto` 的选择规则不变，需要平衡编码策略时显式传入 `--engine balanced`。

- 相对 4.0.0，新增 `balanced`。它用采样拟合降低编码开销，仍保存完整残差，并按位校验还原结果。解码器无需拟合。
- 相对 5.0.0，修复在 Linux 上核验 Windows 实验记录时的路径解析，保留库名和摘要检查。系统只返回动态库短名时，按已加载的 NetCDF-C 库定位文件并计算摘要。配对脚本固定追加搜索策略并记录实际取值。
- 区分固定 128 网格的查询标签与实际空间块边界，避免误读 64 和 256 分块实验。命令行与 Python 同时接受 `精确模式` 和旧拼写 `精确模型`。
- 恢复上版中英文 README 章节、根目录单文件工具和 `dist/` 发行布局。另提供不含这些构建产物的源码包。二者各有独立的 `SHA256SUMS`。

## 选择文件

| 文件 | 用途 |
|---|---|
| `AER-NC-5.0.1.zip` | 完整项目。含中英文规范、源码、工具、Wheel、zipapp、测试向量及实验汇总 |
| `AER-NC-5.0.1-source.zip` | 纯源码与文档。适合重建及审计 |
| `AER-NC-5.0.1-verification.zip` | 可选的验证附件。含 5.0.1 本地报告、4.0.0 升级补丁及 5.0.0 历史实验记录 |

安装与迁移见 [README](README.md)。在全新解压目录运行 `python tools/distribution.py check`。测试范围和限制见[测量记录](RESULTS.md)。请按[复现说明](REPRODUCE.md)在自己的数据上比较引擎。

## Release notes

Version 5.0.1 keeps wire revision 4. Existing 4.0.0 archives can be opened directly. Rebuild the native library when upgrading. Select `--engine balanced` explicitly to use sampled fitting and conditional candidate search. The default `auto` policy is unchanged.

This patch handles Windows library names when checking benchmark logs on POSIX, identifies the loaded NetCDF-C library even when given only a soname, records the actual search policy in paired runs, distinguishes physical chunk boundaries from the fixed reference grid, and accepts both Chinese spellings for Bytewise mode. The full bundle contains the CLI zipapp and Wheel. The source bundle is free of installation artifacts. See [measurements](RESULTS.md) for the separation between local 5.0.1 checks and 5.0.0 performance records.
