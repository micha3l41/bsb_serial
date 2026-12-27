DOMAIN = "bsb_serial"
DEFAULTS = {
    "port": "/dev/ttyUSB0",
    "invert": True,
    "own_address": 66,      # 0x42, wie BSB-LAN
    "dest_address": 0,      # Heizungsregler
    "device_family": 97,
    "device_variant": 100,
    "scan_on_start": True,
    "room_resend_minutes": 0,
    "log_telegrams": True,
}
# Nur diese Parameter dürfen geschrieben werden (SET). Temperaturen mit harten Grenzen in °C.
WRITABLE_ENUM = (700, 1000, 1600)
WRITABLE_TEMP = {710: (10, 30), 1010: (10, 30), 1610: (35, 65)}
# Option -> Parameternummer
ROOM_SENSORS = {"room_sensor_1": 10000, "room_sensor_2": 10001}
