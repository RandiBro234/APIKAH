# Handoff: API Vercel membaca R2

Untuk pengelola project Vercel `apikah-api`. Tujuannya: dashboard prediksi
minimal jalan tanpa menunggu Supabase.

Status: kontrak `r2-api-v1` sudah diimplementasikan di API Vercel. Data R2 untuk `2026-09-02` tersedia; frontend adapter belum aktif. Berkas kontrak mesin: `backend/contracts/r2_contract.json`.

## Peran

```text
R2 (privat)  ->  Vercel API (perantara)  ->  frontend
```

- Browser tidak pernah memanggil R2 dan tidak pernah memegang kredensial.
- API hanya membaca. Tidak menulis, tidak menjalankan model.

## 1. Buat token baca

Cloudflare dashboard -> R2 -> Manage R2 API Tokens -> Create Account API token:

- Permission: **Object Read only**
- Scope: bucket `apikah-data` saja
- Simpan Access Key ID dan Secret Access Key (hanya tampil sekali)

Jangan memakai token Read & Write milik proses unggah.

## 2. Pasang environment di Vercel

Project `apikah-api` -> Settings -> Environment Variables -> Production:

```text
R2_ENDPOINT=https://<account-id>.r2.cloudflarestorage.com
R2_BUCKET=apikah-data
R2_ACCESS_KEY_ID=<token read-only>
R2_SECRET_ACCESS_KEY=<secret read-only>
```

Lalu redeploy. Function hanya membaca env saat deploy.

## 3. Cara API mengambil objek

R2 memakai S3 API. Contoh minimal:

```python
import os
import boto3
from botocore.config import Config

client = boto3.client(
    "s3",
    endpoint_url=os.environ["R2_ENDPOINT"],
    region_name="auto",
    aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
    aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
    config=Config(signature_version="s3v4", retries={"max_attempts": 3}),
)

def get_bytes(key: str) -> bytes:
    return client.get_object(Bucket=os.environ["R2_BUCKET"], Key=key)["Body"].read()
```

Simpan cache memori sederhana (60 detik) agar satu instance tidak mengunduh
objek yang sama berulang kali.

## 4. Objek yang dibaca

```text
meta.json
predictions/latest.json
predictions/<tanggal>/risk_h1.geojson
predictions/<tanggal>/risk_h2.geojson
predictions/<tanggal>/risk_h7.geojson
hotspots/72h.geojson
hotspots/72h.meta.json
```

`predictions/latest.json` adalah pointer. Jangan menulis tanggal di kode.

```json
{
  "date": "2026-09-02",
  "model_version": "v2026.12.1",
  "data_version": "2026-09-02",
  "generated_at": "2026-12-02T00:00:00Z",
  "horizons": {
    "h1": { "horizon_days": 1, "target_date": "2026-09-03", "file": "risk_h1.geojson" },
    "h2": { "horizon_days": 2, "target_date": "2026-09-04", "file": "risk_h2.geojson" },
    "h7": { "horizon_days": 7, "target_date": "2026-09-09", "file": "risk_h7.geojson" }
  }
}
```

## 5. Endpoint

| Endpoint | Sumber R2 | Perilaku |
|---|---|---|
| `GET /health` | - | `{"status":"ok","git_sha":"..."}` |
| `GET /v1/meta` | `meta.json` | kirim apa adanya |
| `GET /v1/risk/{h1\|h2\|h7}` | `latest.json` + `risk_<h>.geojson` | kirim GeoJSON apa adanya |
| `GET /v1/hotspots` | `hotspots/72h.geojson` | kirim GeoJSON apa adanya; query `hours` opsional 1-168 |
| `/v1/cells`, `/v1/regions`, `/v1/metrics`, `/v1/history` | - | `501` dengan pesan jelas |

Header:

```text
Content-Type: application/geo+json
Cache-Control: public, s-maxage=300, stale-while-revalidate=60
ETag: "<tanggal>-<horizon>"
```

## 6. Bentuk data

`meta.json`:

```json
{
  "generated_at": "2026-12-02T00:00:00Z",
  "data_hotspot_latest_at": "2026-09-30T16:00:00Z",
  "model_version": "v2026.12.1",
  "data_version": "2026-09-02",
  "stale_after_hours": 30,
  "is_sample": false,
  "features_latest_at": "2026-09-02",
  "horizons": ["h1", "h2", "h7"]
}
```

Properti minimum tiap feature risiko (dipakai frontend):

```json
{
  "cell_id": 2144,
  "level": 2,
  "score": 0.31,
  "horizon_days": 1,
  "target_date": "2026-09-03",
  "probability": 0.44,
  "drivers": ["frp_max_today", "..."],
  "province": null,
  "island": null,
  "peat_pct": null
}
```

`horizon_days` dan `target_date` **wajib**. Frontend memetakan keduanya menjadi
`horizon` dan `prediction_date`. `probability` opsional; bila tidak ada,
tooltip memakai `score`.

Properti hotspot:

```json
{ "time_local": "2026-09-30T11:40:00+07:00", "confidence": "n", "frp": 3.01 }
```

## 7. Aturan gagal

| Kondisi | Status | Detail |
|---|---|---|
| `latest.json` tidak ada | 503 | `Belum ada prediksi` |
| objek horizon tidak ada | 404 | `Data untuk horizon ini belum tersedia` |
| R2 tidak dapat diakses | 503 | `Sumber data tidak dapat diakses` |
| horizon bukan h1/h2/h7 | 400 | `Horizon harus h1, h2, atau h7` |

Jangan mengembalikan data contoh dari server. Frontend punya fallback statis
sendiri yang sudah berlabel.

## 8. Verifikasi

```bash
curl -sS https://apikah-api.vercel.app/health
curl -sS https://apikah-api.vercel.app/v1/meta | head -c 300
curl -sS -o /dev/null -w "%{http_code}\n" https://apikah-api.vercel.app/v1/risk/h1
curl -sS -o /dev/null -w "%{http_code}\n" https://apikah-api.vercel.app/v1/hotspots
```

Lokal sebelum deploy:

```bash
R2_ACCESS_KEY_ID=... R2_SECRET_ACCESS_KEY=... python backend/scripts/check_r2.py
```

## 9. Status objek R2

Sudah tersedia dan sudah dibaca API:

- `meta.json`
- `predictions/latest.json`
- `predictions/2026-09-02/risk_h1.geojson`
- `predictions/2026-09-02/risk_h2.geojson`
- `predictions/2026-09-02/risk_h7.geojson`
- `predictions/2026-09-02/predictions.parquet`
- `predictions/2026-09-02/checksums.sha256`
- `hotspots/72h.geojson`
- `hotspots/72h.meta.json`
- `models/v2026.12.1/` (manifest, preprocess, checksums, 18 artefak)

Hasil smoke test production:

- `/v1/meta` 200
- `/v1/risk/h1` 200, ETag `"2026-09-02-h1"`
- `/v1/risk/h2` 200
- `/v1/risk/h7` 200
- `/v1/hotspots` 200, sekitar 3,3 MB
- `/v1/cells`, `/v1/regions`, `/v1/metrics`, `/v1/history` 501

Frontend masih perlu adapter API; server tidak mengirim data contoh.

## 10. Deploy

Auto-deploy GitHub belum aktif. Deploy manual:

```bash
npx vercel link --project apikah-api
npx vercel deploy --prod --yes
```

Deploy production terakhir: `https://apikah-api.vercel.app`. Deploy berikutnya
tetap manual lewat Vercel CLI karena GitHub auto-deploy belum aktif.
