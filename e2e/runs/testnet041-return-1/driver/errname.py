"""errname.py OUT_DIR TEXT...: names the custom error whose selector appears in TEXT (cast's revert output), from the
error entries of every ABI under OUT_DIR (forge's out/). Prints `Name(args)` or the raw data."""
import json, os, re, sys
from hashlib import sha3_256  # not keccak; selectors come from forge's methodIdentifiers-free ABI, so compute below
def keccak(b):
    # Keccak-256 (Ethereum), small pure-Python implementation
    RC=[0x1,0x8082,0x800000000000808a,0x8000000080008000,0x808b,0x80000001,0x8000000080008081,0x8000000000008009,0x8a,0x88,0x80008009,0x8000000a,0x8000808b,0x800000000000008b,0x8000000000008089,0x8000000000008003,0x8000000000008002,0x8000000000000080,0x800a,0x800000008000000a,0x8000000080008081,0x8000000000008080,0x80000001,0x8000000080008008]
    r=[[0,36,3,41,18],[1,44,10,45,2],[62,6,43,15,61],[28,55,25,21,56],[27,20,39,8,14]]
    M=(1<<64)-1
    rot=lambda x,n:((x<<n)|(x>>(64-n)))&M if n else x
    rate=136; b=bytearray(b); b.append(1)
    while len(b)%rate: b.append(0)
    b[-1]|=0x80
    s=[[0]*5 for _ in range(5)]
    for off in range(0,len(b),rate):
        blk=b[off:off+rate]
        for i in range(rate//8):
            s[i%5][i//5]^=int.from_bytes(blk[8*i:8*i+8],'little')
        for rc in RC:
            C=[s[x][0]^s[x][1]^s[x][2]^s[x][3]^s[x][4] for x in range(5)]
            D=[C[(x-1)%5]^rot(C[(x+1)%5],1) for x in range(5)]
            s=[[s[x][y]^D[x] for y in range(5)] for x in range(5)]
            B=[[0]*5 for _ in range(5)]
            for x in range(5):
                for y in range(5):
                    B[y][(2*x+3*y)%5]=rot(s[x][y],r[x][y])
            s=[[B[x][y]^((~B[(x+1)%5][y])&B[(x+2)%5][y]) for y in range(5)] for x in range(5)]
            s[0][0]^=rc
    out=b''.join(s[i%5][i//5].to_bytes(8,'little') for i in range(4))
    return out
names={}
for root,_,files in os.walk(sys.argv[1]):
    for f in files:
        if not f.endswith('.json'): continue
        try: abi=json.load(open(os.path.join(root,f))).get('abi',[])
        except Exception: continue
        for e in abi if isinstance(abi,list) else []:
            if e.get('type')=='error':
                sig=e['name']+'('+','.join(i['type'] for i in e['inputs'])+')'
                names['0x'+keccak(sig.encode())[:4].hex()]=sig
text=' '.join(sys.argv[2:])
m=re.search(r'0x[0-9a-fA-F]{8,}',text.split('data:')[-1]) if 'data' in text else None
if m:
    d=m.group(0); print(names.get(d[:10].lower(), 'unknown '+d[:10]), d[10:74] if len(d)>10 else '')
else:
    print(text.strip()[:300])
