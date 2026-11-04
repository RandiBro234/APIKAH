"""Verifikasi isi data/features_raw terhadap data/MANIFEST_raw.csv."""
from __future__ import annotations

import csv
import hashlib
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from apikah_crawler.verify_data import verify


def sha(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


class VerifyDataTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.repo = Path(self.temp.name)
        self.data = self.repo / "data"
        self.manifest = self.data / "MANIFEST_raw.csv"

    def tearDown(self):
        self.temp.cleanup()

    def write_manifest(self, rows):
        self.manifest.parent.mkdir(parents=True, exist_ok=True)
        with self.manifest.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["path", "bytes", "sha256"])
            writer.writerows(rows)

    def put(self, relative: str, payload: bytes) -> Path:
        path = self.data / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(payload)
        return path

    # --- berkas uji dengan magic bytes yang benar -------------------------
    @staticmethod
    def nc4(isi: bytes = b"\x00" * 64) -> bytes:
        return b"\x89HDF\r\n\x1a\n" + isi

    @staticmethod
    def hdf5(isi: bytes = b"\x00" * 64) -> bytes:
        return b"\x89HDF\r\n\x1a\n" + isi

    @staticmethod
    def hdf4(isi: bytes = b"\x00" * 64) -> bytes:
        """MCD64A1 memakai HDF-EOS (HDF4), bukan HDF5."""
        return b"\x0e\x03\x13\x01" + isi

    @staticmethod
    def tiff(isi: bytes = b"\x00" * 64) -> bytes:
        return b"II*\x00" + isi

    @staticmethod
    def bigtiff(isi: bytes = b"\x00" * 64) -> bytes:
        """Peta gambut memakai BigTIFF (versi 43), bukan TIFF klasik (42)."""
        return b"II+\x00" + isi

    def test_semua_cocok(self):
        a = self.put("features_raw/copernicus/a.nc", self.nc4())
        b = self.put("features_raw/nasa/b.hdf", self.hdf5())
        self.write_manifest([
            ("features_raw/copernicus/a.nc", a.stat().st_size, sha(self.nc4())),
            ("features_raw/nasa/b.hdf", b.stat().st_size, sha(self.hdf5())),
        ])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual((result["ok"], result["mismatch"], result["missing"]), (2, 0, 0))
        self.assertEqual(result["format_error"], 0)
        self.assertEqual(result["exit_code"], 0)

    def test_zip_bernama_nc_terdeteksi_rusak(self):
        """CDS kadang mengirim zip untuk permintaan besar; kalau tersimpan
        sebagai .nc, checksum tetap cocok tapi isinya bukan NetCDF."""
        isi = b"PK\x03\x04" + b"\x00" * 60
        a = self.put("features_raw/copernicus/a.nc", isi)
        self.write_manifest([
            ("features_raw/copernicus/a.nc", a.stat().st_size, sha(isi))])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["format_error"], 1, "zip ber-.nc harus tertangkap")
        self.assertEqual(result["exit_code"], 1)

    def test_html_bernama_nc_terdeteksi_rusak(self):
        isi = b"<!DOCTYPE html><html>error</html>"
        a = self.put("features_raw/copernicus/b.nc", isi)
        self.write_manifest([
            ("features_raw/copernicus/b.nc", a.stat().st_size, sha(isi))])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["format_error"], 1)
        self.assertEqual(result["exit_code"], 1)

    def test_tiff_dengan_magic_benar_lolos(self):
        isi = self.tiff()
        a = self.put("features_raw/static/dem/a.tif", isi)
        self.write_manifest([
            ("features_raw/static/dem/a.tif", a.stat().st_size, sha(isi))])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["format_error"], 0)
        self.assertEqual(result["ok"], 1)
        self.assertEqual(result["exit_code"], 0)

    def test_hdf4_lolos_karena_mcd64a1_memang_hdf4(self):
        isi = self.hdf4()
        a = self.put("features_raw/nasa/mcd64a1/a.hdf", isi)
        self.write_manifest([
            ("features_raw/nasa/mcd64a1/a.hdf", a.stat().st_size, sha(isi))])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["format_error"], 0, "HDF4 harus diterima untuk .hdf")
        self.assertEqual(result["ok"], 1)
        self.assertEqual(result["exit_code"], 0)

    def test_bigtiff_lolos_karena_peta_gambut_bigtiff(self):
        isi = self.bigtiff()
        a = self.put("features_raw/static/peatlands/p.tif", isi)
        self.write_manifest([
            ("features_raw/static/peatlands/p.tif", a.stat().st_size, sha(isi))])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["format_error"], 0, "BigTIFF harus diterima untuk .tif")
        self.assertEqual(result["ok"], 1)
        self.assertEqual(result["exit_code"], 0)


    def test_isi_berubah_terdeteksi(self):
        a = self.put("features_raw/copernicus/a.nc", b"alpha")
        self.write_manifest([
            ("features_raw/copernicus/a.nc", a.stat().st_size, sha(b"alpha"))])
        a.write_bytes(b"alpha-tampered")

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual((result["ok"], result["mismatch"]), (0, 1))
        self.assertEqual(result["exit_code"], 1)

    def test_berkas_hilang_terdeteksi(self):
        isi = self.hdf5()
        b = self.put("features_raw/nasa/b.hdf", isi)
        self.write_manifest([
            ("features_raw/nasa/b.hdf", b.stat().st_size, sha(isi)),
            ("features_raw/nasa/hilang.hdf", 4, sha(b"gone")),
        ])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual((result["ok"], result["missing"]), (1, 1))
        self.assertEqual(result["exit_code"], 1)

    def test_baris_rusak_dilaporkan_bukan_dilewati(self):
        self.write_manifest([("features_raw/x.nc", "bukan-angka", "")])

        result = verify(self.manifest, self.data / "features_raw")

        self.assertEqual(result["invalid"], 1)
        self.assertEqual(result["exit_code"], 1)


if __name__ == "__main__":
    unittest.main()
