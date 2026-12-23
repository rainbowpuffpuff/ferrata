#!/usr/bin/env python3
"""A new throwaway BIP-39 recovery phrase for a run (e2e/basecamp041/own/README.md): 12 words from 128 bits of the
operating system's generator (`secrets`) and BIP-39's checksum, written to OUT (created, mode 600). Nothing of the
phrase is printed or logged.

    python3 -I e2e/basecamp041/own/phrase.py WORDLIST OUT

WORDLIST: BIP-39's English list (2048 words; its SHA-256 is checked).
"""
import hashlib
import os
import secrets
import sys

ENGLISH_SHA256 = "2f5eed53a4727b4bf8880d8f3f199efc90e58503646d9ff8eff3a2ed3b24dbda"


def main() -> int:
    wordlist, out = sys.argv[1], sys.argv[2]
    raw = open(wordlist, "rb").read()
    if hashlib.sha256(raw).hexdigest() != ENGLISH_SHA256:
        print("phrase.py: the word list is not BIP-39's English list", file=sys.stderr)
        return 1
    words = raw.decode().split()
    entropy = secrets.token_bytes(16)
    bits = (int.from_bytes(entropy, "big") << 4) | (hashlib.sha256(entropy).digest()[0] >> 4)
    phrase = " ".join(words[(bits >> (11 * (11 - i))) & 0x7FF] for i in range(12))
    fd = os.open(out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(phrase + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
