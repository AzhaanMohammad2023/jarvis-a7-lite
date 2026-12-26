import os
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel
from google import genai
from google.genai import types

app = FastAPI()

client = genai.Client()

SYSTEM_PROMPT = (
    "You are Jarvis, a calm, sharp, concise AI voice assistant. "
    "Reply in plain spoken English (no markdown, no emojis, no bullet lists). "
    "Keep every answer under 2 short sentences."
)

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

@app.get("/health")
def health():
    return {"status": "ok"}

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

@app.post("/ask")
def ask_jarvis(req: AskRequest):
    user_text = req.message.strip()
    if not user_text:
        return {"reply": "I did not catch that, sir."}
    try:
        response = client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=user_text,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                max_output_tokens=120,
            ),
        )
        reply = (response.text or "").strip()
        return {"reply": reply or "Ready when you are."}
    except Exception as e:
        return {"reply": f"Connection issue: {str(e)[:80]}"}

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
      --cyan-dim: rgba(0, 229, 255, 0.16);
      --pink: #ff2e88;
      --amber: #ffab00;
      --green: #00ffa3;
      --text: #e2f8ff;
      --muted: #648296;
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    body {
      margin: 0;
      min-height: 100vh;
      background:
        radial-gradient(circle at 50% 42%, rgba(0, 229, 255, 0.10), transparent 55%),
        linear-gradient(rgba(0, 229, 255, 0.03) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 229, 255, 0.03) 1px, transparent 1px),
        var(--bg);
      background-size: 100% 100%, 36px 36px, 36px 36px, 100% 100%;
      color: var(--text);
      font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: space-between;
      padding: 18px 20px 22px;
      overflow: hidden;
    }
    header {
      width: 100%;
      max-width: 680px;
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
    .dot {
      width: 7px;
      height: 7px;
      border-radius: 50%;
      background: var(--muted);
    }
    .dot.active { background: var(--green); box-shadow: 0 0 8px var(--green); }
    .dot.listening { background: var(--pink); box-shadow: 0 0 8px var(--pink); }
    .dot.thinking { background: var(--amber); box-shadow: 0 0 8px var(--amber); }
    .dot.speaking { background: var(--cyan); box-shadow: 0 0 8px var(--cyan); }

    main {
      flex: 1;
      width: 100%;
      max-width: 680px;
      display: flex;
      flex-direction: column;
      align-items: center;
      justify-content: center;
      gap: 18px;
    }

    /* Arc Reactor Core */
    .core-wrap {
      position: relative;
      width: 220px;
      height: 220px;
      display: flex;
      align-items: center;
      justify-content: center;
      cursor: pointer;
      user-select: none;
    }
    .ring-outer, .ring-mid {
      position: absolute;
      border-radius: 50%;
      pointer-events: none;
    }
    .ring-outer {
      width: 220px;
      height: 220px;
      border: 2px dashed rgba(0, 229, 255, 0.35);
      animation: spin 18s linear infinite;
    }
    .ring-mid {
      width: 186px;
      height: 186px;
      border: 3px solid transparent;
      border-top-color: var(--cyan);
      border-bottom-color: var(--cyan);
      animation: spin-rev 7s linear infinite;
      opacity: 0.75;
    }
    .core {
      width: 146px;
      height: 146px;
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
    .core-label {
      font-size: 13px;
      font-weight: 600;
      letter-spacing: 3px;
      color: var(--cyan);
    }
    .core-sub {
      font-size: 10px;
      letter-spacing: 1.5px;
      color: var(--muted);
      margin-top: 5px;
    }

    /* State colors */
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

    /* Live transcript & equalizer */
    .eq {
      display: flex;
      gap: 5px;
      height: 22px;
      align-items: center;
      opacity: 0.25;
      transition: opacity 0.2s;
    }
    .eq.on { opacity: 1; }
    .eq span {
      width: 4px;
      height: 6px;
      border-radius: 3px;
      background: var(--cyan);
      animation: bar 0.9s ease-in-out infinite;
    }
    .eq.pink span { background: var(--pink); }
    .eq span:nth-child(2) { animation-delay: 0.15s; }
    .eq span:nth-child(3) { animation-delay: 0.3s; }
    .eq span:nth-child(4) { animation-delay: 0.45s; }
    .eq span:nth-child(5) { animation-delay: 0.6s; }
    @keyframes bar { 0%, 100% { height: 6px; } 50% { height: 22px; } }

    #live-text {
      min-height: 22px;
      font-size: 14px;
      color: var(--cyan);
      letter-spacing: 0.4px;
      text-align: center;
      opacity: 0.9;
    }

    /* Conversation feed */
    #log {
      width: 100%;
      max-width: 600px;
      height: 120px;
      overflow-y: auto;
      background: rgba(6, 16, 30, 0.72);
      border: 1px solid rgba(0, 229, 255, 0.16);
      border-radius: 14px;
      padding: 12px 14px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      font-size: 14px;
      line-height: 1.4;
    }
    .msg-user { color: #8cb7cc; text-align: right; }
    .msg-ai { color: #e9fbff; text-align: left; }

    footer {
      width: 100%;
      max-width: 600px;
      display: flex;
      justify-content: center;
      gap: 12px;
      padding-top: 12px;
    }
    button {
      background: rgba(0, 229, 255, 0.08);
      color: var(--cyan);
      border: 1px solid rgba(0, 229, 255, 0.32);
      border-radius: 999px;
      padding: 10px 20px;
      font-size: 12px;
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
    <div>J.A.R.V.I.S. // MK-II</div>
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

    <div id="log">
      <div class="msg-ai">System ready. Tap the core to begin continuous listening.</div>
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
const jarvisAudio = new Audio();
jarvisAudio.preload = 'none';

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
    const coreWrap = document.getElementById('core-wrap');
    const coreLabel = document.getElementById('core-label');
    const coreSub = document.getElementById('core-sub');
    const dot = document.getElementById('dot');
    const badge = document.getElementById('status-badge');
    const eq = document.getElementById('eq');
    const liveText = document.getElementById('live-text');
    const logEl = document.getElementById('log');
    const toggleAutoBtn = document.getElementById('toggle-auto');
    const clearBtn = document.getElementById('clear-log');

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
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
      logEl.scrollTop = logEl.scrollHeight;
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

    function startListening() {
      if (!SpeechRec || !sessionActive || isSpeaking || isThinking) return;
      stopListening();

      rec = new SpeechRec();
      rec.lang = 'en-IN';
      rec.continuous = false;       // More reliable auto-restart loop on Android Chrome
      rec.interimResults = true;
      rec.maxAlternatives = 1;

      let finalText = '';

      rec.onstart = () => {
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

    function speak(text) {
      isSpeaking = true;
      stopListening();
      window.speechSynthesis.cancel();

      const utter = new SpeechSynthesisUtterance(text);
      if (selectedVoice) utter.voice = selectedVoice;
      utter.lang = selectedVoice ? selectedVoice.lang : 'en-IN';
      utter.rate = 1.0;
      utter.pitch = 0.94;

      utter.onstart = () => setUI('speaking', 'SPEAKING', 'VOICE OUTPUT', text);
      utter.onend = () => {
        isSpeaking = false;
        if (sessionActive && autoMode) {
          setUI('listening', 'LISTENING', 'SPEAK NOW', 'Listening...');
          scheduleListen(250);
        } else {
          setUI('', 'READY', 'TAP TO SPEAK', 'Ready.');
        }
      };
      utter.onerror = () => {
        isSpeaking = false;
        scheduleListen(500);
      };

      window.speechSynthesis.speak(utter);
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
          body: JSON.stringify({ message: transcript })
        });
        const data = await res.json();
        const reply = (data.reply || 'No response received.').trim();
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
      // Unlock speechSynthesis on first user gesture
      window.speechSynthesis.cancel();

      if (sessionActive) {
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
      logEl.innerHTML = '<div class="msg-ai">Log cleared.</div>';
    });
  </script>
</body>
</html>"""
import io
import edge_tts
from fastapi import Query
from fastapi.responses import StreamingResponse

DEFAULT_VOICE = "en-GB-RyanNeural"

@app.get("/tts")
async def tts(
    text: str = Query(..., min_length=1, max_length=600),
    voice: str = Query(DEFAULT_VOICE),
    rate: str = Query("+0%"),
    pitch: str = Query("+0Hz"),
):
    communicate = edge_tts.Communicate(text=text.strip(), voice=voice, rate=rate, pitch=pitch)
    buf = io.BytesIO()
    async for chunk in communicate.stream():
        if chunk["type"] == "audio":
            buf.write(chunk["data"])
    buf.seek(0)
    return StreamingResponse(buf, media_type="audio/mpeg")