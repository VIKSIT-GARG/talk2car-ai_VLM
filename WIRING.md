# VLM CAR v2 — Complete Wiring Guide

## Component List
- ESP32 DevKit V1 (30-pin)
- Arduino Uno R3
- L298N Motor Driver
- 2× BO Geared Motor
- 1× Castor Wheel
- 2× IR Blaster Sensor Module
- 2× Battery packs (each pack: 2×18650 in series, ~7.4V nominal)
- 1kΩ Resistors 
- 2kΩ Resistor 
- Breadboard
- Phone (camera, IP Webcam HTTP stream) / optionally you can use any camera module that can directly talk with esp32 or arduino either it can stream over same loccal network 

---

## Power Architecture

```
Battery Pack 1 (2×18650 in series, ~7.4V) powers only L298N:
  Pack1 (+) ──► L298N VIN
  Pack1 (−) ──► L298N GND
  pack1 (-) ──► Breadboard GND rail

Battery Pack 2 (2×18650 in series, ~7.4V) powers logic boards:
  Pack2 (+) ──► Arduino VIN
  Pack2 (+) ──► ESP32 VIN
  Pack2 (−) ──► Breadboard GND rail

Common ground (mandatory):
  L298N GND ──► GND rail
  Arduino GND ─► GND rail
  ESP32 GND ──► GND rail
  Both battery negatives tied to same GND rail

L298N 5V jumper = ON (do not remove)
```

---

## L298N → Motors

```
L298N   OUT1 ──► Motor LEFT  pin A
L298N   OUT2 ──► Motor LEFT  pin B
L298N   OUT3 ──► Motor RIGHT pin A
L298N   OUT4 ──► Motor RIGHT pin B

L298N   ENA jumper REMOVED  (enables PWM)
L298N   ENB jumper REMOVED  (enables PWM)
```

---

## Arduino Uno → L298N

```
Arduino D3  (PWM) ──► L298N ENA
Arduino D4        ──► L298N IN1
Arduino D5        ──► L298N IN2
Arduino D6        ──► L298N IN3
Arduino D7        ──► L298N IN4
Arduino D11 (PWM) ──► L298N ENB
```

---

## ESP32 → Arduino (Serial2)

```
ESP32  GPIO17 (TX2) ──────────────────────► Arduino D0 (RX)
Arduino D1 (TX) ──[1kΩ]──┬──────────────► ESP32  GPIO16 (RX2)
                          └──[2kΩ]──► GND

Voltage divider on Arduino TX → ESP32 RX:
  Arduino TX outputs 5V, ESP32 RX expects 3.3V max
  Divider: Vout = 5V × 2kΩ/(1kΩ+2kΩ) = 3.33V ✓

```

---

## IR Sensors → ESP32

```
IR Left module:
  VCC ──► Arduino 5V
  GND ──► GND
  OUT ──► [1kΩ in series] ──► ESP32 GPIO34

IR Right module:
  VCC ──► Arduino 5V
  GND ──► GND
  OUT ──► [1kΩ in series] ──► ESP32 GPIO35

Note: GPIO34 and GPIO35 are INPUT ONLY pins on ESP32 — perfect for sensors.
IR modules output LOW when obstacle detected (active low).
Adjust sensitivity pot on each IR module until reliable at ~10cm.
```

---

## Full ASCII Wiring Diagram

```
                    ┌─────────────────────────────────┐
 BATTERY PACK 1     │                                 │
 (+)───────────────►│VIN                         OUT1 ├──► Motor L (A)
 (−)───────────────►│GND    L298N               OUT2 ├──► Motor L (B)
                    │       MODULE               OUT3 ├──► Motor R (A)
                    │5V jumper ON                OUT4 ├──► Motor R (B)
                    │                                 │
                    │  ENA◄──D3  IN1◄──D4  IN2◄──D5  │
                    │  ENB◄──D11 IN3◄──D6  IN4◄──D7  │
                    └─────────────────────────────────┘

 BATTERY PACK 2 (+) ───────────────► Arduino VIN
 BATTERY PACK 2 (+) ───────────────► ESP32 VIN
 BATTERY PACK 2 (−) ───────────────► GND rail

                    ┌──────────────────────────────────┐
                    │          ARDUINO UNO              │
                    │  D0(RX) ◄────────── ESP32 GPIO17  │
                    │  D1(TX) ─[1kΩ]─┬──► ESP32 GPIO16  │
                    │                └─[2kΩ]──► GND rail│
                    │  5V ───────────────► IR VCC (both)│
                    │  GND ──────────────► GND rail     │
                    └──────────────────────────────────┘

                    ┌──────────────────────────────────┐
                    │          ESP32 DevKit V1          │
                    │  GPIO34 ◄─[1kΩ]─ IR LEFT OUT      │
                    │  GPIO35 ◄─[1kΩ]─ IR RIGHT OUT     │
                    │  VIN    ◄──────── Battery Pack 2+ │
                    │  GND    ─────────► GND rail       │
                    └──────────────────────────────────┘

 All grounds share the same breadboard GND channel:
 Pack1−, Pack2−, L298N GND, Arduino GND, ESP32 GND, IR GND.
```

---

## IR Sensor Placement

```
        [IR LEFT]  [IR RIGHT]
            \          /
             \        /
         ┌───────────────┐
         │               │
         │   CAR FRONT   │
         │               │
         └───────────────┘
              CASTOR
```
Mount IR sensors at front corners, angled ~30° outward.
Both pointing forward, ~5–10cm above ground.

---

## Phone Camera Mount
Mount Phone on top of car, camera pointing forward.
Use rubber bands or a 3D-printed bracket.
iPhone connects to the same home WiFi network as ESP32 and laptop.

---

## Checklist before power-on

- [ ] Battery Pack 1: + to L298N VIN, − to L298N GND
- [ ] Battery Pack 2: + to Arduino VIN and ESP32 VIN, − to common GND rail
- [ ] Common GND rail shared by all modules and both battery negatives
- [ ] L298N 5V jumper ON (do not remove)
- [ ] ENA and ENB jumpers REMOVED from L298N
- [ ] Voltage divider built (Arduino TX → ESP32 RX)
- [ ] IR OUT lines pass through 1kΩ before ESP32 GPIO34/GPIO35
- [ ] IR VCC powered from Arduino 5V
- [ ] HC-05 not present (replaced by ESP32 WiFi)
- [ ] Arduino sketch uploaded (disconnect D0/D1 wires first)
- [ ] ESP32 sketch uploaded via USB (ESP32 by Espressif Systems 2.0.17 + ArduinoJson installed)
- [ ] Serial Monitor checked for both Arduino and ESP32 after upload
- [ ] IR sensitivity pots adjusted (test with hand at 10cm)
- [ ] iPhone IP Webcam app running, HTTP URL noted
- [ ] Laptop, ESP32, and iPhone connected to same home WiFi network
