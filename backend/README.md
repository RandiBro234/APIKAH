# Backend APIKAH

Status: Fase 0. Skeleton API, kontrak data, dan skema database. Belum ada data produksi dan belum ada kode lama yang diubah.

Rencana lengkap ada di `docs/backend/RENCANA_BACKEND.md` (di-ignore Git).

## Struktur

```text
backend/
  app/
    main.py                 # entrypoint FastAPI
    api/routes/             # health, meta, risk, hotspots, cells, regions, history, metrics, predictions
    core/                   # config dan koneksi database
    models/tables.py        # model SQLAlchemy
    schemas/risk.py         # skema respons Pydantic
    repositories/queries.py # query database
    services/model_loader.py# pemuat artefak model XGBoost
  contracts/
    feature_contract.json   # kontrak fitur, grid, target, anti-bocor
    feature_list.json       # daftar fitur model
    api_contract.md         # kontrak endpoint
  migrations/001_init.sql   # skema Postgres/Supabase
  pipeline/run_daily.py     # pipeline harian
  tests/                    # tes kontrak, config, model_loader, dan API
  Dockerfile
  render.yaml
  requirements.txt
```

## Menjalankan lokal

Dari root repo (direkomendasikan memakai `.venv` di root):

```powershell
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
Copy-Item backend\.env.example backend\.env   # isi DATABASE_URL jika belum ada
uvicorn backend.app.main:app --reload --port 8002 --env-file backend/.env
```

Atau dari direktori `backend/`:

```powershell
cd backend
uvicorn app.main:app --reload --port 8002 --env-file .env
```

`backend/app/core/config.py` membaca variabel dari environment proses (tidak memuat `.env` otomatis), jadi flag `--env-file` atau `$env:DATABASE_URL` wajib diberikan. Tanpa `DATABASE_URL`, endpoint `/health` tetap hidup (`200`), sedangkan endpoint data mengembalikan `503`.

## Endpoint

- `GET /health`
- `GET /v1/meta`
- `GET /v1/risk/{horizon}` (`d0`, `h1`, `h2`, `w1`-`w4`, atau angka `0`-`28`)
- `GET /v1/hotspots?hours=72`
- `GET /v1/cells/{cell_id}?horizon=`
- `GET /v1/regions?level=province&horizon=1`
- `GET /v1/predictions/{horizon}`
- `GET /v1/history` (501 sampai arsip R2 diimplementasikan)
- `GET /v1/metrics?days=30`

Detail ada di `contracts/api_contract.md`.

## Tes

```powershell
python -m unittest discover -s backend/tests -v
python backend/pipeline/run_daily.py --dry-run
```

## Environment

| Variabel | Wajib | Keterangan |
|---|---|---|
| `DATABASE_URL` | untuk endpoint data | Postgres/Supabase |
| `SUPABASE_URL` | belum dipakai | disiapkan untuk Storage |
| `SUPABASE_SERVICE_KEY` | belum dipakai | jangan diekspos ke klien |
| `R2_PUBLIC_BASE_URL` | belum dipakai | arsip GeoJSON/Parquet |
| `CORS_ORIGINS` | tidak | default `http://localhost:5173` |
| `STALE_AFTER_HOURS` | tidak | default `24` |

## Deploy

- API: Render free web service, `render.yaml`.
- Pipeline harian: `.github/workflows/daily.yml` (saat ini dry-run).
- Database: Supabase Postgres, jalankan `migrations/001_init.sql`.
- Arsip: Cloudflare R2.
