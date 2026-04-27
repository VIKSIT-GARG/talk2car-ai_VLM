"""
VLM CAR — bridge.py
====================
TWO-STAGE LLM PIPELINE:
  Stage 1 — Gemini Flash via backboard.io  (cheap, no image, prompt optimizer)
  Stage 2 — Gemini ER via AI Studio        (vision, full sequence planner)

Camera: IPWebcam app — fetches /shot.jpg over HTTP (no RTSP, no buffering lag)
"""
from openai import OpenAI
import os, base64, threading, time, json, re
import logging, io, requests
from flask import Flask, render_template, request, jsonify, Response
from google import genai
from google.genai import types
from PIL import Image
from dotenv import load_dotenv

load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────
GEMINI_ER_KEY    = os.getenv("GEMINI_ER_KEY")
IPWEBCAM_URL     = os.getenv("IPWEBCAM_URL", "http://192.168.1.100:8080")
ESP32_IP         = os.getenv("ESP32_IP")
OPENROUTER_KEY    = os.getenv("OPENROUTER_KEY")

missing = [k for k, v in {
    "GEMINI_ER_KEY":    GEMINI_ER_KEY,
    "ESP32_IP":         ESP32_IP,
    "IPWEBCAM_URL":     IPWEBCAM_URL,
    "OPENROUTER_KEY":   OPENROUTER_KEY,
}.items() if not v]
if missing:
    raise ValueError(f"Missing env vars: {', '.join(missing)}")

ESP32      = f"http://{ESP32_IP}"
FLASK_PORT = 5000

# ── Two separate Gemini clients ───────────────────────────────────────────
client_er    = genai.Client(api_key=GEMINI_ER_KEY)
client_flash = OpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=os.getenv("OPENROUTER_KEY"),
)
# ── Robot physical constants - change these values according to your model {important} ──────────────────────────────────────────────
ROBOT = {
    "wheel_dia_mm":         65,
    "track_width_mm":       120,
    "max_rpm":              200,
    "pwm_slow":             140,   # 100 is too weak, use 140 minimum
    "pwm_normal":           160,
    "pwm_fast":             200,
    "mm_per_sec_at_pwm160": 300,
    "mm_per_sec_at_pwm100": 140,   # ignore 100, use 140 as slow
    "turn_90deg_ms":        2068,
    "turn_180deg_ms":       4136,
}
# ── Stage 1 prompt ────────────────────────────────────────────────────────
STAGE1_PROMPT = """
You are a robotics prompt engineer. Convert natural language robot command to structured JSON.

Robot: 2-wheel differential drive. 65mm wheels. 120mm track.
PWM 160 = 170mm/s. 90deg pivot = 600ms at PWM 150.
Moves: F=forward B=backward L=pivot-left R=pivot-right S=stop.
Has IR obstacle sensors (front-left, front-right) and front camera.

Extract these fields:
- goal_type: "navigate" | "shape" | "explore" | "custom"
- target_object: string or null
- speed_override: PWM 60-220 or null
- shape: "square" | "circle" | "figure8" | null
- shape_reps: integer (default 1)
- shape_size_mm: integer (default 500)
- avoid_obstacles: boolean
- approach_distance: "close" | "medium" | "far"
- extra_instructions: string or null
- estimated_complexity: "simple" | "medium" | "complex"

Output ONLY valid JSON. No markdown. No prose.
"""

# ── Stage 2 prompt ────────────────────────────────────────────────────────
STAGE2_SYSTEM = """
You are the motion planner for a 2-wheel differential drive robot.
Input: camera image (robot POV) + task context JSON.
Output: COMPLETE movement sequence for the ENTIRE journey in ONE response.

CRITICAL RULES:
1. Output ONLY a JSON array. No prose. No markdown.
2. ONE call = ENTIRE journey. Never plan one step at a time.
3. Minimum 3 steps for any navigation task.
4. Last step MUST be S (stop).
5. Never put S as first or only step. No consecutive S steps.

STEP FORMAT:
{"cmd":"F"|"B"|"L"|"R"|"S","spd":60-220,"dur":100-3000,"note":"reason","ir_check":bool,"checkpoint":bool}

RULES:
- spd: use speed_override from context if given, else 300
- dur: forward: distance_mm / 300 * 1000 = dur_ms  (at PWM 160) ; 90deg turn = 2068ms, 180deg = 4136ms  (at PWM 150)
- MINIMUM forward dur: 500ms (motor needs time to overcome inertia)
- MINIMUM PWM: 140 (below this motor stalls under robot weight)
- ir_check: TRUE on every F step
- checkpoint: TRUE only at first corner of shape loop 1, or when near navigation goal
- note: 3-5 words
- NEVER use spd below 140 — robot stalls at low PWM due to weight

SPATIAL REASONING (frame 640x480):
- x<213=left, x>426=right, else center
- Size >50% frame = close(300ms fwd), 20-50% = medium(800ms), <20% = far(1500ms+)
- Not visible: R,SPD:100,DUR:400 to search

SHAPES:
  Square (size S mm): fwd=S/170*1000ms, turn=600ms
    [F,R,F,R,F,R,F,R,S] checkpoint at step 2 of rep 1 only
  Circle (8 segs): F(short)+R(small) x8 per rep

NAVIGATE: align → forward segments → checkpoint near goal → slow approach → S
EXPLORE: F with ir_check:true, system replans on IR trigger automatically
"""

# ── App state ─────────────────────────────────────────────────────────────
app = Flask(__name__)
logging.basicConfig(level=logging.INFO, format="%(asctime)s  %(message)s")
log = logging.getLogger("vlmcar")

state = {
    "status":       "idle",
    "task":         "",
    "task_context": {},
    "steps":        [],
    "step_idx":     0,
    "log":          [],
    "api_calls":    {"stage1": 0, "stage2": 0},
    "ir_left":      False,
    "ir_right":     False,
    "esp32_ok":     False,
    "cam_ok":       False,
    "mode":         0,
}
lock         = threading.Lock()
stop_evt     = threading.Event()
last_ir_poll = 0

# ── Logging ───────────────────────────────────────────────────────────────
def log_event(msg):
    ts = time.strftime("%H:%M:%S")
    log.info(msg)
    with lock:
        state["log"].append(f"[{ts}] {msg}")
        if len(state["log"]) > 500:
            state["log"] = state["log"][-500:]

# ── ESP32 comms ───────────────────────────────────────────────────────────
def esp32_get(path):
    try:
        return requests.get(f"{ESP32}{path}", timeout=3).json()
    except Exception as e:
        log_event(f"ESP32 GET {path} fail: {e}")
        return {}

def esp32_post(path, data):
    try:
        return requests.post(f"{ESP32}{path}", json=data, timeout=5).json()
    except Exception as e:
        log_event(f"ESP32 POST {path} fail: {e}")
        return {"ok": False}

def set_mode(m):
    esp32_post("/mode", {"mode": m})
    with lock: state["mode"] = m

def emergency_stop():
    esp32_post("/cmd", {"cmd":"S","spd":0,"dur":0})
    log_event("STOP")

# ── Camera — IPWebcam HTTP ────────────────────────────────────────────────
def grab_frame():
    """
    Fetch single JPEG from IPWebcam /shot.jpg.
    Returns (base64_str, jpeg_bytes).
    No RTSP, no buffer, always fresh frame.
    """
    try:
        r = requests.get(f"{IPWEBCAM_URL}/shot.jpg", timeout=3)
        if r.status_code == 200:
            img = Image.open(io.BytesIO(r.content)).resize((640,480), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=75)
            jpg = buf.getvalue()
            with lock: state["cam_ok"] = True
            return base64.b64encode(jpg).decode(), jpg
    except Exception as e:
        log_event(f"Camera fail: {e}")
        with lock: state["cam_ok"] = False

    # Blank fallback
    img = Image.new("RGB", (640,480), (30,30,30))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    jpg = buf.getvalue()
    return base64.b64encode(jpg).decode(), jpg

# ── LLM calls ─────────────────────────────────────────────────────────────
def clean_json(raw):
    raw = re.sub(r"```json|```", "", raw).strip()
    # If truncated, try to salvage by closing the array
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        # Try adding closing brackets to fix truncation
        for suffix in ["]", "}]", "\"}]", "\"}}]"]:
            try:
                return json.loads(raw + suffix)
            except json.JSONDecodeError:
                continue
        # Total fail — return a safe stop
        log_event("JSON parse failed completely — returning safe stop")
        return [{"cmd":"S","spd":0,"dur":0,
                 "note":"parse error","ir_check":False,"checkpoint":False}]

def stage1_optimize(user_prompt):
    with lock:
        state["api_calls"]["stage1"] += 1
        n = state["api_calls"]["stage1"]
    log_event(f"[S1 #{n}] Optimizing prompt...")

    resp = client_flash.chat.completions.create(
        model="inclusionai/ling-2.6-flash:free",
        messages=[
            {"role": "system", "content": STAGE1_PROMPT},
            {"role": "user",   "content": f"USER PROMPT: {user_prompt}"}
        ],
        max_tokens=512,
        temperature=0.1,
    )
    ctx = clean_json(resp.choices[0].message.content.strip())
    ctx["robot"] = ROBOT
    log_event(f"[S1] {json.dumps(ctx)[:150]}")
    return ctx

def stage2_plan(img_bytes, task_ctx, replan_reason=""):
    """Vision model — full sequence planner. Called at start + IR + checkpoint only."""
    with lock:
        state["api_calls"]["stage2"] += 1
        n = state["api_calls"]["stage2"]
    log_event(f"[S2 #{n}] Planning full sequence...")

    prompt = (f"{STAGE2_SYSTEM}\n\nTASK CONTEXT:\n{json.dumps(task_ctx, indent=2)}")
    if replan_reason:
        prompt += f"\n\nREPLAN REASON: {replan_reason}"
    prompt += "\n\nOutput JSON array now."

    resp = client_er.models.generate_content(
        model="gemini-robotics-er-1.6-preview",
        contents=[
            types.Part.from_bytes(data=img_bytes, mime_type="image/jpeg"),
            prompt,
        ],
        config=types.GenerateContentConfig(temperature=0.1, max_output_tokens = 4096)
    )
    steps = clean_json(resp.text.strip())
    log_event(f"[S2] Raw: {resp.text[:150]}")

    # Enforce final stop
    if not steps or steps[-1].get("cmd") != "S":
        steps.append({"cmd":"S","spd":0,"dur":0,
                      "note":"auto-stop","ir_check":False,"checkpoint":False})

    # Strip intermediate stops
    steps = [s for i,s in enumerate(steps)
             if not (s.get("cmd")=="S" and i < len(steps)-1)]

    log_event(f"[S2] {len(steps)} steps ready")
    return steps

# --- ONLY SHOWING MODIFIED PARTS ---

# ── Step execution ────────────────────────────────────────────────────────
def send_step(step):
    cmd      = step.get("cmd","S")
    spd      = max(step.get("spd",160), 180)   # 🔥 force higher speed
    dur      = step.get("dur",500)
    ir_check = step.get("ir_check",False)

    # 🔁 FIX: swap left/right
    if cmd == "L":
        cmd = "R"
    elif cmd == "R":
        cmd = "L"

    if cmd == "S":
        emergency_stop()
        return True, False

    # 🔥 Smooth turning fix
    if cmd in ["L", "R"]:
        r = esp32_post("/vlm_cmd", {
            "cmd": cmd,
            "spd": max(spd, 190),   # stronger turning
            "dur": dur,
            "ir_check": ir_check,
            "smooth": True          # ⚠️ handle in ESP32
        })
    else:
        r = esp32_post("/vlm_cmd", {
            "cmd": cmd,
            "spd": max(spd, 180),
            "dur": dur,
            "ir_check": ir_check
        })

    ir_hit = r.get("ir_triggered", False)

    if ir_hit:
        with lock:
            state["ir_left"]  = r.get("irLeft",  False)
            state["ir_right"] = r.get("irRight", False)
        log_event(f"IR hit! L={state['ir_left']} R={state['ir_right']}")

    return r.get("ok", False), ir_hit

# ── Task runner ───────────────────────────────────────────────────────────
def task_runner(user_prompt):
    stop_evt.clear()
    with lock:
        state.update({"status":"running","task":user_prompt,
                      "steps":[],"step_idx":0,"task_context":{}})
    log_event(f"══ TASK: {user_prompt} ══")

    try:
        # Stage 1 — once, no image
        task_ctx = stage1_optimize(user_prompt)
        with lock: state["task_context"] = task_ctx

        # Stage 2 — full plan with image
        _, img_bytes = grab_frame()
        steps = stage2_plan(img_bytes, task_ctx)
        with lock: state["steps"] = steps

        i = 0
        while i < len(steps):
            if stop_evt.is_set():
                break

            step = steps[i]
            with lock: state["step_idx"] = i
            cmd  = step.get("cmd","S")
            dur  = step.get("dur",0)
            log_event(f"Step {i+1}/{len(steps)}: {cmd} "
                      f"spd={step.get('spd')} dur={dur}ms '{step.get('note','')}'")

            ok, ir_hit = send_step(step)

            if ir_hit:
                # Local backoff — no LLM
                emergency_stop()
                time.sleep(0.2)
                esp32_post("/vlm_cmd",{"cmd":"B","spd":120,"dur":400,"ir_check":False})
                time.sleep(0.5)
                emergency_stop()

                with lock:
                    state["status"] = "replanning"
                    il = state["ir_left"]
                    ir = state["ir_right"]

                _, img_bytes = grab_frame()
                reason = (f"IR obstacle at step {i+1}. "
                          f"L={il} R={ir}. Backed up. Replan remaining path.")
                new_steps = stage2_plan(img_bytes, task_ctx, replan_reason=reason)
                steps = steps[:i] + new_steps
                with lock: state.update({"steps":steps,"status":"running"})
                log_event(f"Replanned: {len(new_steps)} steps")
                continue

            # Wait for move duration
            if dur > 0 and cmd != "S":
                deadline = time.time() + dur/1000.0 + 0.1
                while time.time() < deadline:
                    if stop_evt.is_set(): break
                    time.sleep(0.04)

            # Checkpoint — grab image and replan remaining
            if step.get("checkpoint") and not stop_evt.is_set():
                with lock: state["status"] = "capturing"
                log_event(f"Checkpoint at step {i+1}")
                _, img_bytes = grab_frame()
                reason = (f"Checkpoint after step {i+1}/{len(steps)}. "
                          f"Assess position, replan remaining path.")
                new_steps = stage2_plan(img_bytes, task_ctx, replan_reason=reason)
                steps = steps[:i+1] + new_steps
                with lock: state.update({"steps":steps,"status":"running"})
                log_event(f"Checkpoint: {len(new_steps)} steps remaining")

            i += 1

        emergency_stop()
        with lock: state["status"] = "done"
        log_event("══ TASK COMPLETE ══")

    except Exception as e:
        import traceback
        log_event(f"ERROR: {e}")
        log_event(traceback.format_exc())
        emergency_stop()
        with lock: state["status"] = "error"

# ── Flask routes ──────────────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template("index.html")

@app.route("/api/state")
def api_state():
    global last_ir_poll
    if time.time() - last_ir_poll > 3:
        ir = esp32_get("/ir")
        last_ir_poll = time.time()
        with lock:
            state["ir_left"]  = ir.get("irLeft",  False)
            state["ir_right"] = ir.get("irRight", False)
            state["esp32_ok"] = bool(ir)
    with lock:
        s = dict(state)
    return jsonify(s)

@app.route("/api/run", methods=["POST"])
def api_run():
    with lock:
        if state["status"] in ("running","replanning","capturing"):
            return jsonify({"error":"already running"}), 400
    task = request.json.get("task","").strip()
    if not task:
        return jsonify({"error":"no task"}), 400
    set_mode(3)
    threading.Thread(target=task_runner, args=(task,), daemon=True).start()
    return jsonify({"ok":True})

@app.route("/api/stop", methods=["POST"])
def api_stop():
    stop_evt.set()
    emergency_stop()
    set_mode(0)
    with lock: state["status"] = "idle"
    return jsonify({"ok":True})

@app.route("/api/manual", methods=["POST"])
def api_manual():
    d = request.json
    esp32_post("/cmd",{"cmd":d.get("cmd","S"),"spd":d.get("spd",160),"dur":d.get("dur",0)})
    return jsonify({"ok":True})

@app.route("/api/set_mode", methods=["POST"])
def api_set_mode():
    set_mode(request.json.get("mode",0))
    return jsonify({"ok":True})

@app.route("/video_feed")
def video_feed():
    """
    Live MJPEG from IPWebcam.
    Fetches /shot.jpg per frame — no RTSP, no cv2 buffer lag.
    No-cache headers prevent browser from holding old frames.
    """
    def gen():
        while True:
            try:
                r = requests.get(f"{IPWEBCAM_URL}/shot.jpg", timeout=2)
                if r.status_code == 200:
                    jpg = r.content
                    with lock: state["cam_ok"] = True
                    yield (b"--frame\r\n"
                           b"Content-Type: image/jpeg\r\n\r\n"
                           + jpg + b"\r\n")
            except Exception:
                with lock: state["cam_ok"] = False
            time.sleep(0.08)  # ~12fps
    return Response(
        gen(),
        mimetype="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma":        "no-cache",
            "Expires":       "0",
        }
    )

# ── Boot ──────────────────────────────────────────────────────────────────
if __name__ == "__main__":
    log_event("VLM Car starting...")
    log_event(f"Camera : {IPWEBCAM_URL}/shot.jpg")
    log_event(f"ESP32  : {ESP32}")

    try:
        r = requests.get(f"{IPWEBCAM_URL}/shot.jpg", timeout=3)
        ok = r.status_code == 200
        with lock: state["cam_ok"] = ok
        log_event("Camera OK" if ok else "Camera FAIL — check IPWebcam app")
    except:
        log_event("Camera not reachable")

    r = esp32_get("/state")
    with lock: state["esp32_ok"] = bool(r)
    log_event(f"ESP32: {'OK' if r else 'not reachable'}")
    log_event(f"Dashboard: http://localhost:{FLASK_PORT}")
    app.run(host="0.0.0.0", port=FLASK_PORT, debug=False, use_reloader=False)
