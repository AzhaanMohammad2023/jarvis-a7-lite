import io
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Optional
from zoneinfo import ZoneInfo

import edge_tts
import httpx
from fastapi import FastAPI, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from google import genai
from google.genai import types
from pydantic import BaseModel

app = FastAPI()

# Reads GEMINI_API_KEY automatically from Render environment variables
client = genai.Client()

DEFAULT_VOICE = "en-GB-RyanNeural"
DEFAULT_CITY = "Lucknow"
DEFAULT_LAT = 26.8467
DEFAULT_LON = 80.9462

SYSTEM_PROMPT = (
    "You are Jarvis, a calm, sharp, concise AI voice assistant. "
    "Reply in plain spoken English (no markdown, no emojis, no bullet lists). "
    "Keep every answer under 2 short sentences."
)

WEATHER_KEYWORDS = (
    "weather", "temperature", "temp", "rain", "fog", "forecast",
    "humidity", "cold", "hot", "outside", "warm", "chilly", "degree", "degrees"
)

SESSION_HISTORY: dict[str, deque[tuple[str, str]]] = defaultdict(lambda: deque(maxlen=12))
WEATHER_CACHE: dict[str, object] = {"ts": 0.0, "summary": "", "ok": False, "status_code": None}

ICON_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512">
  <rect width="512" height="512" fill="#030712"/>
  <circle cx="256" cy="256" r="170" fill="none" stroke="#00e5ff" stroke-width="24"/>
  <circle cx="256" cy="256" r="110" fill="none" stroke="#00e5ff" stroke-width="10" stroke-dasharray="40 20" opacity="0.7"/>
  <circle cx="256" cy="256" r="46" fill="#00e5ff"/>
</svg>"""

SW_JS = """self.addEventListener('install', (e) => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(clients.claim()));
self.addEventListener('fetch', (e) => e.respondWith(fetch(e.request)));"""


class AskRequest(BaseModel):
    message: str
    session_id: Optional[str] = "default"


def get_ist_datetime() -> str:
    now_ist = datetime.now(ZoneInfo("Asia/Kolkata"))
    return now_ist.strftime("%A, %d %B %Y, %I:%M %p IST")


def get_weather_summary_with_status(
    city: str = DEFAULT_CITY, lat: float = DEFAULT_LAT, lon: float = DEFAULT_LON
) -> tuple[str, bool, Optional[int]]:
    now = time.monotonic()
    if WEATHER_CACHE["ok"] and (now - float(WEATHER_CACHE["ts"])) < 600:
        return str(WEATHER_CACHE["summary"]), True, 200

    url = "https://api.open-meteo.com/v1/forecast"
    params = {
        "latitude": lat,
        "longitude": lon,
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "timezone": "Asia/Kolkata",
    }
    try:
        with httpx.Client(timeout=8.0) as http:
            res = http.get(url, params=params)
            res.raise_for_status()
            cur = res.json().get("current", {})
        summary = (
            f"{city} weather: {cur.get('temperature_2m')}C "
            f"(feels like {cur.get('apparent_temperature')}C), "
            f"humidity {cur.get('relative_humidity_2m')}%, "
            f"wind {cur.get('wind_speed_10m')} km/h."
        )
        WEATHER_CACHE.update({"ts": now, "summary": summary, "ok": True, "status_code": 200})
        return summary, True, 200
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        body = exc.response.text[:160]
        print(f"[weather-error] HTTP {code}: {body}")
        WEATHER_CACHE["status_code"] = code
        return f"{city} live weather fetch failed (HTTP {code}).", False, code
    except Exception as exc:
        print(f"[weather-error] {exc}")
        return f"{city} live weather fetch failed ({type(exc).__name__}).", False, None


def extract_sources(response) -> list[str]:
    domains: list[str] = []
    try:
        candidates = getattr(response, "candidates", None) or []
        for cand in candidates:
            gm = getattr(cand, "grounding_metadata", None)
            chunks = getattr(gm, "grounding_chunks", None) or []
            for ch in chunks:
                web = getattr(ch, "web", None)
                title = getattr(web, "title", None) or getattr(web, "uri", None)
                if title and title not in domains:
                    domains.append(title)
    except Exception:
        pass
    return domains[:3]


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/weather")
def weather_debug():
    summary, ok, status_code = get_weather_summary_with_status()
    return {"ok": ok, "status_code": status_code, "summary": summary}


@app.get("/manifest.json")
def manifest():
    return JSONResponse(
        content={
            "name": "J.A.R.V.I.S.",
            "short_name": "Jarvis",
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#030712",
            "theme_color": "#030712",
            "icons": [
                {
                    "src": "/icon.svg",
                    "sizes": "192x192 512x512",
                    "type": "image/svg+xml",
                    "purpose": "any maskable",
                }
            ],
        },
        media_type="application/manifest+json",
    )


@app.get("/icon.svg")
def icon():
    return Response(content=ICON_SVG, media_type="image/svg+xml")


@app.get("/sw.js")
def service_worker():
    return Response(content=SW_JS, media_type="application/javascript")


@app.get("/tts")
async def tts(
    text: str = Query(..., min_length=1, max_length=600),
    voice: str = Query(DEFAULT_VOICE),
    rate: str = Query("+0%"),
    pitch: str = Query("+0Hz"),
):
    communicate = edge_tts.Communicate(
        text=text.strip(), voice=voice, rate=rate, pitch=pitch
    )
    buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    buf.seek(0)
    return StreamingResponse(buf, media_type="audio/mpeg")


@app.post("/ask")
def ask_jarvis(req: AskRequest):
    user_text = req.message.strip()
    if not user_text:
        return {"reply": "I did not catch that, sir.", "sources": []}

    sid = (req.session_id or "default").strip() or "default"
    history = SESSION_HISTORY[sid]

    context_lines = [f"Current date and time: {get_ist_datetime()}."]
    if any(word in user_text.lower() for word in WEATHER_KEYWORDS):
        w_summary, w_ok, _ = get_weather_summary_with_status()
        if w_ok:
            context_lines.append(f"Use this exact reading: {w_summary}")
        else:
            context_lines.append(w_summary)

    dynamic_prompt = f"{SYSTEM_PROMPT} " + " ".join(context_lines)

    contents = []
    for role, text in history:
        contents.append(types.Content(role=role, parts=[types.Part.from_text(text=text)]))
    contents.append(types.Content(role="user", parts=[types.Part.from_text(text=user_text)]))

    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=dynamic_prompt,
                max_output_tokens=160,
            ),
        )
        reply = (response.text or "").strip() or "Ready when you are."
        history.append(("user", user_text))
        history.append(("model", reply))
        return {"reply": reply, "sources": extract_sources(response)}
    except Exception as exc:
        return {"reply": f"Connection issue: {str(exc)[:90]}", "sources": []}


@app.get("/", response_class=HTMLResponse)
def hud():
    return """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0, maximum-scale=1.0, user-scalable=no" />
  <meta name="theme-color" content="#030712" />
  <link rel="manifest" href="/manifest.json" />
  <link rel="icon" type="image/svg+xml" href="/icon.svg" />
  <title>J.A.R.V.I.S.</title>
  <style>
    :root {
      --bg: #030712;
      --cyan: #00e5ff;
      --pink: #ff2e88;
      --amber: #ffab00;
      --green: #00ffa3;
      --text: #e2f8ff;
      --muted: #648296;
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    html, body {
      width: 100vw;
      height: 100dvh;
      margin: 0;
      overflow: hidden;
      overscroll-behavior: none;
    }
    body {
      background:
        radial-gradient(circle at 50% 42%, rgba(0, 229, 255, 0.10), transparent 55%),
        linear-gradient(rgba(0, 229, 255, 0.03) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 229, 255, 0.03) 1px, transparent 1px),
        var(--bg);
      background-size: 100% 100%, 36px 36px, 36px 36px, 100% 100%;
      color: var(--text);
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      display: grid;
      grid-template-rows: auto minmax(0, 1fr) auto;
      gap: 10px;
      padding: 14px 20px 18px;
    }
    header {
      width: 100%;
      max-width: 720px;
      margin: 0 auto;
      display: flex;
      justify-content: space-between;
      align-items: center;
      font-size: 12px;
      letter-spacing: 2.5px;
      color: var(--cyan);
      text-transform: uppercase;
    }
    .pill {
      display: inline-flex;
      align-items: center;
      gap: 7px;
      padding: 5px 11px;
      border-radius: 999px;
      border: 1px solid rgba(0, 229, 255, 0.25);
      background: rgba(0, 229, 255, 0.06);
      font-size: 11px;
    }
    .dot { width: 7px; height: 7px; border-radius: 50%; background: var(--muted); }
    .dot.active { background: var(--green); box-shadow: 0 0 8px var(--green); }
    .dot.listening { background: var(--pink); box-shadow: 0 0 8px var(--pink); }
    .dot.thinking { background: var(--amber); box-shadow: 0 0 8px var(--amber); }
    .dot.speaking { background: var(--cyan); box-shadow: 0 0 8px var(--cyan); }

    main {
      min-height: 0;
      width: 100%;
      max-width: 720px;
      margin: 0 auto;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 12px;
      overflow: hidden;
    }
    .core-wrap {
      position: relative;
      width: 210px;
      height: 210px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      user-select: none;
    }
    .ring-outer, .ring-mid { position: absolute; border-radius: 50%; pointer-events: none; }
    .ring-outer {
      width: 210px; height: 210px;
      border: 2px dashed rgba(0, 229, 255, 0.35);
      animation: spin 18s linear infinite;
    }
    .ring-mid {
      width: 176px; height: 176px;
      border: 3px solid transparent;
      border-top-color: var(--cyan);
      border-bottom-color: var(--cyan);
      animation: spin-rev 7s linear infinite;
      opacity: 0.75;
    }
    .core {
      width: 140px; height: 140px;
      border-radius: 50%;
      border: 3px solid var(--cyan);
      background: radial-gradient(circle, rgba(0, 229, 255, 0.22), rgba(3, 7, 18, 0.92));
      box-shadow: 0 0 32px rgba(0, 229, 255, 0.35), inset 0 0 22px rgba(0, 229, 255, 0.25);
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      text-align: center;
      transition: all 0.22s ease;
    }
    .core-label { font-size: 13px; font-weight: 600; letter-spacing: 3px; color: var(--cyan); }
    .core-sub { font-size: 10px; letter-spacing: 1.5px; color: var(--muted); margin-top: 5px; }

    .state-listening .ring-mid { border-top-color: var(--pink); border-bottom-color: var(--pink); animation-duration: 2.2s; }
    .state-listening .ring-outer { border-color: rgba(255, 46, 136, 0.4); }
    .state-listening .core {
      border-color: var(--pink);
      box-shadow: 0 0 42px rgba(255, 46, 136, 0.55), inset 0 0 26px rgba(255, 46, 136, 0.3);
      transform: scale(1.05);
    }
    .state-listening .core-label { color: var(--pink); }

    .state-thinking .ring-mid { border-top-color: var(--amber); border-bottom-color: var(--amber); animation-duration: 1.1s; }
    .state-thinking .core {
      border-color: var(--amber);
      box-shadow: 0 0 42px rgba(255, 171, 0, 0.5), inset 0 0 24px rgba(255, 171, 0, 0.28);
    }
    .state-thinking .core-label { color: var(--amber); }

    .state-speaking .core {
      animation: pulse 1s ease-in-out infinite alternate;
      box-shadow: 0 0 52px rgba(0, 229, 255, 0.7), inset 0 0 30px rgba(0, 229, 255, 0.4);
    }

    @keyframes spin { from { transform: rotate(0deg); } to { transform: rotate(360deg); } }
    @keyframes spin-rev { from { transform: rotate(360deg); } to { transform: rotate(0deg); } }
    @keyframes pulse { from { transform: scale(1); } to { transform: scale(1.08); } }

    .eq { display: flex; gap: 5px; height: 20px; align-items: center; opacity: 0.25; transition: opacity 0.2s; }
    .eq.on { opacity: 1; }
    .eq span { width: 4px; height: 6px; border-radius: 3px; background: var(--cyan); animation: bar 0.9s ease-in-out infinite; }
    .eq.pink span { background: var(--pink); }
    .eq span:nth-child(2) { animation-delay: 0.15s; }
    .eq span:nth-child(3) { animation-delay: 0.3s; }
    .eq span:nth-child(4) { animation-delay: 0.45s; }
    .eq span:nth-child(5) { animation-delay: 0.6s; }
    @keyframes bar { 0%, 100% { height: 6px; } 50% { height: 20px; } }

    #live-text {
      min-height: 22px;
      font-size: 14px;
      color: var(--cyan);
      letter-spacing: 0.4px;
      text-align: center;
      opacity: 0.92;
      max-width: 600px;
    }
    #sources {
      min-height: 16px;
      font-size: 11px;
      color: var(--muted);
      text-align: center;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
      max-width: 600px;
    }
    #log {
      width: 100%;
      max-width: 600px;
      min-height: 0;
      max-height: 106px;
      overflow: hidden;
      background: rgba(6, 16, 30, 0.72);
      border: 1px solid rgba(0, 229, 255, 0.16);
      border-radius: 14px;
      padding: 10px 14px;
      display: flex;
      flex-direction: column;
      justify-content: flex-end;
      gap: 6px;
      font-size: 13.5px;
      line-height: 1.35;
    }
    .msg-user { color: #8cb7cc; text-align: right; }
    .msg-ai { color: #e9fbff; text-align: left; }

    footer {
      width: 100%;
      max-width: 600px;
      margin: 0 auto;
      display: flex;
      justify-content: center;
      gap: 12px;
    }
    button {
      background: rgba(0, 229, 255, 0.08);
      color: var(--cyan);
      border: 1px solid rgba(0, 229, 255, 0.32);
      border-radius: 999px;
      padding: 9px 18px;
      font-size: 11.5px;
      letter-spacing: 1.5px;
      text-transform: uppercase;
      cursor: pointer;
    }
    button.active {
      background: rgba(0, 255, 163, 0.14);
      color: var(--green);
      border-color: rgba(0, 255, 163, 0.45);
    }
  </style>
</head>
<body>
  <header>
    <div>J.A.R.V.I.S. // MK-IV</div>
    <div class="pill"><span class="dot" id="dot"></span><span id="status-badge">STANDBY</span></div>
  </header>

  <main>
    <div class="core-wrap" id="core-wrap">
      <div class="ring-outer"></div>
      <div class="ring-mid"></div>
      <div class="core">
        <div class="core-label" id="core-label">START</div>
        <div class="core-sub" id="core-sub">TAP ONCE</div>
      </div>
    </div>

    <div class="eq" id="eq">
      <span></span><span></span><span></span><span></span><span></span>
    </div>

    <div id="live-text">Tap the core once to enable hands-free mode.</div>
    <div id="sources"></div>

    <div id="log">
      <div class="msg-ai">Jarvis: Systems online. Neural voice armed.</div>
    </div>
  </main>

  <footer>
    <button id="toggle-auto" class="active">AUTO: ON</button>
    <button id="clear-log">CLEAR</button>
  </footer>

  <script>
    if ('serviceWorker' in navigator) {
      navigator.serviceWorker.register('/sw.js', { scope: '/' });
    }

    const coreWrap = document.getElementById('core-wrap');
    const coreLabel = document.getElementById('core-label');
    const coreSub = document.getElementById('core-sub');
    const dot = document.getElementById('dot');
    const badge = document.getElementById('status-badge');
    const eq = document.getElementById('eq');
    const liveText = document.getElementById('live-text');
    const sourcesEl = document.getElementById('sources');
    const logEl = document.getElementById('log');
    const toggleAutoBtn = document.getElementById('toggle-auto');
    const clearBtn = document.getElementById('clear-log');

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    const jarvisAudio = new Audio();
    jarvisAudio.preload = 'none';

    let rec = null;
    let autoMode = true;
    let sessionActive = false;
    let isSpeaking = false;
    let isThinking = false;
    let restartTimer = null;
    let selectedVoice = null;

    function loadVoices() {
      const voices = window.speechSynthesis.getVoices();
      if (!voices.length) return;
      selectedVoice =
        voices.find(v => v.lang === 'en-IN' && /male|ravi|prabhat|english/i.test(v.name)) ||
        voices.find(v => v.lang === 'en-GB' && /male|daniel|george/i.test(v.name)) ||
        voices.find(v => v.lang.startsWith('en-')) ||
        voices[0];
    }
    loadVoices();
    if ('onvoiceschanged' in window.speechSynthesis) {
      window.speechSynthesis.onvoiceschanged = loadVoices;
    }

    function playChime(freq = 880, duration = 0.08) {
      try {
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        const ctx = new AudioCtx();
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.type = 'sine';
        osc.frequency.value = freq;
        gain.gain.setValueAtTime(0.05, ctx.currentTime);
        gain.gain.exponentialRampToValueAtTime(0.0001, ctx.currentTime + duration);
        osc.connect(gain);
        gain.connect(ctx.destination);
        osc.start();
        osc.stop(ctx.currentTime + duration);
        osc.onended = () => ctx.close();
      } catch (_) {}
    }

    function setUI(mode, label, sub, text) {
      coreWrap.className = 'core-wrap' + (mode ? ' state-' + mode : '');
      dot.className = 'dot' + (mode ? ' ' + mode : (sessionActive ? ' active' : ''));
      badge.textContent = label;
      coreLabel.textContent = label;
      coreSub.textContent = sub;
      if (text !== undefined) liveText.textContent = text;
      eq.className = 'eq' + (mode === 'listening' ? ' on pink' : mode === 'speaking' ? ' on' : '');
    }

    function addMsg(text, who) {
      const div = document.createElement('div');
      div.className = who === 'user' ? 'msg-user' : 'msg-ai';
      div.textContent = (who === 'user' ? 'You: ' : 'Jarvis: ') + text;
      logEl.appendChild(div);
      while (logEl.children.length > 3) {
        logEl.removeChild(logEl.firstChild);
      }
    }

    function stopListening() {
      clearTimeout(restartTimer);
      if (rec) {
        try { rec.onend = null; rec.abort(); } catch (e) {}
        rec = null;
      }
    }

    function scheduleListen(delay = 350) {
      clearTimeout(restartTimer);
      if (!sessionActive || !autoMode || isSpeaking || isThinking) return;
      restartTimer = setTimeout(startListening, delay);
    }

    function fallbackSpeak(text, onStart, onDone) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      if (selectedVoice) utter.voice = selectedVoice;
      utter.lang = selectedVoice ? selectedVoice.lang : 'en-IN';
      utter.rate = 1.0;
      utter.pitch = 0.94;
      utter.onstart = onStart;
      utter.onend = onDone;
      utter.onerror = onDone;
      window.speechSynthesis.speak(utter);
    }

    async function speak(text) {
      isSpeaking = true;
      stopListening();
      window.speechSynthesis.cancel();
      jarvisAudio.pause();

      const onStart = () => setUI('speaking', 'SPEAKING', 'VOICE OUTPUT', text);
      const onDone = () => {
        jarvisAudio.onplay = null;
        jarvisAudio.onended = null;
        jarvisAudio.onerror = null;
        isSpeaking = false;
        if (sessionActive && autoMode) {
          setUI('listening', 'LISTENING', 'SPEAK NOW', 'Listening...');
          scheduleListen(250);
        } else {
          setUI('', 'READY', 'TAP TO SPEAK', 'Ready.');
        }
      };

      jarvisAudio.onplay = onStart;
      jarvisAudio.onended = onDone;
      jarvisAudio.onerror = () => fallbackSpeak(text, onStart, onDone);
      jarvisAudio.src = `/tts?text=${encodeURIComponent(text)}&voice=${encodeURIComponent('en-GB-RyanNeural')}`;

      try {
        await jarvisAudio.play();
      } catch (_) {
        fallbackSpeak(text, onStart, onDone);
      }
    }

    function startListening() {
      if (!SpeechRec || !sessionActive || isSpeaking || isThinking) return;
      stopListening();

      rec = new SpeechRec();
      rec.lang = 'en-IN';
      rec.continuous = false;
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      let finalText = '';

      rec.onstart = () => {
        playChime(880, 0.07);
        setUI('listening', 'LISTENING', 'SPEAK NOW', 'Listening...');
      };

      rec.onresult = (e) => {
        let interim = '';
        for (let i = e.resultIndex; i < e.results.length; i++) {
          const t = e.results[i][0].transcript;
          if (e.results[i].isFinal) finalText += t;
          else interim += t;
        }
        liveText.textContent = finalText || interim || 'Listening...';
      };

      rec.onerror = (e) => {
        if (e.error === 'no-speech' || e.error === 'aborted') {
          scheduleListen(400);
        } else if (e.error === 'not-allowed') {
          sessionActive = false;
          setUI('', 'MIC BLOCKED', 'ALLOW PERMISSION', 'Please allow microphone access in Chrome.');
        } else {
          setUI('', 'RETRYING', e.error.toUpperCase(), 'Audio error: ' + e.error);
          scheduleListen(900);
        }
      };

      rec.onend = () => {
        const spoken = finalText.trim();
        if (spoken && sessionActive && !isThinking && !isSpeaking) {
          sendToJarvis(spoken);
        } else {
          scheduleListen(350);
        }
      };

      try {
        rec.start();
      } catch (e) {
        scheduleListen(600);
      }
    }

    async function sendToJarvis(transcript) {
      isThinking = true;
      stopListening();
      addMsg(transcript, 'user');
      setUI('thinking', 'THINKING', 'PROCESSING', '"' + transcript + '"');

      try {
        const res = await fetch('/ask', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: transcript, session_id: 'tab-a7-lite' })
        });
        const data = await res.json();
        const reply = (data.reply || 'No response received.').trim();
        const srcs = Array.isArray(data.sources) ? data.sources : [];
        sourcesEl.textContent = srcs.length ? 'Sources: ' + srcs.join(' · ') : '';
        isThinking = false;
        addMsg(reply, 'ai');
        speak(reply);
      } catch (err) {
        isThinking = false;
        const msg = 'Network error. Server may be waking up.';
        addMsg(msg, 'ai');
        speak(msg);
      }
    }

    coreWrap.addEventListener('click', () => {
      if (!SpeechRec) {
        setUI('', 'UNSUPPORTED', 'USE CHROME', 'Open this app in Google Chrome.');
        return;
      }
      window.speechSynthesis.cancel();
      jarvisAudio.pause();

      if (sessionActive) {
        playChime(520, 0.09);
        sessionActive = false;
        isSpeaking = false;
        isThinking = false;
        stopListening();
        setUI('', 'PAUSED', 'TAP TO START', 'Hands-free paused. Tap core to resume.');
      } else {
        sessionActive = true;
        startListening();
      }
    });

    toggleAutoBtn.addEventListener('click', () => {
      autoMode = !autoMode;
      toggleAutoBtn.textContent = autoMode ? 'AUTO: ON' : 'AUTO: OFF';
      toggleAutoBtn.className = autoMode ? 'active' : '';
      if (autoMode && sessionActive && !isSpeaking && !isThinking) {
        scheduleListen(200);
      }
    });

    clearBtn.addEventListener('click', () => {
      sourcesEl.textContent = '';
      logEl.innerHTML = '<div class="msg-ai">Jarvis: Log cleared.</div>';
    });
  </script>
</body>
</html>"""