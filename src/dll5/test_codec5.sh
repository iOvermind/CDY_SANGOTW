#!/bin/sh
# Build codec.c natively and test it the way the San5 DLL uses it, against build/san5cht.tbl from build.sh.
set -e
cd "$(dirname "$0")"
mkdir -p build
cc -std=c99 -O1 -Wall -Wextra -I../dll -o build/test_codec5 test_codec5.c ../dll/codec.c -liconv
./build/test_codec5 build/san5cht.tbl
