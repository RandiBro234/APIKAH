# APIKAH: panduan agent

## Batas proyek
- Aplikasi baru ada di `frontend/`; jangan gunakan `frontend_old/` sebagai acuan.
- Crawler: implementasi di `hotspot_crawler/apikah_crawler/`; `hotspot_crawler/*.py` adalah wrapper CLI lama, jangan ganti nama atau taruh logika baru di sana.
- Backend masih fase skeleton; entrypoint FastAPI `backend/app/main.py`. Daily pipeline GitHub Actions saat ini hanya menjalankan `backend/pipeline/run_daily.py --dry-run`; `--execute` belum diimplementasikan.
- Untuk status pipeline/data aktif, gunakan `docs/pipeline/README.md` dan `docs/agent-notes/current-handoff.md`; arsip di `docs/agent-notes/archive/` bisa usang.

## Perintah terverifikasi
Frontend, jalankan dari `frontend/`:
```powershell
npm run dev
npm run lint
npm run typecheck
npm run build
npm run data:sample
```
`build` menjalankan `tsc -b` lalu Vite build. Backend, dari root:
```powershell
python -m unittest discover -s backend/tests -v
python backend/pipeline/run_daily.py --dry-run
```
Crawler, Python 3.12, jalankan dari `hotspot_crawler/`; instal dependensi dengan `python -m pip install -r requirements.txt`. Tes crawler custom dijalankan sebagai `python -m tests.test_<modul>`; tes unittest sebagai `python -m unittest tests.<modul>`. `unittest discover` bukan runner crawler. Daftar lengkap ada di `docs/pipeline/README.md`.

## Data dan operasi crawler
- Sebelum crawl: `python verify_params.py`, lalu `python preflight.py`; verifikasi parameter tidak mengunduh, preflight memeriksa endpoint/kredensial.
- Urutan pipeline: crawl -> postprocess -> build static/derived features -> `build_training_table.py`. Gunakan `--dry-run` untuk crawl tanpa unduhan.
- Semua path keluaran crawler ditentukan dari lokasi package; tetap jalankan wrapper dari `hotspot_crawler/`.
- Parquet gabungan hotspot adalah data lengkap; CSV legacy terpotong. Data mentah crawler dan log/lock metadata tidak boleh masuk Git. Audit ukuran dan atribusi sebelum menambah keluaran ke `features_processed/`; pertahankan `data/NOTICE.md`.
- `data/features_raw/README_data_mentah.txt` menjelaskan pemasangan data mentah. Setelah ekstrak, `python verify_data.py` memverifikasi checksum.

## Kontrak dan UI
- Kontrak backend ada di `backend/contracts/`; koordinasikan perubahan kontrak sebelum mengubah konsumen. Skema database berada di `backend/migrations/001_init.sql`; jangan mengasumsikan Alembic, karena belum terkonfigurasi di repo.
- Frontend memakai horizon `d0`, `d1`, `d2`, `d3`, `w2`, `w3`; adapter data memetakan horizon model di `frontend/src/lib/map-data.ts`. Verifikasi kode dan kontrak aktif sebelum mengganti kode horizon atau level risiko.
- Semua teks UI berbahasa Indonesia. Gunakan “risiko munculnya hotspot” dan “perkiraan area terdampak”; dampak berupa rentang. Cantumkan “Hotspot adalah deteksi satelit, bukan konfirmasi kebakaran.” Data simulasi wajib berlabel “DATA CONTOH”. Jangan tampilkan klaim simulasi sebagai fakta atau rujukan dokumen internal.
- Untuk UI/copy, baca `DESIGN.md` dan skill antislop yang sesuai. Sebelum pekerjaan UI, tanyakan apakah antislop berlaku DURING atau AFTER.
- Token UI ditetapkan melalui CSS variables di `frontend/src/styles/tokens.css`; frontend saat ini tema terang saja. `CLAUDE.md` merangkum aturan tema dan perintah frontend.

## Data dan perubahan lokal
- Jangan stage massal (`git add -A`): pertahankan data hotspot tracked dan jangan tambahkan data mentah, log, lock, atau GADM baru. Audit file data dan lisensinya sebelum perubahan.
- Jangan menimpa atau memasukkan perubahan lokal pengguna yang tidak terkait. Jangan commit atau push kecuali diminta.
