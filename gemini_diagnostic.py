
import os
from pathlib import Path
from dotenv import load_dotenv
from google import genai
from google.genai import types

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

api_key = os.getenv("GEMINI_API_KEY")
model = os.getenv("GEMINI_MODEL")

print("Gemini Diagnostic")
print("-----------------")
print("API key configured:", bool(api_key))
print("Model:", model)

if not api_key or not model:
    print("ERROR: Missing API key or model.")
    raise SystemExit(1)

try:
    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=60000)
    )

    print("\nSending test request...")

    response = client.models.generate_content(
        model=model,
        contents="Reply with exactly: GEMINI CONNECTION SUCCESS"
    )

    print("\nSUCCESS!")
    print("Response:", response.text)

except Exception as error:
    print("\nGEMINI TEST FAILED")
    print("Error type:", type(error).__name__)
    print("Error details:", str(error))
