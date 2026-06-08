import sys
from database import engine
from models import Base

def migrate_up():
    print("🔄 Menjalankan migrasi: Membuat tabel di PostgreSQL...")
    try:
        Base.metadata.create_all(bind=engine)
        print("✅ Migrasi sukses! Semua tabel berhasil dibuat.")
    except Exception as e:
        print(f"❌ Migrasi gagal: {e}")

def migrate_down():
    print("⚠️ Menghapus semua tabel dari database...")
    try:
        Base.metadata.drop_all(bind=engine)
        print("💥 Semua tabel berhasil dihapus.")
    except Exception as e:
        print(f"❌ Gagal menghapus tabel: {e}")

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("\n❌ Perintah tidak lengkap!")
        print("Gunakan:")
        print("  python migration.py up    -> Untuk membuat tabel")
        print("  python migration.py down  -> Untuk menghapus seluruh tabel\n")
        sys.exit(1)

    command = sys.argv[1].lower()
    if command == "up":
        migrate_up()
    elif command == "down":
        migrate_down()
    else:
        print(f"❌ Perintah '{command}' tidak dikenal. Gunakan 'up' atau 'down'.")