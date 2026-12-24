
from converter.gemini_client import ask_gemini

print("Testing Gemini connection...")

try:
    response = ask_gemini(
        "Explain what Python is in two simple sentences."
    )

    print("\nGemini Response:")
    print(response)

    print("\nGemini connection successful!")

except Exception as error:
    print("\nGemini connection failed:")
    print(error)
