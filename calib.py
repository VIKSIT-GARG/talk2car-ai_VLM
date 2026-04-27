"""
VLM CAR — calibrate.py
=======================
Run this ONCE to find your robot's real speed and turn timing.
Then paste the results into bridge.py ROBOT constants.

Usage:
  python calibrate.py

Make sure:
  - ESP32 is powered and on WiFi
  - Arduino is connected to ESP32
  - Car is on the floor with space to move
  - ESP32_IP is set in your .env
"""

import requests, time, os
from dotenv import load_dotenv

load_dotenv()

ESP32_IP = os.getenv("ESP32_IP")
if not ESP32_IP:
    raise ValueError("Missing ESP32_IP in .env")

ESP32 = f"http://{ESP32_IP}"

def send(cmd, spd, dur):
    try:
        r = requests.post(f"{ESP32}/cmd",
            json={"cmd": cmd, "spd": spd, "dur": dur},
            timeout=10)
        return r.json()
    except Exception as e:
        print(f"  ERROR: {e}")
        return {}

def wait(seconds, msg=""):
    if msg: print(f"  {msg}")
    time.sleep(seconds)

def get_input_mm(prompt):
    while True:
        try:
            val = float(input(prompt))
            if val > 0:
                return val
            print("  Must be positive")
        except ValueError:
            print("  Enter a number")

def get_input_deg(prompt):
    while True:
        try:
            val = float(input(prompt))
            if 0 < val <= 360:
                return val
            print("  Enter 0-360")
        except ValueError:
            print("  Enter a number")

print("=" * 50)
print("  VLM CAR CALIBRATION")
print("=" * 50)
print()
print("This will run 3 tests.")
print("Have a ruler ready.")
print()
input("Press ENTER when car is on floor with space ahead...")

# ── Test 1: Forward at PWM 160 for 2000ms ─────────────────────────────────
print()
print("TEST 1 — Forward speed at PWM 160")
print("-" * 35)
print("Mark the starting position of your car (put tape or finger on floor).")
input("Press ENTER to run forward for 2 seconds...")

send("F", 160, 2000)
wait(2.5, "Running...")

dist_160 = get_input_mm("Measure distance moved (mm): ")
spd_160 = dist_160 / 2.0
print(f"  → Speed at PWM 160 = {spd_160:.1f} mm/s")

# ── Test 2: Forward at PWM 100 for 2000ms ─────────────────────────────────
print()
print("TEST 2 — Forward speed at PWM 100 (slow)")
print("-" * 35)
print("Mark the starting position again.")
input("Press ENTER to run forward SLOW for 2 seconds...")

send("F", 100, 2000)
wait(2.5, "Running...")

dist_100 = get_input_mm("Measure distance moved (mm): ")
spd_100 = dist_100 / 2.0
print(f"  → Speed at PWM 100 = {spd_100:.1f} mm/s")

# ── Test 3: Turn calibration ───────────────────────────────────────────────
print()
print("TEST 3 — Turn angle at PWM 150 for 600ms")
print("-" * 35)
print("Put car facing a straight line (wall edge, tape, etc)")
print("so you can clearly see the angle after turning.")
input("Press ENTER to turn LEFT for 600ms...")

send("L", 150, 600)
wait(1.0, "Turning...")

deg_600 = get_input_deg("How many degrees did it turn? (eyeball it): ")
# Calculate ms needed for 90 degrees
ms_per_deg = 600 / deg_600
turn_90_ms  = int(ms_per_deg * 90)
turn_180_ms = int(ms_per_deg * 180)
print(f"  → {deg_600}° in 600ms")
print(f"  → 90° needs ~{turn_90_ms}ms")
print(f"  → 180° needs ~{turn_180_ms}ms")

# ── Verify 90 degree turn ──────────────────────────────────────────────────
print()
print("VERIFY — Testing 90° turn")
print("-" * 35)
print("Line car up again facing straight.")
input(f"Press ENTER to test {turn_90_ms}ms turn (should be ~90°)...")

send("L", 150, turn_90_ms)
wait((turn_90_ms / 1000) + 0.5, "Turning...")

correction = input("Was it 90°? (y/n): ").strip().lower()
if correction == "n":
    actual_deg = get_input_deg("How many degrees was it actually? ")
    ms_per_deg  = turn_90_ms / actual_deg
    turn_90_ms  = int(ms_per_deg * 90)
    turn_180_ms = int(ms_per_deg * 180)
    print(f"  → Corrected: 90° = {turn_90_ms}ms, 180° = {turn_180_ms}ms")

# ── Results ────────────────────────────────────────────────────────────────
print()
print("=" * 50)
print("  CALIBRATION COMPLETE")
print("=" * 50)
print()
print("Copy these values into bridge.py ROBOT dict:")
print()
print("ROBOT = {")
print(f'    "wheel_dia_mm":         65,')
print(f'    "track_width_mm":       120,')
print(f'    "max_rpm":              200,')
print(f'    "pwm_slow":             100,')
print(f'    "pwm_normal":           160,')
print(f'    "pwm_fast":             210,')
print(f'    "mm_per_sec_at_pwm160": {spd_160:.0f},')
print(f'    "mm_per_sec_at_pwm100": {spd_100:.0f},')
print(f'    "turn_90deg_ms":        {turn_90_ms},')
print(f'    "turn_180deg_ms":       {turn_180_ms},')
print("}")
print()
print("Also update STAGE2_SYSTEM prompt line:")
print(f'    "forward: distance_mm / {spd_160:.0f} * 1000 = dur_ms"')
print(f'    "90deg turn = {turn_90_ms}ms, 180deg = {turn_180_ms}ms"')
print()
print("Done!")