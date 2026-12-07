"""Small Gemini helper: send a prompt, get JSON back. Set JOBAGENT_MOCK=1 to run offline with canned answers."""
import json
import os
import time
import urllib.error
import urllib.request

from common import load_secrets

MODEL = os.environ.get("JOBAGENT_MODEL", "gemini-2.5-flash")
REVIEW_MODEL = os.environ.get("JOBAGENT_REVIEW_MODEL", "gemini-3.5-flash")  # different model = independent check


def ask_json(prompt, mock_answer=None, temperature=0.2, model=None):
    if os.environ.get("JOBAGENT_MOCK") == "1":
        return mock_answer or {}
    key = load_secrets().get("GEMINI_API_KEY", "")
    if not key:
        raise RuntimeError("Missing GEMINI_API_KEY in config/secrets.env")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model or MODEL}:generateContent"
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}],
                       "generationConfig": {"responseMimeType": "application/json", "temperature": temperature}}).encode()
    for attempt in range(4):
        req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                text = json.load(r)["candidates"][0]["content"]["parts"][0]["text"]
            return json.loads(text)
        except urllib.error.HTTPError as e:
            if e.code in (429, 500, 503) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            raise RuntimeError(f"Gemini HTTP {e.code}: {e.read()[:200]!r}")
    raise RuntimeError("Gemini: retries exhausted")
