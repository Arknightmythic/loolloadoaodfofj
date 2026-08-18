# =============================================================================
# Centralized License Manager  (penerbit lisensi)
#
# Satu image, DUA service di compose:
#   1. license-api -> uvicorn main:app   (menyimpan & memakai RSA private key)
#   2. license-ui  -> streamlit dashboard.py
#
# ⚠️ KEAMANAN: aplikasi ini memegang RSA PRIVATE KEY penerbit lisensi. Siapa pun
# yang bisa mengaksesnya bisa menerbitkan lisensi apa pun. Di compose, kedua
# port-nya di-bind ke 127.0.0.1 saja (tidak diekspos ke jaringan) dan diakses
# lewat SSH tunnel. Jangan diubah tanpa alasan kuat.
# =============================================================================
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    TZ=Asia/Jakarta

WORKDIR /app

# [B-61] Acquire::Retries -- jaringan server kantor lambat dan DNS-nya sempat
# menjawab EAI_AGAIN, membuat apt-get menggantung lalu gagal. Tanpa retry, satu
# kedipan resolver menggagalkan seluruh build image ini.
RUN apt-get -o Acquire::Retries=3 update \
    && apt-get -o Acquire::Retries=3 install -y --no-install-recommends \
        tzdata curl libpq5 \
    && ln -snf /usr/share/zoneinfo/$TZ /etc/localtime && echo $TZ > /etc/timezone \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY . /app/

# hardware_id.py TIDAK disalin ke sini. Compose me-mount berkas aslinya dari
# hardwareID/hardware_id.py ke /app/hardware_id.py (read-only), supaya rumus
# fingerprint hanya punya SATU sumber. Menggandakannya berarti suatu saat
# salinan bisa berbeda dan lisensi diam-diam tidak cocok. Lihat B-53.

EXPOSE 8000 8501

CMD ["sh", "-c", "uvicorn main:app --host 0.0.0.0 --port 8000"]
