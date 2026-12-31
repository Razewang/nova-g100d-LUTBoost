"""Offline NOVA LUTBoost authoring, N9A1 encoder and batch CLI."""
import argparse
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
import os
import re
import zlib

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np
import gate_fit as gate

FIELDS = ("ID", "NAME", "GROUP", "ORDER", "BASE", "OPACITY", "AUTHOR", "VERSION", "DESC")
LIMITS = dict(ID=20, NAME=31, GROUP=23, AUTHOR=31, VERSION=15, DESC=95)
LABELS = dict(ID="唯一 ID", NAME="菜单名称", GROUP="分类", ORDER="排序", BASE="输入基底",
              OPACITY="不透明度", AUTHOR="作者", VERSION="版本", DESC="简介")
TAG = re.compile(r"^#\s*NOVA_(\w+)(?:[\t =]+(.*))?$", re.I | re.ASCII)
SHORT = re.compile(r"[a-zA-Z0-9_-]{1,8}")
NUM = re.compile(r"[+-]?(?:[0-9]+\.?[0-9]*|\.[0-9]+)(?:[eE][+-]?[0-9]+)?")
MAX_BYTES = 32 * 1024 * 1024
LIFT_SCALE = 0.875
LIFT_OFFSET = np.array([32., 16., 16.])
FOOTER = 248 * 18 + 13


@dataclass
class Job:
    source: Path
    stem: str
    meta: dict
    size: int
    tagged: bool
    fitted: bool
    stamp: tuple

    @property
    def filename(self):
        return self.stem.upper() + ".CUB"


def stamp(path):
    info = path.stat()
    if info.st_size > MAX_BYTES:
        raise ValueError("单文件需小于 32 MiB")
    return info.st_size, info.st_mtime_ns


def unquote(value):
    if len(value) >= 2 and value[0] == value[-1] == '"':
        return value[1:-1]
    return value


def tags(lines):
    values = {}
    for line in lines:
        m = TAG.fullmatch(line.strip())
        if m and m[1].upper() in (*FIELDS, "FIT"):
            key = m[1].upper()
            if key in values:
                raise ValueError(f"文件头重复 #NOVA_{key}")
            values[key] = unquote((m[2] or "").strip())
    return values


def inspect(path):
    """Read header only. Keep omitted opacity distinct from an explicit 100%."""
    path = Path(path).resolve()
    info = stamp(path)
    if path.suffix.lower() not in (".cub", ".cube", ".vlt"):
        raise ValueError("请选择 .cube、.cub 或 .vlt 三维色表")
    head = []
    with path.open("r", encoding="utf-8-sig") as f:
        for line in f:
            t = line.strip()
            if t and t[0] in "0123456789.-+":
                break
            head.append(t)
    known = tags(head)
    size = 0
    for line in head:
        words = line.partition("#")[0].split()
        if not words:
            continue
        if words[0].upper().startswith("LUT_1D"):
            raise ValueError("不支持 1D 或混合 1D / 3D 表")
        if words[0].upper() == "LUT_3D_SIZE":
            if size or len(words) != 2 or not re.fullmatch("[0-9]{1,2}", words[1]):
                raise ValueError("尺寸声明有误或重复")
            size = int(words[1])
    if not 2 <= size <= 65:
        raise ValueError("需要 LUT_3D_SIZE，支持 2 至 65")
    vlog = path.suffix.lower() == ".vlt" or any(
        re.match(r"#\s*LUMIXPHOTOSTYLE\s+V[-_ ]?LOG", s, re.I) for s in head)
    short = path.stem.upper()
    if not SHORT.fullmatch(short) or reserved(short):
        short = f"L{zlib.crc32(path.stem.encode()) & 0xfffffff:07X}"
    name = path.stem.encode()[:31].decode(errors="ignore").strip()
    fit = known.pop("FIT", "") == "N9A1"
    meta = dict(ID=short, NAME=name, GROUP="我的 LUT", ORDER="", BASE="VLOG" if vlog else "CAMERA",
                OPACITY="" if known else "100", AUTHOR="", VERSION="", DESC="")
    meta.update(known)
    meta["BASE"] = meta["BASE"].upper()
    return Job(path, short, meta, size, bool(known), fit, info)


def reserved(stem):
    return bool(re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", stem.upper()))


def validate(job):
    m = job.meta
    if not SHORT.fullmatch(job.stem) or reserved(job.stem):
        raise ValueError("短文件名限 1–8 位英数字、_ 或 -，避开系统保留名")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{1,20}", m["ID"]):
        raise ValueError("ID 限 1–20 位英数字、点、_ 或 -")
    if not m["NAME"].strip() or not m["GROUP"].strip():
        raise ValueError("菜单名称和分类必填")
    if m["BASE"] not in ("CAMERA", "VLOG"):
        raise ValueError("基底需为 CAMERA 或 VLOG")
    for key, limit in (("ORDER", 65535), ("OPACITY", 100)):
        s = m[key]
        if s and (not re.fullmatch(r"[0-9]{1,5}", s) or int(s) > limit):
            raise ValueError(f"{LABELS[key]}应为 0–{limit} 的整数或留空")
    for key, limit in LIMITS.items():
        s = m[key]
        if s != s.strip() or any(ord(c) < 32 or ord(c) == 127 or ord(c) > 65535 for c in s):
            raise ValueError(f"{LABELS[key]}请用单行文字，去掉首尾空格、控制符和表情")
        if len(s.encode()) > limit:
            raise ValueError(f"{LABELS[key]}超过 {limit} 个 UTF-8 字节")


def prepare(jobs, folder):
    """Preflight the entire batch, including collisions with an existing card library."""
    if not jobs:
        raise ValueError("请先导入 LUT")
    names, ids = set(), set()
    if folder.exists():
        for p in folder.iterdir():
            if p.suffix.lower() != ".cub" or not p.is_file():
                continue
            names.add(p.name.upper())
            with p.open("rb") as f:
                header = f.read(2048).decode("utf-8-sig", errors="ignore")
            for line in header.splitlines():
                m = TAG.fullmatch(line.strip())
                if m and m[1].upper() == "ID":
                    ids.add(unquote((m[2] or "").strip()).upper())
    if len(names) + len(jobs) > 128:
        raise ValueError("相机最多扫描 128 个 CUB，请减少数量或选择空目录")
    for job in jobs:
        try:
            validate(job)
            if job.filename in names:
                raise ValueError(f"{job.filename} 已存在或重名，请改短文件名或换空目录")
            uid = job.meta["ID"].upper()
            if uid in ids:
                raise ValueError(f"ID {uid} 重复，机内会跳过冲突的所有表")
            ids.add(uid)
            names.add(job.filename)
        except ValueError as exc:
            raise ValueError(f"{job.source.name} · {exc}") from exc


def parse(job):
    """Validate before fitting. Keep CUBE sample bytes, comments, TITLE and domain."""
    if job.stamp != stamp(job.source):
        raise ValueError("源文件已变化，请重新导入")
    data = job.source.read_bytes().removeprefix(b"\xef\xbb\xbf")
    if b"\0" in data:
        raise ValueError("需要 UTF-8 文本色表")
    eol = b"\r\n" if b"\r\n" in data else b"\n"
    if b"\r" in data.replace(b"\r\n", b""):
        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        eol = b"\n"
    n = job.size
    rows = np.empty((n**3, 3))
    pre, body, domain = [], [], {}
    count, size_seen = 0, False
    for no, line in enumerate(data.splitlines(keepends=True), 1):
        raw = line.strip()
        if not raw or raw.startswith(b"#"):
            if raw.startswith((b"#N9:", b"#N9!")):
                continue
            tag = TAG.fullmatch(raw.decode())
            if tag and tag[1].upper() in (*FIELDS, "FIT"):
                if count:
                    raise ValueError(f"第 {no} 行的 NOVA 标签应放在文件头")
                continue
            (body if count else pre).append(line)
            continue
        pure = line.partition(b"#")[0].strip()
        if len(line.partition(b"#")[0].rstrip(b"\r\n")) >= 255:
            raise ValueError(f"第 {no} 行超过机内行长限制")
        t = pure.decode().split()
        key = t[0].upper()
        if key == "LUT_3D_SIZE":
            if size_seen or count or t[1:] != [str(n)]:
                raise ValueError("尺寸声明重复、有误或位置错误")
            size_seen = True
            # Move the size to the front so even long vendor headers fit the SD scanner.
            if b"#" in line:
                pre.append(b"#" + line.partition(b"#")[2])
        elif key in ("DOMAIN_MIN", "DOMAIN_MAX", "LUT_3D_INPUT_RANGE"):
            if count or key in domain or len(t) != (3 if key == "LUT_3D_INPUT_RANGE" else 4):
                raise ValueError(f"第 {no} 行定义域重复或有误")
            if not all(NUM.fullmatch(s) for s in t[1:]):
                raise ValueError(f"第 {no} 行定义域不是数值")
            domain[key] = np.array(t[1:], float)
            pre.append(line)
        elif key == "TITLE" and not count:
            pre.append(line)
        elif size_seen and len(t) == 3 and all(NUM.fullmatch(s) for s in t):
            if count >= len(rows):
                raise ValueError("RGB 数据行过多")
            rows[count] = t
            count += 1
            body.append(line)
        else:
            raise ValueError(f"第 {no} 行不是有效的 RGB 三元组或支持的指令")
    if count != len(rows):
        raise ValueError(f"需要 {len(rows)} 行 RGB，实际 {count} 行")
    if "LUT_3D_INPUT_RANGE" in domain:
        if len(domain) != 1:
            raise ValueError("请只使用一种定义域声明")
        a, b = domain["LUT_3D_INPUT_RANGE"]
        lo, hi = np.full(3, a), np.full(3, b)
    else:
        lo = domain.get("DOMAIN_MIN", np.zeros(3))
        hi = domain.get("DOMAIN_MAX", np.ones(3))
    if job.source.suffix.lower() == ".vlt" and rows.max() > 2:
        if rows.min() < 0 or rows.max() > 4095 or not np.equal(rows, np.floor(rows)).all():
            raise ValueError("VLT 整数应为 0–4095")
        rows /= 4095
        if hi.max() > 2:
            lo, hi = lo / 4095, hi / 4095
        pre = [p for p in pre if not p.strip().upper().startswith((b"DOMAIN_", b"LUT_3D_INPUT_RANGE"))]
        pre += [(k + " " + " ".join(map(str, v))).encode() + eol
                for k, v in (("DOMAIN_MIN", lo), ("DOMAIN_MAX", hi))]
        body = [(b"%.9g %.9g %.9g" % tuple(row)) + eol for row in rows]
    if not np.isfinite(rows).all() or rows.min() < -2 or rows.max() >= 2:
        raise ValueError("RGB 需在机内 Q14 范围内（-2 至小于 2），且均为有限数")
    if (not np.isfinite([lo, hi]).all() or np.max(np.abs([lo, hi])) > 100 or
            np.any(hi - lo < 1 / 65536) or np.any(hi - lo > 255)):
        raise ValueError("定义域范围有误，请检查 DOMAIN_MIN / MAX")
    # Keep TITLE and vendor comments in their original relative order.
    payload = f"LUT_3D_SIZE {n}".encode() + eol + b"".join(pre) + b"".join(body)
    if not payload.endswith(b"\n"):
        payload += eol
    return (rows.reshape(n, n, n, 3), lo, hi), payload, eol


def header(meta, eol, optimize):
    lines = []
    for k in FIELDS:
        v = meta[k]
        if not v and k in ("ORDER", "OPACITY"):
            continue
        if not v or v.startswith("=") or (v.startswith('"') and v.endswith('"')):
            v = '"' + v + '"'
        lines.append(f"#NOVA_{k} {v}".encode() + eol)
    if optimize:
        lines.append(b"#NOVA_FIT N9A1" + eol)
    return b"".join(lines)


@lru_cache(maxsize=3)
def samples(vlog, lift):
    pts, weights = gate.photo_points(vlog or lift)
    if lift:
        # Only the photo histogram represents recorded V-Log. Uniform samples
        # are already distributed over the input of the hardware lattice.
        rgb = pts[:-gate.UNIFORM]
        rgb[:] = (rgb - LIFT_OFFSET) / LIFT_SCALE
    return pts, weights


def mapper(cube, lift):
    f = gate.target(cube)
    return (lambda p: f(LIFT_OFFSET + LIFT_SCALE * p)) if lift else f


def fit_tables(cube, base):
    # No opacity pre-blend. NOVA handles user overrides after selecting a table.
    return tuple(gate.fit(mapper(cube, lift), *samples(base == "VLOG", lift),
                          vlog=lift or base == "VLOG")
                 for lift in (False, True))


def fnv(data):
    value = 0x811c9dc5
    for b in data:
        value = ((value ^ b) * 16777619) & 0xffffffff
    return value


def encode(job, optimize=True):
    validate(job)
    cube, payload, eol = parse(job)
    data = header(job.meta, eol, optimize) + payload
    if optimize:
        raw = np.stack(fit_tables(cube, job.meta["BASE"])).reshape(18, 243)
        data += b"".join(b"#N9:" + (row + 48).tobytes() + b"\n" for row in raw)
        data += f"#N9!{fnv(data):08X}\n".encode()
    if len(data) > MAX_BYTES:
        raise ValueError("导出超过 32 MiB，请缩小源文件")
    return data


def decode_tables(data):
    footer = data[-FOOTER:]
    if len(footer) != FOOTER or footer[-13:] != f"#N9!{fnv(data[:-13]):08X}\n".encode():
        raise ValueError("N9 校验失败")
    rows = np.frombuffer(footer[:-13], dtype=np.uint8).reshape(18, 248)
    values = rows[:, 4:-1] - 48
    if not (rows[:, :4] == list(b"#N9:")).all() or (rows[:, -1] != 10).any() or values.max() > 63:
        raise ValueError("N9 数据异常")
    return values.reshape(2, 729, 3)


def save(job, folder, optimize=True):
    data = encode(job, optimize)
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / job.filename
    stream = dest.open("xb")
    try:
        with stream:
            stream.write(data)
        if dest.read_bytes() != data:
            raise OSError("写入后校验失败")
    except BaseException:
        dest.unlink(missing_ok=True)
        raise
    return dest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="+", type=Path)
    parser.add_argument("-o", "--out", type=Path, required=True, help="直接输出 CUB 的目录")
    parser.add_argument("--plain", action="store_true", help="仅编辑文字，不加 N9 表")
    parser.add_argument("--stem", help="8.3 文件主名（单个输入）")
    for k in FIELDS:
        parser.add_argument("--" + k.lower(), help=LABELS[k])
    args = parser.parse_args()
    try:
        jobs = [inspect(p) for p in args.sources]
        overrides = {k: getattr(args, k.lower()) for k in FIELDS if getattr(args, k.lower()) is not None}
        if len(jobs) > 1 and (args.stem or "ID" in overrides):
            parser.error("短文件名和 ID 只能为单个输入指定")
        for job in jobs:
            job.meta.update(overrides)
            job.stem = args.stem or job.stem
        prepare(jobs, args.out)
        for job in jobs:
            print(save(job, args.out, not args.plain), flush=True)
    except (ValueError, OSError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
