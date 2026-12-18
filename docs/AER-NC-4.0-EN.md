# AER-NC 4.0

**Lossless Scientific Array Archives**

Binary Format Specification · English edition

> 2026-12-17　/　Wire revision 4　/　Reference software 5.0.1

### Abstract

AER-NC stores typed arrays and metadata in a single file. Compact mode preserves the bits of NetCDF storage values and supports indexed reads. Bytewise mode restores an arbitrary input file verbatim. The two modes share a fixed header and a verifiable directory.

Revision 4 adds independently compressed index pages, constant blocks, strided copies, storage-word predictors and context-directed residual length coding. Decoders require neither model fitting nor access to a source file.

### Contents

| Implementation task | Sections |
|---|---|
| Reconstruction targets and container | 01, 02, 02A |
| Science model and addressing | 03, 04 |
| Payload and arithmetic decoder | 05, 05A, 06, 07, 07A, 07B, 08, 08A |
| Verification and interoperability | 09, 10 |
| Design references | Appendix A |

## 01 — Conformance and Reconstruction Goals

### 1.1 Version and Scope

This specification defines wire revision 4 of .aer. Sections 01–10 including all lettered sections are normative. MUST and MUST NOT state requirements, MAY denotes an option and SHOULD denotes a recommendation. Check both signature and revision. No previous edition is needed for decoding. The Chinese text governs in case of ambiguity.

### 1.2 Compact and Bytewise Modes

An archive can select only one reconstruction goal. Both prohibit lossy quantization. The mode determines acceptance criteria; the encoding engine determines which candidates are searched. Integer modes 0–14 and 23–30 below describe only intra-block encoding.

| Archive mode | Required reconstruction | Acceptance method |
|---|---|---|
| Compact · 0 | NetCDF data model, group and dimension references, variable types, every bit of unscaled stored values, and typed attributes | Compare data model, attributes and all canonical variable bytes |
| Bytewise · 1 | All source file bytes, including header, padding, compressed streams and internal layout | Verify byte count and SHA-256; compare byte for byte when the original is available |

**Compact** (`compact`, default) partitions data by variable and supports slice reads. It preserves array ordering of groups, dimensions and variables, and dimension identity; indices start at 0. Reconstructed files may differ in layout, filters, byte order and private markers, and their file digest may change. Size savings depend on the input.

**Bytewise** (`bytewise`) archives arbitrary files sequentially, including NetCDF, GRIB and empty files. Variables can be read only after unpacking. This mode SHOULD be selected when the original digest must match or variable types fall outside Section 03.

Complete readers MUST support both archive modes, all tags and integer modes 0–14 and 23–30. Partial implementations MUST declare their scope. Writers MAY use only a subset of legal encodings. Unsupported modes MUST produce an error; implementations MUST NOT discard variables, substitute values or automatically switch modes.

### 1.3 Definition of Reproducibility

For a given archive, conforming readers MUST produce identical canonical bytes. Compact reconstruction MAY disregard attribute enumeration order but MUST preserve types, counts and contents. Bytewise mode MUST pass source digest verification. Two independent encodings may produce different block forms and Zstandard frames. To reproduce release samples byte for byte, use the frozen vectors in Section 10 and record toolchain versions.

> Implementation boundary: Archives can preserve scientific semantics but do not determine CF compliance, infer units or supply missing coordinate reference systems.

## 02 — File Header and Directory

The file consists of a 64-byte fixed header, zero or more consecutive payloads, zero or more compressed index pages and one compressed root directory. Unless explicitly specified otherwise, multibyte numbers are little-endian, offsets start at file byte 0, intervals are half-open, and all lengths are in bytes without alignment padding.

| Offset | Length | Type | Constraint |
|---:|---:|---|---|
| 0 | 8 | bytes | Hexadecimal 41 45 52 4E 43 0D 0A 1A |
| 8 | 2 | uint16 | Revision, MUST be 4 |
| 10 | 2 | uint16 | 0 for Compact, 1 for Bytewise |
| 12 | 8 | uint64 | Root start O, at least 64 |
| 20 | 8 | uint64 | Compressed root length C |
| 28 | 4 | uint32 | Uncompressed root length U |
| 32 | 32 | bytes | Raw SHA-256 digest of the first 32 header bytes concatenated with the compressed root |

O + C MUST equal the file length, which MUST NOT exceed 2⁶³−1. Require 4 < U ≤ 2²⁶ and 0 < C ≤ 2²⁶ + 2²⁰. Verify SHA256(file[0:32] || file[O:O+C]) and decode one Section 05 Zstandard frame to exactly U bytes.

Read a uint32 F. The high bit signals paging. Its lower 31 bits give the length J > 0 of the immediately following UTF-8 JSON object without BOM. N denotes total record count here and in Section 02A.

- High bit 0. The root ends with N Section 04 records. Require U = 4 + J + 75N and 0 ≤ N ≤ 1024. The payload area ends at P = O.
- High bit 1. Read a uint64 N > 0 followed by the Section 02A page table. Small files MAY use paging. Empty archives MUST use inline records.

Check all extents with sufficient precision, preventing truncation and wraparound.

### 2.1 JSON Metadata

The following table lists all fields. Objects MUST NOT contain unknown members or duplicate keys. Field order is arbitrary. Numeric fields use nonnegative decimal integer notation, with maximum 2⁶³−1; booleans MUST NOT be treated as integers. Digests use 64 lowercase hexadecimal characters. Record arrays are not included in JSON. All arrays are interpreted in their given order. Strings contain only Unicode scalar values. Integer syntax is 0 or a nonzero digit followed by zero or more digits, ASCII only.

| Name | Value |
|---|---|
| profile | `"science"` for Compact, `"exact"` for Bytewise. MUST match the fixed header |
| source_size | Source file size in bytes |
| source_sha256 | Source file SHA-256; provenance only in Compact mode |
| tile | 32, 64, 128, 256 or 512. Retained but ignored in Bytewise mode |
| schema | Required only in Compact mode; prohibited in Bytewise mode. See Section 03 |

> Compatibility: These two strings are fixed directory values for revisions 1–4. CLI and Python interfaces use `compact` and `bytewise`. Display names MUST NOT be written into the directory or directly substituted for strings in old files.

## 02A — Paged Index

Page capacity is 1,024 records. L = ceil(N / 1024) and U = 12 + J + 60L. Descriptor k begins at byte 12 + J + 60k of the uncompressed root, with zero-based k. No padding is present.

| Offset | Type | Meaning |
|---:|---|---|
| 0 | uint64 | A, absolute offset of the first payload of this page |
| 8 | uint64 | B, absolute offset of the compressed index page |
| 16 | uint32 | Ck, compressed index page length |
| 20 | uint64 | Vk, sum of D over the records on this page |
| 28 | bytes[32] | SHA-256 of the compressed index page |

Page k holds m = min(1024, N − 1024k) records. Require 0 < Ck ≤ 75m + 1024. Verify the compressed page digest before decoding one Section 05 frame to exactly 75m bytes. It contains only Section 04 records, starting at global record 1024k.

P is the first B. Require 64 < P < O. The first A equals 64. Subsequent A values increase strictly and all A values are below P. Pages in order cover [P,O) exactly without gaps or overlaps. Sum E over each page and check against the difference between its A and the next A, substituting P for the next A on the last page. Validate Vk per page. For Bytewise the sum of Vk MUST equal source_size.

### Random access

For record i, find page floor(i/1024), then read its record at decoded page offset 75×(i mod 1024). Add the sum of E for earlier records within that page to A to obtain the file offset. References MAY cross pages, always using global record numbers.

The 64 MiB root bounds the capacity to 1024 × floor((2²⁶ − 12 − J)/60) records for a given J in paged form, subject also to payload and file size limits.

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

Each record is exactly 75 bytes. Inline record i begins at 4 + J + 75i within the decompressed root, starting at i=0. Digests are raw binary. Offsets below are relative to the record.

| Offset | Field | Content |
|---:|---|---|
| 0 | uint32 E | Encoded length including one tag byte, 1 ≤ E ≤ D + 1 |
| 4 | uint32 D | Decoded length, 1 to 2²⁶ bytes |
| 8 | uint8 | ASCII tag from Section 05, MUST match first payload byte |
| 9 | bytes[32] | SHA-256 of canonical decoded bytes |
| 41 | bytes[32] | SHA-256 of complete encoded bytes including tag |
| 73 | uint16 Δ | Reference distance in records; 0 for independent blocks |

Block i begins at file offset 64 plus the sum of E for the preceding i records. The sum of all E MUST equal P−64. With no blocks, P=O=64. Bytewise mode partitions in file order, with D ≤ 4 MiB per block and only R and Z permitted. The sum of D equals source_size. Empty files have zero blocks. Compact block shapes are determined by schema.

### 4.2 Computing Block Indices from Logical Coordinates

Concatenate variables in vars order. Scalars occupy one block. Variables with any zero-length axis have no blocks. One-dimensional variables use blocks of 65,536 elements. For rank two or higher, tile the last two axes with side length tile, clipping edges without padding. Tile rows are outermost, columns innermost. Within each tile, enumerate all leading dimensions in C order, taking one position along each leading axis at a time.

Let F be the first record index of the variable, L the product of leading dimension lengths, and j the leading coordinates flattened in C order. For rank two, L=1 and j=0. Let W be the last-axis length, B the tile side length, and y, x the coordinates. The record index is

```
columns = ceil(W / B)
record  = F + (floor(y / B) * columns + floor(x / B)) * L + j
```

### 4.3 Reference Constraints

T, D, X and K require 1 ≤ Δ ≤ 256 and i ≥ Δ. Parent i−Δ MUST belong to the same variable and spatial tile. Subtract the parent leading coordinates from the current ones. Exactly one difference MUST be positive and all others zero. For T, D and X that positive difference MUST be 1. K MAY skip steps. Wrapping across axes is prohibited. Every other tag requires Δ=0.

Independent blocks have depth 0. A reference adds 1 to parent depth. Maximum depth is 7. Validate the complete dependency chain for every accessed block, including cache hits. Random reads MAY defer checks of unrelated pages. Full verification MUST visit every page and block. References use indices independently of names or coordinate spacing.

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
| F | Fixed-width numeric | Repeat one atomic word N times |
| K | Fixed-width numeric fields | Empty body, copy all parent bytes |
| B / X | Fixed-width numeric fields | Submode byte and Section 05A data |
| M | Floating-point fields | Bitmap bypass and inner payload, see Section 06 |

A field requires rank at least two, with each leading dimension having length one within a block. S is not used for NC_CHAR or NC_STRING. For I, the reference writer sign-extends narrow signed integers to 32 bits and zero-extends unsigned integers.

### 5.1 Byte Planes

For little-endian byte b of element i, the plane offset is b×N+i. S has Zstandard content length w×N. The width byte r for P and D MUST be 2 or 4, with content length r×N. Interleave by the same rule, interpret as unsigned little-endian words z, and zero-extend to 32 bits.

### 5.2 Spatial Inverse Transform for P and D

First map z to residual d using `(z >> 1) XOR −(z AND 1)`. Perform prefix sums from left to right along each row and from top to bottom along each column, treating values outside boundaries as zero. Execute each direction once, modulo 2³² at every step, and interpret the result as int32. This is equivalent to reversing two-dimensional differencing. The first cell's difference equals its V. Section 06 defines subsequent steps.

### 5.3 Addressing Example

For leading coordinates [time step, pressure level] with eight levels per time step, current coordinate [3,4] has within-tile index 28. Δ=1 points to [3,3], and Δ=8 to [2,4]. Applying Δ=1 to [3,0] points to [2,7] and is therefore illegal. T, D and X require a single step on one axis.

## 05A — Storage-Word Prediction

F, K, B and X are restricted to types 1 and 3 through 11. F permits any rank and E=1+w. K requires E=1. K and X require rank at least 3. B requires rank at least 2. Here w is atomic width in bytes, N is element count and D=Nw. Interpret every atom including signed zeros, infinities and NaNs as a little-endian unsigned word of w bytes. Keep only the low 8w bits of operations.

### Submode 0

After B or X read a zero byte and one Zstandard frame yielding exactly D bytes. Interleave w planes per Section 5.1 to obtain z. Recover the residual word d and reconstruct in row-major order.

```
d = (z >> 1) XOR (0 - (z AND 1))
B: word[y,x] = d + (word[y,x-1] if x > 0 else 0)
X: word[y,x] = d + parent_word[y,x]
```

The B left boundary resets at each row. To encode, take the corresponding difference d and use logical right shift in the mapping below.

```
z = (d << 1) XOR (0 - (d >> (8*w-1)))
```

### Submode 1

Read byte 1 and one Section 07 integer block. Require w ≤ 4. Let V be the low 8w bits of each decoded word. B outputs V directly, with no further prefix sum. X adds V to the parent word. Neither supplies a reference plane to the integer core. Modes 13, 14, 29 and 30 are forbidden here.

Reject other submodes. Both submodes prohibit floating-point differencing and merging distinct bit patterns on the basis of numeric equality.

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

Integer blocks are invoked by I, A, T, inner A or submode 1 of B and X. Height H and width W come from actual tile dimensions. Each output word is 32 bits, N=H×W. The mode number is the first byte of the integer block, distinct from the outer ASCII tag. Total integer block length does not exceed 1+4N.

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

Modes 23–30 use base mode equal to mode minus 16. Interpret predictors, boundaries, coefficients and neighbor states using the base mode. Section 08A replaces the prefix and probability rules. Modes 29 and 30 require T. Reject every unlisted mode.

Modes 2–5 and 7–14 first read one little-endian uint32 as the original first-cell word. Modes 9 and 10 then read eight little-endian int16 coefficients. Modes 11–14 read the number of little-endian int16 coefficients specified in the table. Other modes read no coefficients. For these predictive modes, remaining bytes form the arithmetic stream in Section 08, at least four bytes long. Starting at the second cell in row-major order, L, U and C are the left, upper and upper-left neighbors interpreted as signed int32. Modes 2–4 use left on the first row and upper on the first column. Modes 7 and 8 follow the same boundary rules. Compute and clip using sufficiently wide signed intermediates before reducing modulo 2³². Mode 5 always uses zero.

### 7.2 Residual Mapping and Bit Length

Let X be the original word and P the prediction. The writer computes d=(X−P) mod 2³². Apply the following mapping to uint32 d, retaining the low 32 bits of shift and XOR results.

```
z = (d << 1) XOR (0 - (d >> 31))
d = (z >> 1) XOR (0 - (z AND 1))
X = (P + d) mod 2^32
```

Let k be the number of significant bits of z: k=0 for z=0, otherwise k=floor(log₂z)+1. For base modes encode k ones, followed by a zero only if k<32. For k>0, omit the leading significant bit, which is always one, and transmit the remaining k−1 bits from high to low. These are decisions supplied to the arithmetic coder, not directly concatenated bytes.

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

Modes 11 and 13 use r=3; modes 12 and 14 use r=4. Let V be decoded signed words of the current integer block: for I and submode 1 of B and X, words before low-bit extraction; for A, Q; for T, values before adding p back. p is the parent prediction mapped to the current scale according to Section 06. The algorithm uses local tile coordinates and MUST NOT read adjacent tiles.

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

## 08A — Context-Directed Prefix

Integer modes 23–30 map to base modes 7–14. Keep the original word, prediction residual, context c and neighbor state update of the base mode. Replace the unary prefix of Section 7.2 and probability initialization and updates of Sections 7A.3 and 8.2. Initialize both tables to 2048.

### 8A.1 Decisions

test(j) performs one Section 08 arithmetic decision using table entry [c,j]. The encoder supplies the bit for true length > j. The decoder obtains the decision bit. Evaluate Boolean operators with short circuiting. Each reached test executes exactly once. Both c and k range from 0 to 32. Threshold j ranges from 0 to 31.

```
if c > 0 and test(c-1) == 0:
    k = c-1
    while k > 0 and test(k-1) == 0:
        k = k-1
else:
    k = c
    while k < 32 and test(k) == 1:
        k = k+1
```

The encoder answers tests with the true bit length, using k above as a search cursor. At c=0 start upward at threshold 0. At c=32 first test threshold 31. A one then establishes the length. Omit the leading significant bit and send the suffix per Section 8.1.

### 8A.2 Adaptation

Update each visited adaptive entry with its old f and the decision bit. Fixed suffix bits remain unadapted. Interval calculation, normalization and termination follow Section 08.

```
if bit == 0: f = f + ((4158 - f) >> 6)
if bit == 1: f = f - ((f + 62) >> 6)
```

For c=7 and k=5, thresholds 6, 5 and 4 give decisions 0, 0 and 1. Four suffix bits follow.

## 09 — Validation and Evolution

### 9.1 Full verification

1. Check signature, revision, file size, header, root extent and digest. Decode with enforced limits. Parse JSON and page descriptors strictly.
2. Check profile and model. For Compact compute the Section 04 record count and require equality with the directory. For Bytewise check the total decoded length.
3. Check page bounds, digests and records. Verify block types, lengths, coverage, parent coordinates and depth. Never follow an unchecked reference.
4. Check payload tag and encoded digest before decoding. Check decoded length and digest. Fixed-width blocks MUST hold the declared elements exactly. String blocks MUST consume all bytes. For Bytewise also check the complete source digest.
5. When comparing an external NetCDF dataset, verify model, variables, dimension identities, typed attributes and all canonical bytes. Attribute enumeration order may differ. The Compact source digest serves as provenance.

### 9.2 Failure behavior

Report unknown revisions, tags or modes, missing parents, invalid extents, duplicate keys, digest errors, trailing bytes and unsupported types. Report any implementation resource limit explicitly. Successful partial access covers only the parts checked. A metadata query cannot certify the whole file. Integrity checks do not authenticate the producer.

### 9.3 Compatibility

Older readers should reject revision 4. Changing the revision field alone is not a migration. Changes to the meaning of existing streams require a new revision. The reference software verifies and reindexes compatible revisions 1–3. Revision 4 has no external reconstruction file.

## 10 — Interoperability Vectors and Acceptance

### 10.1 Minimal Integer Vector

Height 2, width 3, elements in row order. First cell 29315, mode 3. Subsequent prediction residuals are 1, 2, 1, 0, 0; after ZigZag they are 2, 4, 2, 0, 0. The complete integer block is 10 bytes, excluding the outer tag.

```
input     29315 29316 29318
          29316 29317 29319
encoded   03 83 72 00 00 CE 2E FC 00 00
```

### 10.2 Complete files

The table lists the first 16 hexadecimal digits of the SHA-256 of decoded bytes concatenated in record order. Full digests and headers are in vectors/expected.json.

| File | Bytes | Blocks | Decoded digest prefix |
|---|---:|---:|---|
| compact.aer | 1,773 | 9 | 0c77a9ecb696d15c |
| bytewise.aer | 3,548 | 1 | 01ac5cde1259e72e |
| joint.aer | 6,981 | 6 | a8a65af8fffb4ab0 |
| paged.aer | 6,263 | 1,028 | ad19988afb6dc2ef |

The first 32 bytes of compact.aer follow. O=636, C=1137, U=1615, J=936. Tags in order are R, Z, S, I, A, T, P, D and M.

```
41 45 52 4e 43 0d 0a 1a 04 00 00 00 7c 02 00 00
00 00 00 00 71 04 00 00 00 00 00 00 4f 06 00 00
```

For paged.aer, P=5340, O=5867, C=396, U=493 and J=361. The page tuples (A,B,Ck,Vk) are (64,5340,422,1048576) and (5336,5762,105,4096). Record 1027 is K with Δ=4 at offset 5339. Its parent is record 1023 on the preceding page.

### 10.3 Acceptance

legacy/vectors/tiles.json and vectors/pivot.json cover modes 0–14 and 23–30 respectively. They contain streams, shapes and expected little-endian words. parent_hex gives mapped p. The second page of vectors/bad-page.aer is damaged. Access to that page and full verification MUST fail. Its first block is independently readable. Compact and bytewise fixtures use legacy/vectors/source.nc. Joint and paged use legacy/vectors/layers.nc and vectors/paged.nc respectively.

## Appendix A — Design references

Bellard’s [NNCP](https://bellard.org/nncp/) reports program size alongside compressed size. [BPG](https://bellard.org/bpg/) highlights the cost of a compact decoder. [FLAC](https://www.rfc-editor.org/rfc/rfc9639.html) and [Zarr v3 indexed sharding](https://zarr-specs.readthedocs.io/en/latest/v3/codecs/sharding-indexed/) inform the separation of prediction from residual coding and fine-grained access from physical grouping. AER-NC is an independent format.

The scientific mapping follows the [NetCDF model](https://docs.unidata.ucar.edu/netcdf-c/current/netcdf_data_model.html). [CF conventions](https://cfconventions.org/Data/cf-conventions/cf-conventions-1.12/cf-conventions.html) guide downstream interpretation. The base definitions are [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259), [RFC 4648](https://www.rfc-editor.org/rfc/rfc4648), [RFC 8878](https://www.rfc-editor.org/rfc/rfc8878), [FIPS 180-4](https://doi.org/10.6028/NIST.FIPS.180-4) and [IEEE 754-2019](https://doi.org/10.1109/IEEESTD.2019.8766229).

Suggested citation — AER-NC, Lossless Scientific Array Archives, Binary Format Specification, wire revision 4, reference software 5.0.1, 2026-12-17. Project specification without external certification or peer review.

### A.4 Non-normative encoder choices in 5.0.1

Software 5.0.1 writes revision 4. Balanced uses the fast candidate set and a deterministic two-dimensional subsample for wide fitting. All residuals are encoded and the reconstruction is checked. Fast and balanced may run an additional sampled search in C. Let B denote the best payload length in bytes and N the number of atoms in the tile. The default policy runs this search if the best mode number is at most 10 or 20 × B > 7 × (1 + 4 × N). It keeps the shorter actual encoding. Ablations can set AER_EXTRA_SEARCH to on, off or gated. Decoders only interpret the selected mode.

The benchmark uses a custom aer_nc_schema JSON mapping for typed metadata in Zarr. Both implementations read the same derived NetCDF for fixed-width comparisons. The manifest records the original and derived digests separately. This experimental mapping is outside the archive syntax. See RESULTS.md.
