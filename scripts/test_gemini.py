from common import load_secrets
import json, urllib.request

key = load_secrets().get("GEMINI_API_KEY", "")
print("Key ends with:", key[-4:] if key else "(empty)")
models = ["gemini-flash-latest", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-3.5-flash",
          "gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"]
body = json.dumps({"contents": [{"parts": [{"text": "Say OK"}]}]}).encode()
for m in models:
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent"
    req = urllib.request.Request(url, data=body, headers={"Content-Type": "application/json", "x-goog-api-key": key})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            json.load(r); print(f"WORKS   {m}")
    except urllib.error.HTTPError as e:
        print(f"FAILED  {m}  ({e.code})")
    except Exception as e:
        print(f"FAILED  {m}  ({e})")