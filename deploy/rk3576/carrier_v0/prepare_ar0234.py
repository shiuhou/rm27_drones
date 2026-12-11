"""Prepare an AR0234 driver kit and CAM0 boot candidate offline; never deploy.

Only accepts the pinned Rockchip driver and the verified V0 Wi-Fi boot.
Preserves DT structure/node offsets, FIT header, kernel and U-Boot resource.
Large upstream source and generated files remain outside Git.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct
import subprocess

from fdt import cells, layout, nodes

SOURCE_SHA256 = '672b7429befdf9bb81b6aedc18ac25d0a6405bb002a7cb3dbb2cc8a0029a4a75'
BASELINE_SHA256 = '0df83ba8f81f0e39689f8c3c00b2058328784d87035519bea3eee1e7c9905395'
SOURCE_COMMIT = 'fff153fe57d6a2b7b2fd13e217998063eabc9381'
REFERENCE_COMMIT = '1eb3f7c3e112f0e7b38dd8ef9631756f7a6d609c'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def build_boot(original):
    fit_nodes = nodes(original)
    offset = cells(fit_nodes['/images/fdt']['data-position'])[0]
    size = cells(fit_nodes['/images/fdt']['data-size'])[0]
    dt = bytearray(original[offset:offset + size])
    before = nodes(dt)
    node_records, props, children = layout(dt)
    a, b = '/i2c@2ac90000', '/i2c@2acb0000'
    old, new = a + '/imx415_3@37', b + '/ar0234@10'
    sensor_ep = old + '/port/endpoint'
    peer = next(path for path, values in before.items()
                if values.get('phandle') == before[sensor_ep]['remote-endpoint'])
    assert peer == '/csi2-dcphy0/ports/port@0/endpoint@1'
    assert before[peer]['remote-endpoint'] == before[sensor_ep]['phandle']

    def put(path, key, value):
        at, pos, length, _ = props[path, key]
        assert len(value) <= length, (path, key)
        if key == 'status' and len(value) != length:
            old_space = (length + 3) & ~3
            new_space = (len(value) + 3) & ~3
            struct.pack_into('>I', dt, at + 4, len(value))
            dt[pos:pos + new_space] = value + b'\0' * (new_space - len(value))
            dt[pos + new_space:pos + old_space] = struct.pack('>I', 4) * ((old_space - new_space) // 4)
            return
        dt[pos:pos + length] = value + b'\0' * (length - len(value))

    def rename(path, name):
        _, start, end = node_records[path]
        value = name.encode() + b'\0'
        assert (len(value) + 3) & ~3 == end - start
        dt[start:end] = value + b'\0' * (end - start - len(value))

    # Use the populated I2C6 storage slot for native I2C8_M1 without shifting
    # any nodes. Controller resources/phandles follow hardware addresses.
    assert set(before[a]) == set(before[b])
    rename(a, 'i2c@2acb0000')
    rename(b, 'i2c@2ac90000')
    for key in before[a]:
        if key != 'status':
            put(a, key, before[b][key])
            put(b, key, before[a][key])
    put(a, 'status', b'okay\0')
    put(b, 'status', b'fail\0')
    put(a, 'pinctrl-0', before['/pinctrl/i2c8/i2c8m1-xfer']['phandle'])
    rename(old, 'ar0234@10')

    values = dict(before[old])
    values.update({
        'compatible': b'onnn,ar0234cs\0',
        'status': b'okay\0',
        'reg': struct.pack('>I', 0x10),
        'rockchip,camera-module-name': b'RM27-AR0234\0',
        'rockchip,camera-module-lens-name': b'UNKNOWN\0',
    })
    # The module connector supplies +3V3; these vendor sensor rail/PWDN
    # descriptions are not measurements of the installed module's rails.
    for key in ('avdd-supply', 'power-gpios', 'pwdn-gpios'):
        values.pop(key)
    start = node_records[old][2]
    packed = bytearray()
    for key, value in values.items():
        packed += struct.pack('>III', 3, len(value), props[old, key][3])
        packed += value + b'\0' * (-len(value) % 4)
    space = children[old] - start
    assert len(packed) <= space and (space - len(packed)) % 4 == 0
    dt[start:children[old]] = packed + struct.pack('>I', 4) * ((space - len(packed)) // 4)
    for path in (sensor_ep, peer):
        at, pos, length, _ = props[path, 'data-lanes']
        assert length == 16 and cells(before[path]['data-lanes']) == (1, 2, 3, 4)
        struct.pack_into('>I', dt, at + 4, 8)
        dt[pos:pos + 8] = struct.pack('>II', 1, 2)
        dt[pos + 8:pos + 16] = struct.pack('>II', 4, 4)  # FDT_NOP padding

    def mapped(path):
        if path == old or path.startswith(old + '/'):
            return new + path[len(old):]
        if path == a or path.startswith(a + '/'):
            return b + path[len(a):]
        if path == b:
            return a
        return path

    for key, value in before['/__symbols__'].items():
        path = value.rstrip(b'\0').decode()
        target = mapped(path) if path not in (a, b) else path
        if target != path:
            put('/__symbols__', key, target.encode() + b'\0')

    after = nodes(dt)
    new_records, _, _ = layout(dt)
    assert len(node_records) == len(new_records)
    for path, (pos, _, _) in node_records.items():
        assert new_records[mapped(path)][0] == pos, path
    for value in after['/__symbols__'].values():
        assert value.rstrip(b'\0').decode() in after
    assert cells(after[new]['reset-gpios']) == (
        cells(before['/pinctrl/gpio@2ae30000']['phandle'])[0], 15, 1)
    assert after[new]['pinctrl-0'] == before['/pinctrl/cam_clk0/cam_clk0m0-clk0']['phandle']
    assert after[b]['reg'] == before[b]['reg']
    assert after[b]['clocks'] == before[b]['clocks']
    assert cells(after[b]['pinctrl-0']) == cells(before['/pinctrl/i2c8/i2c8m1-xfer']['phandle'])
    endpoint = after[new + '/port/endpoint']
    assert endpoint['remote-endpoint'] == after[peer]['phandle']
    assert after[peer]['remote-endpoint'] == endpoint['phandle']
    assert cells(endpoint['data-lanes']) == cells(after[peer]['data-lanes']) == (1, 2)
    allowed = {a, b, old, sensor_ep, peer, '/__symbols__'}
    changes = []
    for path, properties in before.items():
        target = mapped(path)
        for key in sorted(properties.keys() | after[target].keys()):
            if properties.get(key) != after[target].get(key):
                assert path in allowed, (path, key)
                changes.append({'baseline_path': path, 'candidate_path': target, 'property': key})
    for path in ('/mmc@2a320000', '/sdio-pwrseq', '/wireless-wlan',
                 '/wireless-bluetooth', '/phy@2b010000', '/pcie@2a200000'):
        assert after[path] == before[path], path

    fit = bytearray(original)
    fit[offset:offset + size] = dt
    _, fit_props, _ = layout(fit)
    _, hash_pos, length, _ = fit_props['/images/fdt/hash', 'value']
    assert length == 32
    fit[hash_pos:hash_pos + 32] = hashlib.sha256(dt).digest()
    assert fit[:40] == original[:40]
    fit_after = nodes(fit)
    for part in ('fdt', 'kernel', 'resource'):
        properties = fit_after['/images/' + part]
        pos = cells(properties['data-position'])[0]
        length = cells(properties['data-size'])[0]
        assert hashlib.sha256(fit[pos:pos + length]).digest() == fit_after['/images/' + part + '/hash']['value']
        if part != 'fdt':
            assert fit[pos:pos + length] == original[pos:pos + length]
    # Only Linux DT payload and its FIT digest may differ, including boot padding.
    reconstructed = bytearray(fit)
    reconstructed[offset:offset + size] = original[offset:offset + size]
    reconstructed[hash_pos:hash_pos + 32] = original[hash_pos:hash_pos + 32]
    assert reconstructed == original
    return bytes(fit), bytes(dt), {
        'sensor_path': new, 'adapter': 8, 'candidate_i2c_address': '0x10',
        'candidate_id': '0x0A56 at register 0x3000, BE16',
        'data_lanes': [1, 2], 'receiver_endpoint': peer,
        'cam0_clock_request_hz': 24000000,
        'all_node_offsets_preserved': True, 'all_symbols_resolve': True,
        'all_other_DT_properties_unchanged': True,
        'wifi_nodes_unchanged': True, 'kernel_resource_unchanged': True,
        'changes': changes, 'hardware_qualified': False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--baseline-boot', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not __debug__:
        parser.error('Do not use -O: validation assertions must run.')
    if args.output.exists():
        parser.error('Output already exists; choose a new directory.')
    source, baseline = args.source.read_bytes(), args.baseline_boot.read_bytes()
    if digest(source) != SOURCE_SHA256:
        parser.error('Driver source differs from the pinned reference.')
    if digest(baseline) != BASELINE_SHA256:
        parser.error('Boot differs from the verified V0 Wi-Fi baseline.')
    image, dt, validation = build_boot(baseline)
    args.output.mkdir(parents=True)
    driver = args.output / 'driver'
    driver.mkdir()
    (driver / 'ar0234.c').write_bytes(source)
    patch = Path(__file__).with_name('ar0234-rk3576.patch').resolve()
    result = subprocess.run(['patch', '--batch', '--fuzz=0', '-p1', '-i', str(patch)],
                            cwd=driver, capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
    (driver / 'ar0234.c').rename(driver / 'rm27_ar0234.c')
    (driver / 'Makefile').write_text('obj-m += rm27_ar0234.o\n')
    (args.output / 'cam0-ar0234.img').write_bytes(image)
    (args.output / 'cam0-ar0234.dtb').write_bytes(dt)
    manifest = {
        'scope': 'offline AR0234 CAM0 diagnostic candidate; no board access',
        'source_repo': 'https://github.com/DingWH03/ar0234_driver',
        'source_path': 'radxa_zero3/rk2410/drivers/media/i2c/ar0234.c',
        'source_commit': SOURCE_COMMIT, 'source_sha256': SOURCE_SHA256,
        'two_lane_register_reference_repo': 'https://github.com/Kurokesu/ar0234-rpi-driver',
        'two_lane_register_reference_commit': REFERENCE_COMMIT,
        'patch_sha256': digest(patch.read_bytes()),
        'adapted_source_sha256': digest((driver / 'rm27_ar0234.c').read_bytes()),
        'baseline_sha256': BASELINE_SHA256, 'boot_sha256': digest(image),
        'dt_sha256': digest(dt), 'boot_bytes': len(image),
        'candidate_mode': {'width': 1920, 'height': 1080, 'bits': 10,
                           'link_frequency_hz': 450000000, 'pixel_rate_hz': 180000000,
                           'hts_pixels': 2448, 'vts_lines': 2451,
                           'fps_computed': 180000000 / (2448 * 2451),
                           'measured': False, 'cfa': 'read customer-revision register at probe'},
        **validation,
    }
    (args.output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps({k: manifest[k] for k in ('boot_sha256', 'adapted_source_sha256', 'data_lanes', 'hardware_qualified')}, indent=2))


if __name__ == '__main__':
    main()
