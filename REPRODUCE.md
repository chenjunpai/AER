# 复现 AER-NC 5.0.1

从全新解压的项目根目录执行。以下为 Linux Bash 示例，使用 Python 3.12。新输出目录必须尚不存在。测试过程中避免覆盖原始数据。Windows 原生构建请参阅 [README](README.md)。历史 4.0.0 命令单列于 [bench/reproduce-4.0.0.md](bench/reproduce-4.0.0.md)。

## 1　校验发布件与准备环境

```sh
python tools/distribution.py check
sha256sum --check --quiet SHA256SUMS
python -m venv ../aer-env
. ../aer-env/bin/activate
python -m pip install 'setuptools>=68' wheel
python -m pip install -e '.[benchmark,xarray,docs]' scipy pytest
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
unset AER4_TILE_LIB AER3_TILE_LIB AER_SEARCH_STATS AER_EXTRA_SEARCH
make check PYTHON=python
python -m pytest -q
python -m aer_nc --version
python tools/standalone.py vectors/joint.aer
python -m aer_nc verify vectors/paged.aer --against vectors/paged.nc
python tools/vectors.py ../new-vectors
diff -qr vectors ../new-vectors
```

系统需 C99 编译器、Make、NetCDF-C 和 HDF5 支持。`distribution.py check` 针对干净解压目录，会检查文件集合。构建产生的原生库或其他新增文件会令其报告差异。只需检查原有文件的内容时可单独使用 `sha256sum`。源码包中没有 Wheel 和 zipapp，这两项可按第 5 节构建。CI 环境会额外安装可选依赖并输出 JUnit 文件、提交号及构建摘要。

## 2　跨版本和大文件

将可信的 GitHub 4.0.0 源码解压到同级 `../AER-main`，在两个目录分别构建。下列命令让旧版和本版各自写入归档，对方读取并核对同一份源数据。`compat_check.py` 需要 SciPy 生成 CDF-2 数组。

```sh
make -C ../AER-main
make
python tools/compat_check.py --v4-root ../AER-main --out ../compat.json
python tools/cross_verify.py --legacy-root ../AER-main \
    --legacy-library ../AER-main/aer_nc/libaer.so --output ../cross.json
python tools/vectors_acceptance.py --new-vectors ../check-vectors \
    --native-lib aer_nc/libaer.so --cross-decode ../cross.json \
    --output ../vectors.json --log ../vectors.log
sh tools/size.sh
```

在允许大尺寸稀疏文件的本地文件系统执行以下命令。它检查两种 129 MiB 数组的分页、完整还原和 5 GiB 以上的稀疏归档偏移。没有稀疏支持时，先确认可用空间与配额。

```sh
python tools/large_acceptance.py --work-dir ../large-work \
    --evidence ../large-logs --output ../large.json
```

## 3　重算历史实验

解开验证附件到同级 `../AER-NC-5.0.1-verification`。本节只需 Python 标准库。脚本检查每项配置、重复编号、库摘要、查询坐标和返回值摘要，再从 5.0.0 日志重算 CSV。请勿使用 `python -O` 关闭断言。

```sh
V=../AER-NC-5.0.1-verification
(cd "$V" && sha256sum --check --quiet SHA256SUMS)
python tools/recheck_bench.py "$V/benchmarks" ../gates
python "$V/recompute.py" "$V/benchmarks" ../totals
for f in ../totals/*.csv; do cmp "$f" "bench/v5/$(basename "$f")" || exit 1; done
```

`benchmarks/requirements-lock-r2.txt` 是历史环境快照，含本地可编辑安装占位符。请按第 1 节建立本版环境。耗时、CPU 调度、缓存状态与构建环境有关。日志复算和重新计时是两项独立操作。

## 4　从数据开始运行新实验

完整对照需要 [17 个输入摘要](bench/v5/inputs.json) 所标识的本地文件。12 份 GOES 的位置见 [GOES19-sources.txt](bench/GOES19-sources.txt)。其余 ERA5 和 WRF 使用数据持有人保留的原件。以下用示例文件名，允许在命令中换成实际路径。`--published` 依据 SHA-256 匹配并恢复标准文件名。仅在摘要完全匹配时生成 `stage.json`。

```sh
python tools/prepare_v5.py --published ../samples \
    ../data/pressure.nc ../data/single-level.zip ../data/wrflowinp_d03 \
    ../data/GOES19-AER.zip ../data/single-level.grib
python tools/check_zarr_fill.py --output ../zarr-fill.json
python tools/run_matrix.py ../samples ../AER-main ../measure-501
python tools/semantic_validate.py ../samples/inputs/*.nc ../samples/inputs/wrflowinp_d03 \
    --engine balanced --out ../full-501
```

`run_matrix.py` 检查全部输入并生成三份派生 NC，双方在同一个固定宽度子集上测量。其余 13 份 NC 保持完整，GRIB 单独归档。主实验使用空间块 128 和时间块 1、4、16。敏感性实验使用气压层、累积场及第一份 GOES，空间块 64 和 256，时间块 4。WRF 小窗口专项单独运行。`semantic_validate.py` 在原件上检查导出文件、原始位模式和 xarray 科学语义。新输出对应 5.0.1，请单独保存。

有其他固定宽度 NC 输入时可运行较小的自定义对照。以下命令需要同时保留结果旁的环境、查询、日志及清单文件。仅测试单一输入时，结论限定在该输入。

```sh
python tools/zarr_compare.py legacy/vectors/layers.nc --out ../small-run \
    --native-lib aer_nc/libaer.so --engines balanced --tile 128 \
    --time-chunks 4 --repeat 3 --threads 1
python tools/release_gate.py ../small-run/results.csv --datasets legacy/vectors/layers.nc \
    --no-v4 --engines balanced --tile 128 --time-chunks 4 --repeat 3
```

## 5　确定性构建与文档

```sh
make dist PYTHON=python OUT=../built
python tools/check_source_pair.py ../built/artifacts/AER-NC-5.0.1-source.zip \
    ../built/artifacts/AER-NC-5.0.1-source.tar
(cd ../built/artifacts && sha256sum --check --quiet SHA256SUMS)
python -m pip install --no-deps ../built/artifacts/aer_nc-5.0.1-py3-none-any.whl
python ../built/artifacts/aer-nc-5.0.1.pyz verify vectors/joint.aer
```

`make dist` 在两个独立目录构建源码 ZIP、源码 TAR、Wheel 和 zipapp。两轮摘要一致后，用其中一组文件拼装 `../built/AER-NC-5.0.1.zip`。完整项目保留 `dist/` 与根目录 `aer-nc.pyz`。构建日志在 `../built/build-report.json`。相同依赖版本及平台内可比较字节，跨工具链请单独验证。参考构建使用 Python 3.12.16、pip 26.3、setuptools 84.2.1、wheel 0.48.0。

PDF 由 Markdown 生成。下列命令适用于已安装 Noto Sans CJK 的 Debian 系统。本版文档构建使用 ReportLab 4.4.10 和 FontTools 4.61.1。输出到项目外以保留发行件原貌。

```sh
python tools/spec_fonts.py /usr/share/fonts/opentype/noto ../spec-fonts
python tools/document.py --font-regular ../spec-fonts/Regular.ttf \
    --font-bold ../spec-fonts/Bold.ttf --output-dir ../new-docs
```

## English guide

Run section 1 in a clean extraction before compiling. Section 2 uses a separate checkout of version 4.0.0. Section 3 replays the included measurements using the Python standard library. Section 4 requires the original research inputs and optional Python packages. Section 5 builds two sets of artifacts and assembles the GitHub bundle. Historical timings and local verification results are listed in [RESULTS.md](RESULTS.md).
