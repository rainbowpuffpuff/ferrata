"""BLS12-381 signature verification as Ethereum's consensus layer signs (BLS_SIG_BLS12381G2_XMD:SHA-256_SSWU_RO_POP_:
public keys in G1, signatures in G2), with the Python standard library only, for scripts/verify.py's offline checks of
recorded light-client updates. It only verifies public data (no secret passes through it), so it makes no attempt at
constant time; it is slow (pure Python: about two seconds per signature).

- Fields: p, Fp2 = Fp[i]/(i^2 + 1); the pairing's Fp12 as Fp[w]/(w^12 - 2w^6 + 2), the twist mapped into it as py_ecc
  does (x/w^2, y/w^3 after i = w^6 - 1); the optimal ate Miller loop over |x| = 0xd201000000010000 and the final
  exponentiation (p^12 - 1)/r. A check e(a, b) * e(c, d) == 1 is not affected by the seed's sign.
- Hashing to G2: RFC 9380's expand_message_xmd (SHA-256), hash_to_field (m = 2, L = 64), the simplified SWU map to the
  3-isogenous curve E2': y^2 = x^3 + 240i x + 1012(1 + i) with Z = -(2 + i), the 3-isogeny (its constants as zkcrypto's
  bls12_381 0.8.0 has them in src/hash_to_curve/map_g2.rs, converted from Montgomery form; they are RFC 9380's
  appendix E.3), and cofactor clearing by h_eff (RFC 9380 section 8.8.2).
- Points: the ZCash serialization (compressed, with the infinity and sign flags); subgroup membership by r-torsion.
Tested against the ethereum/bls12-381-tests v0.1.2 vectors (hash_to_G2, fast_aggregate_verify) when present
(scripts/test_verify_zone_v040_realcl.py).
"""
from __future__ import annotations

import hashlib

P = 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAAAB
R = 0x73EDA753299D7D483339D80809A1D80553BDA402FFFE5BFEFFFFFFFF00000001
X_ABS = 0xD201000000010000  # the curve seed is -X_ABS
assert R == X_ABS**4 - X_ABS**2 + 1 and P == (X_ABS + 1) ** 2 * R // 3 - X_ABS
H_EFF = int(
    "bc69f08f2ee75b3584c6a0ea91b352888e2a8e9145ad7689986ff031508ffe1329c2f178731db956d82bf015d1212b02ec0ec69d7477c1ae"
    "954cbc06689f6a359894c0adebbf6b4e8020005aaa95551", 16)
DST_POP = b"BLS_SIG_BLS12381G2_XMD:SHA-256_SSWU_RO_POP_"

G1_GEN = (0x17F1D3A73197D7942695638C4FA9AC0FC3688C4F9774B905A14E3A3F171BAC586C55E83FF97A1AEFFB3AF00ADB22C6BB,
          0x08B3F481E3AAA0F1A09E30ED741D8AE4FCF5E095D5D00AF600DB18CB2C04B3EDD03CC744A2888AE40CAA232946C5E7E1)

# ---- Fp2 ------------------------------------------------------------------------------------------------------------
F2_ZERO, F2_ONE = (0, 0), (1, 0)


def f2_add(a, b):
    return ((a[0] + b[0]) % P, (a[1] + b[1]) % P)


def f2_sub(a, b):
    return ((a[0] - b[0]) % P, (a[1] - b[1]) % P)


def f2_neg(a):
    return ((-a[0]) % P, (-a[1]) % P)


def f2_mul(a, b):
    t0, t1 = a[0] * b[0], a[1] * b[1]
    return ((t0 - t1) % P, ((a[0] + a[1]) * (b[0] + b[1]) - t0 - t1) % P)


def f2_sqr(a):
    return (((a[0] + a[1]) * (a[0] - a[1])) % P, (2 * a[0] * a[1]) % P)


def f2_inv(a):
    n = pow((a[0] * a[0] + a[1] * a[1]) % P, P - 2, P)
    return ((a[0] * n) % P, (-a[1] * n) % P)


def f2_pow(a, e):
    out = F2_ONE
    while e:
        if e & 1:
            out = f2_mul(out, a)
        a = f2_sqr(a)
        e >>= 1
    return out


def f2_is_square(a):
    n = (a[0] * a[0] + a[1] * a[1]) % P
    return n == 0 or pow(n, (P - 1) // 2, P) == 1


def f2_sqrt(a):
    """A square root of `a` in Fp2 (p = 3 mod 4: Adj and Rodriguez-Henriquez, algorithm 9), or None."""
    if a == F2_ZERO:
        return F2_ZERO
    a1 = f2_pow(a, (P - 3) // 4)
    alpha = f2_mul(f2_sqr(a1), a)
    x0 = f2_mul(a1, a)
    if alpha == (P - 1, 0):
        x = f2_mul((0, 1), x0)
    else:
        x = f2_mul(f2_pow(f2_add(F2_ONE, alpha), (P - 1) // 2), x0)
    return x if f2_sqr(x) == a else None


def f2_sgn0(a):
    return (a[0] % 2) or (a[0] == 0 and a[1] % 2)


# ---- points (affine; None is the point at infinity) -------------------------------------------------------------------
def g1_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        m = 3 * x1 * x1 * pow(2 * y1, P - 2, P) % P
    else:
        m = (y2 - y1) * pow(x2 - x1, P - 2, P) % P
    x3 = (m * m - x1 - x2) % P
    return (x3, (m * (x1 - x3) - y1) % P)


def g1_mul(pt, n):
    out = None
    while n:
        if n & 1:
            out = g1_add(out, pt)
        pt = g1_add(pt, pt)
        n >>= 1
    return out


def g2_add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2:
        if f2_add(y1, y2) == F2_ZERO:
            return None
        m = f2_mul(f2_mul((3, 0), f2_sqr(x1)), f2_inv(f2_add(y1, y1)))
    else:
        m = f2_mul(f2_sub(y2, y1), f2_inv(f2_sub(x2, x1)))
    x3 = f2_sub(f2_sub(f2_sqr(m), x1), x2)
    return (x3, f2_sub(f2_mul(m, f2_sub(x1, x3)), y1))


def g2_mul(pt, n):
    out = None
    while n:
        if n & 1:
            out = g2_add(out, pt)
        pt = g2_add(pt, pt)
        n >>= 1
    return out


def g1_on_curve(pt):
    return pt is None or (pt[1] * pt[1] - pt[0] ** 3 - 4) % P == 0


B2 = (4, 4)  # E2: y^2 = x^3 + 4(1 + i)


def g2_on_curve(pt):
    return pt is None or f2_sub(f2_sqr(pt[1]), f2_add(f2_mul(f2_sqr(pt[0]), pt[0]), B2)) == F2_ZERO


def g1_decompress(b: bytes):
    """A compressed G1 point (48 bytes, ZCash flags), checked on the curve and in the r-torsion; ValueError if not."""
    if len(b) != 48 or not b[0] & 0x80:
        raise ValueError("not a compressed G1 point")
    if b[0] & 0x40:
        if b[0] & 0x3F or any(b[1:]):
            raise ValueError("a malformed point at infinity")
        return None
    x = int.from_bytes(bytes([b[0] & 0x1F]) + b[1:], "big")
    if x >= P:
        raise ValueError("x is not in the field")
    rhs = (x ** 3 + 4) % P
    y = pow(rhs, (P + 1) // 4, P)
    if y * y % P != rhs:
        raise ValueError("x is not on the curve")
    if (y > (P - 1) // 2) != bool(b[0] & 0x20):
        y = P - y
    pt = (x, y)
    if g1_mul(pt, R) is not None:
        raise ValueError("not in the r-torsion")
    return pt


def g2_decompress(b: bytes):
    """A compressed G2 point (96 bytes: c1 then c0, ZCash flags), on the curve and in the r-torsion; ValueError if not."""
    if len(b) != 96 or not b[0] & 0x80:
        raise ValueError("not a compressed G2 point")
    if b[0] & 0x40:
        if b[0] & 0x3F or any(b[1:]):
            raise ValueError("a malformed point at infinity")
        return None
    x1 = int.from_bytes(bytes([b[0] & 0x1F]) + b[1:48], "big")
    x0 = int.from_bytes(b[48:], "big")
    if x0 >= P or x1 >= P:
        raise ValueError("x is not in the field")
    x = (x0, x1)
    y = f2_sqrt(f2_add(f2_mul(f2_sqr(x), x), B2))
    if y is None:
        raise ValueError("x is not on the curve")
    larger = y[1] > (P - 1) // 2 if y[1] else y[0] > (P - 1) // 2
    if larger != bool(b[0] & 0x20):
        y = f2_neg(y)
    pt = (x, y)
    if g2_mul(pt, R) is not None:
        raise ValueError("not in the r-torsion")
    return pt


# ---- hashing to G2 (RFC 9380) ---------------------------------------------------------------------------------------
SSWU_A = (0, 240)
SSWU_B = (1012, 1012)
SSWU_Z = (P - 2, P - 1)
_K = lambda *v: [(a, b) for a, b in v]  # noqa: E731
ISO_XNUM = _K((0x5C759507E8E333EBB5B7A9A47D7ED8532C52D39FD3A042A88B58423C50AE15D5C2638E343D9C71C6238AAAAAAAA97D6,
               0x5C759507E8E333EBB5B7A9A47D7ED8532C52D39FD3A042A88B58423C50AE15D5C2638E343D9C71C6238AAAAAAAA97D6),
              (0, 0x11560BF17BAA99BC32126FCED787C88F984F87ADF7AE0C7F9A208C6B4F20A4181472AAA9CB8D555526A9FFFFFFFFC71A),
              (0x11560BF17BAA99BC32126FCED787C88F984F87ADF7AE0C7F9A208C6B4F20A4181472AAA9CB8D555526A9FFFFFFFFC71E,
               0x8AB05F8BDD54CDE190937E76BC3E447CC27C3D6FBD7063FCD104635A790520C0A395554E5C6AAAA9354FFFFFFFFE38D),
              (0x171D6541FA38CCFAED6DEA691F5FB614CB14B4E7F4E810AA22D6108F142B85757098E38D0F671C7188E2AAAAAAAA5ED1, 0))
ISO_XDEN = _K((0, 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAA63),
              (0xC, 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAA9F),
              (1, 0))
ISO_YNUM = _K((0x1530477C7AB4113B59A4C18B076D11930F7DA5D4A07F649BF54439D87D27E500FC8C25EBF8C92F6812CFC71C71C6D706,
               0x1530477C7AB4113B59A4C18B076D11930F7DA5D4A07F649BF54439D87D27E500FC8C25EBF8C92F6812CFC71C71C6D706),
              (0, 0x5C759507E8E333EBB5B7A9A47D7ED8532C52D39FD3A042A88B58423C50AE15D5C2638E343D9C71C6238AAAAAAAA97BE),
              (0x11560BF17BAA99BC32126FCED787C88F984F87ADF7AE0C7F9A208C6B4F20A4181472AAA9CB8D555526A9FFFFFFFFC71C,
               0x8AB05F8BDD54CDE190937E76BC3E447CC27C3D6FBD7063FCD104635A790520C0A395554E5C6AAAA9354FFFFFFFFE38F),
              (0x124C9AD43B6CF79BFBF7043DE3811AD0761B0F37A1E26286B0E977C69AA274524E79097A56DC4BD9E1B371C71C718B10, 0))
ISO_YDEN = _K((0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFA8FB,
               0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFA8FB),
              (0, 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFA9D3),
              (0x12, 0x1A0111EA397FE69A4B1BA7B6434BACD764774B84F38512BF6730D2A0F6B0F6241EABFFFEB153FFFFB9FEFFFFFFFFAA99),
              (1, 0))


def expand_message_xmd(msg: bytes, dst: bytes, n: int) -> bytes:
    ell = -(-n // 32)
    if ell > 255 or len(dst) > 255:
        raise ValueError("expand_message_xmd: too long")
    dst_prime = dst + bytes([len(dst)])
    b0 = hashlib.sha256(bytes(64) + msg + n.to_bytes(2, "big") + b"\x00" + dst_prime).digest()
    out = [hashlib.sha256(b0 + b"\x01" + dst_prime).digest()]
    for i in range(2, ell + 1):
        out.append(hashlib.sha256(bytes(x ^ y for x, y in zip(b0, out[-1])) + bytes([i]) + dst_prime).digest())
    return b"".join(out)[:n]


def hash_to_field_fp2(msg: bytes, dst: bytes, count: int = 2):
    ub = expand_message_xmd(msg, dst, count * 2 * 64)
    e = [int.from_bytes(ub[64 * k:64 * (k + 1)], "big") % P for k in range(2 * count)]
    return [(e[2 * i], e[2 * i + 1]) for i in range(count)]


def map_to_curve_sswu(u):
    """RFC 9380's simplified SWU map to E2' (section 6.6.2)."""
    zu2 = f2_mul(SSWU_Z, f2_sqr(u))
    tv1 = f2_add(f2_sqr(zu2), zu2)
    if tv1 == F2_ZERO:
        x1 = f2_mul(SSWU_B, f2_inv(f2_mul(SSWU_Z, SSWU_A)))
    else:
        x1 = f2_mul(f2_mul(f2_neg(SSWU_B), f2_inv(SSWU_A)), f2_add(F2_ONE, f2_inv(tv1)))
    gx = lambda x: f2_add(f2_add(f2_mul(f2_sqr(x), x), f2_mul(SSWU_A, x)), SSWU_B)  # noqa: E731
    gx1 = gx(x1)
    if f2_is_square(gx1):
        x, y = x1, f2_sqrt(gx1)
    else:
        x = f2_mul(zu2, x1)
        y = f2_sqrt(gx(x))
    if f2_sgn0(u) != f2_sgn0(y):
        y = f2_neg(y)
    return (x, y)


def _poly(coeffs, x):
    out = F2_ZERO
    for c in reversed(coeffs):
        out = f2_add(f2_mul(out, x), c)
    return out


def iso_map(pt):
    x, y = pt
    xn, xd, yn, yd = _poly(ISO_XNUM, x), _poly(ISO_XDEN, x), _poly(ISO_YNUM, x), _poly(ISO_YDEN, x)
    if xd == F2_ZERO or yd == F2_ZERO:
        return None
    return (f2_mul(xn, f2_inv(xd)), f2_mul(y, f2_mul(yn, f2_inv(yd))))


def hash_to_g2(msg: bytes, dst: bytes = DST_POP):
    u0, u1 = hash_to_field_fp2(msg, dst)
    q = g2_add(iso_map(map_to_curve_sswu(u0)), iso_map(map_to_curve_sswu(u1)))
    return g2_mul(q, H_EFF)


# ---- the pairing --------------------------------------------------------------------------------------------------
# Fp12 = Fp[w]/(w^12 - 2w^6 + 2), elements as 12-tuples, lowest degree first.
_F12_ONE = (1,) + (0,) * 11


def f12_mul(a, b):
    prod = [0] * 23
    for i, ai in enumerate(a):
        if ai:
            for j, bj in enumerate(b):
                prod[i + j] += ai * bj
    for k in range(22, 11, -1):  # w^12 = 2w^6 - 2
        c = prod[k]
        if c:
            prod[k - 6] += 2 * c
            prod[k - 12] -= 2 * c
    return tuple(x % P for x in prod[:12])


def f12_add(a, b):
    return tuple((x + y) % P for x, y in zip(a, b))


def f12_sub(a, b):
    return tuple((x - y) % P for x, y in zip(a, b))


def f12_scale(a, k):
    return tuple(x * k % P for x in a)


def _trim(p):
    while p and p[-1] == 0:
        p = p[:-1]
    return p


def _pdivmod(a, b):
    a, b = list(a), _trim(list(b))
    inv_lead = pow(b[-1], P - 2, P)
    q = [0] * max(len(a) - len(b) + 1, 1)
    for i in range(len(a) - len(b), -1, -1):
        c = a[i + len(b) - 1] * inv_lead % P
        q[i] = c
        if c:
            for j, bj in enumerate(b):
                a[i + j] = (a[i + j] - c * bj) % P
    return _trim(q), _trim(a)


def _pmul(a, b):
    if not a or not b:
        return []
    out = [0] * (len(a) + len(b) - 1)
    for i, ai in enumerate(a):
        for j, bj in enumerate(b):
            out[i + j] = (out[i + j] + ai * bj) % P
    return _trim(out)


def _psub(a, b):
    n = max(len(a), len(b))
    a, b = list(a) + [0] * (n - len(a)), list(b) + [0] * (n - len(b))
    return _trim([(x - y) % P for x, y in zip(a, b)])


_F12_MOD = [2, 0, 0, 0, 0, 0, P - 2, 0, 0, 0, 0, 0, 1]


def f12_inv(a):
    """The inverse modulo w^12 - 2w^6 + 2, by the extended Euclidean algorithm."""
    r0, r1 = _F12_MOD, _trim(list(a))
    s0, s1 = [], [1]
    while r1:
        q, rem = _pdivmod(r0, r1)
        r0, r1 = r1, rem
        s0, s1 = s1, _psub(s0, _pmul(q, s1))
    if len(r0) != 1:
        raise ZeroDivisionError("not invertible in Fp12")
    inv_c = pow(r0[0], P - 2, P)
    s = [x * inv_c % P for x in s0] + [0] * 12
    return tuple(s[:12])


def f12_pow(a, e):
    out = _F12_ONE
    while e:
        if e & 1:
            out = f12_mul(out, a)
        a = f12_mul(a, a)
        e >>= 1
    return out


_W = (0, 1) + (0,) * 10
_W2_INV = f12_inv(f12_mul(_W, _W))
_W3_INV = f12_inv(f12_mul(f12_mul(_W, _W), _W))


def _twist(pt):
    """A G2 point (Fp2 coordinates) as a point of E(Fp12): i = w^6 - 1, then x / w^2, y / w^3."""
    (x0, x1), (y0, y1) = pt
    nx = (x0 - x1,) + (0,) * 5 + (x1,) + (0,) * 5
    ny = (y0 - y1,) + (0,) * 5 + (y1,) + (0,) * 5
    return (f12_mul(tuple(v % P for v in nx), _W2_INV), f12_mul(tuple(v % P for v in ny), _W3_INV))


def _cast_g1(pt):
    return ((pt[0],) + (0,) * 11, (pt[1],) + (0,) * 11)


def _line(p1, p2, t):
    """The line through p1 and p2 (the tangent if equal) evaluated at t, all points of E(Fp12)."""
    (x1, y1), (x2, y2), (xt, yt) = p1, p2, t
    if x1 != x2:
        m = f12_mul(f12_sub(y2, y1), f12_inv(f12_sub(x2, x1)))
    elif y1 == y2:
        m = f12_mul(f12_scale(f12_mul(x1, x1), 3), f12_inv(f12_scale(y1, 2)))
    else:
        return f12_sub(xt, x1)
    return f12_sub(f12_mul(m, f12_sub(xt, x1)), f12_sub(yt, y1))


def _e12_add(p1, p2):
    (x1, y1), (x2, y2) = p1, p2
    if x1 == x2 and y1 == y2:
        m = f12_mul(f12_scale(f12_mul(x1, x1), 3), f12_inv(f12_scale(y1, 2)))
    else:
        m = f12_mul(f12_sub(y2, y1), f12_inv(f12_sub(x2, x1)))
    x3 = f12_sub(f12_sub(f12_mul(m, m), x1), x2)
    return (x3, f12_sub(f12_mul(m, f12_sub(x1, x3)), y1))


def miller_loop(q2, p1):
    """The ate Miller loop over |x| of the G2 point q2 and the G1 point p1 (no final exponentiation)."""
    if q2 is None or p1 is None:
        return _F12_ONE
    q, p = _twist(q2), _cast_g1(p1)
    r, f = q, _F12_ONE
    for i in range(X_ABS.bit_length() - 2, -1, -1):
        f = f12_mul(f12_mul(f, f), _line(r, r, p))
        r = _e12_add(r, r)
        if X_ABS >> i & 1:
            f = f12_mul(f, _line(r, q, p))
            r = _e12_add(r, q)
    return f


_FINAL_EXP = (P**12 - 1) // R


def pairings_are_one(pairs) -> bool:
    """Whether the product of e(g1, g2) over `pairs` [(g1 point, g2 point), ...] is 1 (one final exponentiation)."""
    f = _F12_ONE
    for g1, g2 in pairs:
        f = f12_mul(f, miller_loop(g2, g1))
    return f12_pow(f, _FINAL_EXP) == _F12_ONE


def fast_aggregate_verify(pubkeys, message: bytes, signature: bytes, dst: bytes = DST_POP) -> bool:
    """Ethereum's FastAggregateVerify: every public key given (G1 points, already validated), one message, one
    compressed signature. False on an invalid signature encoding or an empty key list."""
    if not pubkeys or any(pk is None for pk in pubkeys):  # KeyValidate: no key the point at infinity
        return False
    try:
        sig = g2_decompress(signature)
    except ValueError:
        return False
    agg = None
    for pk in pubkeys:
        agg = g1_add(agg, pk)
    if agg is None or sig is None:
        return False
    neg_g1 = (G1_GEN[0], P - G1_GEN[1])
    return pairings_are_one([(agg, hash_to_g2(message, dst)), (neg_g1, sig)])
