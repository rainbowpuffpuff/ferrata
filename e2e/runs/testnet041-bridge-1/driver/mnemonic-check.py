#!/usr/bin/env python3
"""run022: no file of a record holds anything shaped like a BIP-39 mnemonic. Reads no secret: it looks for any run of
12 or more consecutive words of BIP-39's English wordlist (words separated by white space, quotes or commas), the
shape of the run's seed phrases (the user's, the recipient's, the gas-drop relayer's: 24 words each).

  python3 -I mnemonic-check.py RECORD WORDLIST

Prints the number of files read and the names of those holding such a run (never the words); exit 1 if any does.
"""
import json, os, re, sys

record, wordlist = sys.argv[1], sys.argv[2]
words = set(open(wordlist).read().split())
assert len(words) == 2048, f"{wordlist}: {len(words)} words, not BIP-39's 2048"
split = re.compile(r"[\s\"',\[\]]+")
holding, n = [], 0
for root, _, files in os.walk(record):
    for f in sorted(files):
        p = os.path.join(root, f)
        n += 1
        try:
            text = open(p, encoding="utf-8", errors="replace").read()
        except OSError:
            continue
        run = 0
        for tok in split.split(text):
            if tok in words:
                run += 1
                if run >= 12:
                    holding.append(os.path.relpath(p, record))
                    break
            elif tok:
                run = 0
print(json.dumps({"files": n, "min_run": 12, "holding_a_mnemonic_shape": holding}))
sys.exit(1 if holding else 0)
