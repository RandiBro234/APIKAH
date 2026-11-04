"""Pemeriksa format: apakah magic bytes cocok dengan ekstensi berkas."""
from __future__ import annotations

from pathlib import Path

# Magic bytes sah per ekstensi. Ekstensi lain tidak diperiksa.
MAGIC: dict[str, tuple[bytes, ...]] = {
    # NetCDF4/HDF5 atau NetCDF klasik
    ".nc": (b"\x89HDF\r\n\x1a\n", b"CDF\x01", b"CDF\x02"),
    ".nc4": (b"\x89HDF\r\n\x1a\n", b"CDF\x01", b"CDF\x02"),
    # MCD64A1 memakai HDF-EOS (HDF4); produk lain bisa HDF5.
    ".hdf": (b"\x0e\x03\x13\x01", b"\x89HDF\r\n\x1a\n"),
    ".hdf5": (b"\x89HDF\r\n\x1a\n",),
    # GeoTIFF: klasik (versi 42) dan BigTIFF (versi 43), little/big endian
    ".tif": (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"),
    ".tiff": (b"II*\x00", b"MM\x00*", b"II+\x00", b"MM\x00+"),
}


def format_salah(path: Path) -> bool:
    """True bila magic bytes tidak cocok dengan ekstensi.

    Menangkap kasus nyata: CDS membalas zip untuk permintaan besar, lalu
    tersimpan sebagai `.nc`. Checksum tetap cocok, tetapi isinya bukan NetCDF.
    """
    harapan = MAGIC.get(Path(path).suffix.lower())
    if harapan is None:
        return False
    with Path(path).open("rb") as stream:
        kepala = stream.read(8)
    return not any(kepala.startswith(m) for m in harapan)
