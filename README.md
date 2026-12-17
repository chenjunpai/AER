# AER-NC 3.0.1 CN

[Markdown 手册中文版](docs/AER-NC-3.0.1-CN.md) · [Markdown 手册英文版](docs/AER-NC-3.0.1-EN.md) · [复现实验](REPRODUCE.md) · [引用与发布](PUBLICATION.md)

**最后更新时间：2026-12-15**

该项目用于压缩 NetCDF 文件以便于节省在硬盘购买上的开销。

归档 NetCDF 并按变量取数可选**体积模式**，需要恢复原文件的每个字节可选**精确模式**。以中文规范为准，规范开头列出 1.0 至 3.0 的效率对比及 ERA5 压缩效率，逐文件数据见 [复测记录](bench/comparison.csv)。

## 一、文件体积对比

以下为 ERA5 样本的完整归档大小，单位为 MiB（1 MiB = 1,048,576 字节）。各文件独立编码，含文件头、负载和目录。体积模式使用 128 × 128 窗口和完整搜索。单层包含 120 个时次，气压层包含 48 个时次、8 层和 5 个气象变量。

| 数据集 | 原始 NetCDF | AER 1.1 | AER 2.0 | AER 3.0 |
|---|---|---|---|---|
| 瞬时场 | 17.25 | 9.88 | 9.41 | 9.31 |
| 累计场 | 2.25 | 1.54 | 1.50 | 1.50 |
| 单层合计 | 19.50 | 11.42 | 10.91 | 10.81 |
| 气压层 | 56.41 | 35.48 | 33.39 | 25.56 |

| 指标 | 原始 NC | AER 1.1 | AER 2.0 | AER 3.0 |
|---|---|---|---|---|
| 单层 · 节省空间 | — | 8.08 MiB | 8.59 MiB | 8.69 MiB |
| 单层 · 空间节省率 | — | 41.46% | 44.05% | 44.56% |
| 单层 · 相对 NC 压缩倍数 | — | 1.71× | 1.79× | 1.80× |
| 气压层 · 节省空间 | — | 20.93 MiB | 23.01 MiB | 30.85 MiB |
| 气压层 · 空间节省率 | — | 37.11% | 40.80% | 54.69% |
| 气压层 · 相对 NC 压缩倍数 | — | 1.59× | 1.69× | 2.21× |
| 气压层 · bit/气象值（含元数据） | — | 9.460 | 8.905 | 6.816 |
| 气压层 · 相对 Float32 压缩倍数 | — | 3.38× | 3.59× | 4.69× |

节省率 = (1 − 归档字节数 / 原始 NC 字节数) × 100%。气压层 Float32 比较以 31,457,280 个气象值为基准。单层未报告可用于同口径计算的原始 Float32 值数。表中大小和比率分别由字节数计算并四舍五入。

1.0 发布记录仅有单层整体近似值（体积模式约 11.42 MiB），没有气压层实测值。表中 1.1 为原版复测，2.0 为依据规范与同系列源码重建的基线，3.0 使用本包 3.0.1 工具。2.0 重建版单层合计比历史记录多 10 字节。相对 2.0，3.0 单层少 105,027 字节（0.92%），气压层少 8,214,785 字节（23.46%）。

## 二、两种模式对比

| 模式 / 样本 | 原始 NC (MiB) | AER 1.1 (MiB) | AER 2.0 (MiB) | AER 3.0 (MiB) |
|---|---|---|---|---|
| 单层合计 · 体积 | 19.50 | 11.42 | 10.91 | 10.81 |
| 单层合计 · 精确 | 19.50 | 19.38 | 19.38 | 19.38 |
| 气压层 · 体积 | 56.41 | 35.48 | 33.39 | 25.56 |
| 气压层 · 精确 | 56.41 | 56.33 | 56.32 | 56.32 |

- **体积模式（Compact）**保留受支持的 NetCDF 数据模型、类型、属性和未缩放存储值的每一位，支持按变量和切片读取。文件布局、过滤器和字节序可能变化。
- **精确模式（Bytewise）**按字节恢复原件并核对 SHA-256，读取变量前须解包。任意文件（包括 GRIB）均可使用此模式。
- **实验性原件重建**仅用于可信文件。气压层样本的 3.0 体积归档加 11,165 字节附属文件共 26,812,805 字节（25.57 MiB），在测试环境中重现 80 个 HDF5 压缩块并通过原件 SHA-256 验证。此方法依赖兼容的 DEFLATE 输出，不能替代标准精确模式。

## 三、指标对比

下表依据版本规范整理。旧版归档兼容性以读取器支持范围为准，旧读取器不能读取修订 3。表中 — 表示未列为该版能力。

| 技术指标 | 1.0 | 1.1 | 2.0 | 3.0 |
|---|---|---|---|---|
| 文件修订号 | 1 | 1 | 2 | 3 |
| 目录记录 | JSON 六元数组 | 同 1.0 | 73 字节定长 | 75 字节定长 |
| 整数模式 | 0–6 | 0–6 | 0–10 | 0–14 |
| 跨块引用 | 上一时间位置 | 同 1.0 | 同 1.0 | 时间或层等前置轴，距离 1–256 |
| 最多解码块数（含目标块） | 6 | 6 | 6 | 8 |
| 读取修订号 | 1 | 1 | 1, 2 | 1, 2, 3 |
| xarray 接口 | — | ✓ | ✓ | ✓ |
| 宽邻域与父块联合预测 | — | — | — | ✓ |
| 独立文件级参考读取器 | — | — | ✓ | ✓ |
| 空间与时间预测 | ✓ | ✓ | ✓ | ✓ |
| 自适应算术编码 | ✓ | ✓ | ✓ | ✓ |
| 八邻域定点预测 | — | — | ✓ | ✓ |
| 平滑残差上下文 | — | — | ✓ | ✓ |
| 分块随机读取 | ✓ | ✓ | ✓ | ✓ |

3.0 使用定点预测、二进制算术流和跨块引用。GCC 14.2、x86-64、`-Os -DAER_DECODE_ONLY` 下整数解码目标文件的 `.text` 为 2,625 字节，不含目录、运行库、Python 和工作内存。首轮气压层完整搜索耗时 240.533 秒，快速搜索为 98.878 秒。优化内存分配后的复测分别为 217.008 和 76.511 秒，归档与首轮逐字节相同。计时仅代表所测环境。

## 四、存储成本推算

以下按 ERA5 单层实测字节比例线性推算，采用十进制单位（1 TB = 1,000 GB）。仅作容量估算，实际压缩率取决于数据特征。

| 原始 NC 数据量 | AER 1.1 | AER 2.0 | AER 3.0 | 3.0 节省空间 |
|---|---|---|---|---|
| 1 GB | 585.4 MB | 559.5 MB | 554.4 MB | 445.6 MB |
| 100 GB | 58.54 GB | 55.95 GB | 55.44 GB | 44.56 GB |
| 1 TB | 585.4 GB | 559.5 GB | 554.4 GB | 445.6 GB |
| 10 TB | 5.854 TB | 5.595 TB | 5.544 TB | 4.456 TB |
| 100 TB | 58.54 TB | 55.95 TB | 55.44 TB | 44.56 TB |
| 1 PB | 585.4 TB | 559.5 TB | 554.4 TB | 445.6 TB |

气压层 3.0 体积模式在本次样本节省 54.69%，不能直接外推到其他场。逐文件字节数、SHA-256、环境和复测方法见 [bench/comparison.csv](bench/comparison.csv)、[复现说明](REPRODUCE.md)及[中文规范](docs/AER-NC-3.0.1-CN.md)。

## Linux 步骤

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


### 复现案例

解压项目后，在包含 `requirements.txt` 和 `vectors` 的项目根目录逐步执行。输出目录须位于支持硬链接的本地文件系统，并使用新文件名。任一步报错时先停止排查。入门实验使用随包提供的 `vectors/layers.nc`，无需另外下载数据。

#### 1. 准备运行环境

Debian/Ubuntu 需要 Python 3.10 以上及 venv 支持。无 sudo 权限的集群可使用已有 Conda 环境或管理员提供的 NetCDF-C 与编译器；已配置环境无需重复执行 apt 和 venv 步骤。

```bash
# Debian / Ubuntu
sudo apt-get install build-essential libnetcdf-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python --version
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ls -lh vectors/layers.nc
mkdir demo-linux
```

#### 2. 验证随包样本

预期验证成功，独立读取器输出摘要。这两项成功并不表示原生核心已经编译。

```bash
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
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
time python -m aer_nc pack vectors/layers.nc demo-linux/compact.aer --mode compact --engine fast
python -m aer_nc info demo-linux/compact.aer
python -m aer_nc verify demo-linux/compact.aer --against vectors/layers.nc
time python -m aer_nc unpack demo-linux/compact.aer demo-linux/restored.nc
```

#### 5. 精确模式与 SHA-256 验证

PowerShell 预期返回 True；Linux 预期 cmp 成功且两个 SHA-256 摘要相同。

```bash
python -m aer_nc pack vectors/layers.nc demo-linux/bytewise.aer --mode bytewise
python -m aer_nc verify demo-linux/bytewise.aer --against vectors/layers.nc
python -m aer_nc unpack demo-linux/bytewise.aer demo-linux/identical.nc
cmp vectors/layers.nc demo-linux/identical.nc && sha256sum vectors/layers.nc demo-linux/identical.nc
```

#### 6. 统计文件大小与运行时间

记录第 4 步体积模式压缩与解压的实际经过时间（Linux 的 real 或 PowerShell 的 TotalSeconds）。按实际字节数计算，不预设样本压缩率。

```bash
python -c "from pathlib import Path; n=Path('vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-linux/compact.aer'),Path('demo-linux/bytewise.aer')] for m in [p.stat().st_size]]"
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

若无法加载 NetCDF-C，检查 `AER_NETCDF_LIB` 和依赖库；若输出已存在，换用新文件名或目录；若文件系统不支持硬链接，迁移到合适的本地文件系统。Linux 若在 `for (int j = ...)` 处报 `expected an expression`，可能缺少 C99 参数，请使用上述显式编译命令。无法编译原生核心时可使用 portable。以上为复现操作说明，并非新增实测结果。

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
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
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

如果已有可信的项目 C99 核心 Windows 构建版本，且与 Python 进程架构及项目 ABI 兼容，可在运行前将 `AER3_TILE_LIB` 指向该 DLL。Linux 的 `make` 命令和 `libaer.so` 路径无法构建 Windows DLL。这里尚未验证 Windows 构建流程。请将示例路径替换为实际 DLL 路径。

```powershell
$env:AER3_TILE_LIB = (Resolve-Path "C:\path\to\libaer.dll").Path
python -m aer_nc pack source.nc native.aer --mode compact --engine fast
python -m aer_nc verify native.aer --against source.nc
```

如果没有兼容的 DLL，请保持 `AER3_TILE_LIB` 未设置，并使用 `--engine portable`。可执行 `Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue` 清除当前 PowerShell 会话中的设置。

### NetCDF 数据模型

无需单独下载模型。体积模式通过 NetCDF-C 读取受支持的 NetCDF 数据模型。处理增强型文件时，请使用支持 NetCDF-4 的 NetCDF-C 构建版本。用户定义类型需要使用精确模式。数据模型与编码引擎可独立选择。

配置参考 [Conda 的 Windows 安装说明](https://docs.conda.io/projects/conda/en/latest/user-guide/install/windows.html)和 [Unidata 的 NetCDF-C Windows 指南](https://docs.unidata.ucar.edu/netcdf-c/4.10.0/winbin.html)。


### 逐步复现教学案例

解压项目后，在包含 `requirements.txt` 和 `vectors` 的项目根目录逐步执行。输出目录须位于支持硬链接的本地文件系统，并使用新文件名。任一步报错时先停止排查。入门实验使用随包提供的 `vectors/layers.nc`，无需另外下载数据。

#### 1. 准备运行环境

使用已启用 Conda 的 PowerShell；若 DLL 实际名称不同，请修改对应路径。原生 Windows 尚未实测。

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
python --version
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
Get-Item vectors/layers.nc
New-Item -ItemType Directory -Path demo-win
```

#### 2. 验证随包样本

预期验证成功，独立读取器输出摘要。这两项成功并不表示原生核心已经编译。

```powershell
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
```

#### 3. 编译并测试原生核心

跳过 Linux 的 make 命令。没有可信且兼容的 Windows DLL 时使用 portable 引擎，参见上文原生核心说明。

#### 4. 体积模式压缩、查看、验证与解压

预期生成归档和还原 NC 文件。体积模式验证受支持的数据及元数据，不要求物理文件字节完全相同。

```powershell
Measure-Command { python -m aer_nc pack vectors/layers.nc demo-win/compact.aer --mode compact --engine portable }
python -m aer_nc info demo-win/compact.aer
python -m aer_nc verify demo-win/compact.aer --against vectors/layers.nc
Measure-Command { python -m aer_nc unpack demo-win/compact.aer demo-win/restored.nc }
```

#### 5. 精确模式与 SHA-256 验证

PowerShell 预期返回 True；Linux 预期 cmp 成功且两个 SHA-256 摘要相同。

```powershell
python -m aer_nc pack vectors/layers.nc demo-win/bytewise.aer --mode bytewise
python -m aer_nc verify demo-win/bytewise.aer --against vectors/layers.nc
python -m aer_nc unpack demo-win/bytewise.aer demo-win/identical.nc
(Get-FileHash vectors/layers.nc -Algorithm SHA256).Hash -eq (Get-FileHash demo-win/identical.nc -Algorithm SHA256).Hash
```

#### 6. 统计文件大小与运行时间

记录第 4 步体积模式压缩与解压的实际经过时间（Linux 的 real 或 PowerShell 的 TotalSeconds）。按实际字节数计算，不预设样本压缩率。

```powershell
python -c "from pathlib import Path; n=Path('vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-win/compact.aer'),Path('demo-win/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. 替换为实际 ERA5 或 GRIB 数据

将实际文件放入项目根目录或替换引号内的路径。GRIB 使用精确模式。Linux 如需完整搜索实验，可将 fast 改为 aer，并使用新的输出文件名。

```powershell
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-win/era5-pressure.aer --mode compact --engine portable
python -m aer_nc verify demo-win/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-win/era5-pressure.aer demo-win/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-win/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-win/era5-grib.aer demo-win/era5-restored.grib
```

#### 8. 常见问题排查

若无法加载 NetCDF-C，检查 `AER_NETCDF_LIB` 和依赖库；若输出已存在，换用新文件名或目录；若文件系统不支持硬链接，迁移到合适的本地文件系统。Linux 若在 `for (int j = ...)` 处报 `expected an expression`，可能缺少 C99 参数，请使用上述显式编译命令。无法编译原生核心时可使用 portable。以上为复现操作说明，并非新增实测结果。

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

## 从旧版迁移

3.0.1 保持二进制修订号 3。已有文件可直接打开。旧模式名作为输入别名会发出迁移警告。新脚本请使用 `compact` 和 `bytewise`。比较 `Reader.mode` 或解析 `info --json` 的 `profile` 时也应使用这两个值。原始目录字段见规范第 2.1 节，使用 `Reader.doc["profile"]` 或 `info --wire-json` 可读取固定的磁盘值。目录结构校验应使用后者。

合成向量改名为 `vectors/compact.aer` 和 `vectors/bytewise.aer`，二进制内容保持不变。独立读取器 `tools/standalone.py` 可用于受信样本。

## 迁移和验证

```sh
python -m aer_nc migrate vectors/legacy1.aer upgraded.aer
python -m aer_nc verify upgraded.aer --against vectors/source.nc
```

可读取修订 1、2 和同系列 AXLAB 数组归档。migrate 先验证，再复用原负载、重写目录和文件头，最后重新验证。要获得新预测器的收益应从源 NC 重新编码。AXREPL 联合包和 GRIB 专用实验码流需要各自的旧工具提取。

每次写入会在同一文件系统内创建临时文件。请预留回写和归档所需空间。目录解压上限 64 MiB，每记录 75 字节，超过限制应拆分输入。顺序读缓存至多 256 个可引用块，512 方格的 Float64 高秩数组可能需要约 512 MiB 缓存，另计输出、目录、拟合矩阵和库开销。工具没有网络范围读取、并发写入或原地追加接口。

校验和不能鉴别来源，不要在不设资源上限的生产服务中直接解码未知文件。standalone 和 replay 用于受信的样本文件，完整的结构检查使用主工具。

---

# AER-NC 3.0.1 EN

**Latest Update：2026-12-15**

[Chinese Markdown Manual](docs/AER-NC-3.0.1-CN.md) · [English Markdown Manual](docs/AER-NC-3.0.1-EN.md) · [Reproducing Experiments](REPRODUCE.md) · [Citation and Publication](PUBLICATION.md)

This project is used to compress NetCDF files in order to reduce the cost of purchasing hard drives.

Archive NetCDF files and retrieve data by variable with **Compact Mode**. Choose **Bytewise Mode** to restore every byte of the original file. The Chinese specification is authoritative. The opening of the specification compares the technology from versions 1.0 through 3.0 and reports ERA5 compression efficiency. See the [retest records](bench/comparison.csv) for per-file data.

## 1. File Size Comparison

The table reports complete ERA5 archive sizes in MiB (1 MiB = 1,048,576 bytes). Files were encoded independently, including headers, payloads and directories. Compact Mode used 128 × 128 windows and full search. The single-level sample contains 120 time steps. The pressure-level sample contains 48 time steps, 8 levels and 5 meteorological variables.

| Dataset | Original NetCDF | AER 1.1 | AER 2.0 | AER 3.0 |
|---|---|---|---|---|
| Instantaneous field | 17.25 | 9.88 | 9.41 | 9.31 |
| Accumulated field | 2.25 | 1.54 | 1.50 | 1.50 |
| Single-level total | 19.50 | 11.42 | 10.91 | 10.81 |
| Pressure levels | 56.41 | 35.48 | 33.39 | 25.56 |

| Metric | Original NC | AER 1.1 | AER 2.0 | AER 3.0 |
|---|---|---|---|---|
| Single levels · Space saved | — | 8.08 MiB | 8.59 MiB | 8.69 MiB |
| Single levels · Space saved (%) | — | 41.46% | 44.05% | 44.56% |
| Single levels · Ratio vs NC | — | 1.71× | 1.79× | 1.80× |
| Pressure levels · Space saved | — | 20.93 MiB | 23.01 MiB | 30.85 MiB |
| Pressure levels · Space saved (%) | — | 37.11% | 40.80% | 54.69% |
| Pressure levels · Ratio vs NC | — | 1.59× | 1.69× | 2.21× |
| Pressure levels · bits per meteorological value (including overhead) | — | 9.460 | 8.905 | 6.816 |
| Pressure levels · ratio vs raw Float32 | — | 3.38× | 3.59× | 4.69× |

Space saved = (1 − archive bytes / original NC bytes) × 100%. The pressure-level Float32 comparison uses 31,457,280 meteorological values. A comparable raw Float32 value count is not reported for the single-level sample. Sizes and ratios are rounded independently from byte counts.

The 1.0 release record contains only an approximate single-level total of 11.42 MiB in Compact Mode and no pressure-level measurement. The table uses a 1.1 original-tool retest, a 2.0 baseline reconstructed from the specification and related source, and the 3.0.1 tools for 3.0. The reconstructed 2.0 single-level total exceeds the historical record by 10 bytes. Relative to 2.0, 3.0 saves 105,027 bytes (0.92%) on single levels and 8,214,785 bytes (23.46%) on pressure levels.

## 2. Lossless Mode Comparison

| Mode / sample | Original NC (MiB) | AER 1.1 (MiB) | AER 2.0 (MiB) | AER 3.0 (MiB) |
|---|---|---|---|---|
| Single-level total · Compact | 19.50 | 11.42 | 10.91 | 10.81 |
| Single-level total · Bytewise | 19.50 | 19.38 | 19.38 | 19.38 |
| Pressure levels · Compact | 56.41 | 35.48 | 33.39 | 25.56 |
| Pressure levels · Bytewise | 56.41 | 56.33 | 56.32 | 56.32 |

- **Compact Mode** preserves supported NetCDF data models, types, attributes and every bit of unscaled stored values. It supports variable and slice reads. File layout, filters and byte order may change.
- **Bytewise Mode** restores the original bytes and checks SHA-256. Unpack before reading variables. It accepts arbitrary files, including GRIB.
- **Experimental original-file reconstruction** is for trusted files only. For the pressure-level sample, the 3.0 compact archive plus an 11,165-byte sidecar totals 26,812,805 bytes (25.57 MiB). The test environment reproduced all 80 HDF5 compressed chunks and verified the original SHA-256. This requires compatible DEFLATE output and does not replace standard Bytewise Mode.

## 3. Technical Capabilities

The table summarizes the version specifications. Reader compatibility depends on the supported revisions. Older readers cannot read revision 3. A dash indicates a feature not listed for that version.

| Feature | 1.0 | 1.1 | 2.0 | 3.0 |
|---|---|---|---|---|
| File revision | 1 | 1 | 2 | 3 |
| Directory records | JSON six-element arrays | Same as 1.0 | 73 bytes, fixed | 75 bytes, fixed |
| Integer modes | 0–6 | 0–6 | 0–10 | 0–14 |
| Cross-block references | Previous time position | Same as 1.0 | Same as 1.0 | Leading axes including time or level, distance 1–256 |
| Maximum blocks decoded, including target | 6 | 6 | 6 | 8 |
| Readable revisions | 1 | 1 | 1, 2 | 1, 2, 3 |
| xarray interface | — | Yes | Yes | Yes |
| Wide-neighborhood and parent joint prediction | — | — | — | Yes |
| Independent file-level reference reader | — | — | Yes | Yes |
| Spatial and temporal prediction | Yes | Yes | Yes | Yes |
| Adaptive arithmetic coding | Yes | Yes | Yes | Yes |
| Eight-neighbor fixed-point prediction | — | — | Yes | Yes |
| Smooth residual context | — | — | Yes | Yes |
| Block random access | Yes | Yes | Yes | Yes |

Version 3.0 uses fixed-point prediction, a binary arithmetic stream and cross-block references. With GCC 14.2 on x86-64 and `-Os -DAER_DECODE_ONLY`, the integer decoder object's `.text` is 2,625 bytes, excluding directory handling, runtime libraries, Python and working memory. The initial pressure-level full search took 240.533 seconds and fast search took 98.878 seconds. After memory-allocation optimization, repeat runs took 217.008 and 76.511 seconds respectively, producing byte-identical archives to the initial runs. Timings apply to the tested environment.

## 4. Large-Scale Storage Estimates

These linear estimates use the measured ERA5 single-level byte ratios and decimal units (1 TB = 1,000 GB). Actual compression depends on the data.

| Original NC | AER 1.1 | AER 2.0 | AER 3.0 | Space saved in 3.0 |
|---|---|---|---|---|
| 1 GB | 585.4 MB | 559.5 MB | 554.4 MB | 445.6 MB |
| 100 GB | 58.54 GB | 55.95 GB | 55.44 GB | 44.56 GB |
| 1 TB | 585.4 GB | 559.5 GB | 554.4 GB | 445.6 GB |
| 10 TB | 5.854 TB | 5.595 TB | 5.544 TB | 4.456 TB |
| 100 TB | 58.54 TB | 55.95 TB | 55.44 TB | 44.56 TB |
| 1 PB | 585.4 TB | 559.5 TB | 554.4 TB | 445.6 TB |

Compact Mode saved 54.69% on the pressure-level sample. This result cannot be assumed for other fields. See [bench/comparison.csv](bench/comparison.csv), the [reproduction guide](REPRODUCE.md) and the [English specification](docs/AER-NC-3.0.1-EN.md) for per-file sizes, SHA-256, environment and reproduction methods.

## Getting Started on Linux

Python 3.10 or later, NumPy, and zstandard are required. Reading, exporting, or comparing NetCDF files requires the system NetCDF-C shared library. On Debian or Ubuntu, install build-essential and libnetcdf-dev. If the library is outside the library search path, set `AER_NETCDF_LIB` to the shared library path. Testing was performed on Linux x86-64. Other platforms have not been verified. Output paths must refer to new files, and the filesystem must support hard links.

```sh
python -m pip install -r requirements.txt
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
make
make check
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
```

Running `make` in the source directory builds the C99 integer core. Running `python -m aer_nc` from that directory loads it automatically. The included pure Python wheel and zipapp can be used independently. Their default encoder is portable, and they can still decode all specified modes, albeit more slowly. To enable the native core for an installed tool or zipapp, run `export AER3_TILE_LIB="$PWD/aer_nc/libaer.so"`. Load only shared libraries you compiled yourself or trust.


### Step-by-step reproducible example

Run each step from the extracted project root (the directory containing `requirements.txt` and `vectors`). Use a new output directory on a local filesystem supporting hard links. Stop if any command fails. The bundled `vectors/layers.nc` is the input; no external download is needed.

#### 1. Prepare the environment

On Debian/Ubuntu, use Python 3.10+ with venv support. On a cluster without sudo, use an existing Conda environment or administrator-provided NetCDF-C and compiler instead; do not run the apt or venv steps in an already configured environment.

```bash
# Debian / Ubuntu
sudo apt-get install build-essential libnetcdf-dev
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python --version
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
ls -lh vectors/layers.nc
mkdir demo-linux
```

#### 2. Check the bundled archives

Expect successful verification and a digest from the standalone reader; these checks do not prove the native core is built.

```bash
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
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
time python -m aer_nc pack vectors/layers.nc demo-linux/compact.aer --mode compact --engine fast
python -m aer_nc info demo-linux/compact.aer
python -m aer_nc verify demo-linux/compact.aer --against vectors/layers.nc
time python -m aer_nc unpack demo-linux/compact.aer demo-linux/restored.nc
```

#### 5. Bytewise restoration and SHA-256

Expect True in PowerShell or matching SHA-256 digests on Linux.

```bash
python -m aer_nc pack vectors/layers.nc demo-linux/bytewise.aer --mode bytewise
python -m aer_nc verify demo-linux/bytewise.aer --against vectors/layers.nc
python -m aer_nc unpack demo-linux/bytewise.aer demo-linux/identical.nc
cmp vectors/layers.nc demo-linux/identical.nc && sha256sum vectors/layers.nc demo-linux/identical.nc
```

#### 6. Measure size and runtime

Record the wall-clock time from step 4 (compact pack/unpack). Compare actual byte counts; no fixed compression ratio is promised for the bundled sample.

```bash
python -c "from pathlib import Path; n=Path('vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-linux/compact.aer'),Path('demo-linux/bytewise.aer')] for m in [p.stat().st_size]]"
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

If NetCDF-C cannot be loaded, check `AER_NETCDF_LIB` and its dependencies. If output exists, choose a new name or directory. If the filesystem does not support hard links, move the experiment to a suitable local filesystem. On Linux, `expected an expression` at `for (int j = ...)` may indicate missing C99 flags; use the explicit build commands above. If native compilation is unavailable, use portable. These are documented reproduction instructions, not new measured results.

## Getting Started on Windows

The following PowerShell setup is a suggested starting point. The project has been tested on Linux x86-64; native Windows operation has not been verified. Run commands from the project root. Use a local filesystem that supports hard links, such as NTFS, and choose new output filenames.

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
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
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

If you have a trusted Windows build of the project's C99 core compatible with your Python process architecture and the project's ABI, point `AER3_TILE_LIB` to that DLL before running the tool. The Linux `make` instructions and `libaer.so` path do not build a Windows DLL. No Windows build procedure has been verified here. Replace the example path with the actual DLL path.

```powershell
$env:AER3_TILE_LIB = (Resolve-Path "C:\path\to\libaer.dll").Path
python -m aer_nc pack source.nc native.aer --mode compact --engine fast
python -m aer_nc verify native.aer --against source.nc
```

If no compatible DLL is available, leave `AER3_TILE_LIB` unset and use `--engine portable`. To remove the setting in the current PowerShell session, run `Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue`.

### NetCDF Data Models

No separate model download is needed. Compact Mode reads supported NetCDF data models through NetCDF-C. For enhanced-model files, use a NetCDF-C build with NetCDF-4 support. User-defined types require Bytewise Mode. The chosen data model and the encoder engine are independent settings.

Setup references include [Conda on Windows](https://docs.conda.io/projects/conda/en/latest/user-guide/install/windows.html) and [Unidata's NetCDF-C Windows guide](https://docs.unidata.ucar.edu/netcdf-c/4.10.0/winbin.html).


### Step-by-step reproducible example

Run each step from the extracted project root (the directory containing `requirements.txt` and `vectors`). Use a new output directory on a local filesystem supporting hard links. Stop if any command fails. The bundled `vectors/layers.nc` is the input; no external download is needed.

#### 1. Prepare the environment

Use a Conda-enabled PowerShell. Adjust the DLL filename if the listing differs. Native Windows has not been verified.

```powershell
conda create -n aer-nc -c conda-forge python=3.12 numpy zstandard libnetcdf pip
conda activate aer-nc
python -m pip install -r requirements.txt
python --version
Get-ChildItem "$env:CONDA_PREFIX\Library\bin\*netcdf*.dll"
$env:AER_NETCDF_LIB = (Resolve-Path "$env:CONDA_PREFIX\Library\bin\netcdf.dll").Path
Remove-Item Env:AER3_TILE_LIB -ErrorAction SilentlyContinue
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
Get-Item vectors/layers.nc
New-Item -ItemType Directory -Path demo-win
```

#### 2. Check the bundled archives

Expect successful verification and a digest from the standalone reader; these checks do not prove the native core is built.

```powershell
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python -m aer_nc info vectors/layers.aer
python -m aer_nc verify vectors/layers.aer --against vectors/layers.nc
```

#### 3. Build and test the native core

Skip Linux make commands. Use portable unless you have a trusted compatible Windows DLL, as described above.

#### 4. Compress, inspect, verify and restore

The archive and restored NetCDF should be created successfully. Compact verification checks supported data and metadata, not physical file identity.

```powershell
Measure-Command { python -m aer_nc pack vectors/layers.nc demo-win/compact.aer --mode compact --engine portable }
python -m aer_nc info demo-win/compact.aer
python -m aer_nc verify demo-win/compact.aer --against vectors/layers.nc
Measure-Command { python -m aer_nc unpack demo-win/compact.aer demo-win/restored.nc }
```

#### 5. Bytewise restoration and SHA-256

Expect True in PowerShell or matching SHA-256 digests on Linux.

```powershell
python -m aer_nc pack vectors/layers.nc demo-win/bytewise.aer --mode bytewise
python -m aer_nc verify demo-win/bytewise.aer --against vectors/layers.nc
python -m aer_nc unpack demo-win/bytewise.aer demo-win/identical.nc
(Get-FileHash vectors/layers.nc -Algorithm SHA256).Hash -eq (Get-FileHash demo-win/identical.nc -Algorithm SHA256).Hash
```

#### 6. Measure size and runtime

Record the wall-clock time from step 4 (compact pack/unpack). Compare actual byte counts; no fixed compression ratio is promised for the bundled sample.

```powershell
python -c "from pathlib import Path; n=Path('vectors/layers.nc').stat().st_size; [(print(p, 'bytes=', m, 'ratio=', round(n/m,3), 'saved_percent=', round(100*(1-m/n),2))) for p in [Path('demo-win/compact.aer'),Path('demo-win/bytewise.aer')] for m in [p.stat().st_size]]"
```

#### 7. Use your own ERA5 or GRIB data

Copy your own files into the project root or replace the quoted paths. For GRIB use Bytewise Mode. For a full-search Linux experiment, replace fast with aer and use a fresh output name.

```powershell
python -m aer_nc pack "ERA5 hourly data on pressure levels from 1940 to present.nc" demo-win/era5-pressure.aer --mode compact --engine portable
python -m aer_nc verify demo-win/era5-pressure.aer --against "ERA5 hourly data on pressure levels from 1940 to present.nc"
python -m aer_nc unpack demo-win/era5-pressure.aer demo-win/era5-restored.nc
python -m aer_nc pack "ERA5 hourly data on single levels from 1940 to present.grib" demo-win/era5-grib.aer --mode bytewise
python -m aer_nc unpack demo-win/era5-grib.aer demo-win/era5-restored.grib
```

#### 8. Troubleshooting

If NetCDF-C cannot be loaded, check `AER_NETCDF_LIB` and its dependencies. If output exists, choose a new name or directory. If the filesystem does not support hard links, move the experiment to a suitable local filesystem. On Linux, `expected an expression` at `for (int j = ...)` may indicate missing C99 flags; use the explicit build commands above. If native compilation is unavailable, use portable. These are documented reproduction instructions, not new measured results.

## Choosing a Restoration Target

| Mode | Option | Input and Guarantee | Slicing Within Archive |
|---|---|---|---|
| Compact Mode (default) | `--mode compact` | Preserves supported NetCDF models, types, attributes, and unscaled stored values bit for bit | Supported |
| Bytewise Mode | `--mode bytewise` | Restores any file byte for byte and verifies the source file SHA-256 | Unpack first |

The `--mode` option and the Python `pack(..., mode=...)` interface also accept the Chinese names `体积模式` and `精确模式`. The following example assumes that source.nc is in the current directory.

```sh
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m aer_nc pack source.nc data.aer --mode compact --engine fast
python -m aer_nc verify data.aer --against source.nc
python -m aer_nc unpack data.aer restored.nc
python -m aer_nc pack source.nc original.aer --mode bytewise
python -m aer_nc unpack original.aer identical.nc
cmp source.nc identical.nc
```

Compact Mode automatically writes back to a temporary NC file, rereads it, and checks every block, group, dimension reference, variable, and attribute. It preserves storage types and bit patterns, including positive and negative zero, NaN payloads, packed integers, NC_CHAR, and NC_STRING. The source file's physical layout, internal flags, filters, and byte order may change. Use Bytewise Mode for user-defined types, models beyond the supported capabilities, or workflows that require an identical source file digest. GRIB files can also be saved using Bytewise Mode.

### Compact Mode Encoding Options

`--engine` controls the search strategy, and `--refs` controls cross-block references. Both preserve the lossless requirement. Bytewise Mode uses only sequential raw blocks or Zstandard-compressed blocks.

| Option | Behavior |
|---|---|
| `--engine auto` | Selects aer when the native library is available and portable otherwise |
| `--engine aer` | Searches the full candidate set and selects by actual encoded length, greedily for each block |
| `--engine fast` | Reduces the candidate set for large blocks and is recommended for routine conversions |
| `--engine portable` | Uses only general-purpose transforms and Zstandard. Encoding does not require the project's C core |
| `--refs auto` | Tries the preceding position along each identified time and level axis, using coordinate indices |
| `--refs none` | Disables references, which benefits sparse queries and random single-point reads |
| `--refs time / level / all` | Tries time only, level only, or all leading axes. Each block selects at most one parent block |
| `--tile 128` | Default window side length. Supports 32, 64, 128, 256, and 512 |

Full search enables wide neighborhoods for applicable windows of 16 × 16 and larger. Within that range, fast uses 8, 12, and, where applicable, 14. Automatic recognition includes time, valid_time, datetime, and t, as well as pressure_level, level, lev, plev, isobaricinhpa, height, depth, and altitude. These names affect candidate selection only. Axis order and coordinate values remain unchanged. See the reproduction guide for the experimental v2, lattice, and plain options.

## Reading Data Directly from an Archive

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

After installing the plugin, xarray can be used for lazy selection of levels. The optional SciPy dependency supports writing the simple classic model. For enhanced-model output, install the corresponding NetCDF engine for xarray.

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

One group is opened at a time. The group argument can be supplied. xarray may interpret time, masks, and scaling. Use Reader to read raw values. to_aer writes through a temporary NetCDF file, and its bitwise guarantee starts from that file. Higher-level xarray type conversions, encoding options, and omitted unused dimensions cannot be recovered automatically. Use pack to archive an existing NC file.

## Migrating from Older Tools

Version 3.0.1 retains binary revision 3. Existing files can be opened directly. Old mode names remain accepted as input aliases and emit migration warnings. Use `compact` and `bytewise` in new scripts, including when comparing `Reader.mode` or parsing the `profile` field from `info --json`. For the fixed on-disk values, use `Reader.doc["profile"]` or `info --wire-json` to read the original directory field described in Section 2.1 of the specification. Use the latter for directory structure validation.

The synthetic vectors are now named `vectors/compact.aer` and `vectors/bytewise.aer`. Their binary contents are unchanged. The independent reader `tools/standalone.py` can be used with trusted samples.

## Migration and Verification

```sh
python -m aer_nc migrate vectors/legacy1.aer upgraded.aer
python -m aer_nc verify upgraded.aer --against vectors/source.nc
```

Revisions 1 and 2 and the related AXLAB array archives can be read. migrate verifies the archive first, then reuses the original payload, rewrites the directory and file header, and verifies again. To benefit from the new predictors, re-encode from the source NC file. AXREPL joint packages and GRIB-specific experimental bitstreams require their respective older tools for extraction.

Each write creates a temporary file on the same filesystem. Allow enough space for write-back and archiving. The decompressed directory limit is 64 MiB, with 75 bytes per record. Split inputs that exceed the limit. The sequential read cache holds at most 256 referenceable blocks. High-rank Float64 arrays with 512 × 512 tiles may require approximately 512 MiB of cache, in addition to output, directory, fitting matrices, and library overhead. The tools do not provide network range reads, concurrent writes, or in-place appends.

Checksums cannot authenticate the source. Do not directly decode unknown files in production services without resource limits. standalone and replay are intended for trusted samples. Use the main tool for full structural checks.
