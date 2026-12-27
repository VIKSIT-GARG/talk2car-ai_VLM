# 🚗 VLM CAR v2

> A smart RC car controlled by vision-language AI — drive it manually, let IR sensors handle obstacles, or give it a natural language command and watch it think.

---

![Dashboard](images/dashboard.png)

---

## What is this?

VLM CAR v2 is a DIY robot car that combines an **ESP32**, an **Arduino Uno**, a **phone camera**, and **Google Gemini** into a single system. You can control it three ways:

- **Manual** — use a browser-based D-pad dashboard
- **IR Auto** — onboard sensors handle obstacle avoidance with zero API calls
- **VLM Mode** — type a task in plain English and Gemini plans the full motion path

---

## How it looks

| View | |
|---|---|
| Car (top) | ![Car top view](images/car_top.jpeg) |
| Car (side) | ![Car side view](images/car_side.jpeg) |
| Car (side 2) | ![Car side angle](images/car_Side_2.jpeg) |
| Car (below) | ![Car underside](images/car_below.jpeg) |

---

## Dashboard

The control dashboard runs locally at `http://localhost:5000` and lets you switch between all three modes, adjust speed, and type VLM tasks.

![Running Dashboard](images/running%20dashboard.jpeg)
![Running Dashboard 2](images/running_dashboard_2.jpeg)

---

## System Architecture

The system uses a **3-component chain**:

```
Phone Camera → Laptop (bridge.py) → ESP32 → Arduino Uno → Motors
```

- **Phone** streams live video over HTTP (IP Webcam app)
- **Laptop** runs `bridge.py` — handles the dashboard, Gemini API calls, and command routing
- **ESP32** hosts a WiFi access point and relays commands
- **Arduino Uno** drives the motors via PWM

![Wiring overview](images/wiring_gemini.png)

---

## VLM Pipeline (Mode 3)

VLM mode uses a **2-stage LLM pipeline** to minimize API calls:

1. **Stage 1 — Text parsing**: your task is parsed into structured JSON (goal type, target object, speed, etc.)
2. **Stage 2 — Vision planning**: the current camera frame + task context goes to Gemini, which returns a full motion sequence

Replanning only happens when an IR sensor triggers mid-execution or a checkpoint is reached.

![Start logs](images/start_logs.png)
![Running logs](images/running_logs.png)

---

## Demo


> *See `images/test_video.mp4` for a small 5sec run demo*

---

## Files

```
vlmcar2/
├── bridge.py                  ← run on laptop
├── requirements.txt
├── WIRING.md
├── INSTRUCTIONS.md
├── images/
├── templates/
│   └── index.html
├── esp32/
│   └── vlmcar_esp32.ino
└── arduino/
    └── motor_controller.ino
```

---

## Tech Stack

| Component | Role |
|---|---|
| ESP32 | WiFi AP + command relay |
| Arduino Uno | Motor PWM control |
| Google Gemini | Vision-language planning |
| Flask (bridge.py) | Dashboard + API bridge |
| IP Webcam (Android) | Live camera feed |

---

## Quick Start

Full setup steps are in **[INSTRUCTIONS.md](INSTRUCTIONS.md)**.