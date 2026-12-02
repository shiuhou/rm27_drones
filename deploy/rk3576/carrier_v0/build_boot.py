"""Reproduce the hardware-tested 2026-12-01 boot with fixed DT node offsets.

Specific to the original boot SHA-256 checked below and RM27 carrier V0 wiring.
Preserves original FIT header, kernel and U-Boot resource; patches Linux DT only.
Padded okay/fail status values and renamed properties keep DT structure stable.
Run with ordinary Python (without -O); assertions verify the transformation.
No shell commands, device access, flashing, reboot or credentials are involved.
"""
from pathlib import Path
import argparse
import hashlib
import json
import struct

from fdt import nodes, cells

parser = argparse.ArgumentParser(description='Offline builder for the verified YR7635 Debian 6.1.141 + RM27 V0 boot; never flashes a board.')
parser.add_argument('--original', type=Path, required=True, help='Full original 64 MiB boot partition backup')
parser.add_argument('--output', type=Path, required=True, help='New directory; existing paths are rejected')
args = parser.parse_args()
if not __debug__:
    parser.error('Run without -O so all payload and structure assertions remain enabled.')
original = args.original.read_bytes()
if hashlib.sha256(original).hexdigest() != 'f4b93d7ca46566ba7fbc8541f1d080ade025616da52c39919130706373cd9338':
    parser.error('Original boot differs from the verified BSP. Recheck board/BSP; do not bypass this guard.')
fs = nodes(original)
pr = fs['/images/fdt']
off = cells(pr['data-position'])[0]
size = cells(pr['data-size'])[0]
base = original[off:off + size]
if args.output.exists():
    parser.error('Output already exists; choose a new directory.')
p = args.output
d = bytearray(base)
h = struct.unpack('>10I', d[:40])
strings = d[h[3]:h[3] + h[8]]
pos = h[2]
stack = []
records = {}
node_offsets = {}
while True:
    at = pos
    t = struct.unpack_from('>I', d, pos)[0]
    pos += 4
    if t == 1:
        e = d.index(0, pos)
        stack.append(d[pos:e].decode())
        pos = e + 4 & ~3
        node_offsets['/'.join(stack)] = at - h[2]
    elif t == 2:
        stack.pop()
    elif t == 3:
        n, o = struct.unpack_from('>II', d, pos)
        pos += 8
        k = strings[o:strings.index(0, o)].decode()
        records['/'.join(stack), k] = (pos, n, at)
        pos = pos + n + 3 & ~3
    elif t == 9:
        break
    elif t != 4:
        raise ValueError(t)

def put(path, key, b):
    pos, n, _ = records[path, key]
    assert len(b) <= n
    d[pos:pos + n] = b + b'\x00' * (n - len(b))

def u32(path, key, *v):
    put(path, key, struct.pack('>' + str(len(v)) + 'I', *v))
ns = nodes(base)

def ph(path):
    return cells(ns[path]['phandle'])[0]
m = '/mmc@2a320000'
put(m, 'status', b'okay\x00')
u32(m, 'pinctrl-0', *[ph('/pinctrl/sdmmc1/sdmmc1m1-' + x) for x in ('bus4', 'clk', 'cmd')])
u32(m, 'max-frequency', 50000000)
newname = b'no-1-8-v\x00'
nameoff = len(strings)
_, n, at = records[m, 'sd-uhs-sdr104']
assert n == 0
struct.pack_into('>I', d, at + 8, nameoff)
d.extend(newname)
struct.pack_into('>I', d, 4, len(d))
struct.pack_into('>I', d, 32, len(strings) + len(newname))
put('/sdio-pwrseq', 'status', b'okay\x00')
u32('/sdio-pwrseq', 'reset-gpios', ph('/pinctrl/gpio@27320000'), 21, 1)
u32('/pinctrl/wireless-wlan/wifi-poweren-gpio', 'rockchip,pins', 0, 21, 0, ph('/pinctrl/pcfg-pull-none'))
for path in ('/wireless-wlan', '/wireless-bluetooth', '/dsi@27d80000/panel@0'):
    put(path, 'status', b'fail\x00')
put('/pcie@2a200000', 'status', b'fail\x00')
for sensor in ('/i2c@2ae80000/ov13850_3@10', '/i2c@2ae80000/gc05a2_3@37'):
    put(sensor, 'status', b'fail\x00')
for oldname, newname in [('sbu1-dc-gpios', 'rm27,unused-sbu1'), ('sbu2-dc-gpios', 'rm27,unused-sbu2')]:
    _, _, at = records['/phy@2b010000', oldname]
    noff = len(d) - h[3]
    struct.pack_into('>I', d, at + 8, noff)
    d.extend(newname.encode() + b'\x00')
struct.pack_into('>I', d, 4, len(d))
struct.pack_into('>I', d, 32, len(d) - h[3])
new = nodes(d)
changes = {}
for path, pr in ns.items():
    for key in set(pr) | set(new[path]):
        a = pr.get(key)
        b = new[path].get(key)
        if a != b:
            changes[path + '/' + key] = {'before': None if a is None else a.hex(), 'after': None if b is None else b.hex()}
assert len(changes) == 18
assert struct.unpack_from('>I', d, 8)[0] == h[2] and struct.unpack_from('>I', d, 12)[0] == h[3] and (struct.unpack_from('>I', d, 36)[0] == h[9])
assert d[h[3]:h[3] + len(strings)] == strings
fit = bytearray(original)
fs = nodes(fit)
off = cells(fs['/images/fdt']['data-position'])[0]
lim = cells(fs['/images/kernel']['data-position'])[0]
assert off + len(d) <= lim
fit[off:off + len(d)] = d
fh = struct.unpack('>10I', fit[:40])
pos = fh[2]
ss = fit[fh[3]:fh[3] + fh[8]]
stack = []
while True:
    t = struct.unpack_from('>I', fit, pos)[0]
    pos += 4
    if t == 1:
        e = fit.index(0, pos)
        stack.append(fit[pos:e].decode())
        pos = e + 4 & ~3
    elif t == 2:
        stack.pop()
    elif t == 3:
        n, o = struct.unpack_from('>II', fit, pos)
        pos += 8
        k = ss[o:ss.index(0, o)].decode()
        path = '/'.join(stack)
        if (path, k) == ('/images/fdt', 'data-size'):
            fit[pos:pos + 4] = struct.pack('>I', len(d))
        if (path, k) == ('/images/fdt/hash', 'value'):
            fit[pos:pos + 32] = hashlib.sha256(d).digest()
        pos = pos + n + 3 & ~3
    elif t == 9:
        break
    elif t != 4:
        raise ValueError(t)
assert fit[:40] == original[:40] and fit[lim:] == original[lim:]
fn = nodes(fit)
for name in ('fdt', 'kernel', 'resource'):
    pr = fn['/images/' + name]
    o = cells(pr['data-position'])[0]
    sz = cells(pr['data-size'])[0]
    assert hashlib.sha256(fit[o:o + sz]).digest() == fn['/images/' + name + '/hash']['value']
if hashlib.sha256(fit).hexdigest() != '0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395':
    raise ValueError('Output differs from the hardware-tested boot')
p.mkdir(parents=True, exist_ok=False)
(p / 'carrier-stable-nodes.dtb').write_bytes(d)
(p / 'carrier-stable-nodes.img').write_bytes(fit)
manifest = {'sha256': hashlib.sha256(fit).hexdigest(), 'original_sha256': hashlib.sha256(original).hexdigest(), 'bytes': len(fit), 'dt_bytes': len(d), 'dt_structure_size_and_all_node_offsets_preserved': True, 'original_resource_and_kernel_preserved': True, 'changes': changes}
(p / 'stable-nodes-validation.json').write_text(json.dumps(manifest, indent=2) + '\n')
print(manifest['sha256'], len(d), 'node offsets stable; 18 semantic changes; hashes valid')
