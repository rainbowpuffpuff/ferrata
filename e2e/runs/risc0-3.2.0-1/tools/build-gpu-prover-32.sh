#!/usr/bin/env bash
# RISC Zero r0vm 3.2.0 with its CUDA feature, for this PC GPU (RTX 5070 Ti, compute capability 12.0): the recipe of
# gpu-prover/modal_app.py (image, rust 1.89, crates.io release, --locked), built in a container with 8 cores at nice 10.
# Nothing is installed on the PC itself; the product is tmp/r0vm-cuda-32/bin/r0vm.
set -euo pipefail
D=/home/q/ferrata-testnet041/tmp/r0vm-cuda-32; mkdir -p "$D"
exec nice -n 10 podman run --rm --name t041-trips-r0vm32-build --cpus 8 -v "$D:/out:Z" docker.io/nvidia/cuda:12.8.0-devel-ubuntu24.04 bash -c "
set -e; export DEBIAN_FRONTEND=noninteractive PATH=/root/.cargo/bin:\$PATH CARGO_BUILD_JOBS=8 CARGO_INCREMENTAL=0 CARGO_TERM_COLOR=never
apt-get update -qq && apt-get install -y -qq curl build-essential pkg-config libssl-dev protobuf-compiler clang git cmake ca-certificates > /dev/null
curl --proto =https --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal --default-toolchain 1.89.0 > /dev/null 2>&1
export NVCC_APPEND_FLAGS=\"--generate-code arch=compute_120,code=sm_120\"
nvcc --version | tail -2; rustc --version; date -u +START_%FT%TZ
CARGO_TARGET_DIR=/out/target cargo install risc0-r0vm --version =3.2.0 --locked --features cuda --root /out
date -u +DONE_%FT%TZ; sha256sum /out/bin/r0vm"
