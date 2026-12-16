# 复现与验收

## 1　从合成样本开始

在发行包根目录执行。使用 Python 3.12 及 bench/environment.txt 所列版本便于复测。编译使用 make，xarray、SciPy 与 cftime 可选。测试脚本使用断言，请勿设置 PYTHONOPTIMIZE。

```sh
sha256sum -c SHA256SUMS
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
make check
python tools/standalone.py vectors/compact.aer
python tools/standalone.py vectors/joint.aer
python tools/standalone.py vectors/bytewise.aer
python tools/vectors.py regenerated
sh tools/size.sh
```

vectors/ 中的文件是冻结输入。生成脚本写入新目录，legacy1.aer 是沿用的修订 1 固定样本。不同 NetCDF-C、BLAS 或 Zstandard 版本可能产生不同编码。跨实现应先比较现成文件解出的规范化字节。每个同名 JSON 对应解压后的逻辑目录，records 项依次为文件偏移、E、D、ASCII 标签、解码摘要、编码摘要和引用距离。磁盘上无 JSON records 数组。docs/directory.schema.json 仅检查元数据结构。

tools/standalone.py 独立处理头、目录、引用、尺度、位图和散列，使用本项目标量整数算法的独立文件副本，不导入 aer_nc、NumPy 或 NetCDF-C。仅适用于受信的修订 3 样本，不执行完整元数据审查。输出为按记录顺序串接解码块的 SHA-256。按变量或窗口并行时会在内存中保留整个窗口的前置维度序列。它与主工具交叉核验算法，尚不构成第三方独立认证。

## 2　分层文件实验

将用于复测的 ERA5 气压层文件命名为 pressure.nc。输入 SHA-256 必须为下列值，其他数据子集或重新下载得到的文件有可能不同。无此文件仍可运行第 1 节所有测试。

```
0510875aa875548b4674c94066886a06599a38026f19ccd2edfc939e28b6050a
```

```sh
make
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python tools/benchmark.py pressure.nc runs
python tools/pressure.py pressure.nc runs/aer-auto.aer
python tools/standalone.py -j 5 runs/aer-auto.aer
python -m aer_nc unpack runs/bytewise.aer restored-bytewise.nc
cmp pressure.nc restored-bytewise.nc
```

benchmark.py 顺序跑全部配置，保存结果到一个新目录。每次 pack 自带核验。只需完整搜索时可直接使用 `python -m aer_nc pack pressure.nc pressure.aer --engine aer`。tools/pressure.py 专门测试本次布局，需要 xarray。它在随机顺序下读取每个气象平面的一个 31 × 41 窗口，并按 500 hPa 读取全部时次。只累计归档 Reader.read 的耗时。bench/pressure.json 还列出模式、引用来源、深度和规范化串接摘要。

| 引擎和引用策略 | 路径 |
|---|---|
| v2 auto | 重建修订 2 基线，写出修订 2，使用旧步长识别、模式 0 至 10 和旧时间轴规则。该引擎固定使用旧引用规则 |
| lattice none | 修订 3 目录，改进步长识别，模式 0 至 10 |
| aer none | 独立块，允许模式 11、12 |
| aer level | 仅开放层引用，包括联合模式 |
| plain auto | 开放层和时间引用，关闭 13、14 |
| aer auto | 完整搜索，全部模式可用 |
| fast auto | 缩小候选集合 |
| bytewise | 精确模型，用 4 MiB 顺序块恢复原件 |

基线由所给 AER-X 源码和 2.0 规范重建。分层基线的压缩文件字节数与历史值相同，单层总量多 10 字节。bench/ablation.csv 保存首轮数据，bench/replication.txt 保存减少矩阵临时内存后的复测。不同批次有并行负载、缓存和编译环境差异，计时仅说明本机开销。比较率使用 (1−新字节/基准字节)×100%，均按完整文件计。

## 3　其他样本

输入为解压后的两份单层 NC 与十二份卫星 NC。未合并变量、未做跨文件去重。对照 bench/single.csv 与 bench/goes.csv 的文件散列，卫星来源见 bench/GOES19-sources.txt。

```sh
python tools/sample.py single/*.nc > single.csv
python tools/sample.py goes/*.nc > goes.csv
```

## 4　可选 HDF5 原件重建

仅为可信输入的实验。创建附件时另需 h5py，恢复需要体积模式读取器及兼容的 zlib。命令会读取源文件和大数组，请预留内存。生成附属文件时先逐块验证可重放性，并在提交前验证完整原件。压缩器不兼容时可重放的块数可能减少。

```sh
python -m pip install h5py
python tools/replay.py create runs/aer-auto.aer pressure.aerh pressure.nc
python tools/replay.py restore runs/aer-auto.aer pressure.aerh replayed.nc
cmp pressure.nc replayed.nc
```

实验格式 AERH5R03 由八字节 ASCII 签名、小端 uint64 主体长度、32 字节主体 SHA-256 和一个 Zstandard 主体组成。主体解压后以小端 uint64 表示 UTF-8 JSON 长度，随后为 JSON 和按源偏移顺序串接的未替换字节。JSON 含 size、hash 和 chunks。每条按起始偏移、压缩长度、变量路径、起点数组、形状数组、NumPy dtype.str、shuffle 布尔值、zlib 级别和压缩块 SHA-256 排列。恢复时用源端序按 C 顺序组织该范围的字节，若启用 shuffle 则先做字节平面，再调用 zlib。逐块长度和摘要、完整文件摘要都必须匹配。不匹配时停止。只能把 .aerh 作为附属数据使用，不能将此实验称作标准精确模型。

## 5　复测版本对比表

`bench/comparison.csv` 保存 18 条逐文件记录，包括输入、输出的字节数与 SHA-256。每个版本依次处理累计场、瞬时场及气压层，各自运行体积模式和精确模型。体积模式使用 128 窗口和完整搜索。精确模型解包后核验摘要。输入与前两节具有相同的散列。单层合计节省率按合计字节重新计算，不能直接平均两项百分比。

从本发布包根目录运行。前两条命令使用本包的 3.0.1 工具。最后一条需要另备 1.1.0 源码并先在其目录运行 make。请勿设置外部核心库路径，以便从各自源码目录加载匹配的库。

```sh
unset AER3_TILE_LIB
make
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python tools/compare.py . 3.0 single/*accum.nc single/*instant.nc pressure.nc > v3.csv
python tools/compare.py . 2.0 single/*accum.nc single/*instant.nc pressure.nc > v2.csv
python tools/compare.py ../AER-NC-1.1.0 1.1 single/*accum.nc single/*instant.nc pressure.nc > v1.csv
```

1.0 发布记录只列出整体近似体积和节省率，没有气压层记录。2.0 历史数字来自《AER-NC 2.0》附录 A，体积模式与精确模型的重建单层总量分别多 10 字节和 1 字节。两组历史数字均不计入复测 CSV。1.0、1.1、2.0 的格式差异依据 1.0 发布记录、1.1 与 2.0 规范的第 01、02、04、07 节整理。

历史首轮与重复计时沿用初版测量，见 bench/environment.txt。本次跨版本复测和自动化测试环境见 bench/release-environment.txt。各 CSV 的模式名已统一，归档目录字段仍按第 2.1 节解释。

## 6　重建工具分发件

```sh
python tools/zipapp.py
python -m pip wheel . --no-deps -w dist
python tools/schema.py
python -m pip install Markdown==3.11.4 WeasyPrint==70.0
python tools/document.py
```

文档构建使用 Noto Sans CJK SC、DejaVu Sans 与 DejaVu Sans Mono。PDF 字体和分页依赖环境。重新生成发布件会改变清单，请先在未更改的发行包中校验。
