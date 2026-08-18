#!/usr/bin/env python3
"""
hardware_id.py
==============
Script untuk membaca hardware fingerprint server.
Digunakan untuk mendapatkan nilai yang harus dimasukkan saat generate license.

Cara pakai:
    python hardware_id.py
    python hardware_id.py --json      (output dalam format JSON)
    python hardware_id.py --field cpu_id  (hanya tampilkan satu field)

Kompabilitas: Linux & Windows
"""

import argparse
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import uuid


# ─────────────────────────────────────────────────────────────
# Platform helpers
# ─────────────────────────────────────────────────────────────

def _run(cmd: list[str], default: str = "unknown") -> str:
    """Jalankan subprocess, kembalikan stdout bersih atau default jika gagal."""
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, timeout=5
        )
        return result.stdout.strip() or default
    except Exception:
        return default


def _read_file(path: str, default: str = "unknown") -> str:
    try:
        with open(path, "r") as f:
            return f.read().strip()
    except Exception:
        return default


# ─────────────────────────────────────────────────────────────
# CPU ID
# ─────────────────────────────────────────────────────────────

def get_cpu_id() -> str:
    """Ambil CPU serial / model info yang bisa jadi fingerprint."""
    sys_name = platform.system()

    if sys_name == "Linux":
        # Cara 1: cpuid via dmidecode (butuh root)
        raw = _run(["dmidecode", "-t", "processor", "-q"])
        for line in raw.splitlines():
            if "ID:" in line:
                val = line.split("ID:", 1)[1].strip()
                if val and val != "Not Specified":
                    return val

        # Cara 2: /proc/cpuinfo – ambil model name + core count sebagai hash
        cpuinfo = _read_file("/proc/cpuinfo")
        model = "unknown"
        cores = "1"
        for line in cpuinfo.splitlines():
            if "model name" in line:
                model = line.split(":", 1)[1].strip()
            if "cpu cores" in line:
                cores = line.split(":", 1)[1].strip()
        fingerprint = f"{model}::{cores}"
        return hashlib.sha256(fingerprint.encode()).hexdigest()[:24]

    elif sys_name == "Windows":
        raw = _run(
            ["wmic", "cpu", "get", "ProcessorId", "/value"],
            default=""
        )
        for line in raw.splitlines():
            if "ProcessorId=" in line:
                val = line.split("=", 1)[1].strip()
                if val:
                    return val
        # Fallback: hash dari model + cores
        model = platform.processor() or "unknown"
        return hashlib.sha256(model.encode()).hexdigest()[:24]

    return "unsupported_platform"


# ─────────────────────────────────────────────────────────────
# MAC Address (NIC pertama yang non-loopback)
# ─────────────────────────────────────────────────────────────

def get_mac_address() -> str:
    """Ambil MAC address NIC fisik pertama."""
    sys_name = platform.system()

    if sys_name == "Linux":
        # Iterasi interface, skip loopback
        try:
            ifaces = os.listdir("/sys/class/net/")
            for iface in sorted(ifaces):
                if iface == "lo":
                    continue
                addr_file = f"/sys/class/net/{iface}/address"
                mac = _read_file(addr_file)
                # Skip all-zero dan all-ff (virtual)
                if mac and mac not in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"):
                    return mac.upper()
        except Exception:
            pass

    elif sys_name == "Windows":
        raw = _run(["getmac", "/v", "/fo", "list"])
        for line in raw.splitlines():
            if "Physical Address" in line:
                mac = line.split(":", 1)[1].strip()
                if mac and mac != "N/A":
                    return mac.upper()

    # Fallback: uuid.getnode() (Python built-in, tidak selalu fisik)
    mac_int = uuid.getnode()
    mac_str = ":".join(f"{(mac_int >> (8*i)) & 0xff:02X}" for i in reversed(range(6)))
    return mac_str


# ─────────────────────────────────────────────────────────────
# Motherboard / System UUID
# ─────────────────────────────────────────────────────────────

def get_board_uuid() -> str:
    """Ambil UUID motherboard / sistem (paling stabil untuk license)."""
    sys_name = platform.system()

    if sys_name == "Linux":
        # Cara 1: /sys filesystem (tidak butuh root di banyak distro)
        machine_id = _read_file("/etc/machine-id")
        if machine_id and machine_id != "unknown":
            return machine_id

        # Cara 2: dmidecode (butuh root)
        raw = _run(["dmidecode", "-t", "system", "-q"])
        for line in raw.splitlines():
            if "UUID:" in line:
                val = line.split("UUID:", 1)[1].strip()
                if val and val not in ("Not Settable", "Not Present"):
                    return val

        # Cara 3: product_uuid (hanya di beberapa kernel)
        uuid_val = _read_file("/sys/class/dmi/id/product_uuid")
        if uuid_val != "unknown":
            return uuid_val

    elif sys_name == "Windows":
        raw = _run(
            ["wmic", "csproduct", "get", "UUID", "/value"],
            default=""
        )
        for line in raw.splitlines():
            if "UUID=" in line:
                val = line.split("=", 1)[1].strip()
                if val and val != "FFFFFFFF-FFFF-FFFF-FFFF-FFFFFFFFFFFF":
                    return val

    return "unknown"


# ─────────────────────────────────────────────────────────────
# Disk Serial
# ─────────────────────────────────────────────────────────────

def get_disk_serial() -> str:
    """Ambil serial disk utama (biasanya /dev/sda atau C: di Windows)."""
    sys_name = platform.system()

    if sys_name == "Linux":
        # Cara 1: lsblk
        raw = _run(["lsblk", "--nodeps", "-no", "SERIAL"])
        lines = [l.strip() for l in raw.splitlines() if l.strip()]
        if lines and lines[0] not in ("", "unknown"):
            return lines[0]

        # Cara 2: hdparm / udevadm
        for disk in ("/dev/sda", "/dev/nvme0n1", "/dev/vda"):
            raw = _run(["udevadm", "info", "--query=property", f"--name={disk}"])
            for line in raw.splitlines():
                if "ID_SERIAL=" in line or "ID_SERIAL_SHORT=" in line:
                    return line.split("=", 1)[1].strip()

    elif sys_name == "Windows":
        raw = _run(
            ["wmic", "diskdrive", "get", "SerialNumber", "/value"],
            default=""
        )
        for line in raw.splitlines():
            if "SerialNumber=" in line:
                val = line.split("=", 1)[1].strip()
                if val:
                    return val

    return "unknown"


# ─────────────────────────────────────────────────────────────
# RAM Total (GB)
# ─────────────────────────────────────────────────────────────

def get_ram_gb() -> str:
    """Ambil total RAM dalam GB (rounded ke 4 GB terdekat untuk stabilitas)."""
    sys_name = platform.system()

    try:
        if sys_name == "Linux":
            meminfo = _read_file("/proc/meminfo")
            for line in meminfo.splitlines():
                if "MemTotal" in line:
                    kb = int(re.search(r"\d+", line).group())
                    gb = round(kb / 1024 / 1024)
                    return f"{gb}GB"

        elif sys_name == "Windows":
            raw = _run(
                ["wmic", "computersystem", "get", "TotalPhysicalMemory", "/value"],
                default=""
            )
            for line in raw.splitlines():
                if "TotalPhysicalMemory=" in line:
                    val = int(line.split("=", 1)[1].strip())
                    gb = round(val / 1024 / 1024 / 1024)
                    return f"{gb}GB"
    except Exception:
        pass

    return "unknown"


# ─────────────────────────────────────────────────────────────
# OS Info
# ─────────────────────────────────────────────────────────────

def get_os_info() -> str:
    parts = [platform.system(), platform.release()]
    return "-".join(p for p in parts if p)


# ─────────────────────────────────────────────────────────────
# Composite Fingerprint
# ─────────────────────────────────────────────────────────────

def compute_hardware_fingerprint(hw: dict) -> str:
    """
    Buat satu hash representatif dari semua hardware ID.
    Ini yang dipakai sebagai 'hardware_id' di license.
    Urutan field tertentu agar deterministik.
    """
    stable_fields = [
        hw.get("board_uuid", ""),
        hw.get("cpu_id", ""),
        hw.get("mac_address", ""),
        hw.get("disk_serial", ""),
        hw.get("ram_gb", ""),
    ]
    raw = "|".join(stable_fields)
    return hashlib.sha256(raw.encode()).hexdigest()


# ─────────────────────────────────────────────────────────────
# Main collector
# ─────────────────────────────────────────────────────────────

def collect_all() -> dict:
    cpu_id = get_cpu_id()
    mac = get_mac_address()
    board_uuid = get_board_uuid()
    disk_serial = get_disk_serial()
    ram = get_ram_gb()
    os_info = get_os_info()

    hw = {
        "cpu_id": cpu_id,
        "mac_address": mac,
        "board_uuid": board_uuid,
        "disk_serial": disk_serial,
        "ram_gb": ram,
        "os_info": os_info,
    }
    hw["hardware_fingerprint"] = compute_hardware_fingerprint(hw)
    return hw


# ─────────────────────────────────────────────────────────────
# CLI
# ─────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(
        description="Tampilkan hardware ID server untuk keperluan license."
    )
    parser.add_argument(
        "--json", action="store_true",
        help="Output dalam format JSON"
    )
    parser.add_argument(
        "--field",
        choices=["cpu_id", "mac_address", "board_uuid", "disk_serial", "ram_gb", "hardware_fingerprint"],
        help="Hanya tampilkan satu field tertentu"
    )
    args = parser.parse_args()

    hw = collect_all()

    if args.field:
        print(hw.get(args.field, "unknown"))
        return

    if args.json:
        print(json.dumps(hw, indent=2))
        return

    # Pretty print
    width = 60
    print("=" * width)
    print("  HARDWARE FINGERPRINT — Server License Info")
    print("=" * width)
    print(f"  OS            : {hw['os_info']}")
    print(f"  CPU ID        : {hw['cpu_id']}")
    print(f"  MAC Address   : {hw['mac_address']}")
    print(f"  Board UUID    : {hw['board_uuid']}")
    print(f"  Disk Serial   : {hw['disk_serial']}")
    print(f"  RAM           : {hw['ram_gb']}")
    print("-" * width)
    print(f"  FINGERPRINT   : {hw['hardware_fingerprint']}")
    print("=" * width)
    print()
    print("Gunakan nilai FINGERPRINT di atas saat generate license.")
    print("Atau masukkan individual ID sesuai kebutuhan strictness.")
    print()


if __name__ == "__main__":
    main()