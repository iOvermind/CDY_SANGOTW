#!/bin/sh
# Build codec.c natively and test it, and strokes.h, against what build.sh wrote (build/san6cht.tbl and
# build/stroke_table.h).
set -e
cd "$(dirname "$0")"
mkdir -p build
cc -std=c99 -O1 -Wall -Wextra -Ibuild -o build/test_codec test_codec.c codec.c -liconv
./build/test_codec build/san6cht.tbl
