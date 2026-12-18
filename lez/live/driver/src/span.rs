//! The span of a block-range read (`getBlockRange`, at most [`MAX_SPAN`] blocks a call: LEZ's `MAX_BLOCK_RANGE_LEN`), the
//! same for the live driver's follower (`live.rs`, `sync_ranges`) and the bridge CLI's history (`cli/src/lez.rs`,
//! `included`), which include this file by path. An error halves it: LEZ's RPC refuses an answer above jsonrpsee's 10 MiB
//! (-32008 "Response is too big"), and LEZ's public testnet holds blocks of up to 992,665 B (out/return/RETURN.md §1.4).
//! [`GROW_AFTER`] clean calls in a row double it again, up to the cap it started at: a run of large blocks does not keep
//! every later call small. At one block a call an error is the caller's (a block alone above 10 MiB cannot be read).

/// LEZ's `MAX_BLOCK_RANGE_LEN` (v0.4.1, `lez/sequencer/service/src/lib.rs`): the most blocks one call returns.
pub const MAX_SPAN: u64 = 1024;
/// Clean calls in a row before the span doubles.
pub const GROW_AFTER: u32 = 4;

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Span {
    span: u64,
    cap: u64,
    clean: u32,
}

impl Span {
    /// Starting at `cap` blocks a call (1 to [`MAX_SPAN`]).
    pub fn new(cap: u64) -> Self {
        let cap = cap.clamp(1, MAX_SPAN);
        Self { span: cap, cap, clean: 0 }
    }

    /// Blocks the next call asks for.
    pub fn get(&self) -> u64 {
        self.span
    }

    /// The inclusive range of the next call from `start`, not past `last`.
    pub fn range(&self, start: u64, last: u64) -> (u64, u64) {
        (start, last.min(start.saturating_add(self.span - 1)))
    }

    /// A call failed: halve the span. False when it was one block already (nothing left to halve).
    pub fn failed(&mut self) -> bool {
        self.clean = 0;
        if self.span == 1 {
            return false;
        }
        self.span = (self.span / 2).max(1);
        true
    }

    /// A call answered: after [`GROW_AFTER`] of them in a row, double the span (at most the cap). True when it grew.
    pub fn answered(&mut self) -> bool {
        self.clean += 1;
        if self.clean >= GROW_AFTER && self.span < self.cap {
            self.span = (self.span * 2).min(self.cap);
            self.clean = 0;
            return true;
        }
        false
    }
}

#[cfg(test)]
mod span_tests {
    use super::*;

    #[test]
    fn a_span_halves_on_errors_and_grows_back_after_clean_calls_up_to_its_cap() {
        let mut s = Span::new(1024);
        assert_eq!(s.range(1, 10_000), (1, 1024));
        assert_eq!(s.range(9_990, 10_000), (9_990, 10_000));
        assert!(s.failed() && s.failed());
        assert_eq!(s.get(), 256);
        for _ in 0..GROW_AFTER - 1 {
            assert!(!s.answered());
        }
        assert!(s.answered());
        assert_eq!(s.get(), 512);
        // An error in between starts the count again.
        for _ in 0..GROW_AFTER - 1 {
            s.answered();
        }
        assert!(s.failed());
        assert_eq!(s.get(), 256);
        for _ in 0..GROW_AFTER - 1 {
            assert!(!s.answered());
        }
        assert!(s.answered());
        assert_eq!(s.get(), 512);
        for _ in 0..2 * GROW_AFTER {
            s.answered();
        }
        assert_eq!(s.get(), 1024, "back to the cap");
        for _ in 0..4 * GROW_AFTER {
            assert!(!s.answered(), "never above the cap");
        }
        assert_eq!(s.get(), 1024);
    }

    #[test]
    fn a_span_of_one_block_cannot_halve_and_a_cap_is_kept_within_lezs_range() {
        let mut s = Span::new(2);
        assert!(s.failed());
        assert!(!s.failed(), "one block: the caller's error");
        assert_eq!(s.get(), 1);
        assert_eq!(Span::new(0).get(), 1);
        assert_eq!(Span::new(5_000).get(), MAX_SPAN);
        let mut small = Span::new(100);
        small.failed();
        for _ in 0..GROW_AFTER {
            small.answered();
        }
        assert_eq!(small.get(), 100, "grows back to the cap it started at, not past it");
    }
}
