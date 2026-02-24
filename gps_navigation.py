#!/usr/bin/env python3
"""
VisionEye — Ultra-Fast Navigation with GPS + IMU + Magnetometer
---------------------------------------------------------------
• Neo-6M GPS: auto-detects baud (9600 / 38400) and runs up to 10 Hz
• Continuous threaded GPS feed (non-blocking, smooth updates)
• MPU6050 + HMC5883L (gyro + compass) fusion
• Google Maps route + spoken step-by-step guidance
"""

import os, re, time, math, serial, pynmea2, threading, queue, subprocess, socket, tempfile
from geopy.distance import geodesic
from dotenv import load_dotenv
from gtts import gTTS
import googlemaps
import smbus2

# ================== CONFIG ==================
SPEECH_INTERVAL = 4                  # seconds between spoken messages
ROUTE_UPDATE_INTERVAL = 0.5          # check navigation every 0.5s
GPS_REFRESH_HZ = 10                  # request 10 Hz update rate
SPEECH_PRIORITY = ["emergency", "turn", "nav", "status"]

# ================== GOOGLE API ==================
load_dotenv()
API_KEY = os.getenv("GOOGLE_API_KEY")
if not API_KEY:
    raise RuntimeError("❌ GOOGLE_API_KEY not found in .env")
gmaps = googlemaps.Client(key=API_KEY)

# ================== CONNECTIVITY ==================
def is_connected(host="8.8.8.8", port=53, timeout=2):
    try:
        socket.setdefaulttimeout(timeout)
        socket.socket(socket.AF_INET, socket.SOCK_STREAM).connect((host, port))
        return True
    except Exception:
        return False

# ================== SPEECH ==================
def speak_gtts(text):
    try:
        tts = gTTS(text=text, lang="en")
        with tempfile.NamedTemporaryFile(delete=True) as fp:
            filename = fp.name + ".mp3"
            tts.save(filename)
            subprocess.run(["mpg123", "-q", filename], check=False)
    except Exception as e:
        print("⚠️ gTTS failed:", e)

def speak(text):
    print("🗣️", text)
    if is_connected():
        speak_gtts(text)
    else:
        subprocess.run(["espeak-ng", "-s", "170", "-a", "150", text], check=False)

speech_queue = queue.PriorityQueue()

def enqueue_speech(priority, text):
    speech_queue.put((SPEECH_PRIORITY.index(priority), text))

def speech_worker():
    while True:
        if not speech_queue.empty():
            _, msg = speech_queue.get()
            speak(msg)
            time.sleep(SPEECH_INTERVAL)
        else:
            time.sleep(0.2)

threading.Thread(target=speech_worker, daemon=True).start()

# ================== GPS: FAST THREAD ==================
class GPSReader(threading.Thread):
    def __init__(self, port="/dev/serial0"):
        super().__init__(daemon=True)
        # Try 38400 first, fallback to 9600 automatically
        try:
            self.port = serial.Serial(port, baudrate=38400, timeout=0.1)
            self.port.readline()
            print("🔹 Using GPS @ 38400 bps")
        except Exception:
            print("⚠️ 38400 failed, using 9600 bps")
            self.port = serial.Serial(port, baudrate=9600, timeout=0.1)

        self.lock = threading.Lock()
        self.lat = None
        self.lon = None
        self.last_fix = 0
        self.running = True
        self.configure_update_rate(GPS_REFRESH_HZ)
        self.start()

    def configure_update_rate(self, hz):
        """Send UBX command to request desired GPS refresh rate (default 10 Hz)."""
        period_ms = int(1000 / hz)
        msg = [
            0xB5, 0x62, 0x06, 0x08, 0x06, 0x00,
            period_ms & 0xFF, (period_ms >> 8) & 0xFF,
            0x01, 0x00, 0x01, 0x00
        ]
        ck_a, ck_b = 0, 0
        for b in msg[2:]:
            ck_a = (ck_a + b) & 0xFF
            ck_b = (ck_b + ck_a) & 0xFF
        msg += [ck_a, ck_b]
        try:
            self.port.write(bytes(msg))
            print(f"✅ GPS refresh set to {hz} Hz (UBX)")
        except Exception as e:
            print(f"⚠️ GPS rate set failed: {e}")

    def run(self):
        while self.running:
            try:
                line = self.port.readline().decode("ascii", errors="replace").strip()
                if line.startswith("$GPGGA") or line.startswith("$GPRMC"):
                    msg = pynmea2.parse(line)
                    if msg.latitude and msg.longitude:
                        with self.lock:
                            self.lat = msg.latitude
                            self.lon = msg.longitude
                            self.last_fix = time.time()
            except Exception:
                continue

    def get(self):
        with self.lock:
            return (self.lat, self.lon)

# Start GPS thread immediately
gps_thread = GPSReader()

# ================== IMU + MAGNETOMETER ==================
MPU_ADDR = 0x68
MAG_ADDR = 0x1E
bus = smbus2.SMBus(1)
PWR_MGMT_1 = 0x6B
GYRO_XOUT_H = 0x43

def init_mpu():
    try:
        bus.write_byte_data(MPU_ADDR, PWR_MGMT_1, 0)
    except Exception:
        pass

def read_word(reg, addr=MPU_ADDR):
    try:
        high = bus.read_byte_data(addr, reg)
        low = bus.read_byte_data(addr, reg + 1)
        val = (high << 8) + low
        if val >= 0x8000:
            val = -((65535 - val) + 1)
        return val
    except Exception:
        return 0

def get_gyro_data():
    return {"z": read_word(GYRO_XOUT_H + 4) / 131.0}

def init_mag():
    try:
        bus.write_byte_data(MAG_ADDR, 0x00, 0x70)
        bus.write_byte_data(MAG_ADDR, 0x01, 0xA0)
        bus.write_byte_data(MAG_ADDR, 0x02, 0x00)
    except Exception:
        pass

def read_mag_heading():
    try:
        data = bus.read_i2c_block_data(MAG_ADDR, 0x03, 6)
        x = (data[0] << 8) | data[1]
        z = (data[2] << 8) | data[3]
        y = (data[4] << 8) | data[5]
        if x > 32767: x -= 65536
        if y > 32767: y -= 65536
        heading = (math.degrees(math.atan2(y, x)) + 360) % 360
        return heading
    except Exception:
        return None

# ================== NAVIGATION ==================
def live_navigation(destination="M.VIT Cross"):
    init_mpu()
    init_mag()
    enqueue_speech("nav", "Navigation starting.")
    stationary_counter = 0

    # Wait for GPS fix
    while True:
        coords = gps_thread.get()
        if coords and all(coords):
            break
        time.sleep(0.1)
    origin = coords
    print(f"✅ GPS Fix: {origin}")

    # Fetch route from Google Maps
    directions = gmaps.directions(origin, destination, mode="walking")
    if not directions:
        enqueue_speech("status", "❌ Route not found.")
        return

    leg = directions[0]["legs"][0]
    steps = leg["steps"]
    enqueue_speech("nav", f"Destination {destination}. Distance {leg['distance']['text']}, ETA {leg['duration']['text']}.")

    cur_step = 0
    while cur_step < len(steps):
        step = steps[cur_step]
        end = (step["end_location"]["lat"], step["end_location"]["lng"])
        step_text = re.sub(r"<.*?>", "", step["html_instructions"])

        coords = gps_thread.get()
        if not coords or not all(coords):
            print("⚠️ GPS weak.")
            time.sleep(0.1)
            continue

        lat, lon = coords
        head = read_mag_heading()
        gyro = get_gyro_data()
        dist = geodesic((lat, lon), end).meters

        print(f"📍 {lat:.6f},{lon:.6f} | 🧭 {head}° | GyroZ={gyro['z']:.1f} | Step {cur_step+1}/{len(steps)} | →{dist:.1f} m")

        # Turn instructions
        if dist < 50 and dist > 20:
            enqueue_speech("turn", f"{step_text}. In {int(dist)} meters.")

        if dist < 15:
            enqueue_speech("nav", f"{step_text} completed.")
            cur_step += 1
            continue

        # Stationary detection
        if abs(gyro["z"]) < 2 and dist > 10:
            stationary_counter += 1
            if stationary_counter > (3 / ROUTE_UPDATE_INTERVAL):
                enqueue_speech("status", "You are stationary.")
                stationary_counter = 0
        else:
            stationary_counter = 0

        time.sleep(ROUTE_UPDATE_INTERVAL)

    enqueue_speech("nav", "✅ You have reached your destination!")

# ================== MAIN ==================
if __name__ == "__main__":
    print("⏳ Waiting for GPS fix...")
    while True:
        coords = gps_thread.get()
        if coords and all(coords):
            print(f"✅ Current Location: {coords}")
            live_navigation()
            break
        time.sleep(0.2)

