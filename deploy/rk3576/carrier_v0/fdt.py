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


def layout(data):
    """Return node/property storage and first-child offsets for in-place edits.

    Node entries are (token offset, name offset, first-property offset).
    Property entries are (token offset, value offset, byte length, name offset).
    The parser is for the same trusted, hash-checked FDT inputs as ``nodes``.
    """
    h = struct.unpack('>10I', data[:40])
    strings = data[h[3]:h[3] + h[8]]
    pos = h[2]
    stack, node_records, properties, children = [], {}, {}, {}
    while True:
        at = pos
        token = struct.unpack_from('>I', data, pos)[0]
        pos += 4
        if token == 1:
            if stack:
                children.setdefault('/'.join(stack), at)
            end = data.index(0, pos)
            stack.append(data[pos:end].decode())
            node_records['/'.join(stack)] = (at, pos, (end + 4) & ~3)
            pos = (end + 4) & ~3
        elif token == 2:
            children.setdefault('/'.join(stack), at)
            stack.pop()
        elif token == 3:
            length, name_offset = struct.unpack_from('>II', data, pos)
            pos += 8
            name = strings[name_offset:strings.index(0, name_offset)].decode()
            properties['/'.join(stack), name] = (at, pos, length, name_offset)
            pos = (pos + length + 3) & ~3
        elif token == 9:
            return node_records, properties, children
        elif token != 4:
            raise ValueError(token)
