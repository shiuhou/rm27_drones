"""Minimal FDT parser for the hash-verified vendor FIT/DT payload."""
import struct

def nodes(data):
    h = struct.unpack('>10I', data[:40])
    pos = h[2]
    s = data[h[3]:h[3] + h[8]]
    stack = []
    out = {}
    while True:
        t = struct.unpack_from('>I', data, pos)[0]
        pos += 4
        if t == 1:
            e = data.index(0, pos)
            stack.append(data[pos:e].decode())
            pos = e + 4 & ~3
            out.setdefault('/'.join(stack), {})
        elif t == 2:
            stack.pop()
        elif t == 3:
            n, o = struct.unpack_from('>II', data, pos)
            pos += 8
            v = data[pos:pos + n]
            pos = pos + n + 3 & ~3
            k = s[o:s.index(0, o)].decode()
            out['/'.join(stack)][k] = v
        elif t == 9:
            break
        elif t != 4:
            raise ValueError(t)
    return out

def cells(b):
    return struct.unpack('>' + str(len(b) // 4) + 'I', b)
