//! The guest binaries the run deploys: RISC Zero `ProgramBinary` files (`.bin`), as risc0-build
//! writes them and as LEZ's wallet takes them for `program-loader deploy`.

use std::{fs, path::Path};

use anyhow::{anyhow, ensure, Context, Result};
use lee_core::program::ProgramHeader;
use program_loader_core::MAX_SEGMENT_DATA_LEN;
use sha2::{Digest, Sha256};

/// The program header a loader actor state holds: a tagged `LoaderEntry` from LEZ v0.4.0-rc2 on
/// (#943).
#[cfg(all(feature = "lez-rc2", not(feature = "lez-040")))]
pub fn program_header(loader_actor_state: &[u8]) -> Option<ProgramHeader> {
    ProgramHeader::from_loader_actor_state(loader_actor_state)
}

/// The program header a loader actor state holds: v0.4.0 moved the loader's entries to `program_loader_core`
/// (`LoaderActorState`, LEZ #946), with the same encoding.
#[cfg(feature = "lez-040")]
pub fn program_header(loader_actor_state: &[u8]) -> Option<ProgramHeader> {
    <ProgramHeader as program_loader_core::LoaderActorState>::from_loader_actor_state(loader_actor_state)
}

/// The program header a loader actor state holds (LEZ v0.4.0-rc1: untagged).
#[cfg(not(feature = "lez-rc2"))]
pub fn program_header(loader_actor_state: &[u8]) -> Option<ProgramHeader> {
    ProgramHeader::from_bytes(loader_actor_state)
}

/// The image id as hex (little-endian words, as risc0 prints a `Digest`).
pub fn image_id_hex(id: [u32; 8]) -> String {
    hex::encode(id.iter().flat_map(|w| w.to_le_bytes()).collect::<Vec<u8>>())
}

pub fn sha256_hex(bytes: &[u8]) -> String {
    hex::encode(Sha256::digest(bytes))
}

#[derive(Clone)]
pub struct GuestBinary {
    pub name: String,
    /// The whole `ProgramBinary` (user ELF and RISC Zero's v1compat kernel).
    pub bytes: Vec<u8>,
    /// The user ELF: what LEZ's loader stores, in segments.
    pub user_elf: Vec<u8>,
    pub image_id: [u32; 8],
}

impl GuestBinary {
    pub fn load(name: &str, path: &Path) -> Result<Self> {
        let bytes = fs::read(path).with_context(|| format!("reading {}", path.display()))?;
        Self::from_bytes(name, bytes)
    }

    pub fn from_bytes(name: &str, bytes: Vec<u8>) -> Result<Self> {
        let binary = risc0_binfmt::ProgramBinary::decode(&bytes)
            .map_err(|e| anyhow!("{name}: not a RISC Zero program binary: {e}"))?;
        ensure!(
            binary.kernel_elf == risc0_zkos_v1compat::V1COMPAT_ELF,
            "{name}: built with another kernel than RISC Zero's v1compat, which LEZ's loader assumes"
        );
        let image_id: [u32; 8] =
            binary.compute_image_id().map_err(|e| anyhow!("{name}: computing the image id: {e}"))?.into();
        let user_elf = binary.user_elf.to_vec();
        // LEZ v0.4.1 (LEZ #1165) only: the loader refuses at deploy a program whose user ELF is over
        // its caps (the guard below, naming them), instead of panicking in the loader actor when
        // the sequencer computes the program's image id. The older tags have no caps.
        #[cfg(feature = "lez-041")]
        check_load_limits(name, &user_elf)?;
        Ok(Self { name: name.to_string(), bytes, user_elf, image_id })
    }

    pub fn image_hex(&self) -> String {
        image_id_hex(self.image_id)
    }

    pub fn sha256(&self) -> String {
        sha256_hex(&self.bytes)
    }

    /// The chunks LEZ's wallet uploads, one per segment account.
    pub fn chunks(&self) -> Vec<&[u8]> {
        self.user_elf.chunks(MAX_SEGMENT_DATA_LEN).collect()
    }
}

/// LEZ v0.4.1's loader caps (LEZ #1165): a program whose user ELF has more than 8 PT_LOAD segments
/// or more than 4 MiB of summed `p_memsz` is refused at deploy, when the sequencer's loader computes
/// its image id (it panics there, so the `CreateHeader` transaction fails on chain). Refuse it
/// before any segment account is made, with the cap named. v0.4.1 only; v0.4.0 and the release candidates have no caps.
#[cfg(feature = "lez-041")]
pub fn check_load_limits(name: &str, user_elf: &[u8]) -> Result<()> {
    let (segments, memory) = program_loader_core::loadable_memory(user_elf).ok_or_else(|| {
        anyhow!("{name}: the user ELF's program headers do not parse (LEZ v0.4.1's loader refuses it)")
    })?;
    ensure!(
        segments <= program_loader_core::MAX_LOAD_SEGMENTS,
        "{name}: {} PT_LOAD segments are over LEZ v0.4.1's cap of {}",
        segments,
        program_loader_core::MAX_LOAD_SEGMENTS
    );
    ensure!(
        memory <= program_loader_core::MAX_LOADABLE_MEMORY,
        "{name}: {} bytes of loadable memory are over LEZ v0.4.1's cap of {} bytes",
        memory,
        program_loader_core::MAX_LOADABLE_MEMORY
    );
    Ok(())
}

#[cfg(all(test, feature = "lez-041"))]
mod load_limits_tests {
    use super::check_load_limits;

    /// A minimal ELF32 little-endian file whose PT_LOAD segments carry `memszs`, with `others`
    /// non-PT_LOAD entries before them (e_phoff at 28, e_phentsize at 42, e_phnum at 44, p_memsz
    /// at entry offset 20; the layout `program_loader_core::loadable_memory` reads).
    fn elf32(memszs: &[u32], others: usize) -> Vec<u8> {
        let mut elf = vec![0u8; 52];
        elf[0..4].copy_from_slice(b"\x7fELF");
        elf[4] = 1; // EI_CLASS: ELF32
        elf[5] = 1; // EI_DATA: little-endian
        elf[28..32].copy_from_slice(&52u32.to_le_bytes()); // e_phoff
        elf[42..44].copy_from_slice(&32u16.to_le_bytes()); // e_phentsize
        elf[44..46].copy_from_slice(&((others + memszs.len()) as u16).to_le_bytes()); // e_phnum
        for i in 0..others {
            let mut entry = vec![0u8; 32];
            entry[0..4].copy_from_slice(&6u32.to_le_bytes()); // p_type: not PT_LOAD
            elf.extend_from_slice(&entry);
        }
        for &memsz in memszs {
            let mut entry = vec![0u8; 32];
            entry[0..4].copy_from_slice(&1u32.to_le_bytes()); // p_type: PT_LOAD
            entry[20..24].copy_from_slice(&memsz.to_le_bytes()); // p_memsz
            elf.extend_from_slice(&entry);
        }
        elf
    }

    #[test]
    fn a_guest_under_and_at_the_caps_is_taken() {
        for memszs in [&[512u32 << 10, 16][..], &[512u32 << 10; 8]] {
            check_load_limits("guest", &elf32(memszs, 2)).expect("under and at the caps");
        }
    }

    #[test]
    fn a_guest_over_a_cap_is_refused_with_the_cap_named() {
        let over_segments = check_load_limits("guest", &elf32(&[1; 9], 0)).unwrap_err().to_string();
        assert!(over_segments.contains("PT_LOAD segments"), "{over_segments}");
        assert!(over_segments.contains("cap of 8"), "{over_segments}");
        let over_memory = check_load_limits("guest", &elf32(&[2 << 20, (2 << 20) + 1], 0)).unwrap_err().to_string();
        assert!(over_memory.contains("loadable memory"), "{over_memory}");
        assert!(over_memory.contains("4194304"), "{over_memory}");
    }

    #[test]
    fn a_guest_whose_headers_do_not_parse_is_refused() {
        let err = check_load_limits("guest", &[]).unwrap_err().to_string();
        assert!(err.contains("do not parse"), "{err}");
    }
}
