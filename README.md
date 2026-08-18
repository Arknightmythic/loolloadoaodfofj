# hardware_id.py — pembaca identitas hardware untuk lisensi

Satu berkas, tanpa dependensi di luar pustaka standar Python. Menghitung
identitas mesin yang dipakai untuk mengikat lisensi KAI POC.

```bash
python hardware_id.py                              # tabel yang mudah dibaca
python hardware_id.py --json                       # untuk ditempel ke License Manager
python hardware_id.py --field hardware_fingerprint # hanya fingerprint-nya
```

## Kenapa branch terpisah di repo License Manager

Berkas ini dipakai oleh **tiga** hal sekaligus:

1. `LIcense app` — di-mount ke container `license-api` sebagai `/app/hardware_id.py`,
   dan disajikan lewat `GET /api/hardware-id/script` supaya bisa diunduh.
2. `kai-be/deploy/kai.sh hwid` — disalin ke container `kai-be` lalu dijalankan
   di sana.
3. `kai-be/src/utils/dependecies.py` — memuat **ulang** rumus yang sama untuk
   memvalidasi lisensi pada setiap request.

Karena itu ia sengaja **tidak** digandakan ke dalam repo mana pun. Kalau salinan
di satu tempat berbeda dari yang lain, fingerprint yang dihitung ikut berbeda dan
lisensi yang sah akan ditolak dengan HTTP 403 — tanpa petunjuk bahwa penyebabnya
adalah dua berkas yang tidak sinkron. Satu sumber, satu rumus.

Branch ini punya riwayat sendiri (tidak bertemu `main`/`KAI-JIRA-2`) karena isinya
memang bukan bagian dari aplikasi License Manager, hanya bertetangga dengannya.

## Rumus fingerprint

```
SHA256( board_uuid | cpu_id | mac_address | disk_serial | ram_gb )
```

Mengubah urutan, pemisah, atau salah satu komponennya akan membatalkan **semua**
lisensi yang sudah diterbitkan. Kalau memang harus berubah, seluruh lisensi wajib
diterbitkan ulang.

## Menjalankan di dalam container — bukan di host

⚠️ Untuk KAI POC yang berjalan di Docker, nilai yang benar adalah yang dihitung
**dari dalam container `kai-be`**, bukan dari host:

```bash
cd POC/kai-be/deploy && ./kai.sh hwid
```

Alasannya, dua dari lima komponen berbeda antara host dan container:

| Komponen | Di host | Di container |
|---|---|---|
| `mac_address` | NIC fisik | MAC virtual — dipatok di `docker-compose.yml` |
| `board_uuid` | `/etc/machine-id` host | `/etc/machine-id` container — di-mount dari host |
| `disk_serial` | serial disk | selalu `unknown` (`lsblk` tidak ada) |

`cpu_id` dan `ram_gb` dibaca dari `/proc` milik host, jadi sudah stabil sendiri.

Compose mengunci `mac_address` dan me-mount `/etc/machine-id` host justru supaya
fingerprint **tetap sama** setelah `up`, `restart`, maupun `update`. Tanpa
penguncian itu, setiap `docker compose up --build` mengubah fingerprint dan
seluruh endpoint mendadak balas 403 — padahal lisensinya tidak salah.

Detail lengkapnya ada di temuan **B-53** pada `POC/KAI_POC_BUGFIX_LOCAL_PLAN.md`.
