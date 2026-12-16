#!/bin/sh
set -eu
tmpdir=$(mktemp -d ./size-XXXXXX)
trap 'rm -f "$tmpdir/decoder.o"; rmdir "$tmpdir"' EXIT
cc -Os -std=c99 -DAER_DECODE_ONLY -c aer_nc/aer.c -o "$tmpdir/decoder.o"
size -A "$tmpdir/decoder.o"
