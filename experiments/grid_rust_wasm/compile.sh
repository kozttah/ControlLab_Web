#!/bin/sh
set -eu
mkdir -p out
rustc --edition=2021 -O -Cpanic=abort -Cstrip=symbols --crate-type=cdylib --target wasm32-unknown-unknown solver.rs -o out/grid.wasm
rustc --edition=2021 -O -Cpanic=abort --crate-type=cdylib solver.rs -o out/native.so
