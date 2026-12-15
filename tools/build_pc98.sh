#!/bin/sh
# Build the Traditional Chinese game disks of San1 and San2 from the Steam exes, as FD resources for the
# DLL to serve (tools/pc98_fd.py), plus the font tables the NP2kai previews use.
#   tools/build_pc98.sh OUTDIR      -> OUTDIR/san1/FD.bin, OUTDIR/san2/FD.bin, OUTDIR/*.hdm, OUTDIR/font_tc*.bmp
# Reads original/San1/San1.exe and original/San2/San2.exe; writes nothing else but the code tables in
# tools/data (rewritten as they are). Needs nasm (San2's name entry, tools/san2_zhuyin.py).
set -e
cd "$(dirname "$0")/.."
O=$1; T=$O/tmp
PY=.venv/bin/python
mkdir -p "$T" "$O/san1" "$O/san2"

$PY tools/pc98_fd.py unpack original/San1/San1.exe "$T/s1"
$PY tools/pc98_text.py san1 apply "$T/s1/disk0.raw" tools/data/san1_tc.tsv "$T/s1a_t.img"
$PY tools/pc98_names.py san1 apply "$T/s1a_t.img" "$T/s1/disk1.raw" tools/data/san1_names.tsv "$T/s1a_n.img" "$O/s1b_tc.hdm"
$PY tools/pc98_kanjif.py apply "$T/s1a_n.img" tools/data/san1_kanjif.tsv tools/data/san1_names.tsv "$T/s1a_k.img"
$PY tools/pc98_strdat.py apply "$T/s1a_k.img" tools/data/san1_string_tc.tsv "$T/s1a_s.img"
$PY tools/san1_pictures.py apply "$T/s1a_s.img" "$O/s1a_tc.hdm"
$PY tools/pc98_fd.py pack original/San1/San1.exe "$O/san1/FD.bin" "$O/s1a_tc.hdm" "$O/s1b_tc.hdm"
$PY tools/pc98_font.py "$O/font_tc.bmp" tools/data/san1_codes.tsv

$PY tools/pc98_fd.py unpack original/San2/San2.exe "$T/s2"
$PY tools/pc98_text.py san2 apply "$T/s2/disk0.raw" tools/data/san2_tc.tsv "$T/s2a_t.img"
$PY tools/pc98_names.py san2 apply "$T/s2a_t.img" "$T/s2/disk1.raw" tools/data/san2_names.tsv "$T/s2a_n.img" "$T/s2b_n.img"
$PY tools/san2_opening.py apply "$T/s2a_n.img" "$T/s2b_n.img" "$T/s2a_o.img" "$O/s2b_tc.hdm"
$PY tools/san2_zhuyin.py apply "$T/s2a_o.img" "$O/s2a_tc.hdm"
$PY tools/pc98_fd.py pack original/San2/San2.exe "$O/san2/FD.bin" "$O/s2a_tc.hdm" "$O/s2b_tc.hdm"
$PY tools/pc98_font.py "$O/font_tc2.bmp" tools/data/san2_codes.tsv tools/data/san2_zhuyin_codes.tsv
rm -rf "$T"
