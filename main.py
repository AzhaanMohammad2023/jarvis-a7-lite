import os
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from google import genai
from google.genai import types

app = FastAPI()

# Reads GEMINI_API_KEY automatically from Render environment variables
client = genai.Client()

SYSTEM_PROMPT = (
    "You are Jarvis, a calm, sharp, concise AI voice assistant. "
    "Reply in plain spoken English (no markdown, no emojis, no bullet lists). "
    "Keep every answer under 2 short sentences."
)

class AskRequest(BaseModel):
    message: str

@app.get("/health")
def health():
    return {"status": "ok"}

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
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>J.A.R.V.I.S.</title>
  <style>
    body {
      margin: 0; background: #050a14; color: #00e5ff;
      font-family: system-ui, sans-serif; display: flex;
      flex-direction: column; align-items: center; justify-content: center;
      height: 100vh; text-align: center; padding: 20px; box-sizing: border-box;
    }
    #ring {
      width: 190px; height: 190px; border-radius: 50%;
      border: 4px solid #00e5ff;
      box-shadow: 0 0 30px rgba(0, 229, 255, 0.4), inset 0 0 25px rgba(0, 229, 255, 0.25);
      display: flex; align-items: center; justify-content: center;
      font-size: 18px; letter-spacing: 3px; cursor: pointer;
      transition: transform 0.2s, box-shadow 0.2s;
      user-select: none; -webkit-tap-highlight-color: transparent;
    }
    #ring.listening {
      border-color: #ff4081; color: #ff4081;
      box-shadow: 0 0 45px rgba(255, 64, 129, 0.7);
      transform: scale(1.06);
    }
    #ring.thinking {
      border-color: #ffab00; color: #ffab00;
      box-shadow: 0 0 45px rgba(255, 171, 0, 0.6);
    }
    #status { margin-top: 28px; font-size: 15px; opacity: 0.85; min-height: 24px; }
    #reply { margin-top: 14px; font-size: 17px; max-width: 520px; color: #e0f7fa; line-height: 1.4; }
  </style>
</head>
<body>
  <div id="ring">TAP TO<br>SPEAK</div>
  <div id="status">System online. Tap the core.</div>
  <div id="reply"></div>

  <script>
    const ring = document.getElementById('ring');
    const statusEl = document.getElementById('status');
    const replyEl = document.getElementById('reply');

    const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
    if (!SpeechRec) {
      statusEl.textContent = 'Speech recognition not supported in this browser. Use Chrome.';
    }

    function speak(text) {
      window.speechSynthesis.cancel();
      const utter = new SpeechSynthesisUtterance(text);
      utter.rate = 1.02;
      utter.pitch = 0.95;
      utter.onstart = () => {
        ring.className = '';
        ring.innerHTML = 'SPEAKING';
      };
      utter.onend = () => {
        ring.innerHTML = 'TAP TO<br>SPEAK';
        statusEl.textContent = 'Ready.';
      };
      window.speechSynthesis.speak(utter);
    }

    async function sendToJarvis(transcript) {
      ring.className = 'thinking';
      ring.innerHTML = 'THINKING';
      statusEl.textContent = 'You: "' + transcript + '"';
      try {
        const res = await fetch('/ask', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ message: transcript })
        });
        const data = await res.json();
        const reply = data.reply || 'No response received.';
        replyEl.textContent = reply;
        speak(reply);
      } catch (err) {
        ring.className = '';
        ring.innerHTML = 'TAP TO<br>SPEAK';
        statusEl.textContent = 'Network error. Server may be waking up.';
      }
    }

    ring.addEventListener('click', () => {
      if (!SpeechRec) return;
      window.speechSynthesis.cancel();
      const rec = new SpeechRec();
      rec.lang = 'en-IN';
      rec.interimResults = false;
      rec.maxAlternatives = 1;

      rec.onstart = () => {
        ring.className = 'listening';
        ring.innerHTML = 'LISTENING';
        statusEl.textContent = 'Listening...';
      };
      rec.onresult = (e) => {
        const transcript = e.results[0][0].transcript;
        sendToJarvis(transcript);
      };
      rec.onerror = (e) => {
        ring.className = '';
        ring.innerHTML = 'TAP TO<br>SPEAK';
        statusEl.textContent = 'Mic error: ' + e.error;
      };
      rec.start();
    });
  </script>
</body>
</html>"""