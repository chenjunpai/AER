# 复现 AER-NC 4.0.0

> 本页保留 4.0.0 历史命令，需在对应版本的项目根目录中执行。5.0.1 请见[当前复现说明](../REPRODUCE.md)。

在包根目录操作。Linux x86-64 和工具链版本见 bench/environment.txt。源码和合成向量随包提供。以下 full test 依赖 NetCDF-C、Python、NumPy、zstandard、C99 编译器和 make。以下命令中的输出目录必须尚不存在。

## 1　校验发布件与交叉解码

```sh
sha256sum -c SHA256SUMS
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pip install -r requirements.txt
make check
python tools/standalone.py vectors/compact.aer
python tools/standalone.py vectors/paged.aer
python tools/standalone.py vectors/joint.aer
python tools/standalone.py vectors/bytewise.aer
python tools/vectors.py rebuilt
diff -rq vectors rebuilt
bash tools/size.sh
```

独立入口只导入 Python 标准库和 zstandard，按归档顺序输出规范化数据流的 SHA-256。它面向受信向量，未实现完整模型校验。主实现对照 vectors/expected.json，原生 C 与 Python 运算还分别对照 legacy/vectors/tiles.json、vectors/pivot.json。负向用例见 tests/test_v4.py。跨平台重建时库版本可能改变 Zstd 帧或 NetCDF 文件布局，先检查规范化结果和有类型元数据。

可选 xarray 测试还需 xarray、cftime、SciPy。当前记录是 46 项中 44 项通过、2 项跳过。安装这些依赖后可重跑 make check。

## 2　大文件

先用小规模完成烟雾测试。大文件命令仅在允许大尺寸稀疏文件且有足够空间的本地 POSIX 文件系统上执行。若文件系统不保留空洞，请勿运行稀疏 CDF-2 或大偏移生成器。两个脚本使用临时目录并自动清理，默认目录是当前路径，可通过 --dir 更改。

```sh
python tools/large.py --mib 129
python tools/large.py --nc4 --mib 129
python tools/large.py --mib 122880 --progress 100000
python tools/large.py --nc4 --mib 122880 --progress 100000
python tools/offset.py --gib 120
```

结果对照 bench/large-cdf2.json、bench/large-nc4.json、bench/offset.json。前两项走真实 pack、Reader.read、Reader.verify(source) 路径。第三项专门构造未压缩的稀疏负载，按抽样位置检查大偏移。运行时间、文件系统分配量、峰值 RSS 和 NC4 文件摘要可能随平台变化。

## 3　压缩对照

```sh
python tools/compare.py --output synthetic-run legacy/vectors/source.nc
python tools/summary.py > measured.csv
cmp measured.csv bench/comparison.csv
```

第一条命令对传入的文件实际运行两版代码并导出复核。后两条从随包提供的测量记录重算表格，不会重新压缩用户样本。旧版基准的必要源文件位于 legacy/3.0.1。tools/measure.py 通过 PYTHONPATH 选择版本，建议由 compare.py 调用。

复现完整实测需持有对应输入，先核对 SHA-256。上传的 16 个 NC4 样本包括 WRF、ERA5 气压层、两个单层文件及 12 个 GOES-19。卫星 URL 见 bench/GOES19-sources.txt。源站与基础规范链接见规范附录 A。以下命令假设输入已解压，shell 变量 WRF、PRESSURE、INSTANT、ACCUM、GOES_DIR 和 GRIB 指向相应文件或目录。

```sh
mkdir matched
python tools/classic.py "$WRF" matched/wrf-cdf2.nc 2
python tools/classic.py "$INSTANT" matched/instant-cdf1.nc 1
python tools/classic.py "$ACCUM" matched/accum-cdf5.nc 5
python tools/compare.py --output study --stream "$WRF" "$PRESSURE" "$INSTANT" "$ACCUM" "$GOES_DIR"/*.nc matched/*.nc
python -m aer_nc pack "$GRIB" raw.aer --mode bytewise
python -m aer_nc unpack raw.aer restored.grib
cmp "$GRIB" restored.grib
```

study/measurements.jsonl 含每次运行的输入摘要、工具版本、字节数和时间。study/exports.jsonl 含重建验证结果和规范化数据摘要。按输入 SHA-256、引擎和版本配对。发行包中 baseline.jsonl 和 native.jsonl 覆盖 19 项，stream.jsonl 记录 4 项快速对照。exports.jsonl 的归档摘要须匹配 native.jsonl。bytewise.json 记录 GRIB 试验。所有实测记录均在 bench 下。多次测量取中位数更适于性能决策。

## 4　重建工具与文档

```sh
make dist
python aer-nc.pyz --version
python tools/document.py
```

构建 wheel 使用本地 pip、setuptools ≥ 68 和 wheel。单文件入口由 tools/zipapp.py 生成。文档脚本需要 Pandoc、PyMuPDF、fontTools 和 Linux 上的 Noto Sans CJK 与 DejaVu Sans Mono。PDF 为派生阅读版，校验发布件前不要在原目录重新生成 PDF。不同平台字体和 PDF 元数据可能导致文件散列变化。

源码部署只需 make 编译整数核心。可在没有 C 编译器的系统运行单文件工具的 stream 或 portable 引擎。完整解码器及独立向量解码器均不依赖作者服务器、外部模型或网络。
