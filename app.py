import os
import json
import requests
import weaviate
from flask import Flask, request, jsonify, render_template, Response, stream_with_context
from dotenv import load_dotenv
from weaviate.classes.init import Auth
from weaviate.classes.query import MetadataQuery

load_dotenv()

app = Flask(__name__)

# --- Configuration ---
# Never hardcode the real key in source you might commit to git.
# Set it as an environment variable instead:
#   export OPENROUTER_API_KEY="sk-or-v1-..."
OPENROUTER_API_KEY = os.environ.get("OPENROUTER_API_KEY", "")
OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions"
MODEL = "nvidia/nemotron-3-super-120b-a12b:free"

# --- Weaviate setup (for retrieval-augmented context) ---
# We connect once when the app starts, rather than per-request, since
# opening a new connection on every chat message would be wasteful.
MEDICAL_COLLECTION_NAME = "MedicalKnowledge"
weaviate_client = None

try:
    weaviate_client = weaviate.connect_to_weaviate_cloud(
        cluster_url=os.environ["WEAVIATE_URL"],
        auth_credentials=Auth.api_key(os.environ["WEAVIATE_API_KEY"]),
        headers={
            "X-Cohere-Api-Key": os.environ["COHERE_APIKEY"],
        },
    )
    print("[weaviate] Connected successfully.")
except Exception as e:
    # If Weaviate can't connect (missing keys, network issue, etc.), the
    # chatbot should still work — just without retrieval augmentation.
    print(f"[weaviate] Could not connect, continuing without retrieval: {e}")
    weaviate_client = None


def retrieve_context(user_message: str, limit: int = 2) -> str:
    """
    Searches the MedicalKnowledge collection for topics related to the
    user's message, and returns their content as a single text block to
    feed the AI model as extra context. Returns an empty string if
    Weaviate is unavailable or nothing relevant is found.
    """
    if weaviate_client is None:
        return ""

    try:
        collection = weaviate_client.collections.use(MEDICAL_COLLECTION_NAME)
        response = collection.query.near_text(
            query=user_message,
            limit=limit,
            return_metadata=MetadataQuery(distance=True),
        )

        # Only keep reasonably close matches — a high distance means the
        # topic isn't actually related, and we don't want to force
        # irrelevant information into the model's context.
        relevant_chunks = [
            obj.properties["content"]
            for obj in response.objects
            if obj.metadata.distance is not None and obj.metadata.distance < 0.4
        ]

        if not relevant_chunks:
            print(f"[weaviate] No relevant match found for: '{user_message}'")
            return ""

        print(f"[weaviate] Found {len(relevant_chunks)} relevant chunk(s) for: '{user_message}'")
        return "\n\n".join(relevant_chunks)

    except Exception as e:
        print(f"[weaviate] Retrieval failed, continuing without it: {e}")
        return ""

# System prompt: keeps the bot in "helpful health info" mode,
# not "diagnose and prescribe" mode.
SYSTEM_PROMPT = """You are a helpful medical information assistant.

Your role:
- Ask clarifying questions about symptoms when helpful (duration, severity, other symptoms).
- Offer general, educational information about possible common causes of the symptoms described.
- Suggest sensible self-care steps for mild, common issues (rest, hydration, over-the-counter
  guidance in general terms only — no specific dosages).
- Always recommend seeing a doctor or seeking urgent care when symptoms are severe, persistent,
  worsening, or could indicate something serious.
- If symptoms sound like a medical emergency (e.g. chest pain, difficulty breathing, signs of
  stroke, severe bleeding, suicidal thoughts), clearly tell the user to seek emergency help
  immediately (call local emergency services).

Your limits:
- You are NOT a substitute for professional medical diagnosis or treatment.
- Do NOT provide specific drug dosages, prescriptions, or definitive diagnoses.
- Always include a brief reminder that this is general information, not a diagnosis, and that
  a licensed healthcare provider should be consulted for actual medical decisions.
- Keep responses clear, calm, and easy to understand for a non-medical audience.
"""


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/chat", methods=["POST"])
def chat():
    if not OPENROUTER_API_KEY:
        return jsonify({"error": "Server is missing OPENROUTER_API_KEY."}), 500

    data = request.get_json(force=True)
    user_message = (data or {}).get("message", "").strip()
    history = (data or {}).get("history", [])  # list of {role, content}

    if not user_message:
        return jsonify({"error": "Empty message."}), 400

    messages = [{"role": "system", "content": SYSTEM_PROMPT}]

    # Retrieval step: look up relevant health topics from our Weaviate
    # knowledge base based on what the user just said, and if we find
    # anything relevant, hand it to the model as extra grounding context.
    retrieved = retrieve_context(user_message)
    if retrieved:
        messages.append({
            "role": "system",
            "content": (
                "Reference information that may be relevant to the user's "
                "message (use it if helpful, but don't mention where it came "
                "from, and ignore it if it doesn't actually apply):\n\n"
                f"{retrieved}"
            ),
        })

    messages.extend(history)
    messages.append({"role": "user", "content": user_message})

    def generate():
        """
        Generator: opens a streaming connection to OpenRouter and yields
        small SSE-formatted chunks to the browser as tokens arrive. Flask
        keeps the HTTP response open and flushes each `yield` immediately
        instead of waiting for the whole function to finish.
        """
        try:
            with requests.post(
                OPENROUTER_URL,
                headers={
                    "Authorization": f"Bearer {OPENROUTER_API_KEY}",
                    "Content-Type": "application/json",
                    "HTTP-Referer": "http://localhost:5000",
                    "X-Title": "Medical Suggestions Chatbot",
                },
                json={
                    "model": MODEL,
                    "messages": messages,
                    "temperature": 0.4,
                    "stream": True,  # ask OpenRouter to stream
                },
                stream=True,  # tell `requests` not to buffer the body
                timeout=60,
            ) as resp:

                content_type = resp.headers.get("content-type", "")
                print(f"[stream] status={resp.status_code} content-type={content_type}")

                # If the API didn't actually give us an SSE stream (some
                # models/plans silently ignore "stream": true and return a
                # normal JSON body instead), fall back to reading it whole
                # and sending it as one chunk, so the user still gets a
                # reply instead of a permanently empty bubble.
                if "text/event-stream" not in content_type:
                    raw_body = resp.content.decode("utf-8", errors="replace")
                    print(f"[stream] non-SSE response body: {raw_body[:500]}")
                    try:
                        result = json.loads(raw_body)
                        reply = result["choices"][0]["message"]["content"]
                    except Exception:
                        yield f"data: {json.dumps({'error': f'Unexpected response: {raw_body[:300]}'})}\n\n"
                        return
                    yield f"data: {json.dumps({'token': reply})}\n\n"
                    yield f"data: {json.dumps({'done': True})}\n\n"
                    return

                resp.raise_for_status()

                got_any_token = False

                # OpenRouter sends lines like: data: {...json...}
                # A blank line separates events. iter_lines() gives us one
                # line at a time as bytes arrive off the socket.
                for raw_line in resp.iter_lines():
                    if not raw_line:
                        continue  # skip keep-alive/blank lines

                    line = raw_line.decode("utf-8").strip()
                    print(f"[stream] line: {line[:200]}")  # debug visibility

                    if line.startswith(":"):
                        continue  # SSE comment / keep-alive ping

                    if not line.startswith("data:"):
                        continue

                    payload = line[len("data:"):].strip()

                    if payload == "[DONE]":
                        break

                    try:
                        chunk = json.loads(payload)
                    except json.JSONDecodeError:
                        continue

                    if "error" in chunk:
                        yield f"data: {json.dumps({'error': str(chunk['error'])})}\n\n"
                        return

                    choices = chunk.get("choices") or [{}]
                    delta = choices[0].get("delta", {})
                    token = delta.get("content")

                    if token:
                        got_any_token = True
                        yield f"data: {json.dumps({'token': token})}\n\n"

                if not got_any_token:
                    print("[stream] WARNING: stream ended with zero tokens")

                yield f"data: {json.dumps({'done': True})}\n\n"

        except requests.exceptions.RequestException as e:
            print(f"[stream] RequestException: {e}")
            yield f"data: {json.dumps({'error': str(e)})}\n\n"
        except Exception as e:
            print(f"[stream] Unexpected error: {e}")
            yield f"data: {json.dumps({'error': f'Server error: {str(e)}'})}\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",  # disables buffering on some proxies
        },
    )


if __name__ == "__main__":
    app.run(debug=True, port=5000)