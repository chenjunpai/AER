# AER-NC 3.0.1

**Lossless Scientific Array Archives · Binary Format Specification**

> Last updated: 2026-12-15

### Warning: Due to my time and resource constraints, the current English version of the .md file is a translation based on DeepSeek V4 Flash and has not undergone specific text proofreading.

### Abstract

This project originated from the need to save disk storage space. A pressure-level plane can be predicted from nearby grid points, the previous time step, or an adjacent pressure level. AER-NC stores reference distances, integer coefficients, and residuals in the file, allowing readers to operate without training models, consulting external dictionaries, or refitting coefficients. Choose Compact mode to reduce NetCDF archive size while retaining variable-level access. Choose Bytewise mode to reconstruct every byte of the original file. Both are lossless; see Section 1.2 for acceptance criteria.

AER-NC revision 3 defines two lossless modes. Compact preserves the NetCDF data model and stored bit patterns. Bytewise reconstructs the original file byte for byte. A bounded backward reference selects a neighbouring plane along one leading axis. Quantized spatial predictors may use both the current innovation and a reconstructed reference field. The decoder uses the transmitted coefficients, a fixed integer model and explicit rounding rules.

### Reading Guide

| Sections | Implementation task |
|---|---|
| Version comparison | Compare technical changes and compression efficiency across 1.0, 1.1, 2.0 and 3.0 |
| 01 – 03 | Determine lossless reconstruction goals; parse the header, directory and scientific data model |
| 04 – 06 | Calculate block indices; parse dependencies, floating-point scales and special values |
| 07 – 08 | Implement 15 integer modes, fixed-point prediction and binary arithmetic streams |
| 09 – 10 | Check failure behavior and verify frozen vectors individually |
| Appendices A – D | Reproduce benchmarks, assess read costs, use tools and consult references |

## Version Comparison — Technical Evolution

### Technical Comparison of Versions 1.0 to 3.0

All versions provide two reconstruction goals. Major changes concern Compact-mode prediction and directory structure. Decoded block counts below include the requested block itself. Version comparisons are informative.

| Item | 1.0 | 1.1 | 2.0 | 3.0 |
|---|---|---|---|---|
| Binary revision | 1 | 1 | 2 | 3 |
| Directory record | JSON six-element array | Revision 1 retained | 73-byte fixed-length record | 75 bytes, adding reference distance |
| Directory digest coverage | Compressed directory | Compressed directory | First 32 header bytes and compressed directory | Revision 2 retained |
| Integer modes | 0–6 | 0–6 | 0–10 | 0–14 |
| Spatial prediction | Left neighbor, planar, clipped planar, etc. | Bitstream retained, fast search added | Extended context and eight-neighbor fixed-point prediction | Wide-neighborhood and joint parent-block prediction |
| Cross-block reference | Previous record on time axis | Same as 1.0 | Same as 1.0 | One step backward along a leading axis, distance 1–256 |
| Maximum decoded blocks | 6 | 6 | 6 | 8 |
| Read compatibility | Revision 1 | Revision 1 | Revisions 1, 2 | Revisions 1, 2, 3 |

### Choosing an Upgrade Path

**1.0 to 1.1** — Both use revision 1. Version 1.1 completes public decoding rules, synthetic vectors and the xarray interface. Existing archives can be read directly.

**1.1 to 2.0** — The directory switches to binary records, with offsets derived by accumulating lengths. Predictors add eight-neighbor features, but still require the third-to-last dimension to be time, with independent encoding restarted every six positions.

**2.0 to 3.0** — For variables ordered by time, pressure level, latitude and longitude, readers can refer to an adjacent level at the same time or the same level at the previous time. Longer dependency chains increase some random-read costs.

> `migrate` reuses payloads and updates the directory. To apply new predictors to old data, repack from the source NC or a verified reconstructed NC. Bytewise mode always restores source bytes in order and does not use meteorological field prediction.

## Version Comparison — Compression Efficiency

### Compression Efficiency of Versions 1.0 to 3.0

Sizes include the entire archive: header, all payloads and compressed directory. Savings = (1 − archive bytes ÷ original bytes) × 100%. Compact mode uses full search and a tile side length of 128. Files are encoded independently and sizes summed. 1 MiB = 1,048,576 bytes.

**ERA5 single levels** — Two NetCDF-4 files totaling 20,447,501 bytes, containing instantaneous and accumulated fields for 120 time steps. Version 1.0 figures are historical approximations.

| Version and source | Compact size | Savings | Bytewise size | Savings |
|---|---:|---:|---:|---:|
| 1.0 historical record | approx. 11.42 MiB | 41.46% | approx. 19.38 MiB | 0.59% |
| 1.1 original retest | 11,970,412 B | 41.46% | 20,325,939 B | 0.59% |
| 2.0 original specification | 11,440,388 B | 44.05% | 20,325,905 B | 0.59% |
| 2.0 reconstructed retest | 11,440,398 B | 44.05% | 20,325,906 B | 0.59% |
| 3.0 current retest | 11,335,371 B | 44.56% | 20,325,918 B | 0.59% |

**ERA5 pressure levels** — Original file: 59,145,361 bytes, containing 48 time steps, 8 levels and 5 meteorological variables. No measured figures exist for 1.0.

| Version and source | Compact size | Savings | Bytewise size | Savings |
|---|---:|---:|---:|---:|
| 1.0 no record | — | — | — | — |
| 1.1 original retest | 37,199,242 B | 37.11% | 59,061,118 B | 0.14% |
| 2.0 reconstructed retest | 35,016,425 B | 40.80% | 59,060,936 B | 0.14% |
| 3.0 current retest | 26,801,640 B | 54.69% | 59,060,957 B | 0.14% |

Relative to reconstructed 2.0, Compact mode in 3.0 uses 105,027 fewer bytes (0.92%) on the single-level sample and 8,214,785 fewer bytes (23.46%) on the pressure-level sample. Bytewise sizes change very little. Both datasets were already compressed in their source files; results apply only to these samples.

> Sources: 1.0 uses project release records; original 2.0 figures come from Appendix A of that specification. 1.1 uses tool 1.1.0, reconstructed 2.0 uses the current v2 engine, and 3.0 uses tool 3.0.1. See bench/comparison.csv for per-file byte counts and hashes, and REPRODUCE.md for retest procedures.

## 01 — Conformance and Reconstruction Goals

### 1.1 Version and Scope

The document version is 3.0 and the file revision is 3. The extension is `.aer`. Implementations MUST check the signature rather than relying solely on the extension. Reference tools can read revisions 1 and 2. Older readers MUST reject revision 3. Experimental joint archives .axp and early GRIB containers are outside this specification.

Sections 01–10, including 07A and 07B, are normative. MUST and MUST NOT indicate conformance requirements. SHOULD indicates recommended behavior. MAY indicates an implementation choice. Appendices describe the reference implementation and do not prescribe encoding speed, compression ratio or candidate search strategy. Third-party implementations need not reproduce the reference tool's file generation process.

### 1.2 Compact and Bytewise Modes

An archive can select only one reconstruction goal. Both prohibit lossy quantization. The mode determines acceptance criteria; the encoding engine determines which candidates are searched. Integer modes 0–14 below describe only intra-block encoding.

| Archive mode | Required reconstruction | Acceptance method |
|---|---|---|
| Compact · 0 | NetCDF data model, group and dimension references, variable types, every bit of unscaled stored values, and typed attributes | Compare data model, attributes and all canonical variable bytes |
| Bytewise · 1 | All source file bytes, including header, padding, compressed streams and internal layout | Verify byte count and SHA-256; compare byte for byte when the original is available |

**Compact** (`compact`, default) partitions data by variable and supports slice reads. It preserves array ordering of groups, dimensions and variables, and dimension identity; indices start at 0. Reconstructed files may differ in layout, filters, byte order and private markers, and their file digest may change. Size savings depend on the input.

**Bytewise** (`bytewise`) archives arbitrary files sequentially, including NetCDF, GRIB and empty files. Variables can be read only after unpacking. This mode SHOULD be selected when the original digest must match or variable types fall outside Section 03.

Complete readers MUST support both archive modes, all tags and integer modes 0–14. Partial implementations MUST declare their scope. Writers MAY use only a subset of legal encodings. Unsupported modes MUST produce an error; implementations MUST NOT discard variables, substitute values or automatically switch modes.

### 1.3 Definition of Reproducibility

For a given archive, conforming readers MUST produce identical canonical bytes. Compact reconstruction MAY disregard attribute enumeration order but MUST preserve types, counts and contents. Bytewise mode MUST pass source digest verification. Two independent encodings may produce different block forms and Zstandard frames. To reproduce release samples byte for byte, use the frozen vectors in Section 10 and record toolchain versions.

> Implementation boundary: Archives can preserve scientific semantics but do not determine CF compliance, infer units or supply missing coordinate reference systems.

## 02 — File Header and Directory

The file consists of a 64-byte fixed header, zero or more consecutive payloads, and a compressed directory. Unless explicitly specified otherwise, multibyte numbers are little-endian, offsets start at file byte 0, intervals are half-open, and all lengths are in bytes without alignment padding.

| Offset | Length | Type | Constraint |
|---:|---:|---|---|
| 0 | 8 | bytes | Hexadecimal 41 45 52 4E 43 0D 0A 1A |
| 8 | 2 | uint16 | Revision, MUST be 3 |
| 10 | 2 | uint16 | 0 for Compact, 1 for Bytewise |
| 12 | 8 | uint64 | Directory start O, at least 64 |
| 20 | 8 | uint64 | Compressed directory length C |
| 28 | 4 | uint32 | Uncompressed directory length U |
| 32 | 32 | bytes | Raw SHA-256 digest of the first 32 header bytes concatenated with the compressed directory |

O + C MUST equal the file length, 4 ≤ U ≤ 2²⁶, and 0 < C ≤ 2²⁶ + 2²⁰. First verify SHA256(file[0:32] || file[O:O+C]), then decompress one Zstandard frame according to Section 05. Read a uint32 length J, followed by J bytes of a UTF-8 JSON object without a BOM. The remainder consists of binary records from Section 04; U MUST equal 4 + J + 75 × record count.

### 2.1 JSON Metadata

The following table lists all fields. Objects MUST NOT contain unknown members or duplicate keys. Field order is arbitrary. Numeric fields use nonnegative decimal integer notation, with maximum 2⁶³−1; booleans MUST NOT be treated as integers. Digests use 64 lowercase hexadecimal characters. Record arrays are not included in JSON. All arrays are interpreted in their given order. Strings contain only Unicode scalar values. Integer syntax is 0 or a nonzero digit followed by zero or more digits, ASCII only.

| Name | Value |
|---|---|
| profile | `"science"` for Compact, `"exact"` for Bytewise. MUST match the fixed header |
| source_size | Source file size in bytes |
| source_sha256 | Source file SHA-256; provenance only in Compact mode |
| tile | 32, 64, 128, 256 or 512. Retained but ignored in Bytewise mode |
| schema | Required only in Compact mode; prohibited in Bytewise mode. See Section 03 |

> Compatibility: These two strings are fixed directory values for revisions 1–3. CLI and Python interfaces use `compact` and `bytewise`. Display names MUST NOT be written into the directory or directly substituted for strings in old files.

## 03 — Scientific Data Model

schema is an object containing format, groups and vars. format follows NetCDF-C model numbering: 1 classic, 2 64-bit offset, 3 enhanced, 4 NetCDF-4 classic model, 5 CDF-5. Data MUST be representable in the source model. Group, variable, dimension and attribute names are UTF-8 strings; non-root names are 1–256 bytes, contain neither NUL nor forward slash, and satisfy source model naming requirements.

### 3.1 Groups, Dimensions and Variables

groups is an array of group objects. The root group has index 0, an empty name and null parent. Other groups MUST reference a previously encountered group as parent. Each group has parent, name, dims and attrs. Only model 3 permits subgroups. Dimension names within a group are unique; sibling group names and variable names in the same group MUST NOT conflict.

Each dimension is `[name, length, unlimited]`, where length is its current length and unlimited is boolean. Zero length is permitted only for unlimited dimensions. The index in dims is the dimension index within the group. Variables are enumerated in vars order. Each has g, name, type, shape, dims and attrs; g is its group index. Variable dims is an array of `[group index, dimension index]` pairs referencing only the current group or ancestors. shape is an array of nonnegative integers, with length equal to rank and entries equal to the current lengths of referenced dimensions. Rank is 0–32.

### 3.2 Stored Values and Typed Attributes

| Type ID | Atomic type and representation |
|---|---|
| 1 / 3 / 4 / 10 | 8 / 16 / 32 / 64-bit two's-complement signed integers |
| 7 / 8 / 9 / 11 | 8 / 16 / 32 / 64-bit unsigned integers |
| 5 / 6 | IEEE 754 binary32 / binary64, preserving signed zeros and NaN bit patterns |
| 2 | NC_CHAR, one byte per element, may contain NUL |
| 12 | NC_STRING, each element consists of a signed little-endian int32 length and unterminated content bytes. −1 denotes a null pointer, 0 an empty string. Content contains no embedded NUL |

attrs is an array of `[name, type, count, base64]` entries with unique names within each scope. Base64 uses the RFC 4648 standard alphabet and required padding, without line breaks. Decoded bytes contain exactly count atomic values. All values are stored in C order, last dimension fastest. scale_factor, add_offset, calendar decoding and mask substitution MUST NOT be automatically applied before encoding. Models 1, 2 and 4 use only types 1–6; model 5 uses only types 1–11. Model 3 supports all listed types. Except in model 3, only one unlimited dimension is allowed and MUST be the first axis when referenced. User-defined types SHOULD use Bytewise mode. Coordinates, bounds, grid mappings and auxiliary coordinates are recorded as ordinary variables and attributes. Values MUST NOT be automatically rewritten based on attribute hints.

All type IDs, group indices, dimension indices and count fields are integers. Group and variable dims and attrs are arrays. Scalar dims and shape are empty arrays. NC_STRING does not accept lengths below −1; length excludes the prefix. Null pointers and empty strings have no following content.

## 04 — Block Order and Random Access

### 4.1 Record Format

Each record is exactly 75 bytes. Record i begins at 4 + J + 75i within the decompressed directory, starting at i=0. Digests are raw binary. Offsets below are relative to the record.

| Offset | Field | Content |
|---:|---|---|
| 0 | uint32 E | Encoded length including one tag byte, 1 ≤ E ≤ D + 1 |
| 4 | uint32 D | Decoded length, 1 to 2²⁶ bytes |
| 8 | uint8 | ASCII tag from Section 05, MUST match first payload byte |
| 9 | bytes[32] | SHA-256 of canonical decoded bytes |
| 41 | bytes[32] | SHA-256 of complete encoded bytes including tag |
| 73 | uint16 Δ | Reference distance in records; 0 for independent blocks |

Block i begins at file offset 64 plus the sum of E for the preceding i records. The sum of all E MUST equal O−64. With no blocks, O=64. Bytewise mode partitions in file order, with D ≤ 4 MiB per block and only R and Z permitted. The sum of D equals source_size. Empty files have zero blocks. Compact block shapes are determined by schema.

### 4.2 Computing Block Indices from Logical Coordinates

Concatenate variables in vars order. Scalars occupy one block. Variables with any zero-length axis have no blocks. One-dimensional variables use blocks of 65,536 elements. For rank two or higher, tile the last two axes with side length tile, clipping edges without padding. Tile rows are outermost, columns innermost. Within each tile, enumerate all leading dimensions in C order, taking one position along each leading axis at a time.

Let F be the first record index of the variable, L the product of leading dimension lengths, and j the leading coordinates flattened in C order. For rank two, L=1 and j=0. Let W be the last-axis length, B the tile side length, and y, x the coordinates. The record index is

```
columns = ceil(W / B)
record  = F + (floor(y / B) * columns + floor(x / B)) * L + j
```

### 4.3 Reference Constraints

Only T and D use references, with 1 ≤ Δ ≤ 256 and i ≥ Δ. The parent block is i−Δ and MUST belong to the same variable and spatial tile. Subtract the parent's leading coordinates from the current coordinates elementwise: exactly one difference MUST be 1 and all others 0. Wrapping from the first level to the last level of the previous time step is prohibited. All other tags MUST have Δ=0.

Independent blocks have depth 0; referenced blocks have parent depth plus 1, with maximum 7. Readers MUST validate all directory dependencies before decompressing data. References are defined by coordinate indices, independent of axis names, coordinate values, time intervals or pressure ordering.

## 05 — Payload Syntax

Each tag occupies one byte. The following defines the content after the tag. Zstandard uses a single ordinary RFC 8878 frame, with dictionary ID zero, no external dictionary, mandatory content size, and window and content sizes no greater than 64 MiB. Extra frames and trailing bytes are prohibited. If a frame contains a checksum, it MUST be verified. N denotes block element count and w atomic width. Every payload MUST consume exactly E bytes. R and Z MUST produce exactly D bytes.

| Tag | Applicable data | Content and decoding |
|---|---|---|
| R | Any | Raw canonical bytes |
| Z | Any | One Zstandard frame compressing canonical bytes |
| S | Fixed-width numeric | Decompress w consecutive byte planes, then interleave by element |
| I | Integer fields up to 32 bits | Section 07 integer block; take low 8w bits of each word and interpret as target type |
| A / T | Floating-point fields | Scale parameters followed by integer block; T uses parent block |
| P / D | Floating-point fields | Scale parameters, one-byte width and one Zstandard frame; D uses parent block |
| M | Floating-point fields | Bitmap bypass and inner payload, see Section 06 |

A field requires rank at least two, with each leading dimension having length one within a block. S is not used for NC_CHAR or NC_STRING. For I, the reference writer sign-extends narrow signed integers to 32 bits and zero-extends unsigned integers.

### 5.1 Byte Planes

For little-endian byte b of element i, the plane offset is b×N+i. S has Zstandard content length w×N. The width byte r for P and D MUST be 2 or 4, with content length r×N. Interleave by the same rule, interpret as unsigned little-endian words z, and zero-extend to 32 bits.

### 5.2 Spatial Inverse Transform for P and D

First map z to residual d using `(z >> 1) XOR −(z AND 1)`. Perform prefix sums from left to right along each row and from top to bottom along each column, treating values outside boundaries as zero. Execute each direction once, modulo 2³² at every step, and interpret the result as int32. This is equivalent to reversing two-dimensional differencing. The first cell's difference equals its V. Section 06 defines subsequent steps.

### 5.3 Addressing Example

For leading coordinates [time step, pressure level] with eight levels per time step, current coordinate [3,4] has within-tile index 28. Δ=1 points to [3,3], and Δ=8 to [2,4]. Applying Δ=1 to [3,0] points to [2,7] and is therefore illegal. Only a decrement of exactly one index position constitutes a valid parent block.

## 06 — Floating-Point Reconstruction and Special Values

### 6.1 Scale Parameters

A, T, P and D share a 10-byte prefix: an 8-byte finite binary64 base B followed by a 2-byte int16 exponent e, −1022 ≤ e ≤ 1023. A and T obtain signed 32-bit array V from the integer block; P and D obtain V from Section 05. All operations retain stepwise rounding. Reconstruction results for A, T, P and D MUST be finite. Reduced-precision or flush-to-zero options MUST NOT be substituted.

```
A, P:  Q = V
T, D:  p = roundEven(ldexp(float64(previous) - B, -e))
       Q = int32_mod(V + p)
all:   X = target_type(B + ldexp(float64(Q), e))
```

previous is the reconstructed target-type value at the same position in the parent block. Floating-point intermediates use IEEE 754 binary64 round-to-nearest, ties-to-even. ldexp denotes scaling by an integer power of two. p MUST be finite with absolute value less than 2²⁸. int32_mod means reduction modulo 2³² followed by two's-complement interpretation. Conversion to target precision occurs only after addition. Integer Q converts exactly to binary64. Modes 13 and 14 require the complete p before decoding the integer block.

Writers MUST ensure that the inverse transform exactly matches the original block's canonical bytes. Rounding is used only to estimate predictions; residuals fully compensate prediction errors. If this condition cannot be met, another tag SHOULD be used. Numerical tolerances MUST NOT be used to accept different bit patterns.

### 6.2 Bitmap Bypass for M

Read two uint32 values: compressed bypass length L and replaced element count K. 0 < K < N MUST hold. Read L bytes of a Zstandard frame, followed by exactly one tagged inner payload. Only R, Z, S, P and A are permitted inside. The inner payload MUST be independent and cannot be nested further. Its decoded length MUST equal outer D.

The decompressed bypass contains a ceil(N/8)-byte bitmap followed by K×w original bytes. Element i corresponds to bit i mod 8 of bitmap byte floor(i/8), with least significant bit numbered 0. Unused high bits MUST be zero and exactly K bits MUST be set. In element order, take w bytes at a time and overwrite the corresponding positions in the reconstructed inner array. Verify the block hash after overwriting.

> Scientific constraint: The bitmap specifies overwrite positions only, not missingness. For example, special NaN payloads can be preserved through bypass, while finite missing-value sentinels and quality flags remain stored in their original types.

## 07 — Integer Blocks and Predictors

### 7.1 Submodes

Integer blocks are invoked only by I, A, T or inner A. Height H and width W come from actual tile dimensions. Each output word is 32 bits, N=H×W. The mode number is the first byte of the integer block, distinct from the outer ASCII tag. Total integer block length does not exceed 1+4N.

| Mode | Remaining bytes or prediction method |
|---:|---|
| 0 | Exactly N little-endian uint32 values |
| 1 | Exactly one little-endian uint32, repeated N times |
| 2 | Left neighbor L |
| 3 | Planar L+U−C |
| 4 | L+U−C clipped to closed interval [min(L,U), max(L,U)] |
| 5 | Prediction 0 |
| 6 | Exactly N little-endian int16 values, each sign-extended to 32 bits |
| 7 / 8 | Same as 3 / 4 respectively, using extended context |
| 9 / 10 | Eight-neighbor fixed-point prediction; mode 10 additionally smooths context |
| 11 / 12 | Radius 3 / 4 fixed-point prediction, 23 / 39 coefficients |
| 13 / 14 | T only, radius 3 / 4 plus parent features, 47 / 63 coefficients |

Modes 2–5 and 7–14 first read one little-endian uint32 as the original first-cell word. Modes 9 and 10 then read eight little-endian int16 coefficients. Modes 11–14 read the number of little-endian int16 coefficients specified in the table. Other modes read no coefficients. For these predictive modes, remaining bytes form the arithmetic stream in Section 08, at least four bytes long. Starting at the second cell in row-major order, L, U and C are the left, upper and upper-left neighbors interpreted as signed int32. Modes 2–4 use left on the first row and upper on the first column. Modes 7 and 8 follow the same boundary rules. Compute and clip using sufficiently wide signed intermediates before reducing modulo 2³². Mode 5 always uses zero.

### 7.2 Residual Mapping and Bit Length

Let X be the original word and P the prediction. The writer computes d=(X−P) mod 2³². Apply the following mapping to uint32 d, retaining the low 32 bits of shift and XOR results.

```
z = (d << 1) XOR (0 - (d >> 31))
d = (z >> 1) XOR (0 - (z AND 1))
X = (P + d) mod 2^32
```

Let k be the number of significant bits of z: k=0 for z=0, otherwise k=floor(log₂z)+1. Encode k ones, followed by a zero only if k<32. For k>0, omit the leading significant bit, which is always one, and transmit the remaining k−1 bits from high to low. These are decisions supplied to the arithmetic coder, not directly concatenated bytes.

## 07A — Eight-Neighbor Prediction and Context Updates

### 7A.1 Eight Sample Points for Modes 9 and 10

Row and column coordinates y, x start at zero. When x ≥ 2, x + 1 < W and y ≥ 2, take reconstructed int32 grid values in the following order. Each pair specifies relative row and column displacement. Multiply the eight values by the eight transmitted coefficients in order and accumulate S in signed 64-bit precision. Round to the nearest integer, with ties away from zero. All other positions use mode 4, including its first-row and first-column rules.

```
( 0,-1)  ( 0,-2)  (-1,-1)  (-1, 0)
(-1,+1)  (-2,-1)  (-2, 0)  (-2,+1)
P = sign(S) * floor((abs(S) + 512) / 1024) mod 2^32
```

### 7A.2 State for Modes 7–14

The first cell's state is zero. Let L, U, C and R denote decoded states of the left, upper, upper-left and upper-right cells. Only in this section do these letters denote states. Compute temporary a in the following order, rounding all divisions downward. From the second row onward, reading C requires the old value from the previous row. Obtain c first, decode k, then write the current cell's state.

```
if y == 0:          a = L
else if x == 0:     a = U
else if x+1 == W:   a = (L+U+1) // 2
else:               a = (2*L + 2*U + C + R + 3) // 6
c = (a+2) // 4  if mode >= 10 else a
state = 2*(k+c) if mode >= 10 else k
```

c ranges from 0 to 32. States for modes 10–14 range from 0 to 128. The fourfold state scale retains some information about preceding residuals without transmitting additional probability parameters.

### 7A.3 Initial Probabilities for Modes 7–14

All suffix table entries are 2048. For each prefix table position, let d=c−j and initialize f according to the table. Initialization occurs only once at block start; subsequent updates follow Section 08.

| d > 9 | 2 ≤ d ≤ 9 | d = 1 | d = 0 | d < 0 |
|---|---|---|---|---|
| 4 | 2048 right-shifted by d bits | 1200 | 1750 | 2400 |

## 07B — Wide-Neighborhood and Joint Prediction

### 7B.1 Interior Points and Sampling Order

Modes 11 and 13 use r=3; modes 12 and 14 use r=4. Let V be decoded signed words of the current integer block: for I, words before low-bit extraction; for A, Q; for T, values before adding p back. p is the parent prediction mapped to the current scale according to Section 06. The algorithm uses local tile coordinates and MUST NOT read adjacent tiles.

Interior points MUST satisfy x ≥ r, x+r < W and y ≥ r. Modes 13 and 14 additionally require y+2 < H. First set L=V[y,x−1]. Construct features F in the following order, with inclusive loop endpoints. Each appended feature uses the next coefficient. Differences use signed 64-bit precision and MUST NOT first be truncated to int32.

```
for j = 2 .. r:
    append V[y,x-j] - L
for k = 1 .. r:
    for j = -r .. r:
        append V[y-k,x+j] - L
if mode in {13,14}:
    for k = -2 .. 2:
        for j = -2 .. 2:
            if k != 0 or j != 0:
                append p[y+k,x+j] - p[y,x]
```

Radii 3 and 4 observe 24 and 40 positions in the current block, respectively. The left neighbor is already the baseline, so one fewer coefficient is read. Modes 13 and 14 additionally read 24 differences around the parent center. The parent is fully reconstructed, permitting access below and to the right.

### 7B.2 Fixed-Point Computation and Edges

For interior points compute S=Σ F[i]×coeff[i]. There are at most 63 terms, each with absolute value below 2⁴⁷; signed 64-bit precision suffices. Let sign(0)=0. Compute P as follows, rounding ties away from zero. Reduce modulo 2³² only at the end.

```
P = (L + sign(S) * floor((abs(S)+1024)/2048)) mod 2^32
```

The first cell is still read directly. Other non-interior points match the following rules in order. On the first row with x ≥ 2, use twice the immediate left value minus the second left value. On the first column with y ≥ 2, use twice the immediate upper value minus the second upper value. Otherwise use mode 3, including its first-row and first-column rules. All results are modulo 2³². All positions, including edges, use the smoothed context in Section 07A.

## 08 — Binary Arithmetic Stream

### 8.1 Probability Contexts

Reset state for every integer block. The prefix table has 33×32 entries and the suffix table 33×3 entries. Probability f represents the probability of zero multiplied by 4096. Both tables initialize to 2048 for modes 2–5. In these modes, first-cell state is 0 and subsequent cell state equals residual bit length k. On the first row c is the left state; on the first column it is the upper state; elsewhere it is their average rounded upward. Modes 7–14 adjust according to Section 07A.

Prefix decision j uses prefix table [c,j], starting at j=0. The prefix ends upon reaching 32 ones. For the suffix, starting at the highest actually transmitted bit, the first three bits use suffix table [k,0..2] respectively. If fewer than three bits exist, use only the corresponding entries. Lower bits use fixed f=2048 without updates.

### 8.2 Interval and Renormalization

Let M=2³²−1. Initially lo=0, hi=M. The decoder reads the first four stream bytes as big-endian code. For each decision, first calculate the midpoint, using at least 44-bit unsigned precision for multiplication.

```
mid = lo + floor(((hi - lo) * f) / 4096)
bit = 0 if code <= mid else 1
if bit == 0: hi = mid;     f += (4096 - f) >> 5
if bit == 1: lo = mid + 1; f -= f >> 5
while (lo >> 24) == (hi >> 24):
    code = ((code << 8) AND M) OR next_byte()
    lo   = (lo << 8) AND M
    hi   = ((hi << 8) AND M) OR 255
```

All shifts are unsigned logical shifts. Fixed-probability bits omit f updates. Write updates back only to the table entry used for that decision. Every decoder read MUST remain within the stream. After N−1 residuals, input MUST be exactly exhausted and code=lo. Implicit zero bytes MUST NOT be used to pad truncated streams.

Interval endpoints are inclusive uint32 values. When updating f, compute the parenthesized difference before the integer right shift. All table entries remain between 1 and 4095. The decoder SHOULD maintain lo ≤ code ≤ hi before and after each decision.

### 8.3 Writer

The writer uses the known bit instead of the comparison. At each renormalization, emit the high byte of lo before shifting; no code is maintained. Finally append lo as four big-endian bytes. Fields outside the arithmetic stream still follow little-endian rules.

## 09 — Validation, Errors and Evolution

### 9.1 Implementation Order

1. Check signature, revision, archive mode, header and file boundaries. Verify the directory digest before decompressing.
2. Parse UTF-8 and JSON; reject duplicate keys, unknown required semantics, illegal type IDs and out-of-range references. The accompanying JSON Schema checks local structure only.
3. Derive block count and element count per block from variable shapes. Fixed-width block length MUST be N×w. String blocks MUST parse exactly N entries without trailing content.
4. Validate consecutive offsets, lengths and dependency limits. When reading a block, check encoded digest and tag consistency. After the complete inverse transform, verify canonical length and digest.
5. Full verification MUST visit all blocks. Bytewise mode MUST additionally verify the concatenated result's length and SHA-256. Partial queries may claim verification only for blocks actually read.

### 9.2 Failure Behavior

On truncation, checksum failure, invalid pointers, cyclic dependencies, unsupported revisions or attributes that cannot be preserved exactly, implementations MUST stop the relevant operation and report failure. Partial output MUST NOT be labeled a complete archive. Implementations SHOULD write a temporary file first and commit it without overwriting existing files. Writers MUST NOT automatically switch archive modes without user selection.

Implementations SHOULD check element products, index additions and compression windows before allocating memory. Lower resource limits MAY be imposed and explicitly reported. For archives from unknown sources, additional limits SHOULD be placed on total output, directory object count, runtime and underlying library permissions. Hashes only detect content inconsistent with a given digest. They do not authenticate provenance when an attacker can rewrite both data and digests.

### 9.3 Compatibility

Within revision 3, encoders may update search order, parallelization, candidate estimation and Zstandard levels. Decoded results, applicable types, existing tags, reference rules and failure behavior MUST NOT change. New tags, required fields or extensions incomprehensible to older readers require a new binary format revision. Revision 3 has no private extension slots.

> Verification principle: Verifying the archive itself, comparing against the original NC, and verifying after file reconstruction are three distinct operations. Checking only the directory or hashes cannot establish correct scientific interpretation.

## 10 — Interoperability Vectors and Acceptance

### 10.1 Minimal Integer Vector

Height 2, width 3, elements in row order. First cell 29315, mode 3. Subsequent prediction residuals are 1, 2, 1, 0, 0; after ZigZag they are 2, 4, 2, 0, 0. The complete integer block is 10 bytes, excluding the outer tag.

```
input     29315 29316 29318
          29316 29317 29319
encoded   03 83 72 00 00 CE 2E FC 00 00
```

### 10.2 Complete Files

Take vectors/compact.aer as an example. The first 32 header bytes are shown below. O=636, C=1,137, U=1,615, J=936. After directory decompression, the remaining 675 bytes form nine records. Tags in order are R, Z, S, I, A, T, P, D, M. The first block has E=17, D=16, file offset 64, and contains four little-endian int32 time indices.

```
41 45 52 4e 43 0d 0a 1a 03 00 00 00 7c 02 00 00
00 00 00 00 71 04 00 00 00 00 00 00 4f 06 00 00
```

The table gives file lengths and the first 16 hexadecimal characters of SHA-256 over decoded bytes concatenated in directory order. Full digests A, B and C follow. Digests of the files themselves are in SHA256SUMS.

| Sample | Bytes | Decoded digest prefix | Acceptance criterion |
|---|---:|---|---|
| compact.aer | 1,773 | A · 0c77a9ecb696d15c | Compare all variables and attributes against source.nc |
| bytewise.aer | 3,548 | B · 01ac5cde1259e72e | Reconstruct every byte of source.nc |
| layers.aer | 4,159 | C · a8a65af8fffb4ab0 | Distances in order: 0, 1, 2, 1, 2, 1 |
| joint.aer | 6,981 | C · a8a65af8fffb4ab0 | Modes 11, 13, 14, 13, 14, 13 |

```
A  0c77a9ecb696d15c1e57c582e4a18e5daa249ae9a757fc5d4aac6f59fd26d830
B  01ac5cde1259e72eb0b86ae412d03821132e80f9b6c07014600e4db866b7eb83
C  a8a65af8fffb4ab0a30940ba10a96e9e0413c20fa272f24b6115789d4eeef0eb
```

tiles.json provides input bitstreams and output little-endian words for modes 0–14 individually. parent_hex is the mapped p. The three files bad-block, bad-index and bad-parent MUST be rejected for payload digest, directory digest and cross-boundary reference failures, respectively. bad-parent has a valid directory digest.

## Appendix A — Pressure-Level Sample Benchmarks

### A.1 Input and Verification Scope

The ERA5 pressure-level file covers July 28, 2023 at 00:00 through July 29 at 23:00 UTC, one frame per hour. Latitude decreases from 47°N to 15.25°N and longitude increases from 100°E to 131.75°E. Each frame contains eight levels: 1000, 925, 850, 700, 500, 300, 200 and 100 hPa. Five meteorological variables z, q, t, u and v contain 31,457,280 binary32 values in total. Each 128 × 128 plane occupies exactly one block. Six additional variables are coordinates, scalars or identifiers.

| Compact setting | Complete bytes | Savings vs. NC | Initial packing seconds |
|---|---:|---:|---:|
| Original NetCDF-4 | 59,145,361 | — | — |
| Revision 2 reconstructed baseline | 35,016,425 | 40.80% | 55.622 |
| Revision 3 without references | 28,730,112 | 51.42% | 91.221 |
| Revision 3 fast search | 26,826,351 | 54.64% | 98.878 |
| Revision 3 full search | 26,801,640 | 54.69% | 240.533 |

Full search uses a 64-byte header, 26,665,960 bytes of payload and a 135,616-byte compressed directory. It uses 8,214,785 fewer bytes than the baseline, or 23.46%. Total archive bits divided by meteorological value count yields 6.816 bits/value, including coordinate and directory overhead. Fast search uses 24,711 additional bytes, approximately 0.092%. These figures come from a two-day continuous sample of one region.

### A.2 Component Experiments

| Same input, cumulative improvements by row | File bytes | Reduction from previous row |
|---|---:|---:|
| Revision 2 reconstructed baseline | 35,016,425 | — |
| Improved step-size detection, revision 3 directory | 31,427,533 | 3,588,892 |
| Add modes 11 and 12, retain independent blocks | 28,730,112 | 2,697,421 |
| Enable adjacent pressure levels and joint prediction | 28,144,819 | 585,293 |
| Also enable previous time step at same level | 26,801,640 | 1,343,179 |

For q payloads alone, the first step reduces size by 3,592,279 bytes while the directory grows by 3,387 bytes. Another experiment fixes both reference types as enabled but disables joint prediction, yielding 26,875,802 bytes. Enabling modes 13 and 14 saves another 74,162 bytes. This comparison overlaps with the table and should not be added to it.

## Appendix B — Read Costs and Other Samples

### B.1 Prediction Sources

The table covers 1,920 meteorological blocks. The encoder selects the shortest candidate for each block. Previously selected parent depths affect later available references; results are not guaranteed globally optimal.

| Variable | Independent | Adjacent level | Previous time step | Payload bytes |
|---|---:|---:|---:|---:|
| z · Geopotential | 44 | 21 | 319 | 3,338,066 |
| q · Specific humidity | 48 | 60 | 276 | 7,496,686 |
| t · Air temperature | 136 | 3 | 245 | 4,837,853 |
| u · Zonal wind | 118 | 3 | 263 | 5,426,258 |
| v · Meridional wind | 114 | 2 | 268 | 5,566,691 |
| Total | 460 | 89 | 1,371 | 26,665,554 |

For one uncached read per plane, dependency depths imply an average of 3.974 decoded blocks and a maximum of 8. The test shuffles all planes using seed 30 and samples one 31 × 41 region per plane, totaling 1,920 reads, all matching unscaled source NC bytes. A separate xarray selection at 500 hPa for all 48 time steps of five variables passes for all 240 planes.

The native core path and the scalar tool depending only on Python and Zstandard produce identical SHA-256 over concatenated canonical bytes for all 1,926 blocks. This digest excludes directory and attributes; the model is compared separately.

```
2d5c0f5a3e2fbd8d142d6b6aa6ba307b419c0cfe37309d23a0b7b2514e534486
```

### B.2 Additional Samples and Limitations

| File collection | Original bytes | Revision 2 reconstructed | Revision 3 full |
|---|---:|---:|---:|
| ERA5 single levels, two NC files | 20,447,501 | 11,440,398 | 11,335,371 |
| GOES-19 C13, twelve NC files | 4,019,600 | 2,378,806 | 2,362,539 |

All files are encoded independently. The single-level accumulated field grows from 1,572,138 to 1,572,391 bytes. Pressure-level gains cannot be extrapolated to precipitation or satellite fields. Revision 2 was reconstructed from the specification and related source code. Pressure-level totals match existing records, while single-level totals exceed the old document by 10 bytes. The original encoder build artifacts were unavailable, so the two outputs cannot be regarded as byte-identical.

## Appendix C — Implementation and Reproduction

### C.1 Encoder Choices

For each candidate step size 2ᵉ, first estimate integer grid indices from the minimum value. If reconstruction using the minimum as base fails, compute midpoints between each Float32 value and its preceding and following representable values, subtract the cell's integer offset, then intersect all base intervals. Try midpoints and endpoints and compare reconstructed results bitwise. This handles parity differences at rounding boundaries and signed zeros. All 289 specific-humidity blocks that fell back to byte planes under the old algorithm are successfully reconstructed in the sample.

The encoder fits neighborhood differences using regularized least squares and quantizes coefficients to int16. The decoder uses only transmitted coefficients. Modes 11–14 share one integer accumulation loop. Compiled with GCC 14.2, x86-64, -Os and AER_DECODE_ONLY, the integer decoder object file's .text is 2,625 bytes. This excludes directory handling, runtime libraries, working memory and Python.

### C.2 Minimal Verification

Install NumPy and zstandard in the release package root. The first two commands verify archives; the third requires system NetCDF-C. Full tests also require a C99 compiler. xarray, cftime and SciPy are used for optional interface tests.

```sh
python aer-nc.pyz verify vectors/joint.aer
python tools/standalone.py vectors/joint.aer
python aer-nc.pyz verify vectors/joint.aer --against vectors/layers.nc
make check
```

The initial Linux x86-64 run uses Python 3.12.16, NumPy 2.3.5, zstandard 0.25.0 and NetCDF-C 4.9.3. BLAS is limited to one thread. Initial timings include source digest, encoding, writing and rereading. Different experiment processes overlap on the same machine. After optimizing matrix memory allocation, retests take 217.008 and 76.511 seconds for full and fast paths respectively, each byte-identical to its initial output. Timings do not represent cross-platform performance. See REPRODUCE.md and the bench directory for detailed commands, input hashes and environment.

### C.3 Choosing an Archive Mode

```sh
python -m aer_nc pack source.nc data.aer --mode compact
python -m aer_nc pack source.nc original.aer --mode bytewise
```

`--mode` and Python `pack(mode=...)` also accept the Chinese names “体积模式” (Compact) and “精确模式” (Bytewise). `Reader.mode` and the profile in `info --json` return the new English names. Use `Reader.doc` or `info --wire-json` to inspect raw directory fields.

### C.4 Original File Recovery

Bytewise mode produces a 59,060,957-byte archive whose unpacked SHA-256 matches the original. An experimental tool additionally provides an 11,165-byte reconstruction sidecar. Together with the Compact archive, it totals 26,812,805 bytes, reproducing all 80 HDF5 compressed chunks in the test environment and passing original SHA-256 verification.

> This extension requires compatible DEFLATE output and applies only to trusted files. If compressed streams differ, the tool SHOULD stop and retain the Compact archive. For long-term byte-for-byte preservation, use Bytewise mode or retain the original separately.

## Appendix D — Design Rationale and References

### D.1 Related Work

Fabrice Bellard's [NNCP](https://bellard.org/nncp/) evaluates prediction models, compressed size and computational cost together. [BPG](https://bellard.org/bpg/) demonstrates how decoder size can be included among a format's engineering goals. This project follows that evaluation approach, placing expensive fitting on the encoder side and measuring the separately compiled integer core. This format does not invoke these projects' models or bitstreams.

[FLAC · RFC 9639](https://www.rfc-editor.org/rfc/rfc9639.html) is a reference for prediction coefficients and reversible residual design. AER-NC applies these ideas to two-dimensional causal neighborhoods and reconstructed parent planes. [Zarr v3](https://zarr-specs.readthedocs.io/en/latest/v3/core/) separates array chunking from codecs, providing a reference for logical coordinate addressing. AER-NC uses a single-file trailing directory with explicit limits on inter-block references.

The [Unidata NetCDF data model](https://docs.unidata.ucar.edu/netcdf-c/current/netcdf_data_model.html), [CF 1.12](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.12/cf-conventions.html) and [xarray backend interface](https://docs.xarray.dev/en/stable/internals/how-to-add-new-backend.html) are used respectively to define the source model, understand attribute semantics and provide an optional analysis entry point. Native NetCDF-C applications must first export an NC file.

### D.2 Fundamental Definitions and Data

- [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) defines JSON and [RFC 4648](https://www.rfc-editor.org/rfc/rfc4648) defines Base64. Sections 02–03 restrict the legal subsets for this format.
- [RFC 8878](https://www.rfc-editor.org/rfc/rfc8878) defines Zstandard, [FIPS 180-4](https://doi.org/10.6028/NIST.FIPS.180-4) defines SHA-256, and [IEEE 754-2019](https://doi.org/10.1109/IEEESTD.2019.8766229) defines floating-point arithmetic.
- ERA5 [pressure-level](https://doi.org/10.24381/cds.bd0915c6) and [single-level](https://doi.org/10.24381/cds.adbb2d47) data come from the Copernicus Climate Data Store. Satellite samples are [NOAA GOES-19](https://registry.opendata.aws/noaa-goes/) ABI L2 CMIPM. The public toolkit provides only synthetic vectors and benchmark records.

### D.3 Suggested Citation

*AER-NC 3.0 — Lossless Scientific Array Archives: Binary Format Specification*, 2026-12-15, file revision 3, reference tool 3.0.1. When citing experiments, also report archive mode, input digest, tool version and tiling parameters. This project does not claim recognition by a standards organization or external peer review.
