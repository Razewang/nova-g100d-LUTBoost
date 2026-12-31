"""Generate optimized Fuji CUBs and paired thumbnails using the compiled app."""
from pathlib import Path
import json
import os
import sys

os.environ["OPENBLAS_NUM_THREADS"] = "1"
HERE = Path(__file__).resolve().parent


def verify(bridge, sd):
    sys.path[:0] = [str(bridge), str(HERE.parent/"studio")]
    import nova_lut as lut
    from test_card_lut import digest
    from test_browse import Browse, NAMES, LUTS, path, TARGET
    from verify import settings

    report = json.loads((HERE/"fit.json").read_text("utf-8"))
    assert digest((sd/"G100DLDR.BIN").read_bytes()) == report["image"]
    disk = {"A:\\NOVA.CFG":settings(), "A:\\NOVALUTS.BIN":(sd/"NOVALUTS.BIN").read_bytes()}
    jobs = [lut.inspect(HERE.parent/"presets/LUTS"/name) for name in NAMES]
    assert len(jobs) == 11 and len({j.meta["ID"].upper() for j in jobs}) == 11
    for j in jobs:
        data = lut.encode(j)
        assert digest(data) == report["tables"][j.stem]["file"], j.filename
        disk[LUTS+j.filename] = data
        (sd/"LUTS"/j.filename).write_bytes(data)
    cam = Browse(TARGET, disk)
    charts = {}
    for job in jobs:
        key = job.stem
        idx = cam.index[key]
        raw, lifted = lut.decode_tables(disk[LUTS+job.filename])
        cam.clear()
        cam.select(key)
        cam.tick(1200)
        charts[key] = cam.display(key)
        assert charts[key][:2] == (job.meta["NAME"], tuple(job.meta[k] for k in ("AUTHOR","VERSION","DESC")))
        cam.flush()
        assert cam.writes == [path(key)]
        cam.call("feat_lut_select", idx+1)
        assert cam.call("n9_active",idx) and cam.output(idx)[0] == lifted.tobytes()
        cam.call("feat_lut_set_base", idx, 0)
        assert cam.call("n9_active",idx) and cam.output(idx)[0] == raw.tobytes()
        assert not cam.conversions
        (sd/"LUTCACHE"/(key+".NLP")).write_bytes(disk[path(key)])
    warm = Browse(TARGET, disk)
    for key, expected in charts.items():
        warm.select(key)
        assert warm.display(key) == expected
    assert not warm.reads and not warm.conversions
    print("PASS N9 signed-off app, 11 dual tables, metadata, cold and warm charts")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    verify(*map(Path,sys.argv[1:]))
