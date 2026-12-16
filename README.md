# AER-NC 3.0.1

**分层科学数组无损归档** · 文件修订号 3 · 2026-12-15

归档 NetCDF 并按变量取数可选**体积模式**。需要恢复原文件的每个字节可选**精确模式**。中文规范为准。规范开头列出 1.0 至 3.0 的技术对比及 ERA5 压缩效率，逐文件数据见 [复测记录](bench/comparison.csv)。

[规范 PDF](docs/AER-NC-3.0.pdf) · [Markdown 正文](docs/AER-NC-3.0.md) · [HTML](docs/AER-NC-3.0.html) · [复现实验](REPRODUCE.md) · [引用与发布](PUBLICATION.md)

## 在 Linux 上开始

需要 Python 3.10 以上、NumPy、zstandard。读取、导出或比较 NetCDF 文件需要系统 NetCDF-C 动态库。Debian / Ubuntu 可安装 build-essential 与 libnetcdf-dev。若库不在搜索路径，设置 `AER_NETCDF_LIB` 为动态库路径。测试平台为 Linux x86-64，其他平台未验证。输出路径必须是新文件，所在文件系统要支持硬链接。

```sh
python -m pip install -r requirements.txt
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
make
make check
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
```

源码目录中的 `make` 构建 C99 整数核心。源码目录下的 `python -m aer_nc` 自动加载它。随附的纯 Python wheel 和 zipapp 可单独使用，默认编码器为 portable，仍可慢速解码所有规范模式。为已安装的工具或 zipapp 启用原生核心，执行 `export AER3_TILE_LIB="$PWD/aer_nc/libaer.so"`。只加载自己编译或信任的动态库。

## 选择还原目标

| 模式 | 参数 | 输入与保证 | 归档内切片 |
|---|---|---|---|
| 体积模式（默认） | `--mode compact` | 支持的 NetCDF 模型、类型、属性和未缩放存储值逐位保留 | 支持 |
| 精确模式 | `--mode bytewise` | 任意文件，按字节恢复并验证源文件 SHA-256 | 先解包 |

`--mode` 及 Python 的 `pack(..., mode=...)` 也接受中文名 `体积模式` 和 `精确模式`。下例假定当前目录有 source.nc。

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m aer_nc pack source.nc data.aer --mode compact --engine fast
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
cmp source.nc identical.nc
```

体积模式会自动回写到临时 NC，重新读取并核对每块、组、维度引用、变量和属性。保留存储类型和位模式，包括正负零、NaN 载荷、打包整数、NC_CHAR 和 NC_STRING。源文件物理布局、内部标记、过滤器和字节序可变。用户定义类型、超出能力的模型或要求源文件摘要相同的工作流请使用精确模式。GRIB 文件也可用精确模式保存。

### 体积模式的编码参数

`--engine` 控制搜索策略，`--refs` 控制跨块引用。两者均不改变无损要求。精确模式只使用顺序原始块或 Zstandard 压缩块。

| 参数 | 行为 |
|---|---|
| `--engine auto` | 有原生库时选择 aer，其他情况使用 portable |
| `--engine aer` | 完整候选搜索，按实际编码长度选择。搜索是逐块贪心的 |
| `--engine fast` | 大块缩小候选集合，优先推荐给日常转换 |
| `--engine portable` | 仅使用通用变换和 Zstandard，编码不需要项目的 C 核心 |
| `--refs auto` | 在识别出的时间轴、层轴上分别尝试前一位置，按坐标索引判断 |
| `--refs none` | 禁止引用。对稀疏查询和随机单点读取有利 |
| `--refs time / level / all` | 只试时间、只试层或尝试全部前置轴。每块至多选一个父块 |
| `--tile 128` | 默认窗口边长，支持 32、64、128、256、512 |

完整搜索在 16 × 16 及更大的适用窗口启用宽邻域。fast 在该范围内使用 8、12 及适用的 14。自动识别 time、valid_time、datetime、t 及 pressure_level、level、lev、plev、isobaricinhpa、height、depth、altitude 等维名。它们只影响候选选择。轴顺序与坐标值不改变。实验用 v2、lattice、plain 见复现说明。

## 从归档直接读数据

```sh
python -m aer_nc info pressure.aer --json
python -m aer_nc extract pressure.aer sample.npy --var t --slice 0:1,4:5,0:31,0:41
```

extract 以存储类型导出 .npy，只支持单位步长的区间，每轴一段，保留单长轴。NC_STRING 使用 Python 接口读取。Reader 实例内的文件位置可变，并发使用请每线程单独打开，或加锁。

```python
from aer_nc import Reader
with Reader("pressure.aer") as r:
    print(r.read("pressure_level"))
    data = r.read("t", [slice(0,1), slice(4,5), slice(0,31), slice(0,41)])
    print(data.shape, data.dtype)
```

安装插件后可用 xarray 进行延迟选层。可选依赖 SciPy 支持简单经典模型写出。若需增强型写出，请自行安装 xarray 对应的 NetCDF 引擎。

```sh
python -m pip install '.[xarray]' scipy
export AER3_TILE_LIB="$PWD/aer_nc/libaer.so"
```

```python
import xarray as xr
from aer_nc import to_aer
with xr.open_dataset("pressure.aer", engine="aer") as ds:
    part = ds.t.sel(pressure_level=500).isel(valid_time=0).load()
    print(part.shape)
small = xr.Dataset({"temperature": (("y", "x"), part.values)})
to_aer(small, "plane.aer", format="NETCDF3_CLASSIC", engine="fast")
```

每次打开一个组，可传 group。xarray 可解释时间、掩码与缩放。读取原始值请使用 Reader。to_aer 通过临时 NetCDF 文件写出，逐位保证以该文件为起点。xarray 的上层类型转换、编码选项和遗漏的未使用维度无法凭空恢复。对现有 NC 归档请使用 pack。

## 从旧版工具迁移

3.0.1 保持二进制修订号 3。已有文件可直接打开。旧模式名作为输入别名会发出迁移警告。新脚本请使用 `compact` 和 `bytewise`。比较 `Reader.mode` 或解析 `info --json` 的 `profile` 时也应使用这两个值。原始目录字段见规范第 2.1 节，使用 `Reader.doc["profile"]` 或 `info --wire-json` 可读取固定的磁盘值。目录结构校验应使用后者。

合成向量改名为 `vectors/compact.aer` 和 `vectors/bytewise.aer`，二进制内容保持不变。独立读取器 `tools/standalone.py` 可用于受信样本。

## 迁移和验证

```sh
python -m aer_nc migrate vectors/legacy1.aer upgraded.aer
python -m aer_nc verify upgraded.aer --against vectors/source.nc
```

可读取修订 1、2 和同系列 AXLAB 数组归档。migrate 先验证，再复用原负载、重写目录和文件头，最后重新验证。要获得新预测器的收益应从源 NC 重新编码。AXREPL 联合包和 GRIB 专用实验码流需要各自的旧工具提取。

每次写入会在同一文件系统内创建临时文件。请预留回写和归档所需空间。目录解压上限 64 MiB，每记录 75 字节，超过限制应拆分输入。顺序读缓存至多 256 个可引用块，512 方格的 Float64 高秩数组可能需要约 512 MiB 缓存，另计输出、目录、拟合矩阵和库开销。工具没有网络范围读取、并发写入或原地追加接口。

校验和不能鉴别来源。不要在不设资源上限的生产服务中直接解码未知文件。standalone 和 replay 用于受信样本，完整的结构检查使用主工具。
