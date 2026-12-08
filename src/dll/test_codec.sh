#!/bin/sh
# Build codec.c natively and test it against the 字碼表 that build.sh wrote (build/san6cht.tbl).
set -e
cd "$(dirname "$0")"
mkdir -p build
cc -std=c99 -O1 -Wall -Wextra -o build/test_codec test_codec.c codec.c -liconv
./build/test_codec build/san6cht.tbl
