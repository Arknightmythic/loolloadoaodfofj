import streamlit as st
import requests
import json
import pandas as pd

API_BASE_URL = "http://localhost:8000/api"

st.set_page_config(page_title="License Manager", page_icon="🔐", layout="wide")
st.title("🔐 Centralized License Manager")

# --- NAVIGATION ---
menu = st.sidebar.radio("Menu Navigasi", [
    "Daftar Aplikasi & Lisensi", 
    "Setup Aplikasi Baru", 
    "Generate Lisensi Klien"
])

# --- HELPER FETCH DATA ---
def fetch_apps():
    try:
        res = requests.get(f"{API_BASE_URL}/apps")
        if res.status_code == 200:
            return res.json()
    except Exception:
        pass
    return []

# --- MENU 1: DAFTAR APLIKASI & LISENSI ---
if menu == "Daftar Aplikasi & Lisensi":
    st.header("📊 Dashboard Aplikasi Terdaftar")
    apps = fetch_apps()
    
    if not apps:
        st.info("Belum ada aplikasi yang didaftarkan. Silakan ke menu 'Setup Aplikasi Baru'.")
    else:
        # Tampilkan tabel summary aplikasi
        df_apps = pd.DataFrame(apps)
        df_display = df_apps[["app_name", "total_licenses", "available_features"]].copy()
        df_display["available_features"] = df_display["available_features"].apply(lambda x: ", ".join(x))
        df_display.columns = ["Nama Aplikasi", "Jumlah Lisensi Aktif", "Fitur Terdaftar"]
        
        st.dataframe(df_display, use_container_width=True)
        
        st.divider()
        st.subheader("🔍 Detail Lisensi per Aplikasi")
        
        app_names = [a["app_name"] for a in apps]
        selected_app_view = st.selectbox("Pilih aplikasi untuk melihat detail lisensinya:", app_names)
        
        if selected_app_view:
            res_lic = requests.get(f"{API_BASE_URL}/licenses/{selected_app_view}")
            if res_lic.status_code == 200:
                licenses = res_lic.json()
                if not licenses:
                    st.write("Belum ada lisensi untuk aplikasi ini.")
                else:
                    for lic in licenses:
                        with st.expander(f"Klien: {lic['client_name']} | Valid: {lic['valid_until'][:10]}"):
                            st.json(json.loads(lic['license_payload']))
            
            # Tampilkan Public Key untuk disalin developer
            with st.expander("🔑 Lihat Public Key Aplikasi Ini"):
                app_data = next((a for a in apps if a["app_name"] == selected_app_view), None)
                if app_data:
                    st.code(app_data["public_key"], language="text")

# --- MENU 2: SETUP APLIKASI ---
elif menu == "Setup Aplikasi Baru":
    st.header("⚙️ Setup Aplikasi Baru")
    st.write("Daftarkan aplikasi beserta fitur-fitur (modul) yang tersedia di dalamnya.")
    
    with st.form("form_setup_app"):
        app_name = st.text_input("Nama Aplikasi (unik, tanpa spasi)", placeholder="contoh: dokuprime")
        features_input = st.text_area("Daftar Fitur/Modul (pisahkan dengan koma)", placeholder="doc_management, ai_bot, public_service")
        
        submit_app = st.form_submit_button("Daftarkan & Generate Keys")
        
        if submit_app:
            if not app_name or not features_input:
                st.error("Nama aplikasi dan fitur tidak boleh kosong.")
            else:
                features_list = [f.strip() for f in features_input.split(",") if f.strip()]
                payload = {"app_name": app_name, "available_features": features_list}
                
                with st.spinner("Mendaftarkan aplikasi dan membuat RSA Key..."):
                    res = requests.post(f"{API_BASE_URL}/apps", json=payload)
                    if res.status_code == 200:
                        st.success(f"Aplikasi {app_name} berhasil didaftarkan!")
                        st.balloons()
                    else:
                        st.error(f"Gagal: {res.json().get('detail', 'Error')}")

# --- MENU 3: GENERATE LISENSI ---
elif menu == "Generate Lisensi Klien":
    st.header("📄 Generate Lisensi Klien")
    apps = fetch_apps()
    
    if not apps:
        st.warning("Belum ada aplikasi terdaftar. Silakan setup aplikasi terlebih dahulu.")
    else:
        app_names = [a["app_name"] for a in apps]
        
        with st.form("form_generate_license"):
            selected_app = st.selectbox("Untuk Aplikasi:", app_names)
            client_name = st.text_input("Nama Klien / Instansi", placeholder="Instansi A")
            valid_days = st.number_input("Masa Berlaku (Hari)", min_value=1, value=365)
            
            # Ambil fitur dinamis berdasarkan aplikasi yang dipilih di dropdown
            app_data = next((a for a in apps if a["app_name"] == selected_app), None)
            available_features = app_data["available_features"] if app_data else []
            
            selected_features = st.multiselect("Pilih Fitur yang Diaktifkan:", available_features, default=available_features)
            
            submit_license = st.form_submit_button("Generate License File")
            
        if submit_license:
            if not client_name:
                st.error("Nama Klien harus diisi.")
            elif not selected_features:
                st.error("Pilih minimal 1 fitur yang diaktifkan.")
            else:
                payload = {
                    "app_name": selected_app,
                    "client_name": client_name,
                    "valid_days": valid_days,
                    "features": selected_features
                }
                
                with st.spinner("Signing lisensi..."):
                    res = requests.post(f"{API_BASE_URL}/licenses/generate", json=payload)
                    if res.status_code == 200:
                        license_data = res.json()
                        st.success(f"Lisensi untuk {client_name} berhasil dibuat!")
                        
                        json_str = json.dumps(license_data, indent=2)
                        st.download_button(
                            label="⬇️ Download license.key",
                            data=json_str,
                            file_name=f"{selected_app}_license_{client_name.replace(' ', '_').lower()}.key",
                            mime="application/json"
                        )
                    else:
                        st.error("Gagal membuat lisensi.")