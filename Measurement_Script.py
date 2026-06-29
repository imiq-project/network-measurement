#!/usr/bin/env python
# coding: utf-8

# In[ ]:


import serial
import serial.tools.list_ports
import struct
import time
import threading
import subprocess
import csv
import os
import re

LORA_PORT     = "COM3"
GPS_PORT      = "COM5"
LORA_BAUD     = 9600
GPS_BAUD      = 9600
INTERVAL      = 60
GPS_TIMEOUT   = 90
WIFI_INTERVAL = 30

SAVE_DIR      = os.path.join(os.path.expanduser("~"), "lora_measurements")
os.makedirs(SAVE_DIR, exist_ok=True)
WIFI_LOG_FILE = os.path.join(SAVE_DIR, "wifi_scan_log.csv")
print(f"WiFi log will be saved to: {WIFI_LOG_FILE}")

_gps_lock = threading.Lock()
_gps_state = {"lat": None, "lon": None}


def update_gps_state(lat, lon):
    with _gps_lock:
        _gps_state["lat"] = lat
        _gps_state["lon"] = lon


def read_gps_state():
    with _gps_lock:
        return _gps_state["lat"], _gps_state["lon"]


def run_netsh(args):
    try:
        result = subprocess.run(
            ["netsh"] + args,
            capture_output=True, text=True,
            timeout=15, encoding="utf-8", errors="ignore"
        )
        return result.stdout
    except Exception as e:
        print(f"  [WiFi] netsh error: {e}")
        return ""


def extract_field(text, *field_names):
    for name in field_names:
        m = re.search(rf'^\s*{re.escape(name)}\s*:\s*(.+)$',
                      text, re.MULTILINE | re.IGNORECASE)
        if m:
            return m.group(1).strip()
    return ""


def channel_to_freq(channel_str):
    try:
        ch = int(channel_str)
        if ch <= 14:
            return 2484 if ch == 14 else 2407 + ch * 5
        else:
            return 5000 + ch * 5
    except Exception:
        return ""


def parse_networks_output(raw):
    networks = []
    current = {}
    ssid = None
    for line in raw.splitlines():
        line = line.strip()
        m = re.match(r'^SSID\s+\d+\s*:\s*(.*)$', line, re.IGNORECASE)
        if m:
            ssid = m.group(1).strip()
            continue
        m = re.match(r'^BSSID\s+\d+\s*:\s*([0-9a-fA-F]{2}(?::[0-9a-fA-F]{2}){5})$', line, re.IGNORECASE)
        if m:
            if current:
                networks.append(current)
            current = {"ssid": ssid, "bssid": m.group(1).upper(), "source": "scan"}
            continue
        m = re.match(r'^Signal\s*:\s*(\d+)%$', line, re.IGNORECASE)
        if m and current:
            pct = int(m.group(1))
            current["rssi_pct"] = pct
            current["rssi_dbm"] = round((pct / 2) - 100, 1)
            continue
        m = re.match(r'^Channel\s*:\s*(\d+)$', line, re.IGNORECASE)
        if m and current:
            current["channel"] = m.group(1)
            current["frequency_mhz"] = channel_to_freq(m.group(1))
            continue
        m = re.match(r'^Authentication\s*:\s*(.+)$', line, re.IGNORECASE)
        if m and current:
            current["security"] = m.group(1).strip()
            continue
        m = re.match(r'^Radio\s+type\s*:\s*(.+)$', line, re.IGNORECASE)
        if m and current:
            current["radio_type"] = m.group(1).strip()
            continue
    if current:
        networks.append(current)
    has_bssid = any("bssid" in n and n.get("rssi_pct", "") != "" for n in networks)
    return networks if has_bssid else []


def parse_interfaces_output(raw):
    state = extract_field(raw, "State", "Zustand", "Estado", "Etat")
    if "connect" not in state.lower():
        return []
    ssid    = extract_field(raw, "SSID")
    bssid   = extract_field(raw, "AP BSSID", "BSSID")
    signal  = extract_field(raw, "Signal")
    rssi    = extract_field(raw, "Rssi", "RSSI")
    channel = extract_field(raw, "Channel", "Kanal", "Canal")
    auth    = extract_field(raw, "Authentication", "Authentifizierung")
    radio   = extract_field(raw, "Radio type", "Funktyp")
    band    = extract_field(raw, "Band")
    try:
        dbm = int(rssi)
    except Exception:
        try:
            pct = int(signal.replace('%', '').strip())
            dbm = round((pct / 2) - 100, 1)
        except Exception:
            dbm = ""
    try:
        pct = int(signal.replace('%', '').strip())
    except Exception:
        pct = ""
    return [{
        "ssid":          ssid,
        "bssid":         bssid.upper() if bssid else "",
        "rssi_pct":      pct,
        "rssi_dbm":      dbm,
        "channel":       channel,
        "frequency_mhz": channel_to_freq(channel),
        "security":      auth,
        "radio_type":    radio,
        "source":        f"connected ({band})"
    }]


def scan_wifi():
    raw = run_netsh(["wlan", "show", "networks", "mode=bssid"])
    networks = parse_networks_output(raw)
    if networks:
        return networks, "show networks"
    raw = run_netsh(["wlan", "show", "interfaces"])
    networks = parse_interfaces_output(raw)
    return networks, "show interfaces"


def write_wifi_csv_header(log_file):
    fieldnames = [
        "timestamp", "scan_number", "source",
        "ssid", "bssid",
        "rssi_pct", "rssi_dbm",
        "channel", "frequency_mhz",
        "security", "radio_type",
        "latitude", "longitude"
    ]
    with open(log_file, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
    return fieldnames


def wifi_logger_thread(log_file, interval=WIFI_INTERVAL):
    fieldnames = write_wifi_csv_header(log_file)

    scan_num = 0
    while True:
        scan_num += 1
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        networks, strategy = scan_wifi()
        lat, lon = read_gps_state()

        if networks:
            with open(log_file, "a", newline="", encoding="utf-8") as f:
                writer = csv.DictWriter(f, fieldnames=fieldnames)
                for net in networks:
                    writer.writerow({
                        "timestamp":     ts,
                        "scan_number":   scan_num,
                        "source":        strategy,
                        "ssid":          net.get("ssid", ""),
                        "bssid":         net.get("bssid", ""),
                        "rssi_pct":      net.get("rssi_pct", ""),
                        "rssi_dbm":      net.get("rssi_dbm", ""),
                        "channel":       net.get("channel", ""),
                        "frequency_mhz": net.get("frequency_mhz", ""),
                        "security":      net.get("security", ""),
                        "radio_type":    net.get("radio_type", ""),
                        "latitude":      f"{lat:.6f}" if lat is not None else "",
                        "longitude":     f"{lon:.6f}" if lon is not None else ""
                    })
            print(f"  [WiFi] Scan #{scan_num} @ {ts} ({strategy}) — {len(networks)} network(s) logged | GPS: {lat}, {lon}")
        else:
            print(f"  [WiFi] Scan #{scan_num} @ {ts} — no networks found")
        time.sleep(interval)


def nmea_to_decimal(value, direction):
    if not value:
        return None
    dot = value.index('.')
    deg = float(value[:dot - 2])
    minutes = float(value[dot - 2:])
    decimal = deg + minutes / 60.0
    if direction in ('S', 'W'):
        decimal = -decimal
    return decimal


def parse_gprmc(sentence):
    try:
        parts = sentence.strip().split(',')
        if parts[0] not in ('$GPRMC', '$GNRMC'):
            return None, None
        if parts[2] != 'A':
            return None, None
        return nmea_to_decimal(parts[3], parts[4]), nmea_to_decimal(parts[5], parts[6])
    except Exception:
        return None, None


def parse_gpgga(sentence):
    try:
        parts = sentence.strip().split(',')
        if parts[0] not in ('$GPGGA', '$GNGGA'):
            return None, None
        if parts[6] == '0':
            return None, None
        return nmea_to_decimal(parts[2], parts[3]), nmea_to_decimal(parts[4], parts[5])
    except Exception:
        return None, None


def get_gps_fix(gps_ser, timeout=GPS_TIMEOUT):
    print(f"  [GPS] Flushing buffer and waiting for fresh fix (up to {timeout}s)...")
    gps_ser.reset_input_buffer()
    time.sleep(1.5)
    deadline = time.time() + timeout
    buf = ''
    while time.time() < deadline:
        chunk = gps_ser.read(gps_ser.in_waiting or 128)
        if chunk:
            buf += chunk.decode('ascii', errors='ignore')
            lines = buf.split('\n')
            buf = lines[-1]
            for line in lines[:-1]:
                line = line.strip()
                lat, lon = parse_gprmc(line)
                if lat is None:
                    lat, lon = parse_gpgga(line)
                if lat is not None and lon is not None:
                    elapsed = timeout - (deadline - time.time())
                    print(f"  [GPS] Fix acquired in {elapsed:.1f}s: {lat:.6f}, {lon:.6f}")
                    return lat, lon
        time.sleep(0.05)
    print("  [GPS] No fix within timeout.")
    return None, None


def build_payload(packet_num, lat, lon):
    pkt_byte = packet_num % 256
    lat_int  = int(round(lat * 1_000_000))
    lon_int  = int(round(lon * 1_000_000))
    raw = struct.pack('>bii', pkt_byte, lat_int, lon_int)
    return raw.hex().upper()


def open_port(port, baud, label="device"):
    print(f"[LoRa/GPS] Waiting for {label} on {port}...")
    last_msg = time.time()
    while True:
        try:
            ports = [p.device for p in serial.tools.list_ports.comports()]
            if port in ports:
                ser = serial.Serial(port, baud, timeout=1)
                print(f"[LoRa/GPS] {label} opened on {port}.")
                return ser
        except Exception:
            pass
        if time.time() - last_msg >= 10:
            print(f"[LoRa/GPS] Still waiting for {label} on {port}...")
            last_msg = time.time()
        time.sleep(0.3)


def send_packet(ser, payload_hex):
    length = len(payload_hex) // 2
    cmd = f'AT+SENDB=0,2,{length},{payload_hex}\r\n'
    print(f"  [LoRa] Sending: {cmd.strip()}")
    ser.reset_input_buffer()
    ser.write(cmd.encode())
    deadline = time.time() + 15
    buf = b''
    while time.time() < deadline:
        chunk = ser.read(ser.in_waiting or 64)
        if chunk:
            buf += chunk
            print(f"  [LoRa rx] {chunk}")
        if b'txDone' in buf or b'ERROR' in buf:
            break
        time.sleep(0.1)
    return buf


print(f"Starting WiFi scanner (every {WIFI_INTERVAL}s)...")
wifi_thread = threading.Thread(
    target=wifi_logger_thread,
    args=(WIFI_LOG_FILE, WIFI_INTERVAL),
    daemon=True
)
wifi_thread.start()
print("WiFi scanner running.\n")

lora_ser = open_port(LORA_PORT, LORA_BAUD, label="LoRa")
gps_ser  = open_port(GPS_PORT,  GPS_BAUD,  label="GPS")

print("\nWaiting for TTN join...\n")
buffer = b''
boot_time = time.time()
while time.time() - boot_time < 30:
    chunk = lora_ser.read(lora_ser.in_waiting or 64)
    if chunk:
        buffer += chunk
        print(f"[LoRa RX] {chunk}")
    if b'JOINED' in buffer:
        print("\nJoined TTN. Starting packet loop...\n")
        time.sleep(1)
        lora_ser.reset_input_buffer()
        break

packet_num = 0
last_good_lat, last_good_lon = None, None

try:
    while True:
        packet_num += 1
        ts = time.strftime('%H:%M:%S')
        print(f"\n─── Packet #{packet_num} | {ts} ───")

        lat, lon = get_gps_fix(gps_ser)

        if lat is None:
            if last_good_lat is not None:
                lat, lon = last_good_lat, last_good_lon
                print(f"  [GPS] No fresh fix — using cached: {lat:.6f}, {lon:.6f}")
            else:
                print("  [GPS] No fix and no cache — skipping this packet.")
                print(f"  Next attempt in {INTERVAL}s\n")
                time.sleep(INTERVAL)
                continue
        else:
            last_good_lat, last_good_lon = lat, lon
            update_gps_state(lat, lon)

        payload_hex = build_payload(packet_num, lat, lon)
        print(f"  [Payload] HEX={payload_hex}")
        print(f"  [Payload] pkt={packet_num % 256}, lat={lat:.6f}, lon={lon:.6f}")
        send_packet(lora_ser, payload_hex)

        print(f"  Next packet in {INTERVAL}s\n")
        time.sleep(INTERVAL)

except KeyboardInterrupt:
    print("\nStopped.")
    print(f"WiFi log: {WIFI_LOG_FILE}")
    lora_ser.close()
    gps_ser.close()


# In[ ]:




