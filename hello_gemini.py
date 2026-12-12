"""Smoke test: send one short prompt to Gemini and print the reply.

Run: python hello_gemini.py
"""

import sys

from google import genai
from google.genai import types

from config import MODEL, get_api_key


def main() -> int:
    api_key = get_api_key()
    if not api_key:
        print("GEMINI_API_KEY not found. Copy .env.example to .env and add your key.")
        return 1

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=MODEL,
        contents="In one sentence, what is room rent capping in Indian health insurance?",
        config=types.GenerateContentConfig(temperature=0),
    )
    print(f"Model: {MODEL}")
    print("Reply:", response.text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
