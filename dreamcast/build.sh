#!/bin/sh
# Builds the Dreamcast reader and copies it into FAG's assets.
#   1. KallistiOS toolchain: KallistiOS/utils/kos-chain (cp Makefile.dreamcast.cfg Makefile.cfg; make)
#   2. KallistiOS itself:     cp doc/environ.sh.sample environ.sh; . ./environ.sh; make
#   3. mkdcdisc (CDI writer): https://gitlab.com/simulant/mkdcdisc  (meson setup builddir; ninja -C builddir)
set -e
: "${KOS_ENV:=/opt/toolchains/dc/kos/environ.sh}"
. "$KOS_ENV"
cd "$(dirname "$0")/reader"
make clean all
cp fagread.elf ../../assets/dreamcast/fagread.elf
echo "built $(pwd)/fagread.elf"
