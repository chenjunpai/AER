# AER-NC 5.0.1 验证记录与性能对照

[复现步骤](REPRODUCE.md) · [5.0.0 逐配置数据](bench/v5/groups.csv) · [4.0.0 记录](bench/4.0.0.md)

## 5.0.1 本地验证

本次在 Linux x86-64 上运行 Python 3.12.16、GCC 14.2、NumPy 2.3.5、SciPy 1.17.0、zstandard 0.25.0 和 NetCDF-C 4.9.3。验证附件的 `local/` 目录保留本版记录。下表与 5.0.0 的 Windows 性能实验分开统计。

| 检查 | 实际覆盖 | 结果 |
|---|---|---|
| C99 核心与回归 | 核心自测、单元测试与故障输入 | 75 项中 73 项通过，0 项失败。缺少 xarray，跳过 `test_bridge` 与 `test_xarray` |
| 4.0.0 ↔ 5.0.1 | 3 份随包 NC、1 份合成 CDF-2。两个版本分进程并加载各自的库 | 32 项通过。旧写新读 8 项，新写旧读 24 项。精确模式另做逐字节比较 |
| 整数交叉解码 | 本版 C、Python 参考算法、独立标量解码器和 4.0.0 核心 | 137 个用例，覆盖全部 23 种整数模式。多个用例可产生相同码流 |
| 规范向量 | 重建 `vectors/` 并逐文件比较 | 4 份有效归档和模式 23–30 的向量一致，完整目录无差异 |
| 分页与偏移 | CDF-2、NetCDF-4 分别 129 MiB，另有超过 5 GiB 的稀疏精确归档 | 各 2,064 块、3 页均通过源数据比较。稀疏归档抽读 6 块，最后偏移为 5,368,710,464 |
| 解码核心 | `cc -Os -std=c99 -DAER_DECODE_ONLY -c aer_nc/aer.c` | 对象文件的 `.text` 为 2,813 字节。范围仅限整数解码核心，不含 Python、容器、Zstandard 和 NetCDF-C |

本轮未重跑完整气象数据集、Windows 安装、xarray 集成或托管 CI。旧版 120 GiB 压力记录仅用于说明历史测试范围。本版保留 CI 工作流，执行结果应与实际提交号绑定。

## 5.0.0 实验的样本和度量

原始记录来自 Windows 11 AMD64、Python 3.12.16、NumPy 2.5.5、zstandard 0.26.0、Zarr 3.4.2、NumCodecs 0.17.1。BLAS、Blosc 和 Zarr 工作线程设为 1，种子为 42，按样本和轮次轮换次序。未锁定 CPU 频率及系统负载。时间差很小时不推断性能提升。

[输入清单](bench/v5/inputs.json) 覆盖 ERA5 气压层、瞬时及累积场、WRF 和 12 份 GOES-19 文件。另列一个 GRIB 文件，仅测精确模式。三份 ERA5 在双方共同的派生文件中去除 `expver`，并核对保留变量的类型、形状及存储位。其余 13 份 NC4 使用完整文件。Zarr 使用实验性的 `aer_nc_schema` 属性映射类型化元数据。该映射没有承诺任意第三方工具可自动恢复完整 NetCDF 模型。

主实验有 16 × 28 × 3 + 3 = 1,347 条。64 和 256 空间块敏感性实验各 72 条。合计 497 组、1,491 条记录、21,048 条逻辑查询日志。WRF 专项另含 8 条运行记录、46,272 条查询。5.0.1 核验程序在 Linux 上复核了已有记录，重算的 7 份 CSV 与本包汇总一致。重算只能验证记录内部一致性。

### 同一配置用于所有文件

下表给出 128 × 128、默认引用和正常空块策略下的 16 文件合计。每个文件、每种配置各重复 3 次，先取中位数再求和。大小取文件长度之和，含头部、目录及元数据。文件系统实际分配字节另见 [group-totals.csv](bench/v5/group-totals.csv) 的 `disk_bytes` 列。时间单位为秒。

| 软件及配置 | 请求时间块 | 归档字节 | 打包 | 打包加源数据核验 | 全量读 |
|---|---:|---:|---:|---:|---:|
| 5.0.0 · aer | 1 | 77,024,603 | 191.074 | 197.259 | 5.710 |
| 5.0.0 · fast | 1 | 77,304,035 | 93.462 | 99.897 | 5.937 |
| 5.0.0 · balanced | 1 | 77,132,495 | 67.930 | 74.282 | 5.879 |
| 5.0.0 · stream | 1 | 117,730,343 | 12.768 | 14.084 | 0.853 |
| 4.0.0 · aer | 1 | 77,024,603 | 191.218 | 197.335 | 5.650 |
| 4.0.0 · fast | 1 | 77,603,487 | 91.383 | 97.809 | 5.951 |
| Zarr · Zstd | 1 | 244,397,626 | 26.479 | 39.498 | 5.406 |
| Zarr · Blosc-LZ4 | 1 | 240,742,890 | 24.618 | 37.883 | 5.050 |
| Zarr · Bitshuffle-Zstd | 1 | 209,075,146 | 25.850 | 38.841 | 5.284 |
| Zarr · Zstd | 4 | 171,489,545 | 11.654 | 16.092 | 2.197 |
| Zarr · Blosc-LZ4 | 4 | 162,529,637 | 10.332 | 14.620 | 2.035 |
| Zarr · Bitshuffle-Zstd | 4 | 159,168,945 | 11.850 | 16.283 | 2.226 |
| Zarr · Zstd | 16 | 172,804,604 | 7.843 | 10.294 | 1.554 |
| Zarr · Blosc-LZ4 | 16 | 158,521,224 | 6.963 | 9.339 | 1.396 |
| Zarr · Bitshuffle-Zstd | 16 | 159,148,035 | 8.266 | 10.708 | 1.494 |

Zstd 等级 3。Blosc + LZ4 使用等级 5 和 Shuffle，Bitshuffle + Zstd 使用 Blosc、等级 3。请求时间块只作用于识别出的时间维，并按实际长度截断。常规策略允许省略填充值块，严格策略显式写出空块。两者和禁用引用的结果均收录在 [groups.csv](bench/v5/groups.csv)。

### 按数据组选最小 Zarr 配置

在 5 组内分别选 Zarr 最小的总文件长度，GOES 全部文件共用一种配置。比较基准因数据组而异，按大小选择不会同时优化时间。AER-NC 固定用 `balanced` 和自动引用。[逐组明细](bench/v5/best-size.csv) 给出每组的配置及原始字节数。

| 16 份可比输入 | AER-NC 5.0.0 | Zarr v3 |
|---|---:|---:|
| 归档字节 | 77,132,495 | 137,092,858 |
| 写入与源数据核验之和 | 74.282 s | 10.322 s |
| 全量读 | 5.879 s | 1.507 s |

AER-NC 体积减少 43.74%，写入及核验耗时约为这组 Zarr 结果的 7.20 倍。AER 的打包还包含内部核验，全量读调用 `Reader.verify()`。Zarr 写入后单独验证，读时逐变量转为数组字节。计时边界不同，这些结果只比较实际工具流程。双方均按相同逻辑窗口取数并核对返回字节。Zarr 的底层读取放大没有直接测量。

完整 16 份 NC4 使用 `balanced` 单独验证时保留 `expver`，输入共 206,186,682 字节，归档 77,132,834 字节，节省 62.59%。完整归档与横向实验相差 339 字节，不能用两者互换计算。

### 配对测试与小窗口读取

- [配对记录](bench/v5/paired.csv) 使用完整 NC4。5.0.0 第二轮相对前一轮的 `balanced` 打包时间由 74.271 秒降至 69.134 秒，减少 6.92%，16 份归档的 SHA-256 均未改变。`fast` 减少 5.58%，`aer` 增加 0.04%。另一组与 RC2 对比时，`balanced` 用时增加 2.87%，体积降低 0.33%。不同轮次的计时不能串联计算。
- [追加搜索实验](bench/v5/ablation.csv) 仅覆盖 6 份文件。`balanced` 的 `gated` 与 `on` 均为 75,154,656 字节，分别耗时 67.266 秒与 72.779 秒，`off` 用时 65.235 秒且归档为 75,407,444 字节。
- [WRF 专项](bench/v5/wrf-queries.csv) 统计 942 个不同的 SST 跨块窗口。首次访问 p50 分别为自动引用 20.66 ms、禁用引用 5.56 ms、常规 Blosc + LZ4 时间块 4 的 2.51 ms。未清空系统缓存。固定 128 网格的跨界标签描述逻辑窗口，5.0.1 新记录使用 `crosses_spatial_chunk` 另行标记实际空间块边界。

## English summary

The tests for 5.0.1 ran on local Linux. Of 75 unit tests, 73 passed and two optional xarray tests were skipped. All 32 bidirectional archive checks with 4.0.0 and 137 integer decoder cases passed. The two paging tests used synthetic 129 MiB arrays. The 5 GiB test sampled six locations in a sparse file.

Performance tables use **5.0.0** data. The matched comparison excludes the string variable `expver` on both sides for three ERA5 inputs. The 16-file `balanced` total was 77,132,495 bytes versus 137,092,858 bytes for the smallest tested Zarr configuration per group. Write plus verification took 74.282 and 10.322 seconds respectively. AER packing includes internal verification. Full reads include AER integrity checks. Each measurement sums per-file medians of three trials. Operating system caches were retained. The 5.0.1 work rechecked the records without timing new runs on those research inputs.
