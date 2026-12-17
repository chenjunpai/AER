# AER-NC 4.0.0 CN

[Markdown 手册中文版](docs/AER-NC-4.0-CN.md) · [Markdown 手册英文版](docs/AER-NC-4.0-EN.md) · [复现实验](REPRODUCE.md) · [引用与发布](PUBLICATION.md)

**最后更新时间　2026-12-17** · 文件修订 4 · [English](#aer-nc-400-en)

本项目通过压缩 NetCDF 文件来减少磁盘占用，降低长期存储成本。

按变量或切片取数可选**体积模式**，需要恢复原文件每个字节可选**精确模式**。以中文规范为准。逐文件结果见[复测记录](bench/comparison.csv)。

[NC4 文件对比](#nc4-文件对比) · [大文件处理](#大文件处理) · [Linux 步骤](#linux-步骤) · [Windows 步骤](#windows-步骤)

## 一、文件体积对比

以下为 ERA5 样本的完整归档大小，单位为 MiB（1 MiB = 1,048,576 字节）。各文件独立编码，含文件头、负载和目录。体积模式使用 128 × 128 窗口和完整搜索。单层包含 120 个时次，气压层包含 48 个时次、8 层和 5 个气象变量。

| 数据集 | 原始 NetCDF | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 |
|---|---|---|---|---|---|
| 瞬时场 | 17.25 | 9.88 | 9.41 | 9.31 | 9.25 |
| 累计场 | 2.25 | 1.54 | 1.50 | 1.50 | 1.49 |
| 单层合计 | 19.50 | 11.42 | 10.91 | 10.81 | 10.75 |
| 气压层 | 56.41 | 35.48 | 33.39 | 25.56 | 25.41 |

| 指标 | 原始 NC | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 |
|---|---|---|---|---|---|
| 单层 · 节省空间 | — | 8.08 MiB | 8.59 MiB | 8.69 MiB | 8.75 MiB |
| 单层 · 空间节省率 | — | 41.46% | 44.05% | 44.56% | 44.89% |
| 单层 · 相对 NC 压缩倍数 | — | 1.71× | 1.79× | 1.80× | 1.81× |
| 气压层 · 节省空间 | — | 20.93 MiB | 23.01 MiB | 30.85 MiB | 31.00 MiB |
| 气压层 · 空间节省率 | — | 37.11% | 40.80% | 54.69% | 54.96% |
| 气压层 · 相对 NC 压缩倍数 | — | 1.59× | 1.69× | 2.21× | 2.22× |
| 气压层 · bit/气象值（含元数据） | — | 9.460 | 8.905 | 6.816 | 6.775 |
| 气压层 · 相对 Float32 压缩倍数 | — | 3.38× | 3.59× | 4.69× | 4.72× |

节省率 = (1 − 归档字节数 / 原始 NC 字节数) × 100%。气压层 Float32 比较以 31,457,280 个气象值为基准。单层未报告可用于同口径计算的原始 Float32 值数。表中大小和比率分别由字节数计算并四舍五入。

1.0 发布记录仅有单层整体近似值（体积模式约 11.42 MiB），没有气压层实测值。表中 1.1 为原版复测，2.0 为依据规范与同系列源码重建的基线，3.0 列使用 3.0.1 工具的实测值。2.0 重建版单层合计比历史记录多 10 字节。相对 2.0，3.0 单层少 105,027 字节（0.92%），气压层少 8,214,785 字节（23.46%）。

### NC4 文件对比

以下 16 份 NetCDF-4（NC4）文件的体积模式均采用 `--engine aer --tile 128 --refs auto`。文件大小以 MiB 计。最后两列分别以原始 NC4 和 3.0.1 归档为基数。

| 数据集 | 原始 NC4 | 3.0.1 体积 | 4.0.0 体积 | 比原件节省 | 比 3.0.1 减少 |
|---|---:|---:|---:|---:|---:|
| WRF · `wrflowinp_d03` | 116.90 | 102.66 | 35.07 | 70.00% | 65.84% |
| ERA5 · 气压层 | 56.41 | 25.56 | 25.41 | 54.96% | 0.60% |
| ERA5 · 单层瞬时 | 17.25 | 9.31 | 9.25 | 46.35% | 0.62% |
| ERA5 · 单层累计 | 2.25 | 1.50 | 1.49 | 33.72% | 0.37% |
| GOES-19 · 12 份 | 3.83 | 2.25 | 2.24 | 41.60% | 0.63% |
| **合计 · 16 份** | 196.63 | 141.28 | 73.46 | 62.64% | 48.01% |

WRF 的 6,596 块中，2,780 块可复用相同的历史数据，2,087 块为常值。它贡献了大部分体积降幅。三份 ERA5 合计从 38,137,011 字节降至 37,908,313 字节，减少 0.60%。合计按字节数加总后计算。

作为 NC3 对照，使用相同气象变量生成的 CDF-1、CDF-2、CDF-5 文件，4.0.0 归档分别比 3.0.1 小 0.62%、65.84%、0.37%。这三份对照未计入上表。样本构造与限制见[实测报告](RESULTS.md)。

## 二、两种模式对比

| 模式 / 样本 | 原始 NC (MiB) | AER 1.1 (MiB) | AER 2.0 (MiB) | AER 3.0 (MiB) | AER 4.0.0 (MiB) |
|---|---|---|---|---|---|
| 单层合计 · 体积 | 19.50 | 11.42 | 10.91 | 10.81 | 10.75 |
| 单层合计 · 精确 | 19.50 | 19.38 | 19.38 | 19.38 | 19.38 |
| 气压层 · 体积 | 56.41 | 35.48 | 33.39 | 25.56 | 25.41 |
| 气压层 · 精确 | 56.41 | 56.33 | 56.32 | 56.32 | 56.32 |
| WRF · 体积 | 116.90 | — | — | 102.66 | 35.07 |
| WRF · 精确 | 116.90 | — | — | 61.46 | 61.46 |
| GOES-19 合计 · 体积 | 3.83 | — | — | 2.25 | 2.24 |
| GOES-19 合计 · 精确 | 3.83 | — | — | 3.29 | 3.29 |
| **NC4 合计 · 体积** | 196.63 | — | — | 141.28 | 73.46 |
| **NC4 合计 · 精确** | 196.63 | — | — | 140.46 | 140.46 |

“—”表示没有同口径记录。3.0 列使用 3.0.1 的结果。两个版本均对 16 份 NC4 使用精确模式打包并解包，还原文件的 SHA-256 全部与原件一致。详见[两种模式逐文件对照](bench/nc4-modes.csv)。

- **体积模式（Compact）**保留受支持的 NetCDF 数据模型、类型、属性和未缩放存储值的每一位，支持按变量和切片读取。文件布局、过滤器和字节序可能变化。
- **精确模式（Bytewise）**按字节恢复原件并核对 SHA-256，读取变量前须解包。任意文件（包括 GRIB）均可使用此模式。
- **3.0 历史实验（4.0.0 未提供此功能）**仅用于可信文件。气压层样本的 3.0 体积归档加 11,165 字节附属文件共 26,812,805 字节（25.57 MiB），在测试环境中重现 80 个 HDF5 压缩块并通过原件 SHA-256 验证。此方法依赖兼容的 DEFLATE 输出，不能替代标准精确模式。

## 三、指标对比

4.0.0 可读取修订 1 至 4。旧版读取器无法打开修订 4 归档。表中“—”表示未列为该版能力。

| 技术指标 | 1.0 | 1.1 | 2.0 | 3.0 | 4.0.0 |
|---|---|---|---|---|---|
| 文件修订号 | 1 | 1 | 2 | 3 | 4 |
| 目录记录 | JSON 六元数组 | 同 1.0 | 73 字节定长 | 75 字节定长 | 75 字节，内联或分页 |
| 整数模式 | 0–6 | 0–6 | 0–10 | 0–14 | 0–14, 23–30 |
| 跨块引用 | 上一时间位置 | 同 1.0 | 同 1.0 | 时间或层等前置轴，距离 1–256 | 距离 1–256，K 允许沿单轴跨步 |
| 最多解码块数（含目标块） | 6 | 6 | 6 | 8 | 8 |
| 读取修订号 | 1 | 1 | 1, 2 | 1, 2, 3 | 1, 2, 3, 4 |
| xarray 接口 | — | ✓ | ✓ | ✓ | ✓ |
| 宽邻域与父块联合预测 | — | — | — | ✓ | ✓ |
| 独立文件级参考读取器 | — | — | ✓ | ✓ | ✓ |
| 空间与时间预测 | ✓ | ✓ | ✓ | ✓ | ✓ |
| 自适应算术编码 | ✓ | ✓ | ✓ | ✓ | ✓ |
| 八邻域定点预测 | — | — | ✓ | ✓ | ✓ |
| 平滑残差上下文 | — | — | ✓ | ✓ | ✓ |
| 分块随机读取 | ✓ | ✓ | ✓ | ✓ | ✓ |
| 分页索引 | — | — | — | — | 每页最多 1,024 条记录 |
| 常值、跨步复制、存储字预测 | — | — | — | — | F、K、B、X |

3.0 使用定点预测、二进制算术流和跨块引用。GCC 14.2、x86-64、`-Os -DAER_DECODE_ONLY` 下整数解码目标文件的 `.text` 为 2,625 字节，不含目录、运行库、Python 和工作内存。首轮气压层完整搜索耗时 240.533 秒，快速搜索为 98.878 秒。优化内存分配后的复测分别为 217.008 和 76.511 秒，归档与首轮逐字节相同。计时仅代表所测环境。

4.0.0 沿用定点预测和二进制算术编码。整数模式 23–30 从局部预测位长开始搜索，在编码结果更短时采用。同一编译选项下，整数解码核心的 [`.text` 为 2,821 字节](bench/decoder-size.txt)。4.0.0 的气压层样本使用 `aer` 打包耗时 163.78 秒，`stream` 为 9.82 秒，两者分别节省 54.96% 和 10.22% 的空间。`stream` 与旧版 `fast` 是不同引擎。

## 四、存储成本推算

以下按 ERA5 单层实测字节比例线性推算，采用十进制单位（1 TB = 1,000 GB）。仅作容量估算，实际压缩率取决于数据特征。

| 原始 NC 数据量 | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 | 4.0.0 节省空间 |
|---|---:|---:|---:|---:|---:|
| 1 GB | 585.4 MB | 559.5 MB | 554.4 MB | 551.1 MB | 448.9 MB |
| 100 GB | 58.54 GB | 55.95 GB | 55.44 GB | 55.11 GB | 44.89 GB |
| **120 GB** | 70.25 GB | 67.14 GB | 66.52 GB | **66.13 GB** | **53.87 GB** |
| 1 TB | 585.4 GB | 559.5 GB | 554.4 GB | 551.1 GB | 448.9 GB |
| 10 TB | 5.854 TB | 5.595 TB | 5.544 TB | 5.511 TB | 4.489 TB |
| 100 TB | 58.54 TB | 55.95 TB | 55.44 TB | 55.11 TB | 44.89 TB |
| 1 PB | 585.4 TB | 559.5 TB | 554.4 TB | 551.1 TB | 448.9 TB |

120 GB 一行按 ERA5 单层样本的比例推算，不能用作实际输出空间上限。下文[120 G 大文件处理](#120-g-大文件处理)中的压力测试使用 120 GiB（约 128.85 GB）的逻辑数组。气压层样本在 4.0.0 体积模式下节省 54.96%。逐文件字节数、SHA-256、环境和复测方法见[测量记录](bench/comparison.csv)、[复现说明](REPRODUCE.md)及[中文规范](docs/AER-NC-4.0-CN.md)。

## Linux 步骤

需要 Python 3.10 以上、NumPy、zstandard。读取、导出或比较 NetCDF 文件需要系统 NetCDF-C 动态库。Debian / Ubuntu 可安装 build-essential 与 libnetcdf-dev。若库不在搜索路径，设置 `AER_NETCDF_LIB` 为动态库路径。测试平台为 Linux x86-64，其他平台未验证。输出路径必须是新文件，所在文件系统要支持硬链接。

```sh
python -m pip install -r requirements.txt
python -m aer_nc --version
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
make
make check
python -m aer_nc info vectors/paged.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

源码目录中的 `make` 构建 C99 整数核心。源码目录下的 `python -m aer_nc` 自动加载它。随附的纯 Python wheel 和 zipapp 可单独使用，默认编码器为 portable，仍可慢速解码所有规范模式。为已安装的工具或 zipapp 启用原生核心，执行 `export AER4_TILE_LIB="$PWD/aer_nc/libaer.so"`。只加载自己编译或信任的动态库。

从 3.x 升级时请重新编译原生核心，并清除指向旧库的 `AER3_TILE_LIB`。`--engine stream` 和 `--engine portable` 均可在没有原生核心时编码。

### 复现案例

解压项目后，在包含 `requirements.txt` 和 `vectors` 的项目根目录逐步执行。输出目录须位于支持硬链接的本地文件系统，并使用新文件名。任一步报错时先停止排查。入门实验使用随包提供的 `legacy/vectors/layers.nc`，无需另外下载数据。

#### 1. 准备运行环境

Debian/Ubuntu 需要 Python 3.10 以上及 venv 支持。无 sudo 权限的集群可使用已有 Conda 环境或管理员提供的 NetCDF-C 与编译器。已配置环境无需重复执行 apt 和 venv 步骤。

```bash
# Debian / Ubuntu
sudo apt-get install build-essential libnetcdf-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python --version
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ls -lh legacy/vectors/layers.nc
mkdir demo-linux
```

#### 2. 验证随包样本

预期验证成功，独立读取器输出摘要。这两项成功并不表示原生核心已经编译。

```bash
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

#### 3. 编译并测试原生核心

使用 GCC 并显式指定 C99。make check 包含编译依赖。若使用经典 Intel ICC，可改用下方替代命令。

```bash
make clean
make CC=gcc CFLAGS="-std=c99 -Wall -Wextra -O3"
make check CC=gcc CFLAGS="-std=c99 -Wall -Wextra -O3"
ls -lh aer_nc/libaer.so
```

```bash
# Intel ICC alternative
make clean
make CC=icc CFLAGS="-std=c99 -O3"
make check CC=icc CFLAGS="-std=c99 -O3"
```

#### 4. 体积模式压缩、查看、验证与解压

预期生成归档和还原 NC 文件。体积模式验证受支持的数据及元数据，不要求物理文件字节完全相同。

```bash
time python -m aer_nc pack legacy/vectors/layers.nc demo-linux/compact.aer --mode compact --engine fast
python -m aer_nc info demo-linux/compact.aer
python -m aer_nc verify demo-linux/compact.aer --against legacy/vectors/layers.nc
time python -m aer_nc unpack demo-linux/compact.aer demo-linux/restored.nc
```

#### 5. 精确模式与 SHA-256 验证

预期 `cmp` 成功，两个 SHA-256 摘要相同。

```bash
python -m aer_nc pack legacy/vectors/layers.nc demo-linux/bytewise.aer --mode bytewise
python -m aer_nc verify demo-linux/bytewise.aer --against legacy/vectors/layers.nc
python -m aer_nc unpack demo-linux/bytewise.aer demo-linux/identical.nc
cmp legacy/vectors/layers.nc demo-linux/identical.nc && sha256sum legacy/vectors/layers.nc demo-linux/identical.nc
```

#### 6. 统计文件大小与运行时间

记录第 4 步体积模式压缩与解压的实际经过时间（Linux 的 real 或 PowerShell 的 TotalSeconds）。按实际字节数计算，不预设样本压缩率。

```bash
python -c "from pathlib import Path; n=Path('legacy/vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-linux/compact.aer'),Path('demo-linux/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. 替换为实际 ERA5 或 GRIB 数据

将实际文件放入项目根目录或替换引号内的路径。GRIB 使用精确模式。Linux 如需完整搜索实验，可将 fast 改为 aer，并使用新的输出文件名。

```bash
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-linux/era5-pressure.aer --mode compact --engine fast
python -m aer_nc verify demo-linux/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-linux/era5-pressure.aer demo-linux/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-linux/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-linux/era5-grib.aer demo-linux/era5-restored.grib
```

#### 8. 常见问题排查

若无法加载 NetCDF-C，请检查 `AER_NETCDF_LIB` 和依赖库。若输出已存在，请换用新文件名。若文件系统不支持硬链接，请改用合适的本地文件系统。Linux 若在 `for (int j = ...)` 处报 `expected an expression`，请检查 C99 编译参数。无法编译时可用 portable 或 stream。遇到 `directory too large`，见[120 G 大文件处理](#120-g-大文件处理)。

## Windows 步骤

以下 PowerShell 配置可作为起点。项目已在 Linux x86-64 上测试，原生 Windows 运行尚未验证。请在项目根目录执行命令。使用支持硬链接的本地文件系统，例如 NTFS，并为输出选择新文件名。

可以安装 Miniconda，创建包含 NetCDF-C 和 Python 依赖的环境。在已启用 Conda 的 PowerShell 中执行

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
```

在当前环境中查找 NetCDF-C DLL。如果文件名为 `netcdf.dll`，将 `AER_NETCDF_LIB` 设置为其完整路径。如果列出的文件名不同，请替换下方路径中的文件名。确保已激活的环境能找到该 DLL 的依赖库。

```powershell
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

首次转换可使用 portable 编码器。它不需要项目的原生 C 核心。读取 NetCDF 输入和回写仍需要 NetCDF-C。

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
python -m aer_nc pack source.nc data.aer --mode compact --engine portable
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
(Get-FileHash source.nc -Algorithm SHA256).Hash -eq (Get-FileHash identical.nc -Algorithm SHA256).Hash
```

### 可选的原生核心

如果已有可信的项目 C99 核心 Windows 构建版本，且与 Python 进程架构及项目 ABI 兼容，可在运行前将 `AER4_TILE_LIB` 指向该 DLL。Linux 的 `make` 命令和 `libaer.so` 路径无法构建 Windows DLL。这里尚未验证 Windows 构建流程。请将示例路径替换为实际 DLL 路径。

```powershell
$env:AER4_TILE_LIB = (Resolve-Path "C:\path\to\libaer.dll").Path
python -m aer_nc pack source.nc native.aer --mode compact --engine fast
python -m aer_nc verify native.aer --against source.nc
```

如果没有兼容的 DLL，请保持 `AER4_TILE_LIB` 未设置，并使用 `--engine portable`。可执行 `Remove-Item Env:AER4_TILE_LIB -ErrorAction SilentlyContinue` 清除当前 PowerShell 会话中的设置。

### NetCDF 数据模型

无需单独下载模型。体积模式通过 NetCDF-C 读取受支持的 NetCDF 数据模型。处理增强型文件时，请使用支持 NetCDF-4 的 NetCDF-C 构建版本。用户定义类型需要使用精确模式。数据模型与编码引擎可独立选择。

配置参考 [Conda 的 Windows 安装说明](https://docs.conda.io/projects/conda/en/latest/user-guide/install/windows.html)和 [Unidata 的 NetCDF-C Windows 指南](https://docs.unidata.ucar.edu/netcdf-c/4.10.0/winbin.html)。

### 逐步复现教学案例

解压项目后，在包含 `requirements.txt` 和 `vectors` 的项目根目录逐步执行。输出目录须位于支持硬链接的本地文件系统，并使用新文件名。任一步报错时先停止排查。入门实验使用随包提供的 `legacy/vectors/layers.nc`，无需另外下载数据。

#### 1. 准备运行环境

使用已启用 Conda 的 PowerShell。若 DLL 实际名称不同，请修改对应路径。原生 Windows 尚未实测。

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
python --version
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
Remove-Item Env:AER4_TILE_LIB -ErrorAction SilentlyContinue
Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
Get-Item legacy/vectors/layers.nc
New-Item -ItemType Directory -Path demo-win
```

#### 2. 验证随包样本

预期验证成功，独立读取器输出摘要。这两项成功并不表示原生核心已经编译。

```powershell
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

#### 3. 编译并测试原生核心

跳过 Linux 的 make 命令。没有可信且兼容的 Windows DLL 时使用 portable 引擎，参见上文原生核心说明。

#### 4. 体积模式压缩、查看、验证与解压

预期生成归档和还原 NC 文件。体积模式验证受支持的数据及元数据，不要求物理文件字节完全相同。

```powershell
Measure-Command { python -m aer_nc pack legacy/vectors/layers.nc demo-win/compact.aer --mode compact --engine portable }
python -m aer_nc info demo-win/compact.aer
python -m aer_nc verify demo-win/compact.aer --against legacy/vectors/layers.nc
Measure-Command { python -m aer_nc unpack demo-win/compact.aer demo-win/restored.nc }
```

#### 5. 精确模式与 SHA-256 验证

预期 PowerShell 返回 `True`。

```powershell
python -m aer_nc pack legacy/vectors/layers.nc demo-win/bytewise.aer --mode bytewise
python -m aer_nc verify demo-win/bytewise.aer --against legacy/vectors/layers.nc
python -m aer_nc unpack demo-win/bytewise.aer demo-win/identical.nc
(Get-FileHash legacy/vectors/layers.nc -Algorithm SHA256).Hash -eq (Get-FileHash demo-win/identical.nc -Algorithm SHA256).Hash
```

#### 6. 统计文件大小与运行时间

记录第 4 步体积模式压缩与解压的实际经过时间（Linux 的 real 或 PowerShell 的 TotalSeconds）。按实际字节数计算，不预设样本压缩率。

```powershell
python -c "from pathlib import Path; n=Path('legacy/vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-win/compact.aer'),Path('demo-win/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. 替换为实际 ERA5 或 GRIB 数据

将实际文件放入项目根目录或替换引号内的路径。GRIB 使用精确模式。若已配置兼容的 4.0 原生 DLL，可将 portable 改为 aer 并使用新输出文件名。

```powershell
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-win/era5-pressure.aer --mode compact --engine portable
python -m aer_nc verify demo-win/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-win/era5-pressure.aer demo-win/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-win/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-win/era5-grib.aer demo-win/era5-restored.grib
```

#### 8. 常见问题排查

若无法加载 NetCDF-C，请检查 `AER_NETCDF_LIB`、当前 Conda 环境和 DLL 依赖。输出已存在时请改用新文件名。目标卷需支持硬链接。没有兼容 DLL 时，使用 portable 或 stream。遇到 `directory too large`，见[120 G 大文件处理](#120-g-大文件处理)。

## 选择还原目标

| 模式 | 参数 | 输入与保证 | 归档内切片 |
|---|---|---|---|
| 体积模式（默认） | `--mode compact` | 支持的 NetCDF 模型、类型、属性和未缩放存储值逐位保留 | 支持 |
| 精确模式 | `--mode bytewise` | 任意文件，按字节恢复并验证源文件 SHA-256 | 先解包 |

`--mode` 和 Python 的 `pack(..., mode=...)` 均接受 `compact` 和 `bytewise`。工具也接受中文别名 `体积模式` 和 `精确模型`。后者是 4.0.0 命令行的实际拼写。建议脚本统一使用英文选项。以下示例假设当前目录有 source.nc。

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m aer_nc pack source.nc data.aer --mode compact --engine fast
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
cmp source.nc identical.nc
```

体积模式默认逐块试解并验证完整归档。使用 `--check export` 可在提交归档前额外写出临时 NC，重新读取并核对每块、组、维度引用、变量和属性。体积模式保留存储类型和位模式，包括正负零、NaN 载荷、打包整数、NC_CHAR 和 NC_STRING。源文件物理布局、内部标记、过滤器和字节序可变。用户定义类型、超出能力的模型或要求源文件摘要相同的工作流请使用精确模式。GRIB 文件也可用精确模式保存。

### 体积模式的编码参数

`--engine` 控制搜索策略，`--refs` 控制跨块引用。两者均不改变无损要求。精确模式只使用顺序原始块或 Zstandard 压缩块。

| 参数 | 行为 |
|---|---|
| `--engine auto` | 有原生库时选择 aer，其他情况使用 portable |
| `--engine aer` | 完整候选搜索，按实际编码长度选择。搜索是逐块贪心的 |
| `--engine fast` | 缩小原生预测器的搜索范围，需要 C 核心 |
| `--engine stream` | 适合快速处理大文件。尝试常值、复制和存储字差分，跳过格点拟合，无需 C 核心 |
| `--engine portable` | 保留可逆格点、差分和 Zstandard，无需 C 核心 |
| `--check stream` | 默认验证完整归档，省去临时 NC |
| `--check export` | 体积模式另做一次完整 NC 导出和回读检查 |
| `--progress N` | 每 N 块报告进度，默认 0 表示关闭 |
| `--refs auto` | 在识别出的时间轴、层轴上分别尝试前一位置，按坐标索引判断 |
| `--refs none` | 禁止引用。对稀疏查询和随机单点读取有利 |
| `--refs time / level / all` | 只试时间、只试层或尝试全部前置轴。每块至多选一个父块 |
| `--tile 128` | 默认窗口边长，支持 32、64、128、256、512 |

完整搜索在 16 × 16 及更大的适用窗口启用宽邻域。fast 在该范围内尝试基础模式 8、12 和适用的 14，并可尝试对应的新前缀。自动识别 time、valid_time、datetime、t 及 pressure_level、level、lev、plev、isobaricinhpa、height、depth、altitude 等维名。它们只影响候选选择。轴顺序与坐标值不改变。lattice 和 plain 用于缩减预测器集合的对照实验。`--engine v2` 写出修订 2，仍有旧目录限制。

### 大文件处理

如果 3.0.1 及以下的版本在压缩末尾报 `AER: directory too large`，请保留原始 NC 文件，使用 4.0.0 重新打包。3.0.1 及以下的版本把全部记录放进一个上限为 64 MiB 的目录，每条 75 字节，约 89.5 万块就可能超限。实际门槛取决于块数和元数据大小。4.0.0 把记录分成索引页，根目录只需容纳元数据和页表。**分页适用于所有写出修订 4 的引擎**，无需为了启用分页而切换压缩算法。

以下步骤适用于体积模式。命令按 Linux 终端和 Windows PowerShell 通用的写法给出，请在项目根目录执行。将 `large.nc` 替换为实际路径。建议先用随包的 `vectors/paged.nc` 走通流程。各步骤请使用新输出文件名，遇到错误先停止。

#### 1. 检查版本、块数和空间

```sh
python -m aer_nc --version
python -m aer_nc plan "large.nc" --tile 128
```

确认版本为 `AER-NC 4.0.0`。`plan` 读取 NetCDF 模型，按窗口大小计算目录需求，不扫描变量值。

| 输出字段 | 如何判断 |
|---|---|
| `blocks`、`external_pages` | 总块数和外部页数。小归档可直接将记录放在根目录中 |
| `old_limit_exceeded` | `true` 表示旧版单目录超限。若 `root_fits` 为 `true`，可以继续用 4.0.0 打包 |
| `root_bytes`、`root_fits` | 4.0 根目录预计字节数和是否满足 64 MiB 上限。若为 `false`，可改用 `--tile 256` 重新预检，打包时也要用相同窗口 |

增大窗口只能减少空间分块，不能合并时间或层次。若仍超限，检查大属性和前置轴长度，必要时按时间分文件。只需原件时可选择 `bytewise`。`plan` 仅用于体积模式，无法判断压缩率或剩余磁盘空间。

输出盘须支持大文件和硬链接。Linux 可用 `df -h .`，PowerShell 可用 `Get-PSDrive -PSProvider FileSystem` 检查目标卷。预留最终归档和一份临时压缩索引的空间。已有压缩的 NC4 解码后可能远大于原文件，执行 `unpack` 或 `--check export` 前还需为完整还原文件留出空间。

#### 2. 根据数据选择一条打包命令

**重复时次较多的 WRF，优先考虑速度。** `stream` 无需编译 C 核心。 WRF 样本耗时 6.31 秒，节省 64.59%。完整搜索耗时 76.25 秒，约节省 70.00%。

```sh
python -m aer_nc pack "large.nc" "large.aer" --mode compact --engine stream --tile 128 --check stream --progress 10000
```

**ERA5 或优先考虑归档体积的文件。** 已编译 4.0 原生核心时可用 `aer`。同一份 ERA5 气压层样本中，`aer` 比 `stream` 多节省约 44.74 个百分点。以下命令与上一条二选一。

```sh
python -m aer_nc pack "large.nc" "large.aer" --mode compact --engine aer --tile 128 --check stream --progress 10000
```

`--engine stream` 选择编码策略。`--check stream` 控制打包后的完整归档验证，不额外生成整份临时 NC。`--progress 10000` 每处理 10,000 块报告一次进度，结束时另报最后一批。开头和结尾还会计算源文件 SHA-256，期间块计数可能暂时不变。保持输入文件不变。4.0.0 不支持断点续写，旧版未完成的输出也不能用 `migrate` 修复。

#### 3. 验证归档，按需还原

```sh
python -m aer_nc info "large.aer"
python -m aer_nc verify "large.aer" --against "large.nc"
```

确认 `info` 显示 `wire 4`，并等到 `verify` 输出 `compact OK`。它会逐块比较源数据并检查模型和属性。若只需读取变量切片，可直接使用下一节的方法。需要完整 NC 时再执行以下命令。

```sh
python -m aer_nc unpack "large.aer" "large-restored.nc"
python -m aer_nc verify "large.aer" --against "large-restored.nc"
```

在完成所需的还原检查前保留原件。体积模式允许物理文件摘要变化。

这里假设大文件为 120 G， 只需逐字节还原 120 G 原件时，可以直接走下面的精确模式流程，跳过体积模式的预检及打包步骤。精确模式每块最多 4 MiB，120 GiB 恰好分成 30,720 块。每 1,024 块报告一次进度，约为 4 GiB。解包前另留一份原文件大小的空间。

```sh
python -m aer_nc pack "large.nc" "original.aer" --mode bytewise --progress 1024
python -m aer_nc verify "original.aer" --against "large.nc"
python -m aer_nc unpack "original.aer" "identical.nc"
python -m aer_nc verify "original.aer" --against "identical.nc"
```

#### 4. 120 GiB 验证范围

| 合成样本 | 变量逻辑容量 | 块数 | 索引页 | 峰值常驻内存 | 全量源数据比较 |
|---|---:|---:|---:|---:|---|
| [CDF-2 稀疏文件](bench/large-cdf2.json) | 120 GiB | 1,966,080 | 1,920 | 67.5 MiB | 通过 |
| [NC4 未分配填充值块](bench/large-nc4.json) | 120 GiB | 1,966,080 | 1,920 | 118.0 MiB | 通过 |

两项都使用 `stream` 和 128 × 128 窗口。两份合成源文件在磁盘上各实际分配 204 KiB，表中的 120 GiB 指读取全部变量值时的逻辑容量。旧版仅记录区就需 147,456,000 字节，4.0 的页表为 115,200 字节，记录另存于各页。两项都完成了打包、全档验证、跨页抽读及源文件全量比对，未另行导出完整的 120 GiB NC。另对一份超过 120 GiB 的[稀疏归档](bench/offset.json)抽读 6 块，检查了末块位置和 64 位偏移。以上是容量与寻址测试，不能据此预测真实 120 G 气象文件的压缩率、用时或内存上限。

## 从归档直接读数据

下例假设已将含 `t` 和 `pressure_level` 的 ERA5 气压层归档命名为 `pressure.aer`。若已完成上面的复现案例，请将示例路径替换为 `demo-linux/era5-pressure.aer` 或 `demo-win/era5-pressure.aer`。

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

安装插件后可用 xarray 进行延迟选层。可选依赖 SciPy 支持简单经典模型写出。若需增强型写出，请自行安装 xarray 对应的 NetCDF 引擎。以下示例使用在 Linux 上编译的原生核心。本次复测未安装 xarray，相关两项测试跳过。

```sh
python -m pip install '.[xarray]' scipy
export AER4_TILE_LIB="$PWD/aer_nc/libaer.so"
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

## 从旧版迁移

4.0.0 默认写出二进制修订 4，可直接打开修订 1 至 3 的归档。旧模式名作为输入别名会发出迁移警告。新脚本请使用 `compact` 和 `bytewise`。比较 `Reader.mode` 或解析 `info --json` 的 `profile` 时也应使用这两个值。原始目录字段见规范第 2.1 节，使用 `Reader.doc["profile"]` 或 `info --wire-json` 可读取固定的磁盘值。目录结构校验应使用后者。

修订 4 的样例在 `vectors/`，旧版向量和源文件在 `legacy/vectors/`。独立读取器 `tools/standalone.py` 可核对受信的修订 3 和 4 样本。修订 4 的 `Reader.rec`、`blocks` 和 `depth` 按需读取。请在 Reader 打开期间访问，大文件应避免用 `list()` 展开全部记录。

## 迁移和验证

```sh
python -m aer_nc migrate legacy/vectors/legacy1.aer upgraded.aer
python -m aer_nc verify upgraded.aer --against legacy/vectors/source.nc
```

可读取修订 1、2、3 及同系列的修订 1 AXLAB 数组归档。migrate 先验证，再复用原负载、重写目录和文件头，最后重新验证。要获得新预测器的收益应从源 NC 重新编码。AXREPL 联合包和 GRIB 专用实验码流需要各自的旧工具提取。

每次写入会在同一文件系统内创建临时文件。请预留回写和归档所需空间。修订 4 的根目录解压上限为 64 MiB。分页后，每页最多 1,024 条 75 字节记录，按需缓存至多 4 页。顺序读缓存至多 256 个可引用块，512 方格的 Float64 高秩数组可能需要约 512 MiB 缓存，另计输出、目录、拟合矩阵和库开销。工具没有网络范围读取、并发写入或原地追加接口。

校验和不能鉴别来源，不要在不设资源上限的生产服务中直接解码未知文件。standalone 用于受信的样本文件，完整的结构检查使用主工具。

---

# AER-NC 4.0.0 EN

**Last updated 2026-12-17** · Wire revision 4 · [中文](#aer-nc-400-cn)

[Chinese Markdown Manual](docs/AER-NC-4.0-CN.md) · [English Markdown Manual](docs/AER-NC-4.0-EN.md) · [Reproducing Experiments](REPRODUCE.md) · [Citation and Publication](PUBLICATION.md)

AER-NC compresses NetCDF files to reduce disk use and long-term storage costs.

Use **Compact Mode** to read variables or slices directly. Choose **Bytewise Mode** to restore every byte of the original file. The Chinese specification is authoritative. See the [per-file results](bench/comparison.csv).

[NC4 file comparison](#nc4-file-comparison) · [Processing 120 GB files](#processing-120-gb-files) · [Linux](#getting-started-on-linux) · [Windows](#getting-started-on-windows)

## 1. File Size Comparison

The table reports complete ERA5 archive sizes in MiB (1 MiB = 1,048,576 bytes). Files were encoded independently, including headers, payloads and directories. Compact Mode used 128 × 128 windows and full search. The single-level sample contains 120 time steps. The pressure-level sample contains 48 time steps, 8 levels and 5 meteorological variables.

| Dataset | Original NetCDF | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 |
|---|---|---|---|---|---|
| Instantaneous field | 17.25 | 9.88 | 9.41 | 9.31 | 9.25 |
| Accumulated field | 2.25 | 1.54 | 1.50 | 1.50 | 1.49 |
| Single-level total | 19.50 | 11.42 | 10.91 | 10.81 | 10.75 |
| Pressure levels | 56.41 | 35.48 | 33.39 | 25.56 | 25.41 |

| Metric | Original NC | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 |
|---|---|---|---|---|---|
| Single levels · Space saved | — | 8.08 MiB | 8.59 MiB | 8.69 MiB | 8.75 MiB |
| Single levels · Space saved (%) | — | 41.46% | 44.05% | 44.56% | 44.89% |
| Single levels · Ratio vs NC | — | 1.71× | 1.79× | 1.80× | 1.81× |
| Pressure levels · Space saved | — | 20.93 MiB | 23.01 MiB | 30.85 MiB | 31.00 MiB |
| Pressure levels · Space saved (%) | — | 37.11% | 40.80% | 54.69% | 54.96% |
| Pressure levels · Ratio vs NC | — | 1.59× | 1.69× | 2.21× | 2.22× |
| Pressure levels · bits per meteorological value (including overhead) | — | 9.460 | 8.905 | 6.816 | 6.775 |
| Pressure levels · ratio vs raw Float32 | — | 3.38× | 3.59× | 4.69× | 4.72× |

Space saved = (1 − archive bytes / original NC bytes) × 100%. The pressure-level Float32 comparison uses 31,457,280 meteorological values. A comparable raw Float32 value count is not reported for the single-level sample. Sizes and ratios are rounded independently from byte counts.

The 1.0 release record contains only an approximate single-level total of 11.42 MiB in Compact Mode and no pressure-level measurement. The table uses a 1.1 original-tool retest, a 2.0 baseline reconstructed from the specification and related source, and the 3.0.1 tools for 3.0. The reconstructed 2.0 single-level total exceeds the historical record by 10 bytes. Relative to 2.0, 3.0 saves 105,027 bytes (0.92%) on single levels and 8,214,785 bytes (23.46%) on pressure levels.

### NC4 file comparison

Both versions used `--engine aer --tile 128 --refs auto` in Compact Mode on the same 16 NetCDF-4 (NC4) files. Sizes are in MiB. The last two columns use the original file and the 3.0.1 archive as their respective baselines.

| Dataset | Original NC4 | 3.0.1 Compact | 4.0.0 Compact | Saved vs original | Reduction vs 3.0.1 |
|---|---:|---:|---:|---:|---:|
| WRF · `wrflowinp_d03` | 116.90 | 102.66 | 35.07 | 70.00% | 65.84% |
| ERA5 · Pressure levels | 56.41 | 25.56 | 25.41 | 54.96% | 0.60% |
| ERA5 · Instantaneous | 17.25 | 9.31 | 9.25 | 46.35% | 0.62% |
| ERA5 · Accumulated | 2.25 | 1.50 | 1.49 | 33.72% | 0.37% |
| GOES-19 · 12 files | 3.83 | 2.25 | 2.24 | 41.60% | 0.63% |
| **Total · 16 files** | 196.63 | 141.28 | 73.46 | 62.64% | 48.01% |

WRF accounts for most of the reduction. Of its 6,596 blocks, 2,780 reused identical earlier data and 2,087 held constant values. The three ERA5 archives together fell from 38,137,011 to 37,908,313 bytes, a 0.60% reduction. Totals use sums of byte counts.

The NC3 controls were built from matching fields. The 4.0.0 archives were 0.62%, 65.84% and 0.37% smaller than 3.0.1 for CDF-1, CDF-2 and CDF-5, respectively. These three controls are excluded from the NC4 total. See the [test report](RESULTS.md) for construction and limitations.

## 2. Lossless Mode Comparison

| Mode / sample | Original NC (MiB) | AER 1.1 (MiB) | AER 2.0 (MiB) | AER 3.0 (MiB) | AER 4.0.0 (MiB) |
|---|---|---|---|---|---|
| Single-level total · Compact | 19.50 | 11.42 | 10.91 | 10.81 | 10.75 |
| Single-level total · Bytewise | 19.50 | 19.38 | 19.38 | 19.38 | 19.38 |
| Pressure levels · Compact | 56.41 | 35.48 | 33.39 | 25.56 | 25.41 |
| Pressure levels · Bytewise | 56.41 | 56.33 | 56.32 | 56.32 | 56.32 |
| WRF · Compact | 116.90 | — | — | 102.66 | 35.07 |
| WRF · Bytewise | 116.90 | — | — | 61.46 | 61.46 |
| GOES-19 total · Compact | 3.83 | — | — | 2.25 | 2.24 |
| GOES-19 total · Bytewise | 3.83 | — | — | 3.29 | 3.29 |
| **NC4 total · Compact** | 196.63 | — | — | 141.28 | 73.46 |
| **NC4 total · Bytewise** | 196.63 | — | — | 140.46 | 140.46 |

A dash indicates no comparable measurement. The 3.0 column uses 3.0.1 measurements. Both 3.0.1 and 4.0.0 packed and unpacked all 16 NC4 files in Bytewise Mode. Every restored file matched the original SHA-256 digest. See the [per-file mode comparison](bench/nc4-modes.csv).

- **Compact Mode** preserves supported NetCDF data models, types, attributes and every bit of unscaled stored values. It supports variable and slice reads. File layout, filters and byte order may change.
- **Bytewise Mode** restores the original bytes and checks SHA-256. Unpack before reading variables. It accepts arbitrary files, including GRIB.
- **Historical 3.0 reconstruction experiment** (unavailable in 4.0.0) is for trusted files only. For the pressure-level sample, the 3.0 compact archive plus an 11,165-byte sidecar totals 26,812,805 bytes (25.57 MiB). The test environment reproduced all 80 HDF5 compressed chunks and verified the original SHA-256. This requires compatible DEFLATE output and does not replace standard Bytewise Mode.

## 3. Technical Capabilities

Version 4.0.0 reads revisions 1 through 4. Older readers cannot open revision 4 archives. A dash indicates a feature not listed for that version.

| Feature | 1.0 | 1.1 | 2.0 | 3.0 | 4.0.0 |
|---|---|---|---|---|---|
| File revision | 1 | 1 | 2 | 3 | 4 |
| Directory records | JSON six-element arrays | Same as 1.0 | 73 bytes, fixed | 75 bytes, fixed | 75 bytes, inline or paged |
| Integer modes | 0–6 | 0–6 | 0–10 | 0–14 | 0–14, 23–30 |
| Cross-block references | Previous time position | Same as 1.0 | Same as 1.0 | Leading axes including time or level, distance 1–256 | 1–256 blocks, K may skip steps on one axis |
| Maximum blocks decoded, including target | 6 | 6 | 6 | 8 | 8 |
| Readable revisions | 1 | 1 | 1, 2 | 1, 2, 3 | 1, 2, 3, 4 |
| xarray interface | — | Yes | Yes | Yes | Yes |
| Wide-neighborhood and parent joint prediction | — | — | — | Yes | Yes |
| Independent file-level reference reader | — | — | Yes | Yes | Yes |
| Spatial and temporal prediction | Yes | Yes | Yes | Yes | Yes |
| Adaptive arithmetic coding | Yes | Yes | Yes | Yes | Yes |
| Eight-neighbor fixed-point prediction | — | — | Yes | Yes | Yes |
| Smooth residual context | — | — | Yes | Yes | Yes |
| Block random access | Yes | Yes | Yes | Yes | Yes |
| Paged index | — | — | — | — | Up to 1,024 records per page |
| Constants, strided copies and storage-word prediction | — | — | — | — | F, K, B, X |

Version 3.0 uses fixed-point prediction, a binary arithmetic stream and cross-block references. With GCC 14.2 on x86-64 and `-Os -DAER_DECODE_ONLY`, the integer decoder object's `.text` is 2,625 bytes, excluding directory handling, runtime libraries, Python and working memory. The initial pressure-level full search took 240.533 seconds and fast search took 98.878 seconds. After memory-allocation optimization, repeat runs took 217.008 and 76.511 seconds respectively, producing byte-identical archives to the initial runs. Timings apply to the tested environment.

Version 4.0.0 keeps fixed-point prediction and binary arithmetic coding. Modes 23–30 start from the predicted residual length and are selected when they reduce the encoded size. With the same compiler options, the integer decoder [uses 2,821 bytes of `.text`](bench/decoder-size.txt). For the pressure-level sample, `aer` took 163.78 seconds and saved 54.96%. The new `stream` engine took 9.82 seconds and saved 10.22%. The earlier `fast` engine remains a separate option.

## 4. Large-Scale Storage Estimates

These linear estimates use the measured ERA5 single-level byte ratios and decimal units (1 TB = 1,000 GB). Actual compression depends on the data.

| Original NC | AER 1.1 | AER 2.0 | AER 3.0 | AER 4.0.0 | Space saved in 4.0.0 |
|---|---:|---:|---:|---:|---:|
| 1 GB | 585.4 MB | 559.5 MB | 554.4 MB | 551.1 MB | 448.9 MB |
| 100 GB | 58.54 GB | 55.95 GB | 55.44 GB | 55.11 GB | 44.89 GB |
| **120 GB** | 70.25 GB | 67.14 GB | 66.52 GB | **66.13 GB** | **53.87 GB** |
| 1 TB | 585.4 GB | 559.5 GB | 554.4 GB | 551.1 GB | 448.9 GB |
| 10 TB | 5.854 TB | 5.595 TB | 5.544 TB | 5.511 TB | 4.489 TB |
| 100 TB | 58.54 TB | 55.95 TB | 55.44 TB | 55.11 TB | 44.89 TB |
| 1 PB | 585.4 TB | 559.5 TB | 554.4 TB | 551.1 TB | 448.9 TB |

The 120 GB row estimates space using the ERA5 single-level ratio. Actual archives may exceed that estimate. The [large-file tests](#processing-120-gb-files) used 120 GiB of logical data, about 128.85 GB. Compact Mode saved 54.96% on the 4.0.0 pressure-level sample. See the [measurements](bench/comparison.csv), [reproduction guide](REPRODUCE.md) and [English specification](docs/AER-NC-4.0-EN.md).

## Getting Started on Linux

Python 3.10 or later, NumPy, and zstandard are required. Reading, exporting, or comparing NetCDF files requires the system NetCDF-C shared library. On Debian or Ubuntu, install build-essential and libnetcdf-dev. If the library is outside the library search path, set `AER_NETCDF_LIB` to the shared library path. Testing was performed on Linux x86-64. Other platforms have not been verified. Output paths must refer to new files, and the filesystem must support hard links.

```sh
python -m pip install -r requirements.txt
python -m aer_nc --version
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
make
make check
python -m aer_nc info vectors/paged.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

Running `make` in the source directory builds the C99 integer core. Running `python -m aer_nc` from that directory loads it automatically. The included pure Python wheel and zipapp can be used independently. Their default encoder is portable, and they can still decode all specified modes, albeit more slowly. To enable the native core for an installed tool or zipapp, run `export AER4_TILE_LIB="$PWD/aer_nc/libaer.so"`. Load only shared libraries you compiled yourself or trust.

When upgrading from 3.x, rebuild the native core and unset `AER3_TILE_LIB` if it points to an older library. Both `--engine stream` and `--engine portable` work without the native core.

### Step-by-step reproducible example

Run each step from the extracted project root (the directory containing `requirements.txt` and `vectors`). Use a new output directory on a local filesystem supporting hard links. Stop if any command fails. The bundled `legacy/vectors/layers.nc` is the input. No external download is needed.

#### 1. Prepare the environment

On Debian/Ubuntu, use Python 3.10+ with venv support. On a cluster without sudo, use an existing Conda environment or administrator-provided NetCDF-C and compiler instead. Skip the apt or venv steps in an already configured environment.

```bash
# Debian / Ubuntu
sudo apt-get install build-essential libnetcdf-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python --version
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ls -lh legacy/vectors/layers.nc
mkdir demo-linux
```

#### 2. Check the bundled archives

Expect successful verification and a digest from the standalone reader. These checks do not prove the native core is built.

```bash
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

#### 3. Build and test the native core

Build with GCC and explicit C99 flags. `make check` depends on the build. If using classic Intel ICC, use the alternative below instead of GCC.

```bash
make clean
make CC=gcc CFLAGS="-std=c99 -Wall -Wextra -O3"
make check CC=gcc CFLAGS="-std=c99 -Wall -Wextra -O3"
ls -lh aer_nc/libaer.so
```

```bash
# Intel ICC alternative
make clean
make CC=icc CFLAGS="-std=c99 -O3"
make check CC=icc CFLAGS="-std=c99 -O3"
```

#### 4. Compress, inspect, verify and restore

The archive and restored NetCDF should be created successfully. Compact verification checks supported data and metadata, not physical file identity.

```bash
time python -m aer_nc pack legacy/vectors/layers.nc demo-linux/compact.aer --mode compact --engine fast
python -m aer_nc info demo-linux/compact.aer
python -m aer_nc verify demo-linux/compact.aer --against legacy/vectors/layers.nc
time python -m aer_nc unpack demo-linux/compact.aer demo-linux/restored.nc
```

#### 5. Bytewise restoration and SHA-256

Expect `cmp` to succeed and the SHA-256 digests to match.

```bash
python -m aer_nc pack legacy/vectors/layers.nc demo-linux/bytewise.aer --mode bytewise
python -m aer_nc verify demo-linux/bytewise.aer --against legacy/vectors/layers.nc
python -m aer_nc unpack demo-linux/bytewise.aer demo-linux/identical.nc
cmp legacy/vectors/layers.nc demo-linux/identical.nc && sha256sum legacy/vectors/layers.nc demo-linux/identical.nc
```

#### 6. Measure size and runtime

Record the wall-clock time from step 4 (compact pack/unpack). Compare actual byte counts. No fixed compression ratio is promised for the bundled sample.

```bash
python -c "from pathlib import Path; n=Path('legacy/vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-linux/compact.aer'),Path('demo-linux/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. Use your own ERA5 or GRIB data

Copy your own files into the project root or replace the quoted paths. For GRIB use Bytewise Mode. For a full-search Linux experiment, replace fast with aer and use a fresh output name.

```bash
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-linux/era5-pressure.aer --mode compact --engine fast
python -m aer_nc verify demo-linux/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-linux/era5-pressure.aer demo-linux/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-linux/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-linux/era5-grib.aer demo-linux/era5-restored.grib
```

#### 8. Troubleshooting

If NetCDF-C fails to load, check `AER_NETCDF_LIB` and its dependencies. Use a new filename on a filesystem supporting hard links. If Linux reports `expected an expression` at `for (int j = ...)`, check the C99 flags. If compilation is unavailable, use portable or stream. For `directory too large`, see [Processing 120 GB files](#processing-120-gb-files).

## Getting Started on Windows

The following PowerShell setup is a suggested starting point. The project has been tested on Linux x86-64. Native Windows operation has not been verified. Run commands from the project root. Use a local filesystem that supports hard links, such as NTFS, and choose new output filenames.

One option is to install Miniconda and create an environment with NetCDF-C and the Python dependencies. In a Conda-enabled PowerShell prompt, run

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
```

Locate the NetCDF-C DLL in the active environment. If it is named `netcdf.dll`, set `AER_NETCDF_LIB` to its full path. If the listing shows a different name, substitute that name below. Keep the DLL's dependencies available in the activated environment.

```powershell
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

For a first conversion, use the portable encoder. It does not require the project's native C core. NetCDF input and write-back still require NetCDF-C.

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
python -m aer_nc pack source.nc data.aer --mode compact --engine portable
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
(Get-FileHash source.nc -Algorithm SHA256).Hash -eq (Get-FileHash identical.nc -Algorithm SHA256).Hash
```

### Optional Native Core

If you have a trusted Windows build of the project's C99 core compatible with your Python process architecture and the project's ABI, point `AER4_TILE_LIB` to that DLL before running the tool. The Linux `make` instructions and `libaer.so` path do not build a Windows DLL. No Windows build procedure has been verified here. Replace the example path with the actual DLL path.

```powershell
$env:AER4_TILE_LIB = (Resolve-Path "C:\path\to\libaer.dll").Path
python -m aer_nc pack source.nc native.aer --mode compact --engine fast
python -m aer_nc verify native.aer --against source.nc
```

If no compatible DLL is available, leave `AER4_TILE_LIB` unset and use `--engine portable`. To remove the setting in the current PowerShell session, run `Remove-Item Env:AER4_TILE_LIB -ErrorAction SilentlyContinue`.

### NetCDF Data Models

No separate model download is needed. Compact Mode reads supported NetCDF data models through NetCDF-C. For enhanced-model files, use a NetCDF-C build with NetCDF-4 support. User-defined types require Bytewise Mode. The chosen data model and the encoder engine are independent settings.

Setup references include [Conda on Windows](https://docs.conda.io/projects/conda/en/latest/user-guide/install/windows.html) and [Unidata's NetCDF-C Windows guide](https://docs.unidata.ucar.edu/netcdf-c/4.10.0/winbin.html).

### Step-by-step reproducible example

Run each step from the extracted project root (the directory containing `requirements.txt` and `vectors`). Use a new output directory on a local filesystem supporting hard links. Stop if any command fails. The bundled `legacy/vectors/layers.nc` is the input. No external download is needed.

#### 1. Prepare the environment

Use a Conda-enabled PowerShell. Adjust the DLL filename if the listing differs. Native Windows has not been verified.

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
python --version
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
Remove-Item Env:AER4_TILE_LIB -ErrorAction SilentlyContinue
Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
Get-Item legacy/vectors/layers.nc
New-Item -ItemType Directory -Path demo-win
```

#### 2. Check the bundled archives

Expect successful verification and a digest from the standalone reader. These checks do not prove the native core is built.

```powershell
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
python -m aer_nc info vectors/joint.aer
python -m aer_nc verify vectors/joint.aer --against legacy/vectors/layers.nc
```

#### 3. Build and test the native core

Skip Linux make commands. Use portable unless you have a trusted compatible Windows DLL, as described above.

#### 4. Compress, inspect, verify and restore

The archive and restored NetCDF should be created successfully. Compact verification checks supported data and metadata, not physical file identity.

```powershell
Measure-Command { python -m aer_nc pack legacy/vectors/layers.nc demo-win/compact.aer --mode compact --engine portable }
python -m aer_nc info demo-win/compact.aer
python -m aer_nc verify demo-win/compact.aer --against legacy/vectors/layers.nc
Measure-Command { python -m aer_nc unpack demo-win/compact.aer demo-win/restored.nc }
```

#### 5. Bytewise restoration and SHA-256

Expect PowerShell to return `True`.

```powershell
python -m aer_nc pack legacy/vectors/layers.nc demo-win/bytewise.aer --mode bytewise
python -m aer_nc verify demo-win/bytewise.aer --against legacy/vectors/layers.nc
python -m aer_nc unpack demo-win/bytewise.aer demo-win/identical.nc
(Get-FileHash legacy/vectors/layers.nc -Algorithm SHA256).Hash -eq (Get-FileHash demo-win/identical.nc -Algorithm SHA256).Hash
```

#### 6. Measure size and runtime

Record the wall-clock time from step 4 (compact pack/unpack). Compare actual byte counts. No fixed compression ratio is promised for the bundled sample.

```powershell
python -c "from pathlib import Path; n=Path('legacy/vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-win/compact.aer'),Path('demo-win/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. Use your own ERA5 or GRIB data

Place the files in the project root or replace the quoted paths. Use Bytewise Mode for GRIB. With a compatible 4.0 native DLL, you can replace portable with aer and choose a fresh output name.

```powershell
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-win/era5-pressure.aer --mode compact --engine portable
python -m aer_nc verify demo-win/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-win/era5-pressure.aer demo-win/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-win/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-win/era5-grib.aer demo-win/era5-restored.grib
```

#### 8. Troubleshooting

Check `AER_NETCDF_LIB`, the active Conda environment and DLL dependencies if NetCDF-C fails to load. Choose a fresh output name on a volume that supports hard links. Use portable or stream if no compatible native DLL is available. For `directory too large`, see [Processing 120 GB files](#processing-120-gb-files).

## Choosing a Restoration Target

| Mode | Option | Input and Guarantee | Slicing Within Archive |
|---|---|---|---|
| Compact Mode (default) | `--mode compact` | Preserves supported NetCDF models, types, attributes, and unscaled stored values bit for bit | Supported |
| Bytewise Mode | `--mode bytewise` | Restores any file byte for byte and verifies the source file SHA-256 | Unpack first |

Both `--mode` and Python’s `pack(..., mode=...)` accept `compact` and `bytewise`. The Chinese aliases in 4.0.0 are `体积模式` and `精确模型`. Use the English names in scripts. The following example assumes source.nc is in the current directory.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m aer_nc pack source.nc data.aer --mode compact --engine fast
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
cmp source.nc identical.nc
```

By default, Compact Mode test-decodes each block and verifies the complete archive. With `--check export` it also writes and reopens a temporary NC file to check every block, group, dimension reference, variable and attribute before committing the archive. It preserves storage types and bit patterns, including positive and negative zero, NaN payloads, packed integers, NC_CHAR, and NC_STRING. The source file's physical layout, internal flags, filters, and byte order may change. Use Bytewise Mode for user-defined types, models beyond the supported capabilities, or workflows that require an identical source file digest. GRIB files can also be saved using Bytewise Mode.

### Compact Mode Encoding Options

`--engine` controls the search strategy, and `--refs` controls cross-block references. Both preserve the lossless requirement. Bytewise Mode uses only sequential raw blocks or Zstandard-compressed blocks.

| Option | Behavior |
|---|---|
| `--engine auto` | Selects aer when the native library is available and portable otherwise |
| `--engine aer` | Searches the full candidate set and selects by actual encoded length, greedily for each block |
| `--engine fast` | Reduces the native predictor search and requires the C core |
| `--engine stream` | Tries constants, copies and storage-word differences without lattice fitting or a native core |
| `--engine portable` | Uses reversible lattices, differencing and Zstandard without a native core |
| `--check stream` | Default full archive verification without a temporary NC |
| `--check export` | Also exports and reopens an entire temporary NC in Compact Mode |
| `--progress N` | Reports progress every N blocks. The default 0 disables reports |
| `--refs auto` | Tries the preceding position along each identified time and level axis, using coordinate indices |
| `--refs none` | Disables references, which benefits sparse queries and random single-point reads |
| `--refs time / level / all` | Tries time only, level only, or all leading axes. Each block selects at most one parent block |
| `--tile 128` | Default window side length. Supports 32, 64, 128, 256, and 512 |

Full search enables wide neighborhoods for applicable windows of 16 × 16 and larger. Within that range, fast tries base modes 8, 12 and, where applicable, 14. It can also test the corresponding new prefixes. Automatic recognition includes time, valid_time, datetime, and t, as well as pressure_level, level, lev, plev, isobaricinhpa, height, depth, and altitude. These names affect candidate selection only. Axis order and coordinate values remain unchanged. The lattice and plain engines restrict the predictor set for comparisons. `--engine v2` writes revision 2 and retains the old directory limit.

### Processing BIG files

If 3.0.1 (or lower version) reported `AER: directory too large` near the end of a job, keep the original NC file and repack it with 4.0.0. 3.0.1 (or lower version) had a single 64 MiB directory. At 75 bytes per record, it could reach the limit at roughly 895,000 blocks, depending on metadata size. Version 4 moves records into index pages and keeps the page table and metadata in the root. **Every engine that writes version 4 supports paging.**

The following steps use Compact Mode. Run the commands from the project root in a Linux shell or Windows PowerShell. Replace `large.nc` with your path. To try the steps on a small file first, use `vectors/paged.nc`. Choose fresh output names and stop if a command fails.

#### 1. Check the version, block count and disk space

```sh
python -m aer_nc --version
python -m aer_nc plan "large.nc" --tile 128
```

Confirm `AER-NC 4.0.0`. The plan command computes directory requirements from the NetCDF model without scanning variable values.

| Output fields | Interpretation |
|---|---|
| `blocks`, `external_pages` | Block and external page counts. Small archives can store all records in the root |
| `old_limit_exceeded` | A value of `true` means the old directory would overflow. Proceed with 4.0.0 if `root_fits` is `true` |
| `root_bytes`, `root_fits` | Estimated root size and whether it fits the 64 MiB limit. If `false`, retry with `--tile 256` and use the same tile size for packing |

Larger tiles reduce spatial partitions only. They cannot combine times or levels. If the root still exceeds the limit, inspect large attributes and leading dimensions. Split by time if needed or choose Bytewise Mode when only the original file is required. The plan command covers Compact Mode only. It cannot predict compression or check available disk space.

Use a volume that supports large files and hard links. Check space on the output volume with `df -h .` on Linux or `Get-PSDrive -PSProvider FileSystem` in PowerShell. Allow room for the archive and a temporary copy of the compressed index. Compressed NC4 inputs may expand substantially. Allow additional space for a full reconstruction before using `unpack` or `--check export`.

#### 2. Choose one packing command

**For WRF with repeated time steps, prioritize speed.** The `stream` engine requires no C build. On the WRF sample, it saved 64.59% in 6.31 seconds. Full search saved 70.00% in 76.25 seconds.

```sh
python -m aer_nc pack "large.nc" "large.aer" --mode compact --engine stream --tile 128 --check stream --progress 10000
```

**For ERA5 or smaller archives, use full search.** With a compatible 4.0 native core, `aer` saved about 44.74 percentage points more than `stream` on the ERA5 pressure-level sample. Use the following command as an alternative to the preceding one.

```sh
python -m aer_nc pack "large.nc" "large.aer" --mode compact --engine aer --tile 128 --check stream --progress 10000
```

`--engine stream` selects a coding strategy. `--check stream` verifies the complete archive without producing a temporary NC reconstruction. `--progress 10000` reports every 10,000 blocks and at the final block. The block counter may pause while the tool computes the source SHA-256 at the beginning and end. Keep the source unchanged. Version 4.0.0 cannot resume an interrupted job. The migrate command cannot recover an unfinished archive.

#### 3. Verify and restore as needed

```sh
python -m aer_nc info "large.aer"
python -m aer_nc verify "large.aer" --against "large.nc"
```

Check for `wire 4` and wait for `compact OK`. Verification compares all source blocks, the model and attributes. Read slices directly as described below, or restore a full NC file when needed.

```sh
python -m aer_nc unpack "large.aer" "large-restored.nc"
python -m aer_nc verify "large.aer" --against "large-restored.nc"
```

Keep the source until the required restore checks succeed. Compact Mode allows the physical file digest to change.

**For an exact copy of the original 120 GB file**, skip Compact Mode planning and packing and use the Bytewise workflow below. Blocks hold up to 4 MiB each, so a 120 GiB file has exactly 30,720 blocks. Reporting every 1,024 blocks gives an update every 4 GiB. Allow space for an additional copy of the original before unpacking.

```sh
python -m aer_nc pack "large.nc" "original.aer" --mode bytewise --progress 1024
python -m aer_nc verify "original.aer" --against "large.nc"
python -m aer_nc unpack "original.aer" "identical.nc"
python -m aer_nc verify "original.aer" --against "identical.nc"
```

#### 4. Scope of the 120 GiB tests

| Synthetic input | Logical data | Blocks | Index pages | Peak RSS | Full source comparison |
|---|---:|---:|---:|---:|---|
| [Sparse CDF-2](bench/large-cdf2.json) | 120 GiB | 1,966,080 | 1,920 | 67.5 MiB | Passed |
| [NC4 with unallocated fill chunks](bench/large-nc4.json) | 120 GiB | 1,966,080 | 1,920 | 118.0 MiB | Passed |

Both tests used `stream` and 128 × 128 tiles. Each synthetic source file occupied 204 KiB of allocated storage. The 120 GiB figure measures the logical size of all array values. The old record area alone would require 147,456,000 bytes. The new page table takes 115,200 bytes, with records stored separately in pages. Each test covered packing, full verification, cross-page sampling and comparison with all source data. Neither test exported an entire 120 GiB NC file. A separate [sparse archive](bench/offset.json) exceeding 120 GiB was sampled at six blocks to check the last block and 64-bit offsets. These capacity tests cannot predict compression, runtime or peak memory for a real 120 GB weather dataset.

## Reading Data Directly from an Archive

These examples use an ERA5 pressure-level archive named `pressure.aer` containing `t` and `pressure_level`. If you followed the earlier examples, substitute `demo-linux/era5-pressure.aer` or `demo-win/era5-pressure.aer`.

```sh
python -m aer_nc info pressure.aer --json
python -m aer_nc extract pressure.aer sample.npy --var t --slice 0:1,4:5,0:31,0:41
```

The extract command exports .npy using the storage type. It supports one unit-stride range per axis and preserves axes of length one. Read NC_STRING through the Python interface. The file position within a Reader instance is mutable. For concurrent use, open a separate instance per thread or use a lock.

```python
from aer_nc import Reader
with Reader("pressure.aer") as r:
    print(r.read("pressure_level"))
    data = r.read("t", [slice(0,1), slice(4,5), slice(0,31), slice(0,41)])
    print(data.shape, data.dtype)
```

After installing the plugin, xarray can be used for lazy selection of levels. The optional SciPy dependency supports writing the simple classic model. For enhanced-model output, install the corresponding NetCDF engine for xarray. The examples below assume a Linux build of the native core. Two optional tests were skipped because xarray was unavailable in the test environment.

```sh
python -m pip install '.[xarray]' scipy
export AER4_TILE_LIB="$PWD/aer_nc/libaer.so"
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

One group is opened at a time. The group argument can be supplied. xarray may interpret time, masks, and scaling. Use Reader to read raw values. to_aer writes through a temporary NetCDF file, and its bitwise guarantee starts from that file. Higher-level xarray type conversions, encoding options, and omitted unused dimensions cannot be recovered automatically. Use pack to archive an existing NC file.

## Migrating from Older Tools

Version 4.0.0 writes revision 4 by default and opens revisions 1 through 3 directly. Old mode names remain accepted as input aliases and emit migration warnings. Use `compact` and `bytewise` in new scripts, including when comparing `Reader.mode` or parsing the `profile` field from `info --json`. For the fixed on-disk values, use `Reader.doc["profile"]` or `info --wire-json` to read the original directory field described in Section 2.1 of the specification. Use the latter for directory structure validation.

The `vectors/` directory holds revision 4 examples. Older fixtures and sources are in `legacy/vectors/`. Use `tools/standalone.py` for trusted revision 3 or 4 samples. The revision 4 sequences `Reader.rec`, `blocks` and `depth` load on demand. Access them while the Reader is open and avoid converting large indexes to lists.

## Migration and Verification

```sh
python -m aer_nc migrate legacy/vectors/legacy1.aer upgraded.aer
python -m aer_nc verify upgraded.aer --against legacy/vectors/source.nc
```

The reader accepts revisions 1, 2 and 3 and related revision 1 AXLAB array archives. migrate verifies the archive first, then reuses the original payload, rewrites the directory and file header, and verifies again. To benefit from the new predictors, re-encode from the source NC file. AXREPL joint packages and GRIB-specific experimental bitstreams require their respective older tools for extraction.

Each write creates a temporary file on the same filesystem. Allow enough space for write-back and archiving. Revision 4 limits the uncompressed root to 64 MiB. Each external page holds up to 1,024 records of 75 bytes. The reader caches up to four pages. The sequential read cache holds at most 256 referenceable blocks. High-rank Float64 arrays with 512 × 512 tiles may require approximately 512 MiB of cache, in addition to output, directory, fitting matrices, and library overhead. The tools do not provide network range reads, concurrent writes, or in-place appends.

Checksums cannot authenticate the source. Do not directly decode unknown files in production services without resource limits. The standalone reader is intended for trusted samples. Use the main tool for full structural checks.
