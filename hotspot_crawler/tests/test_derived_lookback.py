"""Fitur rolling harus memakai riwayat sebelum bulan yang ditulis.

Bug yang dijaga: kalau `process()` hanya memuat bulan yang diminta, jendela
30 hari tidak pernah penuh sehingga `hujan_30h` kosong total dan
`kering_beruntun` berhenti di angka kecil.
"""
from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from apikah_crawler import build_derived_features as bdf
from apikah_crawler import config

SEL = [(0.125, 100.125), (0.125, 100.375)]


def cuaca(bulan_awal: str, n_bulan: int) -> pd.DataFrame:
    """Buat tabel era5_daily sintetis: hujan 2 mm/hari supaya jendela pasti penuh."""
    dates = pd.date_range(bulan_awal, periods=n_bulan * 30, freq="D")
    baris = []
    for la, lo in SEL:
        for d in dates:
            baris.append({
                "date": d, "lat_c": la, "lon_c": lo,
                "precip_mm": 2.0, "t2m_mean": 27.0, "rh_mean": 80.0, "rh_min": 60.0,
                "vpd_mean": 0.8, "vpd_max": 1.5, "u10_mean": 1.0, "v10_mean": 0.5,
                "swvl1_mean": 0.3, "swvl4_mean": 0.35, "ssrd_mjm2": 18.0, "pev_mm": 3.0,
            })
    return pd.DataFrame(baris)


class LookbackTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        (self.root / "era5_daily").mkdir(parents=True)
        (self.root / "features_daily").mkdir(parents=True)
        self.old_processed = config.PROCESSED
        config.PROCESSED = self.root

        # tiga bulan berurutan, ditulis sebagai berkas era5_daily
        semua = cuaca("2012-01-01", 3)
        for bulan in ("2012-01", "2012-02", "2012-03"):
            potong = semua[semua.date.dt.strftime("%Y-%m") == bulan]
            potong.to_parquet(self.root / "era5_daily" / f"{bulan}.parquet", index=False)

    def tearDown(self):
        config.PROCESSED = self.old_processed
        self.temp.cleanup()

    def test_bulan_ketiga_punya_jendela_30_hari_penuh(self):
        n = bdf.process(date(2012, 3, 1), date(2012, 3, 1), with_spi=False)
        self.assertEqual(n, 1)

        hasil = pd.read_parquet(self.root / "features_daily" / "2012-03.parquet")
        satu_sel = hasil[(hasil.lat_c == 0.125) & (hasil.lon_c == 100.125)].sort_values("date")

        # 30 hari pertama Maret masih boleh NaN (butuh 30 hari riwayat + lag),
        # tetapi akhir Maret wajib terisi.
        akhir = satu_sel.tail(1)["hujan_30h"].iloc[0]
        self.assertFalse(pd.isna(akhir), "hujan_30h harus terisi di akhir Maret")
        self.assertAlmostEqual(akhir, 60.0, places=6, msg="2 mm x 30 hari")

    def test_tanpa_lookback_jendela_30_hari_akan_kosong(self):
        """Kontrol: kalau hanya bulan itu yang dimuat, hasilnya kosong.

        Tes ini menjaga agar perbaikan lookback tidak dihapus tanpa sadar.
        """
        hanya_maret = pd.read_parquet(self.root / "era5_daily" / "2012-03.parquet")
        df = bdf.build(hanya_maret, pd.DataFrame(columns=["y", "m"]), with_spi=False)
        satu_sel = df[(df.lat_c == 0.125) & (df.lon_c == 100.125)].sort_values("date")
        self.assertTrue(satu_sel["hujan_30h"].isna().all(),
                        "tanpa riwayat, hujan_30h memang harus kosong")

    def test_spi_tidak_dibuat_saat_no_spi(self):
        bdf.process(date(2012, 3, 1), date(2012, 3, 1), with_spi=False)
        hasil = pd.read_parquet(self.root / "features_daily" / "2012-03.parquet")
        self.assertNotIn("spi_30", hasil.columns)
        self.assertNotIn("spi_90", hasil.columns)

    def test_kering_beruntun_meneruskan_riwayat_bulan_sebelumnya(self):
        # ganti hujan Februari-Maret jadi 0 supaya rentetan kering panjang
        semua = cuaca("2012-01-01", 3)
        semua.loc[semua.date >= "2012-02-01", "precip_mm"] = 0.0
        for bulan in ("2012-01", "2012-02", "2012-03"):
            potong = semua[semua.date.dt.strftime("%Y-%m") == bulan]
            potong.to_parquet(self.root / "era5_daily" / f"{bulan}.parquet", index=False)

        bdf.process(date(2012, 3, 1), date(2012, 3, 1), with_spi=False)
        hasil = pd.read_parquet(self.root / "features_daily" / "2012-03.parquet")
        satu_sel = hasil[(hasil.lat_c == 0.125) & (hasil.lon_c == 100.125)]
        self.assertGreater(satu_sel["kering_beruntun"].max(), 40,
                           "rentetan kering harus melewati batas bulan")


if __name__ == "__main__":
    unittest.main()
