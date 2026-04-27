# 🛠️ INSTRUCTIONS — VLM CAR v2 Setup

This guide walks through everything needed to get VLM CAR v2 running from scratch.

---

## Prerequisites

- Arduino IDE installed
- Python 3.x on your laptop
- An Android phone with **IP Webcam** installed
- A Gemini API key (from [Google AI Studio](https://aistudio.google.com))
- ESP32 and Arduino Uno both connected via USB

---

## Step 1 — Upload Arduino sketch

1. Open `arduino/motor_controller.ino` in Arduino IDE
2. **Disconnect D0 and D1 wires** from the Arduino before uploading
3. Upload the sketch
4. Reconnect D0/D1 after upload completes
5. Open Serial Monitor at **115200 baud** — you should see `READY`

> ⚠️ Skipping the D0/D1 disconnect step will cause upload failures.

---

## Step 2 — Upload ESP32 sketch

1. Add the ESP32 board to Arduino IDE:
   - Go to **File → Preferences**
   - Add this URL to "Additional Boards Manager URLs":
     ```
     https://dl.espressif.com/dl/package_esp32_index.json
     ```
   - Go to **Tools → Board Manager**, search **esp32 by Espressif Systems**
   - Install version **2.0.17** (exact version used in this project)

2. Install the **ArduinoJson** library via Library Manager

3. Select board: `ESP32 Dev Module`

4. Upload `esp32/vlmcar_esp32.ino`

5. Open Serial Monitor at **115200 baud** and verify boot logs and IP address are shown

6. Make sure the upload format is set to **DIO**

---

## Step 3 — Set up the phone camera

1. Install **IP Webcam** on your Android phone
2. Make sure your phone, ESP32, and laptop are **all on the same network**
3. Open the app and tap **Start server**
4. Note the HTTP base URL shown on screen (example: `http://192.168.4.2:8080`)
5. Verify the stream works by opening `http://<your-ip>:8080/shot.jpg` in a browser

---

## Step 4 — Laptop setup

```bash
# Navigate to the project folder
cd vlmcar2

# Install Python dependencies
pip install -r requirements.txt

# Set your Gemini API key (in bridge.py or as an environment variable)
export GEMINI_API_KEY=your_key_here

# Run the bridge
python bridge.py
```

Then open **http://localhost:5000** in your browser.

![Dashboard](images/dashboard.png)

---

## Step 5 — Wiring

See **[WIRING.md](WIRING.md)** for the full wiring diagram and pin reference.

![Wiring reference](images/wiring_gemini.png)

---

## How the 3 modes work

### Mode 1 — Manual

Use the D-pad on the dashboard to send commands directly to the ESP32, which forwards them to the Arduino.

- Hold a button → continuous movement
- Release → stop
- Speed slider controls PWM duty cycle

### Mode 2 — IR Auto

The ESP32 reads both IR sensors in a loop — no laptop or API calls needed.

| Sensor state | Action |
|---|---|
| Both clear | Forward |
| Left blocked | Turn right |
| Right blocked | Turn left |
| Both blocked | Stop |

### Mode 3 — VLM

Type a natural language task (e.g. *"go to the red cup and stop"*), then click **RUN**.

**What happens:**

1. Your task is sent to Gemini (text only) → parsed into structured JSON
2. Current camera frame + task JSON → Gemini vision → full motion plan returned
3. Steps execute one by one via ESP32 → Arduino
4. IR sensors are checked before every forward step — if triggered, the car backs up and replans
5. At checkpoint steps, a new photo is taken and Gemini replans from that position

**Typical API calls: 2** (1 text parse + 1 vision plan). Replanning adds calls only when needed.

![Start logs](images/start_logs.png)
![Running logs](images/running_logs.png)

---

## Troubleshooting

| Problem | Fix |
|---|---|
| ESP32 not on network | Check Serial Monitor shows `AP started` |
| Arduino not responding | Re-upload with D0/D1 disconnected |
| IR always triggered | Adjust the blue potentiometer on the IR module |
| Camera black / no feed | Check `IPWEBCAM_URL` is correct and `/shot.jpg` loads in browser |
| Gemini API error | Check `GEMINI_API_KEY` and confirm the model name is exact |
| Motors spin wrong direction | Swap OUT1/OUT2 or OUT3/OUT4 wires on the L298N |

---

## Running dashboard reference

![Running Dashboard](images/running_dashboard.jpeg)
![Running Dashboard 2](images/running_dashboard_2.jpeg)

---

Back to [README.md](README.md)