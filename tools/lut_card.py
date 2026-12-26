"""Write one self-describing NOVA .CUB without resampling its RGB data."""
import argparse
import re
from pathlib import Path


def encode_lut(source, *, name, group, base, uid, order=65535, opacity=100,
               author="", version="", desc=""):
    if base not in ("VLOG", "CAMERA"):
        raise ValueError("Use VLOG or CAMERA for the input base")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,20}", uid):
        raise ValueError("ID must be 1-20 ASCII letters, digits, dots, underscores or hyphens")
    if not (0 <= order <= 65535 and 0 <= opacity <= 100):
        raise ValueError("ORDER must be 0-65535 and OPACITY 0-100")
    if not group.strip() or not name.strip():
        raise ValueError("Empty name or group")
    values = dict(ID=uid, NAME=name, GROUP=group, ORDER=str(order), BASE=base,
                  OPACITY=str(opacity), AUTHOR=author, VERSION=version, DESC=desc)
    for k, v in values.items():
        if any(ord(c) < 32 or ord(c) == 127 or ord(c) > 65535 for c in v):
            raise ValueError(f"Use plain single-line BMP text for {k}")
        limit = dict(NAME=31, GROUP=23, AUTHOR=31, VERSION=15, DESC=95).get(k, 20)
        if len(v.encode("utf8")) > limit or v != v.strip() or v.startswith("="):
            raise ValueError(f"{k} needs trimmed text up to {limit} UTF-8 bytes")
    source = source.removeprefix(b'\xef\xbb\xbf')
    lines = source.splitlines(keepends=True)
    header = []
    size = None
    rows = 0
    for line in lines:
        text = line.strip()
        if text.startswith(b"#") and text[1:].lstrip().upper().startswith(b"NOVA_"):
            raise ValueError("Already tagged. Edit the existing #NOVA_ lines instead.")
        if not text or text.startswith(b"#"):
            continue
        if text.upper().startswith(b"LUT_1D_SIZE"):
            raise ValueError("1D shaper tables are not supported")
        if text.upper().startswith(b"LUT_3D_SIZE"):
            size = int(text.split()[1])
        if text[:1] in b"0123456789.+-":
            columns = text.split(b"#", 1)[0].split()
            if len(columns) != 3 or not all(re.fullmatch(rb"[+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?", v)
                                            for v in columns):
                raise ValueError("Expected three numeric columns per LUT row")
            rows += 1
    if size is None or not 2 <= size <= 65 or rows != size**3:
        raise ValueError(f"Expected a complete 3D LUT, found size {size} and {rows} nodes")
    eol = b"\r\n" if b"\r\n" in source else b"\n"
    for k, v in values.items():
        header.append(("#NOVA_" + k + " " + (v or '""')).encode("utf8") + eol)
    # Preserve the original TITLE, Panasonic hint, domain and every sample byte.
    return b"".join(header) + source


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    for key in ("name", "group", "id"):
        parser.add_argument("--" + key, required=True)
    parser.add_argument("--base", choices=("VLOG", "CAMERA"), required=True)
    parser.add_argument("--opacity", type=int, default=100)
    parser.add_argument("--order", type=int, default=65535)
    for key in ("desc", "author", "version"):
        parser.add_argument("--" + key, default="")
    args = parser.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,8}\.[Cc][Uu][Bb]", args.output.name):
        parser.error("Use an 8.3 short filename such as FILM01.CUB")
    try:
        data = encode_lut(args.source.read_bytes(), name=args.name, group=args.group,
                          base=args.base, uid=args.id, order=args.order, opacity=args.opacity,
                          desc=args.desc, author=args.author, version=args.version)
        with args.output.open("xb") as out:
            out.write(data)
    except (OSError, ValueError) as err:
        parser.error(str(err))
    print(args.output, len(data))


if __name__ == "__main__":
    main()
