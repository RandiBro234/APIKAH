# Audit cakupan spasial grid APIKAH

Audit ini hanya membaca sumber dan menulis ringkasan ke `reports/`; tidak mengubah dataset training.

## Temuan awal

- Grid training: **3,583 sel unik**; rentang pusat lintang -11.375…6.125, bujur 95.125…141.625.

- Grid union ERA5 dari 177 bulan: **13,561 sel unik**.

- Batas ADM2 dipakai sebagai proxy daratan: **519 poligon**, metadata 2020; lisensi Creative Commons Attribution 3.0 Intergovernmental Organisations (CC BY 3.0 IGO).

- Hotspot mentah: 3,941,038 titik dari 2012-01-20 sampai 2026-09-30; tercatat pada 3,267 sel unik dan 5,360 tanggal. **Keberadaan label positif bukan pengganti mask observasi negatif.**

- Rekonsiliasi label: **3,870,415** raw detections jatuh ke sel training, **70,623** (1.79%) jatuh ke 441 sel positif di luar training. Fraksi darat ADM2 maksimum sel tersebut: 0.456; jumlah dengan >=50% darat: 0.

- Dari deteksi pada sel positif di luar training, sepanjang 177 bulan ada 0 sel-bulan dengan `t2m_mean` valid dan 10,226 tanpa nilai valid. Angka ini adalah sel-bulan positif, bukan deteksi unik.

- Pada bulan sampel yang diperiksa, kandidat sel tampak pada koordinat raw NetCDF tetapi semua nilai `t2m` di footprint-nya NaN. Sel-sel berada dalam bounding box request, jadi batas request bukan penyebab langsung. Median `wc_air` pada sel dikecualikan 0.958; maksimum fraksi darat ADM2 0.456. Ini konsisten dengan mask/definisi laut-pesisir ERA5-Land, tetapi penyebab upstream spesifik belum dipastikan.

## Kandidat sel darat menurut proporsi luas

Ambang adalah sensitivitas, bukan keputusan final. Sel pesisir parsial dibiarkan terlihat agar tidak otomatis dibuang atau dianggap penuh darat.

| minimum_land_fraction | eligible_cells | cells_in_training | cells_in_era5_union | cells_with_any_raw_hotspot | eligible_no_hotspot_cells | training_coverage_pct |
| --------------------- | -------------- | ----------------- | ------------------- | -------------------------- | ------------------------- | --------------------- |
| 0.0                   | 3811           | 3020              | 3811                | 3267                       | 544                       | 79.244                |
| 0.01                  | 3461           | 3003              | 3461                | 3200                       | 261                       | 86.767                |
| 0.1                   | 3042           | 2917              | 3042                | 2876                       | 166                       | 95.891                |
| 0.25                  | 2759           | 2736              | 2759                | 2605                       | 154                       | 99.166                |
| 0.5                   | 2420           | 2420              | 2420                | 2285                       | 135                       | 100.0                 |
| 0.75                  | 2131           | 2131              | 2131                | 2003                       | 128                       | 100.0                 |
| 0.9                   | 1939           | 1939              | 1939                | 1819                       | 120                       | 100.0                 |
| 0.99                  | 1793           | 1793              | 1793                | 1681                       | 112                       | 100.0                 |

## Perubahan cakupan training sepanjang bulan

Training memiliki 177 file bulanan; jumlah sel unik per file berkisar **3,583–3,583** (lihat `audit_training_month_coverage.csv`).

ERA5 memiliki 177 file bulanan; jumlah sel unik per file berkisar **13,561–13,561** (lihat `audit_era5_month_coverage.csv`).

## Berkas rinci

- `audit_grid_land_cell_detail.csv`: proporsi daratan per sel training, keanggotaan ERA5, dan pernah/tidaknya ada label hotspot positif.

- `audit_grid_land_thresholds.csv`: jumlah sel eligible pada beberapa ambang fraksi darat.

- `audit_grid_land50_missing_from_training.csv`: kandidat sel dengan >=50% darat yang tidak ada di training grid saat ini.

- `audit_hotspot_cells_excluded.csv`, `audit_hotspot_excluded_by_month.csv`: deteksi mentah pada sel yang tidak masuk training, dirinci per sel dan per bulan, termasuk validitas ERA5 dan karakteristik statis.

- `audit_training_month_coverage.csv`, `audit_era5_month_coverage.csv`: metadata jumlah baris/sel tiap file bulanan.

- `audit_grid_static_overlap.csv`: kecocokan grid training dengan fitur statis/elevasi, bila tabel tersedia.

## Batasan interpretasi dan keputusan tertunda

- ADM2 2020 digunakan sebagai proxy gabungan darat; pulau kecil tanpa poligon atau gap geometri dapat dianggap bukan darat oleh operasi union. Periksa daftar unmatched dan batas sumber sebelum membuat mask final.

- Presence hotspot hanya membuktikan setidaknya satu deteksi positif, bukan bahwa semua hari/sel negatif benar-benar teramati. VIIRS bukan continuous wall-to-wall daily sensor per sel; jangan memberi label nol pada sel yang observasinya tidak memadai tanpa audit jadwal/cakupan pengamatan.

- `training` saat ini dibangun dari grid yang ada di ERA5 dan mengisi target kosong menjadi nol; audit ini tidak menyimpulkan bahwa semua nol adalah negatives valid.

- Belum menambah baris sel baru atau menetapkan cutoff fraksi darat final. Hasil perlu dibahas sebelum pembentukan dataset multi-horizon.

