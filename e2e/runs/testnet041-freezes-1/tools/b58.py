"""b58.py HEX32...: the LEZ base58 account id of each 32-byte hex id (public ids only)."""
import sys
A = '123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz'
def b58(b):
    n = int.from_bytes(b, 'big'); s = ''
    while n: n, r = divmod(n, 58); s = A[r] + s
    return '1' * (len(b) - len(b.lstrip(b'\0'))) + s
for h in sys.argv[1:]:
    print(h, b58(bytes.fromhex(h.removeprefix('0x'))))
