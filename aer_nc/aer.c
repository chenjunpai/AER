/* AER-NC 4.0. C99 integer tile codec. See aer.h for buffer sizes. */
#include "aer.h"
#include <limits.h>
#include <stddef.h>
#include <string.h>
enum { RAW, CONST, LEFT, PLANE, MED, ZERO, SHORT_RAW, MAX_W = 512 };
typedef struct {
  uint32_t lo, hi, code;
  size_t pos, cap;
  uint8_t *out;
  const uint8_t *in;
  uint16_t stop[33][32], high[33][3];
  uint8_t above[MAX_W];
  unsigned pivot;
} State;
static uint32_t get32(const uint8_t *p) {
  return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 |
         (uint32_t)p[3] << 24;
}
static void put32(uint8_t *p, uint32_t u) {
  for (unsigned j = 0; j < 4; j++)
    p[j] = (uint8_t)(u >> (8 * j));
}
static int valid(unsigned w, unsigned h) {
  return w && h && w <= MAX_W && h <= MAX_W;
}
static inline unsigned bit(State *s, uint16_t *p, unsigned b) {
  unsigned f = p && *p ? *p : 2048;
  uint32_t mid = s->lo + (uint32_t)(((uint64_t)(s->hi - s->lo) * f) >> 12);
  if (s->in)
    b = s->code > mid;
  if (b)
    s->lo = mid + 1;
  else
    s->hi = mid;
  if (p) {
    if (s->pivot)
      *p = (uint16_t)(b ? f - ((f + 62) >> 6) : f + ((4158 - f) >> 6));
    else
      *p = (uint16_t)(b ? f - (f >> 5) : f + ((4096 - f) >> 5));
  }
  while ((s->lo >> 24) == (s->hi >> 24)) {
    if (s->pos >= s->cap) {
      s->pos = s->cap + 1;
      break;
    }
    if (s->in)
      s->code = (s->code << 8) | s->in[s->pos];
    else
      s->out[s->pos] = (uint8_t)(s->lo >> 24);
    s->pos++;
    s->lo <<= 8;
    s->hi = (s->hi << 8) | 255u;
  }
  return b;
}
static unsigned width32(uint32_t u) {
#if defined(__GNUC__) && UINT_MAX == 0xffffffffu
  return u ? 32u - (unsigned)__builtin_clz(u) : 0;
#else
  unsigned k = 0;
  while (u) {
    k++;
    u >>= 1;
  }
  return k;
#endif
}
static int64_t signed32(uint32_t u) {
  return (int64_t)(u ^ UINT32_C(0x80000000)) - INT64_C(2147483648);
}
static uint32_t predict(const uint32_t *p, unsigned x, unsigned y, int w,
                        int mode) {
  if (mode == ZERO)
    return 0;
  if (!x)
    return p[-w];
  if (!y || mode == LEFT)
    return p[-1];
  int64_t a = signed32(p[-1]), b = signed32(p[-w]), c = signed32(p[-w - 1]);
  int64_t v = a + b - c;
  if (mode == MED) {
    if (c >= (a > b ? a : b))
      v = a < b ? a : b;
    if (c <= (a < b ? a : b))
      v = a > b ? a : b;
  }
  return (uint32_t)v;
}

/* 8 causal taps, Q10 coefficients, signed symmetric rounding. */
static uint32_t lpc(const uint32_t *p, int w, const int *c) {
  int ix[8] = {-1, -2, -w - 1, -w, -w + 1, -2 * w - 1, -2 * w, -2 * w + 1};
  int64_t y = 0;
  for (int j = 0; j < 8; j++)
    y += signed32(p[ix[j]]) * c[j];
  return (uint32_t)(y < 0 ? -((-y + 512) >> 10) : (y + 512) >> 10);
}
/* Modes 11/12 fit a field of innovations. 13/14 also use the
   already known reference plane, centred on the predicted site. */
static int count(int mode) {
  return mode < 9     ? 0
         : mode <= 10 ? 8
         : mode == 11 ? 23
         : mode == 12 ? 39
         : mode == 13 ? 47
                      : 63;
}
static uint32_t wide(const uint32_t *p, const uint32_t *r, int w, int radius,
                     const int *c) {
  int64_t base = signed32(p[-1]), sum = 0;
  for (int j = 2; j <= radius; j++)
    sum += (signed32(p[-j]) - base) * (*c++);
  for (int k = 1; k <= radius; k++)
    for (int j = -radius; j <= radius; j++)
      sum += (signed32(p[j - k * w]) - base) * (*c++);
  if (r) {
    for (int k = -2; k <= 2; k++)
      for (int j = -2; j <= 2; j++)
        if (k || j)
          sum += (signed32(r[k * w + j]) - signed32(*r)) * (*c++);
  }
  return (uint32_t)(base +
                    (sum < 0 ? -((-sum + 1024) >> 11) : (sum + 1024) >> 11));
}
static size_t run(State *s, const uint32_t *src, uint32_t *dst, unsigned w,
                  unsigned h, int mode, const uint32_t *ref) {
  s->pivot = (unsigned)mode >> 4;
  mode &= 15;
  s->hi = UINT32_MAX;
  s->pos = 5u + 2u * (size_t)count(mode);
  int coeff[64] = {0};
  if (s->cap < s->pos + 4)
    return 0;
  if (mode >= 9) {
    const uint8_t *params = (s->in ? s->in : s->out) + 5;
    for (int j = 0; j < count(mode); j++) {
      int u = params[2 * j] + 256 * params[2 * j + 1];
      coeff[j] = u >= 32768 ? u - 65536 : u;
    }
  }
  if (mode >= 7 && !s->pivot) {
    for (unsigned c = 0; c < 33; c++)
      for (unsigned j = 0; j < 32; j++) {
        int d = (int)c - (int)j;
        s->stop[c][j] = (d > 1    ? (d > 9 ? 4 : 2048 >> d)
                         : d == 1 ? 1200
                         : d == 0 ? 1750
                                  : 2400);
      }
  }
  if (s->cap < 9)
    return 0;
  if (s->in) {
    dst[0] = get32(s->in + 1);
    for (int j = 0; j < 4; j++)
      s->code = (s->code << 8) | s->in[s->pos++];
  } else {
    s->out[0] = (uint8_t)((unsigned)mode + 16u * s->pivot);
    put32(s->out + 1, src[0]);
  }
  for (unsigned y = 0; y < h; y++) {
    unsigned left = 0, diag = 0;
    for (unsigned x = 0; x < w; x++) {
      unsigned i = y * w + x;
      if (!i)
        continue;
      const uint32_t *p = (src ? src : dst) + i;
      unsigned radius = (mode & 1) ? 3 : 4;
      uint32_t pred;
      if (mode >= 11) {
        if (x >= radius && x + radius < w && y >= radius &&
            (mode < 13 || y + 2 < h))
          pred =
              wide(p, mode >= 13 ? ref + i : NULL, (int)w, (int)radius, coeff);
        else if (!y && x >= 2)
          pred = 2 * p[-1] - p[-2];
        else if (!x && y >= 2)
          pred = 2 * p[-(int)w] - p[-2 * (int)w];
        else
          pred = predict(p, x, y, (int)w, PLANE);
      } else
        pred = (mode >= 9 && x >= 2 && x + 1 < w && y >= 2)
                   ? lpc(p, (int)w, coeff)
                   : predict(p, x, y, (int)w,
                             mode == 7   ? PLANE
                             : mode >= 8 ? MED
                                         : mode);
      uint32_t d = src ? src[i] - pred : 0;
      uint32_t z = (d << 1) ^ (0u - (d >> 31));
      unsigned ctx = (!y   ? left
                      : !x ? s->above[x]
                           : (left + s->above[x] + 1) / 2);
      if (mode >= 7 && x && y && x + 1 < w)
        ctx = (2 * left + 2 * s->above[x] + diag + s->above[x + 1] + 3) / 6;
      diag = s->above[x];
      if (mode >= 10)
        ctx = (ctx + 2) / 4;
      unsigned k = 0, n = width32(z);
      /* Pivot prefix tests the context threshold first. The downward
         and upward arms need at most 32 decisions combined per symbol. */
      if (s->pivot && ctx && !bit(s, &s->stop[ctx][ctx-1], n >= ctx)) {
        k = ctx - 1;
        while (k && !bit(s, &s->stop[ctx][k-1], n >= k))
          --k;
      } else {
        k = s->pivot ? ctx : 0;
        while (k < 32 && bit(s, &s->stop[ctx][k], k < n))
          ++k;
      }
      left = s->above[x] = (uint8_t)(mode >= 10 ? 2 * (k + ctx) : k);
      uint32_t u = k ? 1u : 0u;
      for (unsigned j = 1; j < k; j++) {
        unsigned b =
            bit(s, j <= 3 ? &s->high[k][j - 1] : NULL, (z >> (k - 1 - j)) & 1u);
        u = (u << 1) | b;
      }
      if (s->pos > s->cap)
        return 0;
      if (dst)
        dst[i] = pred + ((u >> 1) ^ (0u - (u & 1u)));
    }
  }
  if (s->in)
    return s->pos == s->cap && s->code == s->lo ? s->pos : 0;
  if (s->cap - s->pos < 4)
    return 0;
  for (unsigned j = 0; j < 4; j++)
    s->out[s->pos++] = (uint8_t)(s->lo >> (24 - 8 * j));
  return s->pos;
}
int aer_revision(void) { return 4; }
int aer_decode(const uint8_t *in, size_t len, unsigned w, unsigned h,
               uint32_t *dst, const uint32_t *ref) {
  if (!in || !dst || !valid(w, h) || !len || len > 1u + 4 * w * h)
    return 0;
  unsigned mode = in[0];
  if (mode == SHORT_RAW) {
    if (len != 1u + 2 * w * h)
      return 0;
    for (unsigned i = 0; i < w * h; i++) {
      uint32_t v = in[1 + 2 * i] | ((uint32_t)in[2 + 2 * i] << 8);
      dst[i] = (v ^ 32768u) - 32768u;
    }
    return 1;
  }
  if (mode <= CONST) {
    if (len != (mode == RAW ? 1u + 4 * w * h : 5u))
      return 0;
    for (unsigned i = 0; i < w * h; i++)
      dst[i] = get32(in + 1 + (mode == RAW ? 4 * i : 0));
    return 1;
  }
  if ((mode > 14 && (mode < 23 || mode > 30)) ||
      ((mode & 15) >= 13 && !ref) || len < 9)
    return 0;
  State s = {0};
  s.in = in;
  s.cap = len;
  return run(&s, NULL, dst, w, h, (int)mode, ref) != 0;
}
#ifndef AER_DECODE_ONLY
static size_t compress_tile(const uint32_t *a, unsigned w, unsigned h,
                            uint8_t *out, uint8_t *scratch, size_t cap,
                            int fast) {
  if (!a || !valid(w, h) || !out || !scratch || cap < 1u + 4 * w * h)
    return 0;
  unsigned n = w * h, i = 1;
  while (i < n && a[i] == a[0])
    i++;
  if (i == n) {
    out[0] = CONST;
    put32(out + 1, a[0]);
    return 5;
  }
  for (i = 0; i < n && a[i] + 32768u <= 65535u; i++) {
  }
  int fits16 = i == n;
  size_t bound = 1u + (fits16 ? 2u : 4u) * n, best = bound;
  /* Probe at a prime stride to avoid locking to one column on power-of-two
     grids. Only the encoder pays for this choice. The bitstream remains v1. */
  int first = LEFT, last = ZERO;
  if (fast && n >= 256) {
    unsigned best_score = UINT_MAX;
    for (int mode = LEFT; mode <= ZERO; mode++) {
      unsigned score = 0;
      for (unsigned j = 1; j < n; j += 17) {
        uint32_t d = a[j] - predict(a + j, j % w, j / w, (int)w, mode);
        score += width32((d << 1) ^ (0u - (d >> 31)));
      }
      if (score < best_score) {
        first = last = mode;
        best_score = score;
      }
    }
  }
  for (int mode = first; mode <= last; mode++) {
    State s = {0};
    s.out = scratch;
    s.cap = best - 1;
    size_t count = run(&s, a, NULL, w, h, mode, NULL);
    if (count && count < best) {
      memcpy(out, scratch, count);
      best = count;
    }
  }
  if (best == bound && fits16) {
    out[0] = SHORT_RAW;
    for (i = 0; i < n; i++) {
      out[1 + 2 * i] = (uint8_t)a[i];
      out[2 + 2 * i] = (uint8_t)(a[i] >> 8);
    }
  } else if (best == bound) {
    out[0] = RAW;
    for (i = 0; i < n; i++)
      put32(out + 1 + 4 * i, a[i]);
  }
  return best;
}
size_t aer_encode(const uint32_t *a, unsigned w, unsigned h, uint8_t *out,
                  uint8_t *tmp, size_t cap) {
  return compress_tile(a, w, h, out, tmp, cap, 0);
}
size_t aer_fast(const uint32_t *a, unsigned w, unsigned h, uint8_t *out,
                uint8_t *tmp, size_t cap) {
  return compress_tile(a, w, h, out, tmp, cap, 1);
}

size_t aer_try(const uint32_t *a, unsigned w, unsigned h, uint8_t *out,
               size_t cap, int mode, const uint8_t *param,
               const uint32_t *ref) {
  int base = mode & 15;
  if (!a || !valid(w, h) || !out || mode < 7 || mode > 30 ||
      base < 7 || base > 14 || cap < 9u + 2u * (size_t)count(base) ||
      !param || (base >= 13 && !ref))
    return 0;
  State s = {0};
  s.out = out;
  s.cap = cap;
  if (base >= 9)
    memcpy(out + 5, param, 2u * (size_t)count(base));
  return run(&s, a, NULL, w, h, mode, ref);
}

#endif
