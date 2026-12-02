# The lez/ guests built against LEZ v0.4.1

LEZ v0.4.1 (`34782113`, 30 November 2026) keeps v0.4.0's RISC Zero (risc0-zkvm 3.1.0, risc0-build 3.0.7,
risc0-zkos-v1compat 2.2.3) and its guest API: every guest builds from the same sources as on v0.4.0 (the five
`*_lez040.rs` twins included), against v0.4.1's `lee_core`. Every image id changes (the binaries keep their sizes; their
bytes differ), as LEZ's own programs' do in its v0.4.1 artifacts. None is deployed anywhere.

Built on a desktop (Intel Core Ultra 7 265KF, 12 cargo jobs) with `lez/scripts/guest-ids.sh --tag v0.4.1 --out DIR` in a
clean git worktree of `26b26e3e` (every methods crate of lez/, through scripts/guest-rustc: paths remapped, guest Rust
1.91.1 as LEZ's own builds; cargo 1.98.1), on 1 December 2026: [`ids-v0.4.1.tsv`](ids-v0.4.1.tsv). Rebuilt in a second
worktree at another path, with its own target directory and its own copy of LEZ's tree: the 15 ids and binaries equal
(`diff` of the two ids.tsv: no difference).

LEZ v0.4.1 refuses at deploy a program whose user ELF has more than 8 `PT_LOAD` segments or more than 4 MiB of summed
`p_memsz` (LEZ #1165, `lee/program_loader/src/lib.rs` `MAX_LOAD_SEGMENTS`, `MAX_LOADABLE_MEMORY`). Each guest's user ELF
(the build's `riscv32im-risc0-zkvm-elf/release/<guest>`, read as the loader reads it: ELF32 program headers, `p_type` 1)
is far under both: at most 5 segments and 0.48 MiB.

| guest | v0.4.0 build | v0.4.1 build | v0.4.1 binary sha256 | bytes | PT_LOAD | p_memsz |
|---|---|---|---|---:|---:|---:|
| `ferrata_bridge` | `0x7e39359d8d…` | `0xb6cafbf73b35965c3ff2af9a285db1e060c11a91858d785ccb56b2ab11d76c3c` | `7d07e586dbd5c968c94790e3809533b10e4a486da7068554d133043d80b2c031` | 646,252 | 4 | 498,592 |
| `ferrata_consumer` | `0x41a36bde49…` | `0x45c10b5f7bf0f25b008e8e29ed93c0507d021c040bb861e86c3b94feded21093` | `61b5a67b003c2b91bcb3f449d2039d1e9ba6c412dc354ccc87707fa2bab9a660` | 485,892 | 4 | 350,400 |
| `ferrata_consumer_keccak_accel` | `0x52ff31ab56…` | `0x73726826346628b78a90b214ad53d27e526aaf347b41c7cf91273953e0bc263a` | `7068e322fae204954dfc9d28911ff2d80e6295b34838ccd6668538b22743d04f` | 482,888 | 4 | 347,276 |
| `ferrata_holdings` | `0x79a7bab4b9…` | `0xe1bd89e788bc6c718f0c8ca7b6aaa2e512165cb916614ea31feb2b25c888449d` | `ba187ad5cd70ab31ea8b906b974fbed549f5238adb66f1061f0c22b1a26457c9` | 322,220 | 4 | 199,504 |
| `ferrata_lez` | `0x95a93abfe4…` | `0x2a01b42b0968540ba054e44db29fbee2209a3c7e263d26fde237dd435564e4c2` | `40a53a3cbcb10af6e5e24bfc3419eecdb17d91bb47e2742ae2449b8be241b7b4` | 641,184 | 5 | 445,088 |
| `ferrata_lez_class` | `0xa971293b2d…` | `0xa8a438f697915708efc34865e43f69d36583ef8a3fd81989761ecc6db8994379` | `96b87154964d26e41218864676198f1e33bacf0677fdba4319b3c6d5071aa6fd` | 642,348 | 5 | 449,180 |
| `ferrata_lez_keccak_soft` | `0x8acaa28d8d…` | `0xfb503ba77d046a1795b1445edf7850617c1eaf39acc58795351825b0fd5b532f` | `4501b15d4dc8902c13d7876f4eed927d98b527da878a33e09b223ec08f3db9e9` | 644,412 | 5 | 449,148 |
| `ferrata_lez_residue_experimental` | `0xc4db35ad58…` | `0x2c4d4ed0034ca8e23ea5a06aaf014742a2e71fb7eb2f2cd0b4680c089aa5f45f` | `b0b591db6fc84920e90b37913a30dc14f507b0bbf3680192de8df6c3d38778f6` | 661,620 | 5 | 461,472 |
| `ferrata_msg` | `0xcefe356029…` | `0x67f5bad7292059c90693595796fe49343f3036fddee36ce3fabf8536b8f07cb9` | `a17b319fd2b97fedb19299d1b7c4068d8ca29dca476d147de84aa6d2f75c4bba` | 290,008 | 4 | 166,368 |
| `ferrata_msg_v2` | `0xe3c2b44875…` | `0x2269a3f38d5e185f81353b86bdf80f0453fc316f1930292d4e2b656b9fdc5319` | `d24624dfeae1df0138858dc066ec3693c478a0105f014098fe195bf0fe787024` | 315,224 | 4 | 188,768 |
| `ferrata_names` | `0x9339342a2c…` | `0x59d30e4a719dc6bc09538f8733e266c6ef98a137f69c5465d17f5f7a20bbd90c` | `66087514702aa10a60d1af596312b90ebbc264e1e3d5a21a5d3cea6dc30e146c` | 321,920 | 4 | 194,800 |
| `ferrata_rebate` | `0xeddda0baf6…` | `0x65b57943d77641ff26970cd5a6684b85d4d3fd387f6b8ee4d1c68df39c844cd5` | `e893d217797e539ea190d51f460712e878a9aaf48b404c188de7fa36527facfc` | 305,052 | 4 | 182,540 |
| `ferrata_statements` | `0x513ee15e7b…` | `0x6ee049b1a8b26fb94fcc194d93d7627aa210bb1cc8de28c2ba08a1ebbf4314e3` | `2f929665185afb16343b9ecf186fbb0846a64567f4521c3e3d8d7ad6ed96b28f` | 333,132 | 4 | 208,364 |
| `ferrata_statements_reader` | `0x5086019aba…` | `0xb954f841d8c8a2c1bab38297cfa6cd4651fdd6ac2f9bdd488b618e5b0af21935` | `a814e6b7d005af3a059cd1ec470be765219c08561e462bea1513045bea524002` | 330,900 | 4 | 206,876 |
| `scripted` | `0x0a37d9ba1f…` | `0x59305745d9d16f66fc79bb6b9e7a5c8726a208b75e18c520f38015f9741e0008` | `23e910c6d450daed22b23559fcc2cd404837a8b39da85ed1556e181995ae5679` | 284,236 | 4 | 162,472 |
