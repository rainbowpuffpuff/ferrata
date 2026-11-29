# ethereum/bls12-381-tests v0.1.2: the two suites verify's BLS code is tested against

Unmodified YAML files of the public `ethereum/bls12-381-tests` release v0.1.2
(<https://github.com/ethereum/bls12-381-tests/releases/tag/v0.1.2>), from its archive `bls_tests_yaml.tar.gz`, SHA-256
`a4ef909b6248395094949a3bcdeb4e1b5b999733d4436f2c5006edba99d29279` (the digest `scripts/fetch-vectors.sh` pins).

Only the two suites `scripts/test_verify_zone_v040_realcl.py` runs are here, each whole: `hash_to_G2/` (all 4 files)
and `fast_aggregate_verify/` (all 12). `SHA256SUMS` binds every file; the test checks it, then runs both suites on every
run (a missing or changed file is a failure, never a skip), so `scripts/verifylib/bls12381.py` meets the official
vectors in CI's verify job, which does not fetch `vectors/`.

`LICENSE` is the upstream repository's licence at tag v0.1.2 (CC0 1.0 Universal), unmodified.
