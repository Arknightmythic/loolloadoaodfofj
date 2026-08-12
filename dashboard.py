"""
dashboard.py  ──  Streamlit UI untuk Centralized License Manager (Hardware-Bound Edition)
"""

import json
import os
import streamlit as st
import requests
import pandas as pd

# [B-53] Dulu di-hardcode ke http://localhost:8000/api. Di Docker, dashboard
# dan API berjalan di container BERBEDA, jadi 'localhost' menunjuk ke dirinya
# sendiri dan dashboard tidak akan pernah menemukan API.
API_BASE_URL = os.getenv("LICENSE_API_BASE_URL", "http://localhost:8000/api")

st.set_page_config(page_title="License Manager", page_icon="🔐", layout="wide")
st.title("🔐 Centralized License Manager — Hardware Bound")
st.sidebar.caption(f"API: {API_BASE_URL}")

menu = st.sidebar.radio("Menu Navigasi", [
    "Daftar Aplikasi & Lisensi",
    "Setup Aplikasi Baru",
    "Generate Lisensi Klien",
    "Hardware ID Checker",
])

# ─────────────────────────────────────────────────────────────
# HARDWARE ID CHECKER  [B-53]
# ─────────────────────────────────────────────────────────────
if menu == "Hardware ID Checker":
    st.header("🖥️ Hardware ID Checker")
    st.write(
        "Unduh script ini, jalankan di **mesin target**, lalu tempelkan hasil "
        "JSON-nya di bawah untuk diverifikasi sebelum lisensi diterbitkan."
    )

    st.error(
        "**PALING SERING SALAH:** kalau aplikasi target berjalan di dalam "
        "**Docker**, script ini WAJIB dijalankan **dari dalam container**, "
        "bukan di host.\n\n"
        "Fingerprint dihitung dari `board_uuid | cpu_id | mac_address | "
        "disk_serial | ram_gb`. Di dalam container, MAC address dan "
        "`/etc/machine-id` **berbeda** dari host — jadi fingerprint host tidak "
        "akan pernah cocok, dan aplikasi akan menolak semua request dengan "
        "HTTP 403."
    )

    try:
        resp = requests.get(f"{API_BASE_URL}/hardware-id/script", timeout=15)
        if resp.status_code == 200:
            st.download_button(
                "⬇️ Unduh hardware_id.py",
                data=resp.content,
                file_name="hardware_id.py",
                mime="text/x-python",
            )
        else:
            st.warning(f"Script belum tersedia di API (HTTP {resp.status_code}): {resp.text[:200]}")
    except Exception as e:
        st.warning(f"Tidak bisa menghubungi API: {e}")

    st.subheader("Cara menjalankan di server target")
    st.code(
        "# A. Aplikasi jalan LANGSUNG di host\n"
        "python3 hardware_id.py --json\n\n"
        "# B. Aplikasi jalan di DOCKER  <-- pakai ini untuk deployment KAI POC\n"
        "docker compose cp hardware_id.py kai-be:/app/hardware_id.py\n"
        "docker compose exec kai-be python hardware_id.py --json\n\n"
        "# atau lewat skrip bantu yang sudah disediakan:\n"
        "./kai.sh hwid",
        language="bash",
    )

    st.subheader("Tempelkan hasil JSON-nya")
    raw = st.text_area("Output JSON dari hardware_id.py", height=220,
                       placeholder='{\n  "cpu_id": "...",\n  "mac_address": "...",\n  ...\n}')
    if st.button("Verifikasi"):
        try:
            payload = json.loads(raw)
        except Exception as e:
            st.error(f"JSON tidak valid: {e}")
        else:
            try:
                r = requests.post(f"{API_BASE_URL}/hardware-id/verify", json=payload, timeout=15)
                if r.status_code != 200:
                    st.error(f"HTTP {r.status_code}: {r.text[:300]}")
                else:
                    d = r.json()
                    if d.get("match") is True:
                        st.success("✅ Fingerprint cocok dengan hasil hitung ulang.")
                    elif d.get("match") is False:
                        st.error(
                            "❌ Fingerprint TIDAK cocok dengan hasil hitung ulang. "
                            "JSON kemungkinan ter-copy sebagian atau sudah diubah."
                        )
                    else:
                        st.info("JSON tidak memuat `hardware_fingerprint`; dihitung dari field lain.")
                    st.code(d.get("computed_fingerprint", ""), language="text")
                    st.caption("Nilai inilah yang dipakai saat men-generate lisensi.")
                    if d.get("os_info"):
                        st.write(f"OS target: `{d['os_info']}`")
                    for w in d.get("warnings") or []:
                        st.warning(w)
            except Exception as e:
                st.error(f"Gagal menghubungi API: {e}")

    st.stop()


# ─────────────────────────────────────────────────────────────
# HELPER
# ─────────────────────────────────────────────────────────────

def fetch_apps():
    try:
        res = requests.get(f"{API_BASE_URL}/apps")
        if res.status_code == 200:
            return res.json()
    except Exception:
        pass
    return []


# ─────────────────────────────────────────────────────────────
# MENU 1 — DAFTAR APLIKASI & LISENSI
# ─────────────────────────────────────────────────────────────

if menu == "Daftar Aplikasi & Lisensi":
    st.header("📊 Dashboard Aplikasi Terdaftar")
    apps = fetch_apps()

    if not apps:
        st.info("Belum ada aplikasi terdaftar. Silakan ke menu 'Setup Aplikasi Baru'.")
    else:
        df = pd.DataFrame(apps)
        df_display = df[["app_name", "app_id", "total_licenses", "available_features"]].copy()
        df_display["available_features"] = df_display["available_features"].apply(
            lambda x: ", ".join(x) if isinstance(x, list) else x
        )
        df_display.columns = ["Nama Aplikasi", "App ID", "Jumlah Lisensi", "Fitur Terdaftar"]
        st.dataframe(df_display, use_container_width=True)

        st.divider()
        st.subheader("🔍 Detail Lisensi per Aplikasi")

        app_names = [a["app_name"] for a in apps]
        selected_app = st.selectbox("Pilih aplikasi:", app_names)

        if selected_app:
            res_lic = requests.get(f"{API_BASE_URL}/licenses/{selected_app}")
            if res_lic.status_code == 200:
                licenses = res_lic.json()
                if not licenses:
                    st.write("Belum ada lisensi untuk aplikasi ini.")
                else:
                    for lic in licenses:
                        payload = json.loads(lic["license_payload"])
                        data = payload.get("data", {})
                        hw = data.get("hardware_ids", {})
                        with st.expander(
                            f"Klien: {lic['client_name']} | "
                            f"Valid: {lic['valid_until'][:10]} | "
                            f"App ID: {data.get('app_id','—')}"
                        ):
                            col1, col2 = st.columns(2)
                            with col1:
                                st.caption("**License Data**")
                                st.json({
                                    "app_id": data.get("app_id"),
                                    "client_name": data.get("client_name"),
                                    "valid_until": data.get("valid_until"),
                                    "features": data.get("features"),
                                    "strict_hardware": data.get("strict_hardware"),
                                })
                            with col2:
                                st.caption("**Hardware IDs (Bound)**")
                                st.json(hw)

            app_data = next((a for a in apps if a["app_name"] == selected_app), None)
            if app_data:
                with st.expander("🔑 Public Key"):
                    st.code(app_data["public_key"], language="text")
                with st.expander("🆔 App ID"):
                    st.code(app_data["app_id"], language="text")
                    st.info(
                        "Masukkan App ID ini ke file .env aplikasi target: "
                        f"`APP_ID={app_data['app_id']}`"
                    )


# ─────────────────────────────────────────────────────────────
# MENU 2 — SETUP APLIKASI BARU
# ─────────────────────────────────────────────────────────────

elif menu == "Setup Aplikasi Baru":
    st.header("⚙️ Setup Aplikasi Baru")
    st.write(
        "Daftarkan aplikasi beserta fitur dan App ID uniknya. "
        "App ID akan digunakan sebagai salah satu binding saat generate license."
    )

    with st.form("form_setup_app"):
        app_name = st.text_input(
            "Nama Aplikasi (unik, tanpa spasi)",
            placeholder="contoh: dokuprime"
        )
        features_input = st.text_area(
            "Daftar Fitur/Modul (pisahkan koma)",
            placeholder="doc_management, ai_bot, public_service"
        )
        app_id_input = st.text_input(
            "App ID (opsional — kosongkan untuk auto-generate)",
            placeholder="contoh: a1b2c3d4-... (UUID v4)"
        )

        submit = st.form_submit_button("Daftarkan & Generate Keys")

        if submit:
            if not app_name or not features_input:
                st.error("Nama aplikasi dan fitur tidak boleh kosong.")
            else:
                features_list = [f.strip() for f in features_input.split(",") if f.strip()]
                payload = {
                    "app_name": app_name,
                    "available_features": features_list,
                }
                if app_id_input.strip():
                    payload["app_id"] = app_id_input.strip()

                with st.spinner("Mendaftarkan aplikasi dan membuat RSA key..."):
                    res = requests.post(f"{API_BASE_URL}/apps", json=payload)
                    if res.status_code == 200:
                        data = res.json()
                        st.success(f"Aplikasi '{app_name}' berhasil didaftarkan!")
                        st.info(f"**App ID:** `{data['app_id']}`")
                        st.warning(
                            f"⚠️ Tambahkan baris berikut ke `.env` aplikasi target:\n\n"
                            f"```\nAPP_ID={data['app_id']}\n```"
                        )
                        with st.expander("Public Key"):
                            st.code(data["public_key"], language="text")
                        st.balloons()
                    else:
                        st.error(f"Gagal: {res.json().get('detail', 'Error tidak diketahui')}")


# ─────────────────────────────────────────────────────────────
# MENU 3 — GENERATE LISENSI KLIEN
# ─────────────────────────────────────────────────────────────

elif menu == "Generate Lisensi Klien":
    st.header("📄 Generate Lisensi Klien")

    st.info(
        "**Sebelum mengisi form ini**, jalankan perintah berikut di server target "
        "untuk mendapatkan hardware ID:\n\n"
        "```bash\npython hardware_id.py\n```\n\n"
        "Salin nilai `FINGERPRINT` (atau individual ID) ke form di bawah."
    )

    apps = fetch_apps()

    if not apps:
        st.warning("Belum ada aplikasi terdaftar.")
    else:
        app_names = [a["app_name"] for a in apps]

        selected_app = st.selectbox("Untuk Aplikasi:", app_names)
        app_data = next((a for a in apps if a["app_name"] == selected_app), None)

        if app_data:
            st.caption(f"App ID: `{app_data['app_id']}`")

        with st.form("form_generate_license"):
            client_name = st.text_input("Nama Klien / Instansi", placeholder="PT. Contoh Indonesia")
            valid_days = st.number_input("Masa Berlaku (Hari)", min_value=1, value=365)

            available_features = app_data["available_features"] if app_data else []
            selected_features = st.multiselect(
                "Fitur yang Diaktifkan:",
                available_features,
                default=available_features
            )

            st.divider()
            st.subheader("🖥️ Hardware ID Server Target")
            st.caption(
                "Jalankan `python hardware_id.py` di server target, "
                "salin hasilnya ke field di bawah."
            )

            hw_fingerprint = st.text_input(
                "Hardware Fingerprint (DIREKOMENDASIKAN)",
                placeholder="SHA-256 composite hash dari hardware_id.py"
            )

            with st.expander("📋 Individual IDs (opsional, untuk strict mode)"):
                board_uuid = st.text_input(
                    "Board UUID / machine-id",
                    placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
                )
                cpu_id = st.text_input(
                    "CPU ID",
                    placeholder="CPU serial atau hash model"
                )
                mac_address = st.text_input(
                    "MAC Address",
                    placeholder="AA:BB:CC:DD:EE:FF"
                )
                disk_serial = st.text_input(
                    "Disk Serial",
                    placeholder="WD-XXXXXXXXXX"
                )

            strict_hardware = st.checkbox(
                "Strict Hardware Mode (semua ID yang diisi harus cocok)",
                value=True,
                help=(
                    "Jika diaktifkan, semua hardware ID yang diisi di atas "
                    "harus cocok saat validasi. Jika tidak, cukup fingerprint saja."
                )
            )

            submit = st.form_submit_button("Generate License File")

        if submit:
            if not client_name:
                st.error("Nama Klien harus diisi.")
            elif not selected_features:
                st.error("Pilih minimal 1 fitur.")
            elif not hw_fingerprint and not board_uuid and not cpu_id and not mac_address and not disk_serial:
                st.error(
                    "Minimal satu Hardware ID harus diisi. "
                    "Jalankan `python hardware_id.py` di server target."
                )
            else:
                hw_ids = {}
                if hw_fingerprint:
                    hw_ids["hardware_fingerprint"] = hw_fingerprint.strip()
                if board_uuid:
                    hw_ids["board_uuid"] = board_uuid.strip()
                if cpu_id:
                    hw_ids["cpu_id"] = cpu_id.strip()
                if mac_address:
                    hw_ids["mac_address"] = mac_address.upper().strip()
                if disk_serial:
                    hw_ids["disk_serial"] = disk_serial.strip()

                payload = {
                    "app_name": selected_app,
                    "app_id": app_data["app_id"],
                    "client_name": client_name,
                    "valid_days": int(valid_days),
                    "features": selected_features,
                    "hardware_ids": hw_ids,
                    "strict_hardware": strict_hardware,
                }

                with st.spinner("Menandatangani license..."):
                    res = requests.post(f"{API_BASE_URL}/licenses/generate", json=payload)
                    if res.status_code == 200:
                        license_data = res.json()
                        st.success(f"✅ License untuk '{client_name}' berhasil dibuat!")

                        # Tampilkan summary
                        data = license_data["data"]
                        cols = st.columns(3)
                        cols[0].metric("App ID", data["app_id"][:8] + "…")
                        cols[1].metric("Valid Hingga", data["valid_until"][:10])
                        cols[2].metric("Fitur", len(data["features"]))

                        json_str = json.dumps(license_data, indent=2)
                        fname = (
                            f"{selected_app}_"
                            f"{client_name.replace(' ', '_').lower()}.key"
                        )
                        st.download_button(
                            label="⬇️ Download license.key",
                            data=json_str,
                            file_name=fname,
                            mime="application/json"
                        )

                        with st.expander("📄 Isi License File"):
                            st.json(license_data)
                    else:
                        detail = res.json().get("detail", "Error tidak diketahui")
                        st.error(f"Gagal: {detail}")