# The checkpoint guests for LEZ v0.4.0 zones: their image ids

**Superseded on 29 November 2026 (internal review F-1, ADR 0057):** the two checkpoint guests now commit the
checkpoint-fee recipient as journal word 17 (input: the rule's input, then 20 bytes), with new ids, `checkpoint_lez040`
`0x250c31ce…f34f` and `checkpoint_b_lez040` `0x839ee9f3…c61b`
([`docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/`](../../../docs/port-v0.4.0/image-ids/desktop-checkpoint-e2bf4168/));
`segment_lez040` keeps its id. This record is of the pre-F-1 programs, kept as built; no vault is to pin them.

The three guests of [`checkpoint/guests-lez-0-4-0/`](../../guests-lez-0-4-0/Cargo.toml), built by
`checkpoint/methods-segment-lez-0-4-0` and `checkpoint/methods-lez-0-4-0` with checkpoint-core's feature `lez-0-4-0`
(LEZ v0.4.0's block layout, `a255b42c`; Mantle transactions of Logos Blockchain 0.4.0-rc.2, which carry the zone's fork
digest as 0.3.5-rc.1's do): the default guests' sources calling `checkpoint_core::lez_0_4_0::rule`. The two checkpoint
guests verify segment receipts under `segment_lez040`'s id (compiled in by `methods-lez-0-4-0/build.rs`), not the
default segment guest's: a segment parses LEZ blocks. **Not deployed: no vault pins them.** A vault for a v0.4.0 zone
pins `checkpoint_b_lez040` (rule (B)) and the unchanged `release_31`.

Built on 28 November 2026 on the build box from commit `d0b7b97c` (the guest crates; its checkpoint-core tests ran 12
tests in `lez_0_4_0`, that commit's file) with RISC Zero 3.1.0 (risc0-zkvm 3.1.0, risc0-build 3.0.7), guest Rust 1.88.0, through
`scripts/guest-rustc`, `RISC0_BUILD_LOCKED=1`, in a target directory that did not exist before:

    cd checkpoint && cargo build --release -p methods-lez-0-4-0 -p methods -p methods-0-3-5 --locked
    python3 -I scripts/reproduce/guest_ids.py . OUT.tsv      # from the root

([`box1/steps.txt`](box1/steps.txt), [`box1/box1-guests.log`](box1/box1-guests.log), [`box1/ids.tsv`](box1/ids.tsv)).
r0vm 3.1.0 computes risc0-build's id from every binary (`= id` in `ids.tsv`). The R0BF programs (the user ELF with the
v1compat kernel, `ferrata-e2e program-binary`) have the same ids ([`box1/r0bf-ids.jsonl`](box1/r0bf-ids.jsonl)).

| Program | Image id | sha256 of the binary | Bytes | sha256 of the user ELF |
|---|---|---|---:|---|
| segment, LEZ v0.4.0 (`checkpoint/guests-lez-0-4-0/segment`): `segment_lez040` | `0xaced869adae255d5595f0f6c4ae20fdb30d2aa9a69a9ca3250bba0df3aa9557d` | `61a643aebfd89f05ec0cb63ed5921439a3567fedd4da36bcb49e3d5dea4e3816` | 272,744 | `327db2126dfba4fc61915463f075e04e20e44cf0a21e65b00330c0086f578cf5` |
| checkpoint, rule (A), LEZ v0.4.0 (`checkpoint/guests-lez-0-4-0/checkpoint`): `checkpoint_lez040` | `0xfb78cb9317aa041ca732dc5c5c56073d80539bcac1f193cd0bfe05cfd3bc8b53` | `84f9f45da8e43a1edb3b373141c1123f4463604a63039238f98726b281da99ba` | 449,628 | `1f22b50046ec9d82ac06ee31431abc289bda3c6a2277f2e41fe121d268892234` |
| checkpoint, rule (B), LEZ v0.4.0 (`checkpoint/guests-lez-0-4-0/checkpoint-b`): `checkpoint_b_lez040` | `0x04a6ba29daefeb1472969677699cbfa6fb8cf937ea34e4632bdd293e75b36e7f` | `c6ce9c21ff3175dc5a90e17c207c58fa1de5599c6d65eee10b80da386e8dea9c` | 451,072 | `2de46d0676d8bb4741aea380aac08428aeaccf0104be101e6c435fcdaf3c7799` |

**The other guests did not move.** The same build gave the default checkpoint guests, the 0.3.5-rc.1 ones and the
bridge's (`cd bridge && cargo build --release --locked -p methods`) exactly the ids and binaries of
[`docs/image-ids.md`](../../../docs/image-ids.md)'s RISC Zero 3.1 rows (`*_31`), 9 of 9:

| Program | Image id | sha256 of the binary |
|---|---|---|
| `segment_31` | `0x240766633d834cb2617b3f75501513ebeef89cad61a8730a73c685c4f34b3ad9` | `d9ab28b78af89154a66de81d901c7a397f2d3c29ef97ce4c891987ea7863f4a6` |
| `checkpoint_31` | `0x7c93425e9b6fedbd0d79092b3a0b6c164b9a6ee250b9e2e89b26a7fadc4497c1` | `9c39655875e4b308342a660eb044f6402c417d9e379fb4870a93a62636eef131` |
| `checkpoint_b_31` | `0xdafa6ab9a26841681fd071b8e4cdfae514371f82902426dc9fb1e2c80d29cda0` | `6b8952089b4185bd37bbd844387ccc42c84a96535a46c04aa503f785bc988727` |
| `micro_31` | `0x0dc397afcb583efd3f28d7046029f7004b32c83cb7a28ffb78693faa75c588ff` | `356115aa560f9446582c9e4a7db77d9fc89f0a7cfa6abb5e24f75ac762011423` |
| `checkpoint_0_3_5_31` | `0x9140ec7479debc9b40529b0805095d4cfdef93a1e0500c6687a1d7ec4d7c42de` | `0150091f569610763c4719f0f05964a7bfb620fb7c9de02a1fd04e9fcebc19a1` |
| `checkpoint_b_0_3_5_31` | `0x8917f58e76aa805dedc04fc5e2b70404f5078b66b271ec44aaa0c78d9f5eaf04` | `86eaa5502bffbb85d8661e18d24ae83a797cab5e2cdc4db70c01b6a7ae20bbdc` |
| `release_31` | `0xf279af414a8beef160a5a58cef741eba0269b7635a0ccc3d5d22e3c5d771a6fd` | `d0fdcac9fa71ee87d22014ccfbb90f4ac543ae2559838d85a9dd0315c7cae2ac` |
| `claim_31` | `0x3c1afd01cf3f73513b9fe2ffa7c811726bfd4e68e00df61688a2fe811639e108` | `89ce51ccc86b8c259ca02a4812575f0535e8f0a6dd8ccfc62bbe1823811dfcfd` |
| `gasdrop_31` | `0xce3ad533d2c72b38c9779f1c692dd784e3fd754612808696e1362da49c7f8125` | `b0a7dab9e24547e3e234e700c64335cb217810e34cbb08d930914b2f72c84395` |

checkpoint-core's tests in the same job: the default build, `bedrock-0-3-5` and `lez-0-4-0` all pass
([`box1/box1-tests.log`](box1/box1-tests.log)); `cargo clippy --all-targets --features lez-0-4-0 -D warnings` stops on
a test file's unused enum variant (`tests/redteam.rs`, `Obs::Unsupported`, never constructed; the same in every build,
not in CI's clippy, which covers the root workspace only). Allowed in 1337812b; since then clippy passes in all three
builds ([`clippy-01fbf4e7.log`](clippy-01fbf4e7.log), the laptop, Rust 1.88.0: the job's log above is the earlier run).

