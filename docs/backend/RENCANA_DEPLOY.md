# Rencana Deploy APIKAH

> Status: Supabase sudah dibuat dan migrasi baseline selesai; API Vercel sudah live dalam empty state. Prediksi asli dan frontend produksi belum ada.
> Branch kerja: `feat/backend-deploy`
> Diperbarui: 1 Desember 2026
> Cakupan: API, database, data lake, batch inference, frontend, observability, dan rollback.

## 1. Tujuan

Deploy APIKAH dengan data dan model asli, tanpa data contoh, memakai infrastruktur yang sudah disepakati:

| Komponen | Layanan | Peran |
|---|---|---|
| Frontend | Vercel | Menampilkan peta, tabel, dan detail risiko |
| API | Vercel Functions, region Singapore (`sin1`) | Membaca Postgres, menyajikan JSON/GeoJSON |
| Database | Supabase Postgres Free | Data panas: run terbaru, prediksi terbaru, hotspot 72 jam, agregat wilayah, metrik |
| Data lake | Cloudflare R2 Free | Arsip prediksi, fitur, metrik, dan artefak model |
| Batch inference | GitHub Actions cron | Mengambil data harian, membangun fitur, menjalankan model, menulis hasil |
| Model | Tim ML, artefak XGBoost cascade-ordinal | 6 horizon: `h1`, `h2`, `w1`, `w2`, `w3`, `w4` |

Prinsip:

- API hanya membaca. API tidak menjalankan model dan tidak menulis prediksi.
- Model tidak dilatih ulang di produksi.
- Postgres menyimpan data panas; R2 menyimpan arsip.
- Semua data operasional harus asli. Data contoh hanya boleh muncul sebagai fallback yang diberi label jelas.
- Jika data tidak tersedia, tampilkan status basi/tidak tersedia. Jangan isi dengan angka dummy.

## 2. Arsitektur target

```text
[GitHub Actions, 05:00 WIB]
  FIRMS NRT + forecast cuaca + NOAA + CEMS
        |
        v
  build features (49 fitur)
        |
        v
  load model dari R2 -> inference -> kalibrasi -> level
        |
        +----> Supabase: model_runs, predictions_latest,
        |                hotspots_recent, region_daily, metrics_daily
        |
        +----> R2: predictions/YYYY-MM-DD/, metrics/, manifests/

[Vercel FastAPI] --read--> Supabase
        |
        v
[Vercel React + MapLibre] --HTTPS--> Vercel API
```

URL saat ini:

| Layanan | URL | Status |
|---|---|---|
| API | `https://apikah-api.vercel.app` | Live, empty state |
| Frontend | belum ada | Belum dibuat |
| Supabase | `https://mrqiploybcukmdzwjqko.supabase.co` | Aktif |
| R2 | `https://<account-id>.r2.cloudflarestorage.com` | Belum dibuat |

Domain API sudah aktif. Domain frontend belum ada; `CORS_ORIGINS` produksi saat ini masih memakai placeholder dan harus diganti setelah frontend dibuat.

## 3. Kondisi repo saat ini

### 3.1 Yang sudah ada

- Skeleton FastAPI di `backend/app/`.
- Skema Postgres baseline di `backend/alembic/versions/0001_initial.py`.
- Kontrak API di `backend/contracts/api_contract.md`.
- Kontrak fitur lama di `backend/contracts/feature_contract.json` (40 fitur).
- Pipeline harian masih dry-run di `backend/pipeline/run_daily.py`.
- Workflow dry-run di `.github/workflows/daily.yml`.
- Dockerfile API di `backend/Dockerfile`.
- Konfigurasi Vercel di `backend/vercel.json` dan `backend/.python-version`.
- Project Vercel `haindzs-projects/apikah-api` sudah dibuat dan dideploy lewat CLI.
- API live di `https://apikah-api.vercel.app`; `/health` 200 dan endpoint data mengembalikan `404 Belum ada run prediksi`.
- Environment Vercel production sudah diisi: `DATABASE_URL`, `CORS_ORIGINS` (placeholder), dan `STALE_AFTER_HOURS=30`.
- Migrasi Alembic baseline `0001_initial` sudah diterapkan ke Supabase.
- Konfigurasi Render lama di `backend/render.yaml` disimpan sebagai fallback.
- 18 artefak model XGBoost di `modeling/notebook_runs/run-20261201-101134-ea9ee5/artifacts/`.
- 6 metrik validasi di `modeling/notebook_runs/run-20261201-101134-ea9ee5/xgboost_*.json`.
- Kontrak model 49 fitur di `modeling/xgb_contract.py`.
- Label asli 2012-01-20 sampai 2026-09-30 di `data/hotspot_indonesia/combined/`.
- GeoJSON ADM2 dengan 519 kabupaten/kota di `data/geo/adm2_idn_simplified.geojson`.
- Frontend React + Vite + MapLibre yang masih membaca data statis.
- `main` sudah memiliki pemetaan horizon UI ke model di `frontend/src/lib/map-data.ts`: `d0 -> actual`, `d1 -> h1`, `d2 -> h2`, `d7 -> h7`.
- PR #8 di `main` membuat label layer hotspot mengikuti horizon: `d0` = “Hotspot aktual”, horizon lain = “Hotspot prediksi”.

### 3.2 Yang belum ada

- Panel fitur `data/features_processed/modeling_multihorizon_classes_frp/`.
- Data mentah crawler di `data/features_raw/`.
- Kode inference produksi untuk 18 artefak `.ubj`.
- Manifest model dan `preprocess.json`.
- Migrasi operasional `0002_operational_fields`, `0003_regions`, dan `0004_cell_features_latest`.
- Seed wilayah dan sel.
- Output prediksi asli yang siap dimuat ke Supabase.
- R2 bucket, token, dan upload artefak.
- Workflow harian yang benar-benar mengambil data dan menulis hasil.
- Adapter frontend dari data statis ke API.
- Domain frontend produksi dan CORS final.
- GitHub auto-deploy Vercel; saat ini project tidak terhubung ke repo karena repo bukan milik akun Vercel.
- Monitoring dan alert.

### 3.3 Status kesiapan deploy

| Komponen | Status | Dampak |
|---|---|---|
| Artefak model | Siap | 18 `.ubj` dan 6 metrik validasi sudah ada |
| Kontrak 49 fitur | Siap di `modeling/xgb_contract.py` | Perlu disalin/diselaraskan ke backend |
| API Vercel | Live, empty state | `/health` 200; endpoint data `404` sampai ada run sukses |
| Prediksi asli | Belum ada | API belum bisa menyajikan data operasional |
| Panel fitur inference | Belum ada | Model belum bisa dijalankan untuk tanggal baru |
| Data mentah | Belum ada | Panel tidak bisa dibangun ulang dari repo |
| Manifest/preprocess | Belum ada | Inference belum bisa direproduksi |
| Skema database | Baseline diterapkan | Migrasi kolom operasional, wilayah, dan fitur sel belum ada |
| Frontend | Statis | Belum memanggil API dan belum punya domain produksi |

### 3.4 Blocker paling besar

1. Prediksi asli belum ada; yang tersedia baru artefak model.
2. Panel fitur input model tidak ada.
3. Data mentah untuk membangun panel tidak ada.
4. Manifest/preprocess model belum ada.
5. Skema database belum lengkap.
6. Frontend belum memanggil API.

Konsekuensi: API sudah live sebagai **infrastruktur dan API kosong**, bukan produksi berisi data asli. Jangan mengisi database dengan dummy dan jangan menandai layanan sebagai produksi sampai ada prediksi asli atau panel fitur.

## 4. Model yang akan dipakai

### 4.1 Artefak

```text
modeling/notebook_runs/run-20261201-101134-ea9ee5/
  artifacts/
    xgboost_h1_s1.ubj
    xgboost_h1_ge2.ubj
    xgboost_h1_ge3.ubj
    xgboost_h2_s1.ubj
    xgboost_h2_ge2.ubj
    xgboost_h2_ge3.ubj
    xgboost_w1_s1.ubj
    xgboost_w1_ge2.ubj
    xgboost_w1_ge3.ubj
    xgboost_w2_s1.ubj
    xgboost_w2_ge2.ubj
    xgboost_w2_ge3.ubj
    xgboost_w3_s1.ubj
    xgboost_w3_ge2.ubj
    xgboost_w3_ge3.ubj
    xgboost_w4_s1.ubj
    xgboost_w4_ge2.ubj
    xgboost_w4_ge3.ubj
  xgboost_h1.json
  xgboost_h2.json
  xgboost_w1.json
  xgboost_w2.json
  xgboost_w3.json
  xgboost_w4.json
```

### 4.2 Kontrak fitur

- `FEATURE_SET_ID`: `nonstatic49_v2`
- Jumlah fitur: 49
- Urutan fitur wajib sama dengan `modeling/xgb_contract.py`.
- Perubahan urutan menghasilkan prediksi salah tanpa error.
- `backend/contracts/feature_contract.json` saat ini hanya 40 fitur dan belum bisa dipakai untuk model ini.
- Kontrak backend harus diselaraskan menjadi 49 fitur sebelum inference produksi.

### 4.3 Horizon dan pemetaan API

| API | Model | Arti | Target |
|---|---|---|---|
| `h1` | `h1` | Besok | `T+1` |
| `h2` | `h2` | Lusa | `T+2` |
| `h7` | `w1` | Minggu depan | window `T+1..T+7` |
| `h14` opsional | `w2` | Dua minggu | window `T+1..T+14` |
| `h21` opsional | `w3` | Tiga minggu | window `T+1..T+21` |
| tidak diekspos | `w4` | Empat minggu | window `T+1..T+28` |

`h7` tidak boleh dianggap sama dengan `d7` tanpa persetujuan backend dan frontend. Pemetaan resmi untuk kontrak baru:

```text
h1 -> model h1
h2 -> model h2
h7 -> model w1
h14 -> model w2 (opsional)
h21 -> model w3 (opsional)
```

### 4.4 Cascade inference

Setiap horizon memiliki tiga booster:

- `s1`: `P(y >= 1)`
- `ge2`: `P(y >= 2 | y >= 1)`
- `ge3`: `P(y >= 3 | y >= 1)`

Rumus penggabungan:

```python
p_s1 = sigmoid(z_s1)
p_ge2_cond = sigmoid(z_ge2)
p_ge3_cond = min(sigmoid(z_ge3), p_ge2_cond)

p_ge1 = p_s1
p_ge2 = p_s1 * p_ge2_cond
p_ge3 = p_s1 * p_ge3_cond

probs = [
    1.0 - p_ge1,
    p_ge1 - p_ge2,
    p_ge2 - p_ge3,
    p_ge3,
]
probs = clip(probs, 1e-7, 1.0)
probs = probs / probs.sum(axis=1, keepdims=True)
```

Lalu terapkan `class_multipliers` dari JSON metrik:

```python
probs = probs * class_multipliers
probs = probs / probs.sum(axis=1, keepdims=True)
level = argmax(probs) + 1
```

Rekomendasi field API:

| Field | Nilai |
|---|---|
| `level` | `argmax(probs) + 1`, rentang 1-4 |
| `score` | `p_ge1`, probabilitas minimal satu hotspot |
| `probability` | `max(probs)`, keyakinan kelas terpilih |
| `drivers` | top-3 fitur dari `pred_contribs` model `s1`; jika tidak tersedia, array kosong |

`score` dan `probability` harus disepakati dengan frontend sebelum kontrak dibekukan.

### 4.5 Baseline metrik validasi

Angka ini bukan janji performa produksi; ini baseline dari artefak yang ada.

| Model | Macro F1 | QWK | n validasi |
|---|---:|---:|---:|
| `h1` | 0.447 | 0.518 | 3.826.644 |
| `h2` | 0.427 | 0.488 | 3.826.644 |
| `w1` | 0.564 | 0.650 | 3.826.644 |
| `w2` | 0.524 | 0.605 | 3.826.644 |
| `w3` | 0.506 | 0.583 | 3.826.644 |
| `w4` | 0.484 | 0.559 | 3.826.644 |

## 5. Prasyarat akun dan akses

- [x] Akun GitHub dengan akses repo dan Actions.
- [x] Akun Vercel.
- [x] Akun Supabase.
- [ ] Akun Cloudflare dengan R2 aktif.
- [ ] `FIRMS_MAP_KEY` aktif.
- [ ] Akses ke artefak model dan kontrak 49 fitur.
- [ ] Satu set prediksi asli untuk seed awal, atau panel fitur untuk menjalankan inference.
- [ ] Password database kuat dan disimpan di password manager. Rotasi jika password lama pernah terekspos.

## 6. Supabase Postgres

### 6.1 Project aktif

Status: project Supabase sudah dibuat, region Singapore, dan migrasi baseline sudah diterapkan.

- Project ref: `mrqiploybcukmdzwjqko`.
- URL: `https://mrqiploybcukmdzwjqko.supabase.co`.
- `DATABASE_URL` production sudah diisi di Vercel. Nilainya sensitif dan tidak bisa dibaca ulang dari dashboard/CLI.
- Jika perlu mengubah nilai, hapus lalu tambah ulang environment variable tersebut.

Gunakan pooler untuk Vercel dan GitHub Actions:

```text
postgresql+psycopg://postgres.mrqiploybcukmdzwjqko:<password>@aws-1-ap-southeast-1.pooler.supabase.com:6543/postgres?sslmode=require
```

Catatan:

- Host pooler harus `aws-1-ap-southeast-1.pooler.supabase.com`. Host `aws-0` pernah menghasilkan `tenant/user ... not found` dan HTTP 500.
- Port `6543` adalah transaction mode. Gunakan untuk API dan batch.
- Untuk migrasi Alembic, gunakan session mode port `5432` atau direct connection agar DDL tidak terpotong.
- Direct connection Supabase dapat memakai IPv6. Vercel Functions memakai pooler IPv4.
- Transaction mode tidak mendukung prepared statement persisten. Engine SQLAlchemy harus memakai:

```python
from sqlalchemy.pool import NullPool

engine_kwargs = {
    "pool_pre_ping": True,
    "connect_args": {"prepare_threshold": None},
}
if os.getenv("VERCEL"):
    engine_kwargs["poolclass"] = NullPool
else:
    engine_kwargs.update(pool_size=5, max_overflow=5, pool_recycle=300)

create_engine(settings.database_url, **engine_kwargs)
```

### 6.2 Migrasi dengan Alembic

Status: `0001_initial` sudah diterapkan ke Supabase. Tabel yang ada: `alembic_version`, `cell_registry`, `hotspots_recent`, `metrics_daily`, `model_runs`, `predictions_latest`, dan `region_daily`.

Scaffold yang sudah tersedia:

```text
backend/alembic.ini
backend/alembic/env.py
backend/alembic/script.py.mako
backend/alembic/versions/0001_initial.py
```

Migrasi lanjutan yang belum ada:

```text
backend/alembic/versions/0002_operational_fields.py
backend/alembic/versions/0003_regions.py
backend/alembic/versions/0004_cell_features_latest.py
```

Migrasi yang dibutuhkan:

| Migrasi | Isi |
|---|---|
| `0001_initial` | Baseline dari `001_init.sql`: `model_runs`, `cell_registry`, `predictions_latest`, `hotspots_recent`, `region_daily`, `metrics_daily` |
| `0002_operational_fields` | `model_runs.is_sample`, `artifact_uri`, `data_as_of`; `predictions_latest.probability`, `window_days`, `window_start`, `window_end`; `region_daily.region_code`, `window_days`, `window_start`, `window_end` |
| `0003_regions` | Tabel `regions` dengan `region_code`, `level`, `province`, `kabupaten`, `lat_c`, `lon_c`; kolom `kabupaten`, `kabupaten_code`, `province_code` di `cell_registry` |
| `0004_cell_features_latest` | Tabel `cell_features_latest` untuk snapshot 49 fitur per sel; indeks dan constraint |

Aturan:

- Jangan mengubah `001_init.sql` setelah DB produksi dibuat. Jadikan baseline Alembic.
- Semua perubahan skema setelah baseline melalui Alembic.
- Data lake tidak memakai Alembic. Gunakan kontrak, manifest, dan versi dataset.
- Jalankan migrasi sebelum deploy API pertama:

```bash
alembic -c backend/alembic.ini upgrade head
```

### 6.3 Seed data

Status: belum dijalankan. Tabel masih kosong; jangan mengisi dengan data dummy. Seed `cell_registry` menunggu daftar 3.583 sel yang disepakati.

Urutan seed:

1. `regions` dari `data/geo/adm2_idn_simplified.geojson`.
   - 519 kabupaten/kota.
   - 38 provinsi unik.
   - Kode memakai properti `kode`.
2. `cell_registry`.
   - Gunakan daftar sel training yang disepakati, bukan 3.267 sel skeleton.
   - Jumlah target: 3.583 sel.
   - Isi `lat_c`, `lon_c`, `province`, `island`, `peat_pct`, `kabupaten_code`, `province_code`.
   - Lakukan spatial join centroid sel ke ADM2 sekali saat seed.
3. `model_runs`.
   - Satu baris untuk model `v2026.12.1`.
   - `artifact_uri` menunjuk ke R2.
   - `is_sample=false`.
4. `predictions_latest`.
   - Dari file prediksi asli tim ML.
   - Horizon yang dimuat: `h1`, `h2`, `h7`.
   - Jika `h14`/`h21` disetujui, tambahkan `w2`/`w3`.
5. `hotspots_recent`.
   - FIRMS NRT 72 jam terakhir.
6. `region_daily`.
   - Agregasi `predictions_latest` ke provinsi dan kabupaten.
7. `metrics_daily`.
   - Dari metrik validasi/backtest yang tersedia.

Skrip yang perlu dibuat:

```text
backend/scripts/seed_regions.py
backend/scripts/seed_cells.py
backend/scripts/seed_predictions.py
backend/scripts/seed_hotspots.py
backend/pipeline/aggregate_regions.py
backend/scripts/verify_seed.py
```

Semua seed harus idempotent (`insert ... on conflict ...`).

### 6.4 Validasi database

Query minimum setelah seed:

```sql
select count(*) from regions;                 -- 519 + 38
select count(*) from cell_registry;           -- 3.583
select count(*) from predictions_latest;      -- 3.583 x 3 horizon
select count(*) from hotspots_recent;         -- > 0
select count(*) from region_daily;            -- 519 x 3 + 38 x 3
select count(*) from model_runs where status = 'success';
```

Cek juga:

- Tidak ada `cell_id` di `predictions_latest` yang tidak ada di `cell_registry`.
- Tidak ada `kabupaten_code` kosong.
- Tidak ada `score` di luar 0-1.
- Tidak ada `level` di luar 1-4.
- `generated_at` adalah run terbaru.
- `is_sample=false`.

### 6.5 Retensi

- `predictions_latest`: simpan 7 run terakhir, hapus sisanya.
- `hotspots_recent`: simpan 72 jam, hapus lebih lama.
- `region_daily`: simpan 90 hari.
- `metrics_daily`: simpan 365 hari.
- `cell_registry` dan `regions`: permanen.

## 7. Cloudflare R2

### 7.1 Bucket

- Nama: `apikah-data`.
- Privat.
- Lokasi: Automatic.
- Jangan aktifkan public bucket kecuali ada kebutuhan eksplisit.
- Buat API token dengan izin Object Read & Write hanya untuk bucket ini.

### 7.2 Layout

```text
apikah-data/
  models/
    v2026.12.1/
      manifest.json
      preprocess.json
      artifacts/
        xgboost_h1_s1.ubj
        ...
  features/
    as_of=YYYY-MM-DD/
      features.parquet
  predictions/
    YYYY-MM-DD/
      predictions.parquet
      risk_h1.geojson
      risk_h2.geojson
      risk_h7.geojson
  metrics/
    YYYY-MM-DD/
      verification.json
  manifests/
    latest.json
  _tmp/
```

### 7.3 Manifest model

`models/v2026.12.1/manifest.json` minimal:

```json
{
  "model_version": "v2026.12.1",
  "data_version": "2026-12-01",
  "feature_set_id": "nonstatic49_v2",
  "feature_count": 49,
  "feature_hash": "<sha256 urutan fitur>",
  "horizons": {
    "h1": "artifacts/xgboost_h1",
    "h2": "artifacts/xgboost_h2",
    "w1": "artifacts/xgboost_w1",
    "w2": "artifacts/xgboost_w2",
    "w3": "artifacts/xgboost_w3",
    "w4": "artifacts/xgboost_w4"
  },
  "class_names": ["tanpa", "rendah", "sedang", "tinggi"],
  "class_multipliers": {
    "h1": [1.0, 1.54, 4.46, 1.10],
    "h2": [1.0, 1.61, 4.67, 1.21],
    "w1": [1.0, 1.54, 2.87, 0.93]
  },
  "metrics": {
    "h1": {"macro_f1": 0.447, "qwk": 0.518},
    "h2": {"macro_f1": 0.427, "qwk": 0.488},
    "w1": {"macro_f1": 0.564, "qwk": 0.650}
  },
  "trained_at": "2026-12-01T10:11:34Z",
  "git_sha": "<commit>"
}
```

`preprocess.json` minimal:

```json
{
  "feature_order": ["t2m_mean", "t2m_max", "..."],
  "fill_value": 0.0,
  "clip_bounds": {},
  "grid_version": "0.25deg",
  "target_time_basis": "local_solar_date"
}
```

Aturan:

- Model tidak boleh dimuat jika `feature_count`, hash, atau urutan tidak cocok.
- `class_multipliers` harus dibaca dari manifest, bukan hardcoded di API.
- Simpan checksum SHA-256 setiap artefak.
- `latest.json` menunjuk versi model aktif agar rollback mudah.

### 7.4 Unggah artefak

Gunakan salah satu:

- `rclone` ke R2.
- Skrip `boto3` di `backend/scripts/upload_model.py`.
- GitHub Actions dengan secrets R2.

Jangan menaruh token R2 di repo atau di frontend.

## 8. Inference dan pipeline harian

### 8.1 Jadwal

Workflow saat ini:

```yaml
schedule:
  - cron: "0 22 * * *" # 05:00 WIB
```

Pertahankan jadwal ini. Tambahkan `workflow_dispatch` untuk uji manual dan `concurrency` agar tidak ada dua run bersamaan.

### 8.2 Langkah pipeline

```text
1. Preflight
   - cek env wajib
   - cek koneksi Supabase
   - cek akses R2
   - cek FIRMS_MAP_KEY

2. Ambil data
   - FIRMS NRT 72 jam
   - forecast cuaca Open-Meteo/GFS untuk h1/h2/w1
   - NOAA Nino3.4 dan DMI bulanan
   - CEMS terbaru yang tersedia

3. Normalisasi
   - tanggal lokal solar
   - deduplikasi hotspot
   - konversi satelit/frp/confidence
   - simpan snapshot ke R2

4. Bangun fitur
   - 3.583 sel
   - 49 fitur dengan urutan kontrak
   - fitur observasi sampai T-1
   - target date T+1, T+2, T+7

5. Validasi
   - tidak ada NaN tak terduga
   - nilai ekstrem sesuai batas
   - tidak ada kebocoran target
   - hash fitur cocok dengan manifest

6. Inference
   - muat 3 booster per horizon
   - sigmoid + cascade
   - class multipliers
   - level, score, probability, drivers

7. Tulis hasil
   - R2: Parquet + GeoJSON
   - Supabase: transaksi tunggal
   - model_runs.status = success

8. Verifikasi
   - bandingkan prediksi kemarin dengan hotspot aktual
   - tulis metrics_daily

9. Notifikasi
   - sukses: ringkasan run
   - gagal: detail error, tanpa menimpa run sukses terakhir
```

### 8.3 Aturan idempotensi

- `run_id` format: `YYYYMMDD-HHMMSS-<git_sha_7>`.
- Gunakan advisory lock Postgres atau lock R2 `_tmp/<run_id>.lock`.
- Tulis R2 dulu, verifikasi, lalu tulis DB dalam satu transaksi.
- Jika DB gagal, hapus/abaikan prefix R2 run tersebut.
- Jangan menimpa prefix run lain.

### 8.4 Penanganan kegagalan

- `model_runs.status` menjadi `failed` dengan `metrics.error`.
- `predictions_latest` run lama tetap ada.
- API memilih run `success` terbaru.
- Frontend menampilkan `DATA BASI` jika `generated_at` melewati `stale_after_hours`.
- Jangan fallback ke prediksi dummy.

### 8.5 Runtime dan kuota

- Target runtime: < 30 menit.
- Batas GitHub Actions: 6 jam.
- Dataset harian kecil: 3.583 sel x 3 horizon x 49 fitur.
- Prediksi harian: sekitar 10.749 baris.
- Jangan menulis fitur historis ke Supabase; simpan di R2.

### 8.6 Secrets GitHub Actions

| Secret | Wajib | Catatan |
|---|---|---|
| `DATABASE_URL` | Ya | Pooler Supabase |
| `FIRMS_MAP_KEY` | Ya | FIRMS NRT |
| `R2_ENDPOINT` | Ya | `https://<account-id>.r2.cloudflarestorage.com` |
| `R2_BUCKET` | Ya | `apikah-data` |
| `R2_ACCESS_KEY_ID` | Ya | Token R2 |
| `R2_SECRET_ACCESS_KEY` | Ya | Token R2 |
| `R2_PUBLIC_BASE_URL` | Tidak | Hanya jika ada arsip publik |
| `OPEN_METEO_BASE_URL` | Tidak | Default API publik |
| `MODEL_VERSION` | Ya | `v2026.12.1` |
| `DATA_VERSION` | Ya | Tanggal data |
| `ALERT_WEBHOOK_URL` | Tidak | Discord/Slack |

## 9. Deploy API ke Vercel

### 9.1 Konfigurasi Vercel

Status: project sudah dibuat dan dideploy lewat Vercel CLI.

- Project: `haindzs-projects/apikah-api`.
- URL produksi: `https://apikah-api.vercel.app`.
- Project ID: `prj_DccaiK45Sl0up90IAn9vsZ2hznyc`.
- Deploy dilakukan dari direktori `backend`, jadi Root Directory Vercel tidak diset.
- GitHub auto-deploy belum aktif. Project tidak terhubung ke repo karena repo `RandiBro234/APIKAH` bukan milik akun Vercel ini. Deploy berikutnya manual lewat CLI.
- Jika nanti repo di-fork atau dipindahkan ke akun sendiri, hubungkan ulang lewat `vercel git connect`.
- Konfigurasi region ada di `backend/vercel.json` dan versi Python di `backend/.python-version`.

```json
{
  "$schema": "https://openapi.vercel.sh/vercel.json",
  "regions": ["sin1"]
}
```

Catatan:

- Vercel mendeteksi `app/main.py` sebagai entrypoint FastAPI.
- Region function: `sin1` (Singapore), bukan default `iad1`.
- Docker tidak dipakai. `backend/Dockerfile` dan `backend/render.yaml` disimpan sebagai fallback.

### 9.2 Koneksi database

Status: sudah diperbaiki di `backend/app/core/db.py` dan sudah terhubung ke Supabase dari Vercel.

- `connect_args={"prepare_threshold": None}` untuk pooler transaction mode.
- Di Vercel (`VERCEL=1`), engine memakai `NullPool` agar koneksi tidak menumpuk.
- Di lokal/CI, engine tetap memakai pool kecil.
- `DATABASE_URL` production memakai host `aws-1-ap-southeast-1.pooler.supabase.com` dan port `6543`.
- Host `aws-0` menyebabkan error `tenant/user ... not found`; jangan dipakai untuk project ini.
- Setelah mengubah environment variable, deploy ulang agar nilai baru dipakai.

### 9.3 Perbaikan API

- `/health` tetap liveness tanpa DB.
- Tambahkan `/health/ready` opsional untuk cek DB.
- `/v1/meta` mengembalikan `horizons` sebagai map:

```json
{"h1": 1, "h2": 2, "h7": 7}
```

- `/v1/meta` mengembalikan `is_sample=false` dari database, bukan hardcode.
- `/v1/risk/{horizon}` hanya menerima `h1`, `h2`, `h7` (dan `h14`/`h21` jika disetujui).
- Properti fitur:

```json
{
  "cell_id": 50029,
  "level": 4,
  "score": 0.62,
  "probability": 0.41,
  "prediction_date": "2026-12-02",
  "horizon": "h1",
  "province": "Riau",
  "island": "Sumatra",
  "drivers": ["..."],
  "peat_pct": 88
}
```

- `/v1/regions` mendukung `level=province|kabupaten`.
- `/v1/regions` mengembalikan `region_code` dan `region_name`.
- `/v1/hotspots?hours=72` mengembalikan Point dengan `time_local` WIB.
- `/v1/history` tetap `501` sampai pembaca R2 siap.
- GZip sudah aktif.
- Aktifkan ETag dan `Cache-Control` untuk risk.
- CORS hanya GET, origin frontend, `max_age=600`.

### 9.4 CORS

Nilai sementara di Vercel production:

```text
CORS_ORIGINS=https://apikah.vercel.app,http://localhost:5173
```

`https://apikah.vercel.app` masih placeholder karena frontend belum dibuat. Setelah domain frontend production ada, ganti nilainya dengan domain asli dan pertahankan `http://localhost:5173` hanya untuk development.

Jangan memakai `*` untuk produksi. `CORS_ORIGIN_REGEX` belum dibaca oleh kode saat ini; jangan set variabel itu sampai dukungannya ditambahkan. Untuk preview Vercel, tambahkan origin preview secara eksplisit atau gunakan domain produksi.

### 9.5 Langkah deploy

Karena GitHub auto-deploy belum aktif, deploy dilakukan manual dari `backend`:

```powershell
npx vercel login
cd backend
npx vercel link --yes --project apikah-api
npx vercel deploy --prod --yes
```

Set environment hanya sekali atau saat nilainya berubah. Saat diminta `Make it sensitive?`, pilih `yes` untuk `DATABASE_URL`; nilai sensitif tidak bisa dibaca ulang dari dashboard/CLI:

```powershell
npx vercel env add DATABASE_URL production --force
npx vercel env add CORS_ORIGINS production --value "https://apikah.vercel.app,http://localhost:5173" --yes --force
npx vercel env add STALE_AFTER_HOURS production --value 30 --yes --force
```

Setelah mengubah environment variable, deploy ulang:

```powershell
npx vercel deploy --prod --yes
```

Smoke test yang sudah dijalankan pada 1 Desember 2026:

```powershell
curl.exe -i https://apikah-api.vercel.app/health
curl.exe -i https://apikah-api.vercel.app/v1/meta
curl.exe -i https://apikah-api.vercel.app/v1/risk/h1
```

Hasil:

- `/health` → `200 {"status":"ok","service":"apikah-api"}`
- `/v1/meta` → `404 {"detail":"Belum ada run prediksi"}`
- `/v1/risk/h1` → `404 {"detail":"Belum ada run prediksi"}`

Jika `/v1/meta` mengembalikan `503 Database belum dikonfigurasi`, `DATABASE_URL` belum terpasang atau deployment belum diulang. Jika `500`, cek log dengan:

```powershell
npx vercel logs --since 10m --query "level:error"
```

### 9.6 Batasan Vercel

- Function region tunggal: `sin1`.
- Response body maksimum 4.5 MB; risiko GeoJSON harus diuji dengan data asli.
- Python bundle maksimum 500 MB.
- Hobby bersifat non-komersial.
- Cold start lebih singkat daripada Render Free.
- Jangan menjalankan inference atau migrasi Alembic dari Vercel.
- Tanpa koneksi Git, setiap perubahan harus dideploy manual dengan `npx vercel deploy --prod --yes`.
- Environment variable bertipe sensitif tidak bisa dibaca ulang; simpan nilai aslinya di password manager.

## 10. Deploy frontend ke Vercel

Platform final: Vercel. Netlify dan Cloudflare Pages tidak dipakai pada rencana ini.

### 10.1 Environment

```text
VITE_API_BASE_URL=https://apikah-api.vercel.app
VITE_DATA_MODE=api
```

Preview deployment boleh memakai API produksi hanya jika origin preview ditambahkan eksplisit ke `CORS_ORIGINS`. Pola wildcard preview tidak didukung kode saat ini.

### 10.2 Perubahan kode

- `frontend/src/lib/map-data.ts`:
  - pertahankan `modelHorizon()` yang sudah ada: `d0 -> actual`, `d1 -> h1`, `d2 -> h2`, `d7 -> h7`.
  - ganti `readJson('/data/...')` menjadi `${VITE_API_BASE_URL}/v1/...`.
  - fetch `/v1/risk/{h1|h2|h7}`, `/v1/hotspots?hours=72`, dan `/v1/meta`.
  - gunakan `AbortController` dan timeout.
  - validasi shape GeoJSON.
  - `is_sample` harus berasal dari `/v1/meta`, bukan ditebak dari `model_version`.
  - hapus fallback otomatis ke `.sample.geojson` di produksi. Jika fallback tetap dipakai, wajib berlabel `DATA CONTOH`/`DATA BASI`.
- `frontend/src/lib/horizons.ts`:
  - pertahankan key UI `d0/d1/d2/d7` untuk sementara.
  - adapter `map-data.ts` yang memetakan ke `h1/h2/h7`.
  - jangan mengganti key UI sebelum frontend dan backend menyepakati kontrak baru.
- `frontend/src/types/geojson.ts`:
  - tambah `h1/h2/h7` pada tipe `horizon` atau normalisasi di adapter.
  - tambah `prediction_date`, `probability`, `region_code` bila dipakai.
- Pertahankan label layer dari PR #8:
  - `d0` = “Hotspot aktual”.
  - horizon lain = “Hotspot prediksi”.
- Tampilkan selalu:

```text
Hotspot adalah deteksi satelit, bukan konfirmasi kebakaran.
```

- Jangan menampilkan angka simulasi sebagai fakta.
- Jangan memakai istilah “hutan hilang”.

### 10.3 Alternatif rewrite

Untuk menghindari CORS, Vercel dapat memakai rewrite:

```json
{
  "rewrites": [
    { "source": "/api/:path*", "destination": "https://apikah-api.vercel.app/:path*" }
  ]
}
```

Jika memakai rewrite, `VITE_API_BASE_URL=/api`. CORS tetap dikonfigurasi untuk akses langsung.

### 10.4 Langkah deploy

Karena repo belum dimiliki akun Vercel, gunakan CLI seperti API:

```powershell
cd frontend
npx vercel link --yes --project apikah-web
npx vercel env add VITE_API_BASE_URL production --value "https://apikah-api.vercel.app" --yes
npx vercel env add VITE_DATA_MODE production --value "api" --yes
npx vercel deploy --prod --yes
```

Jika repo sudah di-fork atau dipindahkan ke akun sendiri, baru gunakan Git import dengan Root Directory `frontend`, build command `npm run build`, dan output directory `dist`.

Setelah deploy:

1. Catat domain frontend production.
2. Ganti `CORS_ORIGINS` API dengan domain tersebut.
3. Cek peta, horizon, hotspot, detail sel, dan tabel wilayah.
4. Cek perilaku saat API mati atau mengembalikan `404` empty state.

## 11. Observability

Minimum:

| Kebutuhan | Alat |
|---|---|
| Log API | Vercel logs |
| Log pipeline | GitHub Actions logs + ringkasan job |
| Kesehatan API | Uptime monitor `/health` |
| Kesegaran data | `/v1/meta` + `stale_after_hours` |
| Metrik model | `metrics_daily` |
| Kuota DB | Supabase dashboard |
| Kuota R2 | Cloudflare dashboard |
| Alert | Email/Discord/Slack webhook |

Sinyal yang harus dipantau:

- Pipeline gagal 2 kali berturut-turut.
- `generated_at` lebih dari 30 jam.
- Jumlah prediksi turun drastis dari 3.583 x 3.
- `cell_registry` atau `regions` kosong.
- Error rate API > 1%.
- R2 upload gagal.
- Supabase connection limit.

## 12. Keamanan

- Tidak ada secret di repo.
- R2 token hanya izin bucket `apikah-data`.
- R2 bucket privat.
- `SUPABASE_SERVICE_KEY` tidak pernah dikirim ke frontend.
- Frontend hanya memanggil API.
- CORS whitelist.
- Rotasi token R2 dan password DB jika bocor.
- Review dependency.
- Jangan log connection string.
- Jangan aktifkan Supabase REST publik untuk tabel internal.
- Backup sebelum migrasi besar.

## 13. Biaya dan kuota

| Layanan | Kuota gratis | Perkiraan pemakaian |
|---|---|---|
| Vercel Functions | Hobby, 2 GB memory | Trafik rendah, response < 4.5 MB |
| Supabase | 500 MB DB | < 50 MB untuk data panas |
| R2 | 10 GB, egress gratis | < 2 GB untuk 90 hari |
| GitHub Actions | 2.000 menit/bulan (private) | 1 run/hari, < 30 menit |

Jangan menyimpan data mentah 16,9 GB atau fitur historis penuh di Supabase/R2 produksi tanpa perhitungan ulang.

## 14. Urutan eksekusi

### Kondisi saat ini: API live, prediksi belum ada

Sudah selesai:

1. Supabase dibuat dan migrasi baseline `0001_initial` diterapkan.
2. API Vercel dibuat dan dideploy lewat CLI.
3. `DATABASE_URL`, `CORS_ORIGINS` sementara, dan `STALE_AFTER_HOURS` diisi di production.
4. `/health` 200; `/v1/meta` dan `/v1/risk/h1` mengembalikan `404` empty state.

Berikutnya:

1. Seed `regions` dan `cell_registry` setelah daftar 3.583 sel disepakati.
2. Siapkan R2 dan unggah 18 artefak model + manifest.
3. Lengkapi migrasi operasional `0002`-`0004`.
4. Tunggu prediksi asli dari tim ML, lalu seed `model_runs` dan `predictions_latest`.
5. Deploy frontend dengan adapter API dan empty state yang jelas.
6. Ganti `CORS_ORIGINS` placeholder dengan domain frontend production.
7. Pastikan frontend tidak menampilkan data contoh sebagai fakta.

Yang belum bisa dikerjakan:

- Menjalankan model untuk tanggal baru.
- Mengisi `predictions_latest`.
- Menguji `/v1/risk/h1`, `/v1/risk/h2`, `/v1/risk/h7` dengan data asli.
- Menandai layanan sebagai produksi berisi data.

### Jalur minimum setelah prediksi asli tersedia

Syarat: tim ML memberikan satu file prediksi asli, misalnya Parquet atau GeoJSON satu tanggal.

1. Seed `model_runs`, `predictions_latest`, `hotspots_recent`, `region_daily`.
2. Redeploy API jika ada perubahan kode atau environment.
3. Deploy frontend dengan adapter API.
4. Smoke test end-to-end.
5. Verifikasi tidak ada data contoh yang tampil.

Ini adalah jalur tercepat untuk menampilkan data asli tanpa menunggu pipeline harian.

### Jalur lengkap setelah panel fitur tersedia

1. Selesaikan Supabase + Alembic + seed.
2. Siapkan R2 + manifest model.
3. Buat skrip inference 49 fitur dan tulis R2.
4. Buat workflow harian nyata.
5. Deploy API.
6. Deploy frontend.
7. Aktifkan jadwal harian.
8. Verifikasi 3 hari berturut-turut.

### Critical path

```text
Prediksi asli ATAU panel fitur
  -> seed DB
  -> API (sudah live)
  -> frontend deploy
  -> pipeline harian
```

Selama prediksi asli dan panel fitur belum ada, critical path berhenti di “API kosong + frontend empty state”. Jangan mengisi dengan dummy dan jangan menandainya sebagai produksi.

## 15. Checklist acceptance

Checklist ini adalah target produksi berisi data asli. Selama prediksi asli belum ada, hanya `/health` dan empty state yang boleh dianggap lulus. Endpoint data harus mengembalikan `404`/`503`, bukan data dummy.

Status 1 Desember 2026:

- [x] Supabase aktif dan migrasi baseline diterapkan.
- [x] API Vercel live di `https://apikah-api.vercel.app`.
- [x] `/health` 200.
- [x] `/v1/meta` dan `/v1/risk/h1` 404 empty state.
- [ ] Prediksi asli di database.
- [ ] Frontend production dan CORS final.
- [ ] R2 dan pipeline harian.

### API

- [x] `/health` 200.
- [ ] `/v1/meta` 200, `is_sample=false`, `generated_at` valid.
- [ ] `/v1/risk/h1` 200, GeoJSON valid.
- [ ] `/v1/risk/h2` 200.
- [ ] `/v1/risk/h7` 200 dan memakai model `w1`.
- [ ] `/v1/hotspots?hours=72` 200.
- [ ] `/v1/regions?level=province` 200.
- [ ] `/v1/regions?level=kabupaten` 200.
- [ ] `/v1/cells/{cell_id}` 200.
- [ ] `/v1/history` 501 dengan pesan jelas.
- [ ] CORS dari domain frontend berhasil.
- [ ] GZip aktif.
- [ ] Tidak ada error 500 di log.

### Database

- [ ] `regions` 519 kabupaten + 38 provinsi.
- [ ] `cell_registry` 3.583 sel.
- [ ] `predictions_latest` 3.583 x 3 horizon.
- [ ] Tidak ada orphan `cell_id`.
- [ ] `score` 0-1, `level` 1-4.
- [ ] `model_runs` terbaru `success`.
- [ ] Retensi berjalan.

### R2

- [ ] Model manifest ada.
- [ ] 18 artefak `.ubj` ada.
- [ ] Checksum cocok.
- [ ] `predictions/YYYY-MM-DD/` berisi Parquet dan GeoJSON.
- [ ] Bucket privat.
- [ ] Token tidak bocor.

### Pipeline

- [ ] `workflow_dispatch` sukses.
- [ ] Cron 05:00 WIB aktif.
- [ ] Run tidak tumpang tindih.
- [ ] Gagal tidak menimpa run sukses.
- [ ] `metrics_daily` terisi.
- [ ] Notifikasi gagal berfungsi.

### Frontend

- [ ] Peta memuat data API.
- [ ] Horizon `h1`, `h2`, `h7` berfungsi.
- [ ] Hotspot aktual tampil terpisah dari prediksi.
- [ ] Label layer `d0` = “Hotspot aktual”, horizon lain = “Hotspot prediksi”.
- [ ] Detail sel menampilkan skor dan level.
- [ ] Tabel wilayah menampilkan provinsi/kabupaten.
- [ ] Banner data basi muncul saat perlu.
- [ ] Catatan “deteksi satelit” terlihat.
- [ ] Fallback statis berlabel jelas.

### Keamanan

- [ ] Tidak ada secret di repo.
- [ ] CORS tidak wildcard.
- [ ] R2 privat.
- [ ] Service key tidak ada di frontend.
- [ ] Dependency review selesai.

## 16. Rollback

### API

- Vercel: promote deployment sebelumnya atau redeploy commit sebelumnya.
- Jika error karena migrasi, jalankan `alembic downgrade -1` setelah backup.
- Jangan hapus tabel saat rollback darurat.

### Prediksi

- Tandai run bermasalah:

```sql
update model_runs
set status = 'failed'
where run_id = '<run_id>';
```

- API akan memilih run `success` sebelumnya.
- Jangan menghapus `predictions_latest` run lama sampai run baru terverifikasi.

### Pipeline

- Nonaktifkan jadwal sementara.
- Jalankan manual dengan `workflow_dispatch`.
- Perbaiki dan ulangi dengan `run_id` baru.

### Frontend

- Redeploy deployment Vercel sebelumnya.
- Jika API bermasalah, tampilkan fallback dengan label `DATA BASI`, bukan data palsu.

## 17. Risiko dan mitigasi

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Panel fitur tidak ada | Inference tidak bisa jalan | Minta ekspor prediksi asli; deploy API lebih dulu |
| Manifest model tidak ada | Salah urutan fitur | Buat manifest + hash + golden test |
| Pooler Supabase salah mode | Koneksi putus/prepared statement error | `prepare_threshold=None`, migrasi via session mode |
| Vercel response > 4.5 MB | Risk GeoJSON gagal | Uji payload asli; pagination/streaming jika perlu |
| Vercel cold start | Frontend timeout | Timeout 15-20 detik, retry, loading state |
| Cron gagal | Data basi | Alert, run manual, API tetap sajikan run terakhir |
| Data source terlambat | Fitur tidak lengkap | Tandai kualitas data; jangan dummy |
| Kuota free tier | Layanan berhenti | Monitor kuota; data panas saja |
| CORS salah | Frontend gagal | Uji dari domain preview dan produksi |
| Model artifact berubah | Prediksi salah | Checksum, versioning, `latest.json` |
| Timezone | Target date bergeser | Tanggal lokal solar untuk data, WIB untuk API |

## 18. Keputusan yang masih perlu dikonfirmasi

1. Domain kustom dan nama layanan final.
2. Definisi `score`: `P(y>=1)` atau expected severity.
3. Metode `drivers`: SHAP/`pred_contribs` atau array kosong.
4. Apakah `h14` dan `h21` diekspos.
5. Supabase sudah dibuat; R2 belum. Domain frontend production juga belum ada.
6. Mana yang lebih cepat disiapkan tim ML: ekspor satu tanggal prediksi atau panel fitur lengkap.

## 19. Referensi file

- `backend/app/main.py`
- `backend/app/core/config.py`
- `backend/app/core/db.py`
- `backend/app/models/tables.py`
- `backend/app/repositories/queries.py`
- `backend/app/api/routes/`
- `backend/alembic.ini`
- `backend/alembic/versions/0001_initial.py`
- `backend/migrations/001_init.sql`
- `backend/pipeline/run_daily.py`
- `backend/contracts/feature_contract.json`
- `backend/contracts/api_contract.md`
- `backend/Dockerfile`
- `backend/vercel.json`
- `backend/.python-version`
- `backend/.gitignore` (mengabaikan `.vercel`, `.env`, dan `.env.local`)
- `backend/render.yaml` (fallback)
- `backend/requirements.txt`
- `.github/workflows/daily.yml`
- `frontend/src/App.tsx`
- `frontend/src/lib/map-data.ts`
- `frontend/src/lib/horizons.ts`
- `frontend/src/types/geojson.ts`
- `modeling/xgb_contract.py`
- `modeling/notebook_runs/run-20261201-101134-ea9ee5/`
- `data/geo/adm2_idn_simplified.geojson`
- `data/hotspot_indonesia/combined/hotspot_indonesia_2012_2026-09.parquet`
