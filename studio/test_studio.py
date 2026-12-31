"""Desktop format tests. Run with python -B -m unittest test_studio."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import numpy as np
import nova_lut as lut


def identity(n=2, white=1):
    return (f"LUT_3D_SIZE {n}\n" + "".join(
        f"{r*white/(n-1):g} {g*white/(n-1):g} {b*white/(n-1):g}\n"
        for b in range(n) for g in range(n) for r in range(n))).encode()


class Converter(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.folder = self.root / "LUTS"

    def load(self, data, name="input.cube"):
        p = self.root/name
        p.write_bytes(data)
        return lut.inspect(p)

    def test_nova_metadata(self):
        data = (b'\xef\xbb\xbf# nova_id="foo.1"\n#NOVA_NAME ' + "日光".encode() +
                b'\n#NOVA_GROUP Film\n#NOVA_BASE vlog\n#NOVA_AUTHOR ""\n'
                b'#NOVA_CUSTOM original\nTITLE "Day"\n#LUMIXPHOTOSTYLE VLOG\n' + identity())
        job = self.load(data.replace(b"\n", b"\r\n"), "日光.cub")
        self.assertEqual(job.meta["NAME"], "日光")
        self.assertEqual(job.meta["ID"], "foo.1")
        self.assertEqual(job.meta["OPACITY"], "")
        self.assertEqual(job.meta["BASE"], "VLOG")
        job.meta.update(NAME="晨光", GROUP="电影", ORDER="0", AUTHOR="小满", VERSION="v2.3",
                        DESC="=双引号和 # 号", OPACITY="0")
        out = lut.save(job, self.folder)
        exported = out.read_bytes()
        self.assertEqual(lut.inspect(out).meta, job.meta)
        self.assertIn(b"#NOVA_CUSTOM original", exported)
        self.assertIn(b"#LUMIXPHOTOSTYLE VLOG", exported)
        self.assertIn(b'TITLE "Day"', exported)
        self.assertEqual(exported.count(b"#N9:"), 18)
        tables = lut.decode_tables(exported)
        np.testing.assert_array_equal(tables[0], lut.gate.to6(lut.gate.GRID))
        self.assertEqual(lut.encode(lut.inspect(out)), exported)
        plain = lut.encode(lut.inspect(out), False)
        self.assertNotIn(b"#N9:", plain)
        self.assertNotIn(b"#NOVA_FIT", plain)
        self.assertIn(b"1 1 1\r\n", plain)
        self.assertNotEqual(tables[0].tobytes(), tables[1].tobytes())
        with self.assertRaises(ValueError):
            lut.decode_tables(exported[:-2]+b"!\n")
        with self.assertRaises(FileExistsError):
            lut.save(job, self.folder, False)

    def test_limits(self):
        job = self.load(identity())
        for key, val in dict(NAME="汉"*11, GROUP="汉"*8, AUTHOR="汉"*11, VERSION="字"*6,
                             DESC="字"*32, OPACITY="101", ORDER="-1", ID="a/b", BASE="LOG").items():
            with self.subTest(key=key), self.assertRaises(ValueError):
                previous, job.meta[key] = job.meta[key], val
                try:
                    lut.validate(job)
                finally:
                    job.meta[key] = previous
        job.meta.update(NAME="汉"*10+"a", GROUP="汉"*7, AUTHOR="汉"*10, VERSION="字"*5,
                        DESC="字"*31+"ab", OPACITY="100", ORDER="65535", ID="a"*20)
        lut.validate(job)
        for val in ("🌈", "a\nb", " a", " "):
            job.meta["NAME"] = val
            with self.assertRaises(ValueError):
                lut.validate(job)

    def test_bad_source(self):
        ok = identity()
        for data in (ok[:-6], ok+b"0 0 0\n", b"LUT_1D_SIZE 3\n"+ok, ok.replace(b"1 1 1", b"nan 1 1"),
                     b"DOMAIN_MAX 1 0 1\n"+ok, b"#NOVA_ID foo\n#nova_id bar\n"+ok,
                     b"LUT_3D_SIZE 33\n"+ok, b"LUT_3D_SIZE 1\n0 1 0", ok+b"#NOVA_NAME X\n",
                     ok.replace(b"1 0 0", b"1e999 0 0"), ok.replace(b"1 0 0", b"1 0 0 1")):
            with self.subTest(data=data[:20]), self.assertRaises(ValueError):
                lut.encode(self.load(data), False)
        stale = self.load(ok)
        stale.source.write_bytes(b"incomplete")
        with self.assertRaises(ValueError):
            lut.encode(stale)

    def test_domains_and_vlt(self):
        job = self.load(b"#"+b"x"*3000+b"\nDOMAIN_MIN 0 0 0\nDOMAIN_MAX 1 1 1\n"+identity())
        self.assertIn(b"LUT_3D_SIZE 2\n", lut.encode(job, False)[:2048])
        job = self.load(b"LUT_3D_INPUT_RANGE 0 4095\n"+identity(2,4095), "x.vlt")
        self.assertEqual(job.meta["BASE"], "VLOG")
        out = lut.save(job, self.folder, False)
        cube, _, _ = lut.parse(lut.inspect(out))
        self.assertEqual(cube[0][0,0,1].tolist(), [1,0,0])
        self.assertEqual(cube[2].tolist(), [1,1,1])

    def test_monochrome_and_inversion(self):
        cube, _, _ = lut.parse(self.load(identity()))
        rgb, lo, hi = cube
        mono = np.repeat(1-rgb.mean(axis=-1, keepdims=True), 3, axis=-1)
        for t in lut.fit_tables((mono, lo, hi), "CAMERA"):
            self.assertTrue((t[:,1:] == 32).all())
            self.assertGreater(t[lut.gate.GREY[0],0], t[lut.gate.GREY[-1],0])

    def test_conflicts(self):
        a = self.load(identity(), "foo.cube")
        b = self.load(identity(), "bar.cub")
        b.meta["ID"] = "foo"
        with self.assertRaisesRegex(ValueError, "ID"):
            lut.prepare([a,b], self.folder)
        lut.save(a, self.folder, False)
        with self.assertRaisesRegex(ValueError, "ID"):
            lut.prepare([b], self.folder)
        b.meta["ID"] = "bar"
        b.stem = "Foo"
        with self.assertRaisesRegex(ValueError, "重名"):
            lut.prepare([b], self.folder)
        for stem in ("long-file", "con", "中文", "../abc", "xxx.cub"):
            b.stem = stem
            with self.assertRaises(ValueError):
                lut.validate(b)


if __name__ == "__main__":
    unittest.main()
