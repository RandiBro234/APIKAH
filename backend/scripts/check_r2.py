"""Cek kredensial dan akses bucket Cloudflare R2.

Dijalankan sebelum unggah apa pun. Tidak menulis apa-apa ke bucket.

Pemakaian:
    python backend/scripts/check_r2.py

Membaca variabel dari environment, lalu dari `.env` di root repo bila ada.
Nilai rahasia tidak pernah dicetak.
"""
from __future__ import annotations

import os
import sys

from r2_client import bucket_name, load_env, make_client, mask, missing_env


def main() -> int:
    load_env()
    absent = missing_env()
    if absent:
        print("GAGAL: variabel belum diisi: " + ", ".join(absent))
        print("Isi di `.env` root repo. Contoh nama ada di `.env.example`.")
        return 2

    try:
        client = make_client()
    except SystemExit as error:
        print(error)
        return 2
    except ImportError:
        print("GAGAL: boto3 belum terpasang.")
        print("Pasang dulu: python -m pip install -r backend/scripts/requirements-r2.txt")
        return 2

    from botocore.exceptions import BotoCoreError, ClientError

    bucket = bucket_name()
    print(f"endpoint : {os.environ['R2_ENDPOINT']}")
    print(f"bucket   : {bucket}")
    print(f"key id   : {mask(os.environ['R2_ACCESS_KEY_ID'])}")

    try:
        client.head_bucket(Bucket=bucket)
        print("bucket   : OK, dapat diakses")
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "?")
        print(f"GAGAL: bucket tidak dapat diakses ({code}).")
        print("Periksa nama bucket, wilayah token, dan izin Object Read & Write.")
        return 1
    except BotoCoreError as error:
        print(f"GAGAL: koneksi ke R2 error ({error.__class__.__name__}).")
        return 1

    try:
        response = client.list_objects_v2(Bucket=bucket, Prefix="models/", MaxKeys=5)
        keys = [item["Key"] for item in response.get("Contents", [])]
        if keys:
            print("models/  : sudah ada objek")
            for key in keys:
                print(f"  - {key}")
        else:
            print("models/  : kosong, siap diisi")
    except ClientError as error:
        code = error.response.get("Error", {}).get("Code", "?")
        print(f"GAGAL: tidak dapat membaca prefix models/ ({code}).")
        return 1

    print("SIAP: kredensial valid dan bucket dapat dipakai.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
