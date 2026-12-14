from __future__ import annotations
import json, os, random, re, secrets, threading, time, unicodedata, sys
from collections import Counter
from pathlib import Path
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit, join_room as socket_join_room

ROOT = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
app = Flask(__name__)
app.config["SECRET_KEY"] = os.environ.get("DRAWGUESS_SECRET", secrets.token_hex(32))
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading",
                    ping_interval=20, ping_timeout=60, max_http_buffer_size=2_000_000)

WORDS = json.loads((ROOT / "words.json").read_text(encoding="utf-8"))
rooms: dict[str, dict] = {}
lock = threading.RLock()
MAX_PLAYERS = 12
MAX_NAME = 18
MAX_CHAT = 70
DEFAULTS = {"round_time": 90, "rounds": 8, "hint": True, "allow_spectators": True}

def clean_name(value):
    value = re.sub(r"[\x00-\x1f<>]", "", str(value or "")).strip()
    return value[:MAX_NAME]

def norm(value):
    value = unicodedata.normalize("NFKC", str(value or "")).replace("ي", "ی").replace("ك", "ک")
    return re.sub(r"[\sـ‌\u200c\W_]+", "", value).lower()

def make_code():
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        if code not in rooms:
            return code

def new_room(host_sid, host_name):
    code = make_code()
    rooms[code] = {
        "host": host_sid, "players": {host_sid: {"name": host_name, "score": 0, "joined": time.time()}},
        "state": "lobby", "round": 0, "max_rounds": DEFAULTS["rounds"], "round_time_setting": DEFAULTS["round_time"],
        "hint_enabled": DEFAULTS["hint"], "allow_spectators": DEFAULTS["allow_spectators"],
        "drawer": None, "word": None, "round_active": False, "deadline": 0, "next_deadline": 0,
        "countdown_deadline": 0, "used_words": [], "strokes": [], "chat": [], "skip_used": False,
        "created": time.time(), "last_activity": time.time(), "empty_since": None
    }
    return code

def add_chat(r, name, message, kind="message"):
    r["chat"].append({"id": secrets.token_hex(5), "name": name, "text": str(message)[:180], "kind": kind})
    r["chat"] = r["chat"][-MAX_CHAT:]

def remaining(r):
    if r["round_active"]:
        return max(0, int(r["deadline"] - time.time() + .999))
    if r["state"] == "lobby" and r["countdown_deadline"]:
        return max(0, int(r["countdown_deadline"] - time.time() + .999))
    if r["next_deadline"]:
        return max(0, int(r["next_deadline"] - time.time() + .999))
    return 0

def public_state(code, sid):
    r = rooms[code]
    is_drawer = sid == r["drawer"]
    player_list = [{"name": p["name"], "score": p["score"], "is_drawer": s == r["drawer"],
                    "is_host": s == r["host"], "is_me": s == sid}
                   for s, p in r["players"].items()]
    hint = ""
    if r["word"] and not is_drawer and r["hint_enabled"]:
        elapsed = r["round_time_setting"] - remaining(r)
        revealed = min(len(r["word"]), max(0, int(elapsed // 25)))
        hint = " ".join(ch if ch == " " or i < revealed else "＿" for i, ch in enumerate(r["word"]))
    return {
        "room": code, "state": r["state"], "players": player_list, "player_count": len(r["players"]),
        "round": r["round"], "max_rounds": r["max_rounds"], "remaining": remaining(r),
        "round_active": r["round_active"], "is_drawer": is_drawer, "is_host": sid == r["host"],
        "your_word": r["word"] if is_drawer else None, "hint": hint,
        "skip_used": r["skip_used"], "chat": r["chat"][-40:], "strokes": r["strokes"],
        "settings": {"round_time": r["round_time_setting"], "rounds": r["max_rounds"],
                     "hint": r["hint_enabled"], "allow_spectators": r["allow_spectators"]},
        "winner": r.get("winner"), "countdown": remaining(r) if r["state"] == "lobby" else 0
    }

def broadcast(code):
    r = rooms.get(code)
    if not r: return
    r["last_broadcast"] = time.time()
    for sid in list(r["players"]):
        socketio.emit("state", public_state(code, sid), to=sid)

def start_round(code):
    r = rooms.get(code)
    if not r or len(r["players"]) < 2: return
    if r["round"] >= r["max_rounds"]:
        finish_game(code); return
    ids = list(r["players"])
    if r["drawer"] in ids:
        drawer = ids[(ids.index(r["drawer"]) + 1) % len(ids)]
    else:
        drawer = ids[0]
    available = [w for w in WORDS if w not in r["used_words"]]
    if not available:
        r["used_words"] = []; available = WORDS[:]
    r["word"] = random.choice(available); r["used_words"].append(r["word"])
    r["drawer"] = drawer; r["round"] += 1; r["state"] = "playing"
    r["round_active"] = True; r["deadline"] = time.time() + r["round_time_setting"]
    r["next_deadline"] = 0; r["strokes"] = []; r["skip_used"] = False
    add_chat(r, "", f"دور {r['round']} شروع شد؛ نوبت نقاشی: {r['players'][drawer]['name']}", "system")
    socketio.emit("board_clear", {}, room=code)
    broadcast(code)

def end_round(code, winner=None):
    r = rooms.get(code)
    if not r or not r["round_active"]: return
    word = r["word"]; r["round_active"] = False; r["word"] = None
    r["next_deadline"] = time.time() + 4
    r["winner"] = winner
    if winner:
        add_chat(r, "", f"🎉 {winner} کلمه «{word}» را حدس زد!", "correct")
    else:
        add_chat(r, "", f"⏰ زمان تمام شد؛ کلمه «{word}» بود.", "correct")
    broadcast(code)

def finish_game(code):
    r = rooms.get(code)
    if not r: return
    r["state"] = "finished"; r["round_active"] = False; r["next_deadline"] = 0
    r["word"] = None
    add_chat(r, "", "🏆 بازی به پایان رسید!", "correct")
    broadcast(code)

def tick():
    while True:
        time.sleep(.25)
        now = time.time()
        with lock:
            for code, r in list(rooms.items()):
                if not r["players"] and r.get("empty_since") and now - r["empty_since"] > 180:
                    del rooms[code]
                    continue
                if r["state"] == "lobby" and len(r["players"]) >= 2:
                    if not r["countdown_deadline"]: r["countdown_deadline"] = now + 8
                    if now >= r["countdown_deadline"]: start_round(code)
                    elif now - r.get("last_broadcast", 0) >= 1: broadcast(code)
                elif r["state"] == "lobby" and len(r["players"]) < 2:
                    r["countdown_deadline"] = 0
                elif r["round_active"] and now >= r["deadline"]:
                    end_round(code)
                elif r["round_active"] and now - r.get("last_broadcast", 0) >= 1:
                    broadcast(code)
                elif r["state"] == "playing" and not r["round_active"] and r["next_deadline"] and now >= r["next_deadline"]:
                    r["next_deadline"] = 0
                    if r["round"] >= r["max_rounds"]: finish_game(code)
                    elif len(r["players"]) >= 2: start_round(code)
                    else:
                        r["state"] = "lobby"; r["round"] = 0; broadcast(code)

@app.route("/")
def index():
    return render_template("index.html")

@app.route("/room/<code>")
def room_page(code):
    return render_template("room.html", room_id=code.upper())

@app.route("/health")
def health():
    return jsonify({"ok": True, "name": "DrawGuess Pro", "version": "2.0.0"})

@socketio.on("create_room")
def on_create(data):
    name = clean_name(data.get("name"))
    if not name: return emit("notice", {"text": "نام معتبر وارد کن."})
    with lock:
        code = new_room(request.sid, name)
        socket_join_room(code)
        add_chat(rooms[code], "", f"{name} اتاق را ساخت.", "system")
        emit("created", {"room": code})
        emit("state", public_state(code, request.sid))
    print(f"[ROOM] created {code}", flush=True)

@socketio.on("join")
def on_join(data):
    code = str(data.get("room", "")).upper().strip()
    name = clean_name(data.get("name"))
    if not re.fullmatch(r"[A-HJ-NP-Z2-9]{6}", code) or not name:
        return emit("join_error", {"text": "کد اتاق یا نام نامعتبر است."})
    with lock:
        r = rooms.get(code)
        if not r: return emit("join_error", {"text": "اتاق پیدا نشد؛ کد را بررسی کن."})
        if request.sid not in r["players"] and len(r["players"]) >= MAX_PLAYERS:
            return emit("join_error", {"text": "ظرفیت اتاق تکمیل است."})
        if r["state"] == "finished":
            return emit("join_error", {"text": "این بازی تمام شده است."})
        # Prevent duplicate display names while keeping reconnects simple.
        for sid, p in list(r["players"].items()):
            if p["name"].casefold() == name.casefold() and sid != request.sid:
                return emit("join_error", {"text": "این نام در اتاق استفاده شده است."})
        socket_join_room(code)
        r["players"][request.sid] = {"name": name, "score": 0, "joined": time.time()}
        if r["host"] is None:
            r["host"] = request.sid
        r["empty_since"] = None
        r["last_activity"] = time.time()
        add_chat(r, "", f"{name} وارد اتاق شد.", "system")
        emit("joined", {"room": code})
        broadcast(code)

@socketio.on("start_game")
def on_start(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["host"]: return
        if len(r["players"]) < 2:
            return emit("notice", {"text": "برای شروع حداقل دو بازیکن لازم است."})
        if r["state"] not in ("lobby", "finished"): return
        r["round"] = 0; r["used_words"] = []; r["winner"] = None
        for p in r["players"].values(): p["score"] = 0
        r["state"] = "playing"; start_round(code)

@socketio.on("settings")
def on_settings(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["host"] or r["state"] != "lobby": return
        try:
            r["round_time_setting"] = max(45, min(150, int(data.get("round_time", 90))))
            r["max_rounds"] = max(3, min(15, int(data.get("rounds", 8))))
            r["hint_enabled"] = bool(data.get("hint", True))
        except (ValueError, TypeError): return
        broadcast(code)

@socketio.on("draw")
def on_draw(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or not r["round_active"] or request.sid != r["drawer"]: return
        try:
            stroke = {
                "x1": max(0,min(1,float(data["x1"]))), "y1": max(0,min(1,float(data["y1"]))),
                "x2": max(0,min(1,float(data["x2"]))), "y2": max(0,min(1,float(data["y2"]))),
                "color": str(data.get("color","#172033"))[:20],
                "size": max(1,min(40,int(data.get("size",4)))),
                "tool": "eraser" if data.get("tool") == "eraser" else "pen"
            }
        except (KeyError, ValueError, TypeError): return
        r["strokes"].append(stroke)
        if len(r["strokes"]) > 6000: r["strokes"] = r["strokes"][-6000:]
        socketio.emit("draw_data", stroke, room=code, include_self=False)

@socketio.on("undo")
def on_undo(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["drawer"] or not r["round_active"]: return
        if r["strokes"]: r["strokes"].pop()
        socketio.emit("board_sync", {"strokes": r["strokes"]}, room=code)

@socketio.on("clear_board")
def on_clear(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["drawer"] or not r["round_active"]: return
        r["strokes"] = []
        socketio.emit("board_clear", {}, room=code)

@socketio.on("skip_word")
def on_skip(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["drawer"] or not r["round_active"] or r["skip_used"]: return
        r["skip_used"] = True
        available = [w for w in WORDS if w not in r["used_words"]]
        if not available: r["used_words"] = []; available = WORDS[:]
        r["word"] = random.choice(available); r["used_words"].append(r["word"])
        add_chat(r, "", "نقاش کلمه را عوض کرد.", "system")
        broadcast(code)

@socketio.on("guess")
def on_guess(data):
    code = str(data.get("room", "")).upper()
    guess = str(data.get("text", "")).strip()[:100]
    with lock:
        r = rooms.get(code)
        if not r or not r["round_active"] or request.sid == r["drawer"] or request.sid not in r["players"] or not guess: return
        name = r["players"][request.sid]["name"]
        if norm(guess) == norm(r["word"]):
            seconds_left = remaining(r)
            points = max(5, min(15, 5 + seconds_left // 10))
            r["players"][request.sid]["score"] += points
            if r["drawer"] in r["players"]: r["players"][r["drawer"]]["score"] += 5
            end_round(code, name)
        else:
            target, attempt = norm(r["word"]), norm(guess)
            sim = 0
            if target and attempt:
                ca, cb = Counter(target), Counter(attempt)
                sim = sum((ca & cb).values()) / max(len(target), len(attempt))
            kind = "close" if sim >= .55 else "message"
            add_chat(r, name, guess, kind)
            broadcast(code)

@socketio.on("chat")
def on_chat(data):
    code = str(data.get("room", "")).upper(); message = str(data.get("text", "")).strip()[:180]
    with lock:
        r = rooms.get(code)
        if not r or request.sid not in r["players"] or not message: return
        if norm(message) == norm(r["word"]) and r["round_active"] and request.sid != r["drawer"]:
            return
        add_chat(r, r["players"][request.sid]["name"], message, "message")
        broadcast(code)

@socketio.on("play_again")
def on_play_again(data):
    code = str(data.get("room", "")).upper()
    with lock:
        r = rooms.get(code)
        if not r or request.sid != r["host"] or r["state"] != "finished": return
        r["state"] = "lobby"; r["round"] = 0; r["round_active"] = False
        r["drawer"] = None; r["word"] = None; r["used_words"] = []; r["strokes"] = []
        r["countdown_deadline"] = 0; r["winner"] = None
        for p in r["players"].values(): p["score"] = 0
        broadcast(code)

@socketio.on("disconnect")
def on_disconnect():
    sid = request.sid
    with lock:
        for code, r in list(rooms.items()):
            if sid in r["players"]:
                name = r["players"].pop(sid)["name"]
                if not r["players"]:
                    r["empty_since"] = time.time()
                add_chat(r, "", f"{name} از اتاق خارج شد.", "system")
                if r["host"] == sid and r["players"]:
                    r["host"] = next(iter(r["players"]))
                    add_chat(r, "", f"مدیریت اتاق به {r['players'][r['host']]['name']} منتقل شد.", "system")
                if r["drawer"] == sid and r["round_active"]:
                    end_round(code)
                if not r["players"]:
                    # Keep a newly-created room briefly while the creator navigates
                    # from the landing page into the room page.
                    r["host"] = None
                    r["state"] = "lobby"; r["round"] = 0; r["round_active"] = False
                    r["drawer"] = None; r["word"] = None; r["next_deadline"] = 0
                    r["countdown_deadline"] = 0; r["strokes"] = []
                else:
                    if len(r["players"]) < 2 and r["state"] == "playing":
                        r["state"] = "lobby"; r["round_active"] = False; r["round"] = 0
                        r["drawer"] = None; r["word"] = None; r["countdown_deadline"] = 0
                        for p in r["players"].values(): p["score"] = 0
                    broadcast(code)
                break

threading.Thread(target=tick, daemon=True).start()

if __name__ == "__main__":
    print("DrawGuess Pro — http://0.0.0.0:5000")
    socketio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)
