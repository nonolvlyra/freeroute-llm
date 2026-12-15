"""Call FreeRoute with the standard library only (no openai package needed).

Start the router first:  GROQ_API_KEY=... python -m freeroute
Then:                    python examples/python_client.py
"""

import json
import urllib.request

BASE = "http://127.0.0.1:8787"


def chat(model: str, prompt: str) -> str:
    req = urllib.request.Request(
        f"{BASE}/v1/chat/completions",
        data=json.dumps(
            {"model": model, "messages": [{"role": "user", "content": prompt}]}
        ).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        print("served by:", resp.headers.get("X-FreeRoute-Provider"),
              resp.headers.get("X-FreeRoute-Model"))
        data = json.load(resp)
    return data["choices"][0]["message"]["content"]


if __name__ == "__main__":
    # Works with the official openai SDK too:
    #   OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="anything")
    print(chat("auto", "Say hi in one word."))
    print(chat("free:fast", "What is 2+2? Answer with just the number."))
