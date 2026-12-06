#!/usr/bin/env python3
"""Pure Python Real-Time Microphone Translation Client for Gemini 4 Live Translate
Does NOT use google-genai SDK.
Uses standard 'websockets' library, 'pyaudio', 'urllib.request', and 'json'.
"""

import argparse
import asyncio
import base64
import json
import os
import sys
import urllib.request
import pyaudio
import websockets

# Audio configuration
FORMAT = pyaudio.paInt16
CHANNELS = 1
SEND_SAMPLE_RATE = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE = 1024

GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
MODEL = "gemini-4-live-translate"
WS_URL = (
    "wss://generativelanguage.googleapis.com/ws/"
    f"google.ai.generativelanguage.v1beta.GenerativeService.BidiGenerateContent?key={GEMINI_API_KEY}"
)

pya = pyaudio.PyAudio()
audio_queue_mic = asyncio.Queue(maxsize=50)
audio_queue_output = asyncio.Queue()
audio_stream = None


def list_prebuilt_voices(api_key: str, language_code: str | None = None):
    """Lists preset voices from the extended voice library via REST without the SDK."""
    url = "https://generativelanguage.googleapis.com/v1beta/voices?type=prebuilt&pageSize=50"
    if language_code:
        url += f"&languageCode={language_code}"
    req = urllib.request.Request(url, headers={"x-goog-api-key": api_key})
    with urllib.request.urlopen(req) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    voices = data.get("voices") or []
    print(f"Found {len(voices)} preset voice(s) (showing up to 50):")
    for v in voices:
        details = ", ".join(filter(None, [v.get("languageCode"), v.get("gender"), v.get("accent")]))
        suffix = f" ({details})" if details else ""
        print(f"  - {v.get('id') or v.get('displayName')}{suffix}")


async def listen_mic():
    """Captures microphone audio, converts to base64 PCM, and queues it."""
    global audio_stream
    mic_info = pya.get_default_input_device_info()
    print(f"[Translate-Mic] Microphone: {mic_info['name']} ({SEND_SAMPLE_RATE}Hz)")

    audio_stream = await asyncio.to_thread(
        pya.open,
        format=FORMAT,
        channels=CHANNELS,
        rate=SEND_SAMPLE_RATE,
        input=True,
        input_device_index=mic_info["index"],
        frames_per_buffer=CHUNK_SIZE,
    )
    kwargs = {"exception_on_overflow": False} if __debug__ else {}
    while True:
        data = await asyncio.to_thread(audio_stream.read, CHUNK_SIZE, **kwargs)
        base64_pcm = base64.b64encode(data).decode("utf-8")
        await audio_queue_mic.put(base64_pcm)


async def send_to_gemini(ws):
    """Streams microphone audio chunks from queue to Gemini Live API WebSocket."""
    while True:
        b64_pcm = await audio_queue_mic.get()
        msg = {
            "realtimeInput": {
                "audio": {
                    "mimeType": f"audio/pcm;rate={SEND_SAMPLE_RATE}",
                    "data": b64_pcm,
                }
            }
        }
        await ws.send(json.dumps(msg))
        audio_queue_mic.task_done()


async def receive_from_gemini(ws):
    """Receives translated audio and transcripts continuously from WebSocket."""
    async for raw_msg in ws:
        msg = json.loads(raw_msg)
        server_content = msg.get("serverContent", {})
        if not server_content:
            continue

        # 1. Queue translated audio output parts
        model_turn = server_content.get("modelTurn", {})
        for part in model_turn.get("parts", []):
            inline_data = part.get("inlineData", {})
            if inline_data and "data" in inline_data:
                pcm_bytes = base64.b64decode(inline_data["data"])
                audio_queue_output.put_nowait(pcm_bytes)

        # 2. Print input (source) transcript
        input_t = server_content.get("inputTranscription")
        if input_t and input_t.get("text"):
            lang_code = input_t.get("languageCode") or input_t.get("language_code")
            lang = f" ({lang_code})" if lang_code else ""
            print(f"\n[Source{lang}] {input_t['text']}", flush=True)

        # 3. Print output (translated) transcript
        output_t = server_content.get("outputTranscription")
        if output_t and output_t.get("text"):
            lang_code = output_t.get("languageCode") or output_t.get("language_code")
            lang = f" ({lang_code})" if lang_code else ""
            print(f"[Translation{lang}] {output_t['text']}", flush=True)


async def play_audio():
    """Plays translated audio continuously from the output queue."""
    local_pya = pyaudio.PyAudio()
    stream = None
    try:
        stream = await asyncio.to_thread(
            local_pya.open,
            format=FORMAT,
            channels=CHANNELS,
            rate=RECEIVE_SAMPLE_RATE,
            output=True,
        )
        while True:
            bytestream = await audio_queue_output.get()
            await asyncio.to_thread(stream.write, bytestream)
            audio_queue_output.task_done()
    except asyncio.CancelledError:
        pass
    finally:
        if stream is not None:
            try:
                stream.stop_stream()
                stream.close()
            except Exception:
                pass
        local_pya.terminate()


async def run(
    target_lang: str,
    system_instruction: str | None = None,
    voice: str | None = None,
    echo_target_language: bool = True,
):
    if not GEMINI_API_KEY:
        print("Error: GEMINI_API_KEY environment variable is not set.")
        sys.exit(1)

    generation_config: dict = {
        "responseModalities": ["AUDIO"],
        "translationConfig": {
            "targetLanguageCode": target_lang,
            "echoTargetLanguage": echo_target_language,
        },
    }
    if voice:
        generation_config["speechConfig"] = {
            "voiceConfig": {
                "prebuiltVoiceConfig": {
                    "voiceName": voice,
                }
            }
        }

    setup_dict: dict = {
        "model": f"models/{MODEL}",
        "generationConfig": generation_config,
        "inputAudioTranscription": {},
        "outputAudioTranscription": {},
    }
    if system_instruction:
        setup_dict["systemInstruction"] = {
            "parts": [{"text": system_instruction}]
        }

    print(f"[Info] Connecting to Gemini Live (Pure WebSocket, {MODEL}, target={target_lang})...")
    try:
        async with websockets.connect(WS_URL) as ws:
            await ws.send(json.dumps({"setup": setup_dict}))

            raw_setup_resp = await ws.recv()
            setup_resp = json.loads(raw_setup_resp)
            if "setupComplete" in setup_resp:
                print("[Info] Connected! Start speaking (headphones recommended; Ctrl+C to quit).")
            else:
                print(f"[Warning] Setup response: {setup_resp}")

            async with asyncio.TaskGroup() as tg:
                tg.create_task(listen_mic())
                tg.create_task(send_to_gemini(ws))
                tg.create_task(receive_from_gemini(ws))
                tg.create_task(play_audio())
    except asyncio.CancelledError:
        pass
    finally:
        if audio_stream:
            try:
                audio_stream.stop_stream()
                audio_stream.close()
            except Exception:
                pass
        pya.terminate()
        print("\n[Info] Connection closed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Pure WebSocket real-time microphone translation CLI")
    parser.add_argument("--target", default="en", help="Target translation language code (default: en)")
    parser.add_argument("--system-instruction", default=None, help="Optional setup-time system instruction for glossaries or formality")
    parser.add_argument("--voice", default=None, help="Optional preset voice name from the extended voice library (omit for default instant voice replication)")
    parser.add_argument("--no-echo-target-language", action="store_true", help="Do not echo input speech that is already in the target language")
    parser.add_argument("--list-voices", action="store_true", help="List available prebuilt preset voices and exit")
    args = parser.parse_args()

    if args.list_voices:
        if not GEMINI_API_KEY:
            print("Error: GEMINI_API_KEY environment variable is not set.")
            sys.exit(1)
        list_prebuilt_voices(GEMINI_API_KEY)
        raise SystemExit(0)

    try:
        asyncio.run(
            run(
                target_lang=args.target,
                system_instruction=args.system_instruction,
                voice=args.voice,
                echo_target_language=not args.no_echo_target_language,
            )
        )
    except KeyboardInterrupt:
        print("\n[Info] Interrupted by user. Exiting...")
