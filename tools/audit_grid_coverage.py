"""Audit spatial coverage of the APIKAH grid; read-only with respect to source data.

Run from the repository root:
    python tools/audit_grid_coverage.py

Writes Markdown and CSV summaries to reports/. It does not modify training data.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = ROOT / "reports"
GRID_STEP = 0.25
FIRST_HOTSPOT_DATE = pd.Timestamp("2012-01-20")
LAST_LABEL_DATE = pd.Timestamp("2026-09-30")
BOUNDARY = DATA / "features_raw" / "static" / "boundaries" / "idn_adm2.geojson"
BOUNDARY_META = DATA / "features_raw" / "static" / "boundaries" / "idn_adm2.meta.json"
TRAIN_DIR = DATA / "features_processed" / "training"
ERA5_DIR = DATA / "features_processed" / "era5_daily"
STATIC = DATA / "features_processed" / "static_features.parquet"
HOTSPOT_LABEL = DATA / "hotspot_indonesia" / "combined" / "hotspot_indonesia_2012_2026-09.parquet"


def read_grid(path: Path, columns: list[str] | None = None) -> pd.DataFrame:
    if not path.exists():
        raise FileNotFoundError(path)
    t = pq.read_table(path, columns=columns or ["lat_c", "lon_c"])
    return t.select(["lat_c", "lon_c"]).to_pandas().drop_duplicates()


def grid_id(df: pd.DataFrame) -> pd.Series:
    return (df.lat_c.round(6).astype(str) + "," + df.lon_c.round(6).astype(str))


def month_files(folder: Path) -> list[Path]:
    return sorted(folder.glob("????-??.parquet")) if folder.exists() else []


def aggregate_monthly_grid(folder: Path) -> tuple[pd.DataFrame, list[dict]]:
    """Read Parquet metadata only to find file coverage and row counts."""
    files = month_files(folder)
    records: list[dict] = []
    grid_union: set[tuple[float, float]] = set()
    schema_issues: list[str] = []
    for p in files:
        pf = pq.ParquetFile(p)
        names = pf.schema_arrow.names
        if not {"lat_c", "lon_c"}.issubset(names):
            schema_issues.append(f"{p.name}: tidak memiliki lat_c/lon_c")
            continue
        # A monthly Parquet may be large, but this reads just two coordinate columns.
        coords = pq.read_table(p, columns=["lat_c", "lon_c"]).to_pandas().drop_duplicates()
        grid = set(zip(coords.lat_c.round(6), coords.lon_c.round(6)))
        grid_union |= grid
        records.append({
            "file": p.name,
            "rows": pf.metadata.num_rows,
            "n_cells": len(grid),
            "n_row_groups": pf.metadata.num_row_groups,
            "size_mb": round(p.stat().st_size / 1e6, 3),
        })
    out = pd.DataFrame(sorted(grid_union), columns=["lat_c", "lon_c"])
    out = out.sort_values(["lat_c", "lon_c"]).reset_index(drop=True)
    return out, records


def boundary_land_fractions(grid: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Compute cell polygons' land/intersection fractions using ADM2 boundaries.

    Reprojects to EPSG:6933 before measuring areas. Fractions represent the union of
    ADM2 polygons only; unmapped islands or boundary-source omissions are not land.
    """
    if not BOUNDARY.exists():
        raise FileNotFoundError(f"Batas ADM2 tidak ditemukan: {BOUNDARY}")
    try:
        import geopandas as gpd
        from shapely.geometry import box
        from shapely.ops import unary_union
    except ImportError as exc:
        raise RuntimeError("Butuh geopandas dan shapely untuk audit irisan spasial.") from exc

    adm = gpd.read_file(BOUNDARY)
    if adm.crs is None:
        raise ValueError(f"CRS tidak tercantum pada {BOUNDARY}")
    adm = adm.to_crs("EPSG:6933")
    # Project all cells in one vectorized call. Use the ADM2 spatial index rather
    # than intersecting every cell with one huge dissolved multipolygon.
    cells_wgs84 = gpd.GeoDataFrame(
        grid.copy(),
        geometry=[box(float(r.lon_c) - GRID_STEP / 2, float(r.lat_c) - GRID_STEP / 2,
                      float(r.lon_c) + GRID_STEP / 2, float(r.lat_c) + GRID_STEP / 2)
                  for r in grid.itertuples(index=False)],
        crs="EPSG:4326",
    )
    cells = cells_wgs84.to_crs("EPSG:6933")
    cell_areas = cells.geometry.area.to_numpy()
    pairs = gpd.sjoin(cells, adm[["geometry"]], how="left", predicate="intersects")
    matched = pairs.index_right.notna()
    pair_geometries = gpd.GeoSeries(
        pairs.loc[matched].geometry.to_numpy(), crs="EPSG:6933"
    ).intersection(gpd.GeoSeries(
        adm.geometry.loc[pairs.loc[matched, "index_right"].astype(int)].to_numpy(),
        crs="EPSG:6933",
    ), align=False)
    pair_areas = pair_geometries.area.to_numpy()
    area_by_cell = pd.Series(pair_areas, index=pairs.loc[matched].index).groupby(level=0).sum()
    inter_areas = np.zeros(len(cells), dtype=float)
    inter_areas[area_by_cell.index.to_numpy()] = area_by_cell.to_numpy()
    fractions = np.divide(inter_areas, cell_areas, out=np.zeros_like(inter_areas), where=cell_areas > 0)
    detail = grid.copy()
    detail["land_fraction"] = np.clip(fractions, 0.0, 1.0)
    detail["cell_area_km2"] = cell_areas / 1e6
    detail["land_area_km2"] = inter_areas / 1e6
    meta = {}
    if BOUNDARY_META.exists():
        meta = json.loads(BOUNDARY_META.read_text(encoding="utf-8"))
    return detail, {"boundary_features": len(adm), "boundary_crs_source": str(adm.crs),
                    "boundary_metadata": meta}


def static_land_comparison(training_grid: pd.DataFrame) -> pd.DataFrame | None:
    if not STATIC.exists():
        return None
    stat = pq.read_table(STATIC, columns=[
        "lat_c", "lon_c", "elevasi_mean", "wc_air", "wc_pohon", "peat_fraksi"
    ]).to_pandas()
    stat = stat.drop_duplicates(["lat_c", "lon_c"])
    stat["grid_id"] = grid_id(stat)
    stat["static_has_elevation"] = stat.elevasi_mean.notna()
    train = training_grid.copy()
    train["grid_id"] = grid_id(train)
    return train.merge(stat[["grid_id", "static_has_elevation", "wc_air", "wc_pohon", "peat_fraksi"]],
                       on="grid_id", how="outer", indicator=True)


def nearest_era5_cell_km(source: pd.DataFrame, valid_grid: pd.DataFrame) -> np.ndarray:
    """Distance to nearest valid ERA5 cell center, using projected coordinates."""
    import geopandas as gpd
    from scipy.spatial import cKDTree
    from shapely.geometry import Point

    valid_points = gpd.GeoSeries(
        [Point(float(lon), float(lat)) for lat, lon in valid_grid[["lat_c", "lon_c"]].itertuples(index=False, name=None)],
        crs="EPSG:4326",
    ).to_crs("EPSG:6933")
    query_points = gpd.GeoSeries(
        [Point(float(lon), float(lat)) for lat, lon in source[["lat_c", "lon_c"]].itertuples(index=False, name=None)],
        crs="EPSG:4326",
    ).to_crs("EPSG:6933")
    tree = cKDTree(np.column_stack([valid_points.x.to_numpy(), valid_points.y.to_numpy()]))
    distance, _ = tree.query(np.column_stack([query_points.x.to_numpy(), query_points.y.to_numpy()]))
    return distance / 1000.0


def markdown_table(df: pd.DataFrame) -> str:
    """Render a small Markdown table without pandas' optional tabulate dependency."""
    cols = [str(c) for c in df.columns]
    rows = [[str(v) for v in row] for row in df.itertuples(index=False, name=None)]
    widths = [max(len(cols[i]), *(len(row[i]) for row in rows)) for i in range(len(cols))]
    fmt = lambda row: "| " + " | ".join(row[i].ljust(widths[i]) for i in range(len(cols))) + " |"
    return "\n".join([fmt(cols), "| " + " | ".join("-" * w for w in widths) + " |",
                       *(fmt(row) for row in rows)])


def main() -> int:
    started = time.perf_counter()
    def progress(label: str) -> None:
        print(f"[{time.perf_counter() - started:8.1f}s] {label}", flush=True)

    OUT.mkdir(parents=True, exist_ok=True)
    progress("mulai audit")
    train_grid, train_months = aggregate_monthly_grid(TRAIN_DIR)
    progress(f"grid training dibaca: {len(train_grid):,} sel")
    era5_grid, era5_months = aggregate_monthly_grid(ERA5_DIR)
    progress(f"grid ERA5 dibaca: {len(era5_grid):,} sel")
    training_ids = set(grid_id(train_grid))
    era5_ids = set(grid_id(era5_grid))

    # Canonical label Parquet is point-based and does not encode the full observable
    # negative sample frame. Summarize its metadata/coverage separately, not as a land mask.
    label_info: dict = {"exists": HOTSPOT_LABEL.exists()}
    label_grid = pd.DataFrame(columns=["lat_c", "lon_c"])
    if HOTSPOT_LABEL.exists():
        label_table = pq.read_table(HOTSPOT_LABEL, columns=["latitude", "longitude", "acq_date"])
        label_df = label_table.to_pandas()
        label_df["lat_c"] = np.floor(label_df.latitude.to_numpy() / GRID_STEP) * GRID_STEP + GRID_STEP / 2
        label_df["lon_c"] = np.floor(label_df.longitude.to_numpy() / GRID_STEP) * GRID_STEP + GRID_STEP / 2
        label_df["date"] = pd.to_datetime(label_df.acq_date).dt.floor("D")
        label_grid = label_df[["lat_c", "lon_c"]].drop_duplicates()
        label_info.update({
            "rows": len(label_df),
            "min_date": str(label_df.date.min().date()),
            "max_date": str(label_df.date.max().date()),
            "distinct_cells_with_detection": len(label_grid),
            "distinct_dates_with_detection": int(label_df.date.nunique()),
        })
    progress(f"label hotspot dibaca: {label_info.get('rows', 0):,} baris")

    # Audit the whole ERA5 grid, not just the label-derived training subset,
    # so candidate valid land cells missing from training are visible.
    land_detail, boundary_info = boundary_land_fractions(era5_grid)
    progress("fraksi darat dihitung")
    land_detail["grid_id"] = grid_id(land_detail)
    land_detail["in_training"] = land_detail.grid_id.isin(training_ids)
    land_detail["in_era5_union"] = land_detail.grid_id.isin(era5_ids)
    label_ids = set(grid_id(label_grid))
    land_detail["ever_hotspot_in_raw_labels"] = land_detail.grid_id.isin(label_ids)

    # Reconcile raw positive points against the training cell frame and ERA5
    # cells with observed temperature, including date-level monthly summaries.
    excluded_cells = pd.DataFrame()
    excluded_month = pd.DataFrame()
    if HOTSPOT_LABEL.exists():
        training_cell_ids = set(grid_id(train_grid))
        era5_valid_monthly: dict[str, set[str]] = {}
        for p in month_files(ERA5_DIR):
            weather = pq.read_table(p, columns=["lat_c", "lon_c", "t2m_mean"]).to_pandas()
            valid = weather.loc[weather.t2m_mean.notna(), ["lat_c", "lon_c"]].drop_duplicates()
            era5_valid_monthly[p.stem] = set(grid_id(valid))

        label_df["grid_id"] = grid_id(label_df)
        label_df["in_training_grid"] = label_df.grid_id.isin(training_cell_ids)
        label_df["target_month"] = label_df.date.dt.strftime("%Y-%m")
        label_cell_counts = (label_df.groupby(["lat_c", "lon_c", "grid_id"], as_index=False)
                             .agg(n_raw_detections=("date", "size"),
                                  first_detection=("date", "min"),
                                  last_detection=("date", "max"),
                                  n_detection_days=("date", "nunique")))
        label_cell_counts["in_training_grid"] = label_cell_counts.grid_id.isin(training_cell_ids)
        label_cell_counts = label_cell_counts.merge(
            land_detail[["grid_id", "land_fraction", "land_area_km2"]],
            on="grid_id", how="left")
        excluded_cells = label_cell_counts.loc[~label_cell_counts.in_training_grid].copy()
        excluded_cells.to_csv(OUT / "audit_hotspot_cells_excluded.csv", index=False)

        months = []
        for month, part in label_df.loc[~label_df.in_training_grid].groupby("target_month"):
            ids = set(part.grid_id)
            valid_ids = era5_valid_monthly.get(month, set())
            months.append({
                "month": month,
                "raw_detections_outside_training": len(part),
                "positive_cells_outside_training": len(ids),
                "cells_with_valid_t2m_in_that_month": len(ids & valid_ids),
                "cells_without_valid_t2m_in_that_month": len(ids - valid_ids),
            })
        excluded_month = pd.DataFrame(months)
        excluded_month.to_csv(OUT / "audit_hotspot_excluded_by_month.csv", index=False)
        label_info.update({
            "raw_detections_in_training_cells": int(label_df.in_training_grid.sum()),
            "raw_detections_outside_training_cells": int((~label_df.in_training_grid).sum()),
            "cells_with_positive_not_in_training": int(len(excluded_cells)),
            "excluded_cells_max_land_fraction": float(excluded_cells.land_fraction.max()),
            "excluded_cells_max_land_area_km2": float(excluded_cells.land_area_km2.max()),
            "excluded_cells_with_any_land_fraction_ge_0_5": int((excluded_cells.land_fraction >= .5).sum()),
        })

    static_match = static_land_comparison(train_grid)
    if static_match is not None:
        # save exact overlap table separately, keyed by grid centers
        static_match.to_csv(OUT / "audit_grid_static_overlap.csv", index=False)

    # Inspect temperature availability separately from the ERA5 coordinate union.
    # A grid coordinate existing in a file does not imply that land variables are valid.
    valid_era5_by_month: dict[str, set[str]] = {}
    for p in month_files(ERA5_DIR):
        t = pq.read_table(p, columns=["lat_c", "lon_c", "t2m_mean"]).to_pandas()
        valid = t.loc[t.t2m_mean.notna(), ["lat_c", "lon_c"]].drop_duplicates()
        valid_era5_by_month[p.stem] = set(grid_id(valid))
    valid_era5_ids = set().union(*valid_era5_by_month.values()) if valid_era5_by_month else set()
    valid_era5_union = era5_grid.loc[grid_id(era5_grid).isin(valid_era5_ids), ["lat_c", "lon_c"]].drop_duplicates()
    land_detail["ever_valid_era5_t2m"] = land_detail.grid_id.isin(valid_era5_ids)
    land_detail["distance_to_valid_era5_km"] = np.nan
    invalid_mask = ~land_detail.ever_valid_era5_t2m
    if invalid_mask.any() and len(valid_era5_union):
        land_detail.loc[invalid_mask, "distance_to_valid_era5_km"] = nearest_era5_cell_km(
            land_detail.loc[invalid_mask, ["lat_c", "lon_c"]], valid_era5_union
        )
    progress(f"mask t2m valid dihitung: {len(valid_era5_union):,} sel")

    excluded_cells_detail = pd.DataFrame()
    if HOTSPOT_LABEL.exists() and not excluded_cells.empty:
        excluded_cells_detail = excluded_cells.merge(
            land_detail[["grid_id", "ever_valid_era5_t2m", "distance_to_valid_era5_km"]],
            on="grid_id", how="left")
        st = pq.read_table(STATIC, columns=["lat_c", "lon_c", "wc_air", "wc_pohon", "peat_fraksi"])
        st = st.to_pandas().drop_duplicates(["lat_c", "lon_c"])
        excluded_cells_detail = excluded_cells_detail.merge(st, on=["lat_c", "lon_c"], how="left")
        excluded_cells_detail.to_csv(OUT / "audit_hotspot_cells_excluded.csv", index=False)

        monthly_records = []
        for month, valid_ids in valid_era5_by_month.items():
            month_labels = label_df.loc[
                (label_df.target_month == month) & (~label_df.in_training_grid)
            ]
            positive_ids = set(month_labels.grid_id)
            monthly_records.append({
                "month": month,
                "raw_detections_outside_training": len(month_labels),
                "positive_cells_outside_training": len(positive_ids),
                "positive_cells_with_valid_t2m": len(positive_ids & valid_ids),
                "positive_cells_without_valid_t2m": len(positive_ids - valid_ids),
            })
        excluded_month = pd.DataFrame(monthly_records).sort_values("month")
        excluded_month.to_csv(OUT / "audit_hotspot_excluded_by_month.csv", index=False)

    thresholds = [0.0, 0.01, 0.10, 0.25, 0.50, 0.75, 0.90, 0.99]
    counts = []
    for threshold in thresholds:
        eligible = land_detail.land_fraction >= threshold if threshold > 0 else land_detail.land_fraction > 0
        subset = land_detail.loc[eligible]
        counts.append({
            "minimum_land_fraction": threshold,
            "eligible_cells": int(eligible.sum()),
            "cells_in_training": int(subset.in_training.sum()),
            "cells_in_era5_union": int(subset.in_era5_union.sum()),
            "cells_with_any_raw_hotspot": int(subset.ever_hotspot_in_raw_labels.sum()),
            "eligible_no_hotspot_cells": int((~subset.ever_hotspot_in_raw_labels).sum()),
            "training_coverage_pct": round(100 * subset.in_training.mean(), 3) if len(subset) else None,
        })
    counts_df = pd.DataFrame(counts)
    counts_df.to_csv(OUT / "audit_grid_land_thresholds.csv", index=False)
    land_detail.to_csv(OUT / "audit_grid_land_cell_detail.csv", index=False)
    pd.DataFrame(train_months).to_csv(OUT / "audit_training_month_coverage.csv", index=False)
    pd.DataFrame(era5_months).to_csv(OUT / "audit_era5_month_coverage.csv", index=False)

    # Month coverage based on parquet metadata and just coordinate-column reads.
    all_training_counts = pd.DataFrame(train_months)
    all_era5_counts = pd.DataFrame(era5_months)
    threshold_details = land_detail[land_detail.land_fraction >= 0.50]
    misses = threshold_details.loc[~threshold_details.in_training,
                                  ["lat_c", "lon_c", "land_fraction", "in_era5_union", "ever_hotspot_in_raw_labels"]]
    misses.to_csv(OUT / "audit_grid_land50_missing_from_training.csv", index=False)

    report = []
    report.append("# Audit cakupan spasial grid APIKAH\n")
    report.append("Audit ini hanya membaca sumber dan menulis ringkasan ke `reports/`; tidak mengubah dataset training.\n")
    report.append("## Temuan awal\n")
    report.append(f"- Grid training: **{len(train_grid):,} sel unik**; rentang pusat lintang {train_grid.lat_c.min():.3f}…{train_grid.lat_c.max():.3f}, bujur {train_grid.lon_c.min():.3f}…{train_grid.lon_c.max():.3f}.\n")
    report.append(f"- Grid union ERA5 dari {len(era5_months)} bulan: **{len(era5_grid):,} sel unik**.\n")
    report.append(f"- Batas ADM2 dipakai sebagai proxy daratan: **{boundary_info['boundary_features']:,} poligon**, metadata {boundary_info['boundary_metadata'].get('boundaryYearRepresented','?')}; lisensi {boundary_info['boundary_metadata'].get('boundaryLicense','?')}.\n")
    report.append(f"- Hotspot mentah: {label_info.get('rows',0):,} titik dari {label_info.get('min_date','?')} sampai {label_info.get('max_date','?')}; tercatat pada {label_info.get('distinct_cells_with_detection',0):,} sel unik dan {label_info.get('distinct_dates_with_detection',0):,} tanggal. **Keberadaan label positif bukan pengganti mask observasi negatif.**\n")
    if "raw_detections_outside_training_cells" in label_info:
        report.append(f"- Rekonsiliasi label: **{label_info['raw_detections_in_training_cells']:,}** raw detections jatuh ke sel training, **{label_info['raw_detections_outside_training_cells']:,}** ({100 * label_info['raw_detections_outside_training_cells'] / label_info['rows']:.2f}%) jatuh ke {label_info['cells_with_positive_not_in_training']:,} sel positif di luar training. Fraksi darat ADM2 maksimum sel tersebut: {label_info['excluded_cells_max_land_fraction']:.3f}; jumlah dengan >=50% darat: {label_info['excluded_cells_with_any_land_fraction_ge_0_5']}.\n")
        if len(excluded_month):
            cells_with_t2m = int(excluded_month.positive_cells_with_valid_t2m.sum())
            cells_without_t2m = int(excluded_month.positive_cells_without_valid_t2m.sum())
            report.append(f"- Dari deteksi pada sel positif di luar training, sepanjang 177 bulan ada {cells_with_t2m:,} sel-bulan dengan `t2m_mean` valid dan {cells_without_t2m:,} tanpa nilai valid. Angka ini adalah sel-bulan positif, bukan deteksi unik.\n")
        if len(excluded_cells_detail):
            report.append(f"- Pada bulan sampel yang diperiksa, kandidat sel tampak pada koordinat raw NetCDF tetapi semua nilai `t2m` di footprint-nya NaN. Sel-sel berada dalam bounding box request, jadi batas request bukan penyebab langsung. Median `wc_air` pada sel dikecualikan {excluded_cells_detail.wc_air.median():.3f}; maksimum fraksi darat ADM2 {excluded_cells_detail.land_fraction.max():.3f}. Ini konsisten dengan mask/definisi laut-pesisir ERA5-Land, tetapi penyebab upstream spesifik belum dipastikan.\n")
    report.append("## Kandidat sel darat menurut proporsi luas\n")
    report.append("Ambang adalah sensitivitas, bukan keputusan final. Sel pesisir parsial dibiarkan terlihat agar tidak otomatis dibuang atau dianggap penuh darat.\n")
    report.append(markdown_table(counts_df))
    report.append("\n## Perubahan cakupan training sepanjang bulan\n")
    if len(all_training_counts):
        report.append(f"Training memiliki {len(all_training_counts)} file bulanan; jumlah sel unik per file berkisar **{all_training_counts.n_cells.min():,}–{all_training_counts.n_cells.max():,}** (lihat `audit_training_month_coverage.csv`).\n")
    if len(all_era5_counts):
        report.append(f"ERA5 memiliki {len(all_era5_counts)} file bulanan; jumlah sel unik per file berkisar **{all_era5_counts.n_cells.min():,}–{all_era5_counts.n_cells.max():,}** (lihat `audit_era5_month_coverage.csv`).\n")
    report.append("## Berkas rinci\n")
    report.append("- `audit_grid_land_cell_detail.csv`: proporsi daratan per sel training, keanggotaan ERA5, dan pernah/tidaknya ada label hotspot positif.\n")
    report.append("- `audit_grid_land_thresholds.csv`: jumlah sel eligible pada beberapa ambang fraksi darat.\n")
    report.append("- `audit_grid_land50_missing_from_training.csv`: kandidat sel dengan >=50% darat yang tidak ada di training grid saat ini.\n")
    report.append("- `audit_hotspot_cells_excluded.csv`, `audit_hotspot_excluded_by_month.csv`: deteksi mentah pada sel yang tidak masuk training, dirinci per sel dan per bulan, termasuk validitas ERA5 dan karakteristik statis.\n")
    report.append("- `audit_training_month_coverage.csv`, `audit_era5_month_coverage.csv`: metadata jumlah baris/sel tiap file bulanan.\n")
    report.append("- `audit_grid_static_overlap.csv`: kecocokan grid training dengan fitur statis/elevasi, bila tabel tersedia.\n")
    report.append("## Batasan interpretasi dan keputusan tertunda\n")
    report.append("- ADM2 2020 digunakan sebagai proxy gabungan darat; pulau kecil tanpa poligon atau gap geometri dapat dianggap bukan darat oleh operasi union. Periksa daftar unmatched dan batas sumber sebelum membuat mask final.\n")
    report.append("- Presence hotspot hanya membuktikan setidaknya satu deteksi positif, bukan bahwa semua hari/sel negatif benar-benar teramati. VIIRS bukan continuous wall-to-wall daily sensor per sel; jangan memberi label nol pada sel yang observasinya tidak memadai tanpa audit jadwal/cakupan pengamatan.\n")
    report.append("- `training` saat ini dibangun dari grid yang ada di ERA5 dan mengisi target kosong menjadi nol; audit ini tidak menyimpulkan bahwa semua nol adalah negatives valid.\n")
    report.append("- Belum menambah baris sel baru atau menetapkan cutoff fraksi darat final. Hasil perlu dibahas sebelum pembentukan dataset multi-horizon.\n")
    report_path = OUT / "audit_cakupan_grid.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    progress(f"laporan ditulis: {report_path}")
    print(f"laporan: {report_path}")
    print(f"csv: {OUT}")
    print(f"grid training={len(train_grid):,}; era5 union={len(era5_grid):,}; label positive cells={len(label_grid):,}")
    print("\n" + counts_df.to_string(index=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # fail clearly; do not produce partial success report
        print(f"AUDIT GAGAL: {type(exc).__name__}: {exc}", file=sys.stderr)
        raise
