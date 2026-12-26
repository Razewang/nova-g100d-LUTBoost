"""Build the S9 film-only NLUT and the matching look indices as one unit."""
import json
from pathlib import Path
import re
import struct


ROW = re.compile(r',(-?\d+),(\d+),(\d+),\{(-?\d+(?:,-?\d+){3})\},"([^"]*)"\},$')


def make_film_pack(upstream: Path, output: Path, source: Path) -> None:
    data = source.read_bytes()
    magic, total, size = struct.unpack_from('<4sHH', data)
    if magic != b'NLUT' or total < 175 or size != 2212 or len(data) != 8 + total*size:
        raise ValueError('Unexpected pack layout')
    records = [data[8+i*size:8+(i+1)*size] for i in range(total)]
    source_c = (upstream/'looks.c').read_text(encoding='utf8')
    prefix, listing = source_c.split('const look looks[]={\n')
    listing, suffix = listing.split('\n};', 1)
    rows = listing.splitlines()
    used = set()
    mains = variants = 0
    for row in rows:
        m = ROW.search(row)
        if not m:
            raise ValueError('Check upstream look record: '+row[:48])
        main, count = int(m[1]), int(m[3])
        var = [int(x) for x in m[4].split(',')]
        if count > 4 or any(x != -1 for x in var[count:]):
            raise ValueError('Unexpected variant list')
        if main == -1 and not count:
            continue
        if not all(0 <= x < total for x in [main, *var[:count]]):
            raise ValueError('Invalid LUT index')
        if records[main][:19].split(b'\0')[0] != m[5].encode():
            raise ValueError('Unexpected main table: '+m[5])
        mains += 1
        variants += count
        used.update([main, *var[:count]])
    if (len(rows), mains, variants, len(used)) != (96, 82, 93, 175):
        raise ValueError('Unexpected film database, review all references')
    indices = sorted(used)
    compact = {old: new for new, old in enumerate(indices)}
    compact[-1] = -1

    def rewrite(m):
        var = ','.join(str(compact[int(x)]) for x in m[4].split(','))
        return f',{compact[int(m[1])]},{m[2]},{m[3]},' + '{' + var + '},"' + m[5] + '"},'

    body = '\n'.join(ROW.sub(rewrite, row) for row in rows)
    (output/'looks.c').write_text(prefix+'const look looks[]={\n'+body+'\n};'+suffix, encoding='utf8')
    header = (upstream/'looks.h').read_text(encoding='utf8')
    header, n = re.subn(rf'(?m)^#define LOOKS_PACK_RECORDS {total}\b', '#define LOOKS_PACK_RECORDS 175', header)
    if n != 1:
        raise ValueError('Unexpected look count macro')
    payload = b''.join(records[i] for i in indices)
    # Index-based variants require the same record order; verify it at startup.
    check = 0x811c9dc5
    for byte in payload:
        check = ((check ^ byte) * 0x01000193) & 0xffffffff
    (output/'looks.h').write_text(header+f'\n#define FILM_PACK_FNV 0x{check:08x}u\n', encoding='utf8')
    (output/'film_indices.json').write_text(json.dumps(indices), encoding='ascii')
    binary = struct.pack('<4sHH', magic, len(indices), size) + payload
    (output/'NOVALUTS.BIN.tmp').write_bytes(binary)
    print('Film pack:', mains, 'main +', variants, 'variants,', len(binary), 'bytes')
