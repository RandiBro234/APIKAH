# Eksperimen klasifikasi ordinal (fase 1)

Melatih model 4 kelas risiko hotspot dari panel `modeling_multihorizon_classes`.
Fase 1 hanya H1 dan W1; horizon lain menyusul setelah model terpilih.

## Data

- Panel: `data/features_processed/modeling_multihorizon_classes/*.parquet` (36 kolom).
- Fitur: 21 kolom cuaca/iklim/waktu (`config.FEATURES`).
- Target: `target_class_h1` … `target_class_w4` (kelas 0–3: tanpa / rendah / sedang / tinggi).
- Split: train ≤ 2021-12-03; validation 2022-01-01..2024-12-03; test 2025-01-01..2026-09-02.
  Dua periode embargo (4–31 Des 2021 dan 4–31 Des 2024) tidak dipakai agar target
  W+4 tidak melewati batas split.

Path data diatur lewat env `APIKAH_DATA_ROOT` (default `<repo>/data`), sehingga
kode yang sama dipakai di Windows dan Linux.

## Instalasi

```bash
pip install -r requirements-ml.txt   # lightgbm + xgboost-cpu
```

scikit-learn, pandas, numpy, pyarrow sudah tersedia. LightGBM/XGBoost bersifat
opsional: bila belum terpasang, model tersebut dilewati dan proses tetap jalan.

## Smoke test (Windows, hemat memori)

Memuat tiga bulan yang mencakup tiga split, sampling 5% baris kelas 0.

```bash
python -m modeling.ordinal.run_experiment --model hgb --horizon h1 --smoke
```

## Eksperimen fase 1

```bash
# satu konfigurasi
python -m modeling.ordinal.run_experiment --model lightgbm --horizon h1 --neg-frac 0.15
python -m modeling.ordinal.run_experiment --model lightgbm --horizon h1 --weight balanced

# seluruh kombinasi (bash/Linux)
for m in majority climatology logistic hgb lightgbm xgboost; do
  for w in none balanced; do
    for h in h1 w1; do
      python -m modeling.ordinal.run_experiment --model "$m" --horizon "$h" --weight "$w"
    done
  done
done
```

Baseline `majority` dan `climatology` hanya punya satu varian (tanpa bobot).

## Keluaran

- `results/<model>_<horizon>_<weight>.json` — metrik validation dan test,
  termasuk confusion matrix dan precision/recall per kelas.
- `artifacts/` — tempat model tersimpan (belum dipakai di fase 1).

Keduanya diabaikan Git. `--out` hanya boleh menunjuk ke dalam `results/` atau
`artifacts/`; path ke `data/` ditolak.

## Nilai hilang (NaN)

Parquet menyimpan NaN sebagai nilai valid, bukan null Arrow, sehingga alat hitung
biasa bisa melaporkan "0 null" padahal ada NaN. Kondisi terukur pada panel
(19.201.297 baris):

| Kolom | NaN | Porsi |
|---|---|---|
| `fwi`, `dc`, `dmc`, `kbdi` | 273.309 masing-masing | 1,42% |
| `dmi_prev_month` | 340.385 | 1,77% |
| `hujan_30h` | 211.397 | 1,10% |
| `nino34_prev_month` | 111.073 | 0,58% |
| `hujan_14h` | 96.741 | 0,50% |
| `hujan_7h` | 46.579 | 0,24% |
| `hujan_3h` | 17.915 | 0,09% |
| `precip_mm` | 3.583 | 0,02% |

Penanganan: HGB, LightGBM, dan XGBoost menangani NaN secara bawaan; LogisticRegression
memakai `SimpleImputer(strategy="median")` yang dipelajari dari train saja.

## Metrik

Kriteria seleksi: **macro-F1 di validation**. Test dievaluasi sekali setelah
model terpilih. Metrik pendukung: balanced accuracy, log-loss, precision/recall
per kelas, dan confusion matrix.

## Catatan

- Kelas 0 sangat dominan (85–95%). Macro-F1 membuat kelas minoritas ikut dihitung,
  berbeda dari accuracy yang bisa terlihat tinggi hanya dengan menebak kelas 0.
- Varian `balanced`: LogisticRegression/HGB/LightGBM memakai `class_weight`,
  XGBoost memakai `sample_weight` (dicatat pada kolom `weight_impl`).
- `--neg-frac 1.0` memuat seluruh 13 juta baris train; gunakan hanya di mesin
  dengan RAM memadai (Linux).
