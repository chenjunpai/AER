#ifndef AER_TILE_V4
#define AER_TILE_V4
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* One caller-owned C-order tile, 1..512 per axis, nonoverlapping buffers.
 * dst has w*h words. out & scratch each have at least cap >= 1+4*w*h bytes.
 * Return 0 on error, else 1 for decode or the encoded length for encode.
 * The integer-tile interface does not handle the container or checksums. */
int aer_revision(void);
int aer_decode(const uint8_t *, size_t, unsigned, unsigned, uint32_t *,
               const uint32_t *);
/* param: 0/8/23/39/47/63 LE int16s per mode. For modes 13,14,29,30 ref has w*h words.
 */
size_t aer_try(const uint32_t *, unsigned, unsigned, uint8_t *, size_t, int,
               const uint8_t *, const uint32_t *);
size_t aer_encode(const uint32_t *, unsigned, unsigned, uint8_t *, uint8_t *,
                  size_t);
size_t aer_fast(const uint32_t *, unsigned, unsigned, uint8_t *, uint8_t *,
                size_t);
#ifdef __cplusplus
}
#endif
#endif
