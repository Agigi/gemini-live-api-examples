import argparse
import asyncio
from google import genai
from google.genai import types
import pyaudio

# --- Audio config ---
FORMAT = pyaudio.paInt16
CHANNELS = 1
SEND_SAMPLE_RATE = 16000
RECEIVE_SAMPLE_RATE = 24000
CHUNK_SIZE = 1024

MODEL = "gemini-4-live-translate"

pya = pyaudio.PyAudio()
audio_queue_mic = asyncio.Queue(maxsize=50)
audio_queue_output = asyncio.Queue()
audio_stream = None


def list_prebuilt_voices(client: genai.Client, language_code: str | None = None):
    """Lists preset voices from the extended voice library (filtered to prebuilt)."""
    kwargs = {"type_": ["prebuilt"], "page_size": 50}
    if language_code:
        kwargs["language_code"] = [language_code]
    response = client.voices.list(**kwargs)
    voices = response.voices or []
    print(f"Found {len(voices)} preset voice(s) (showing up to 50):")
    for v in voices:
        details = ", ".join(filter(None, [v.language_code, v.gender, v.accent]))
        suffix = f" ({details})" if details else ""
        print(f"  - {v.id or v.display_name}{suffix}")


async def listen_audio():
    """Captures microphone audio and puts raw PCM bytes into the mic queue."""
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
        await audio_queue_mic.put(data)


async def send_realtime(session):
    """Streams microphone audio from the mic queue to the Gemini Live Translate session."""
    while True:
        chunk = await audio_queue_mic.get()
        await session.send_realtime_input(
            audio=types.Blob(
                data=chunk,
                mime_type=f"audio/pcm;rate={SEND_SAMPLE_RATE}",
            )
        )
        audio_queue_mic.task_done()


async def receive_responses(session):
    """Receives translated audio and transcripts continuously from Gemini."""
    while True:
        async for response in session.receive():
            server_content = response.server_content
            if not server_content:
                continue

            if server_content.model_turn:
                for part in server_content.model_turn.parts:
                    if part.inline_data and isinstance(part.inline_data.data, bytes):
                        audio_queue_output.put_nowait(part.inline_data.data)

            if server_content.input_transcription and server_content.input_transcription.text:
                lang = (
                    f" ({server_content.input_transcription.language_code})"
                    if server_content.input_transcription.language_code
                    else ""
                )
                print(f"\n[Source{lang}] {server_content.input_transcription.text}", flush=True)

            if server_content.output_transcription and server_content.output_transcription.text:
                lang = (
                    f" ({server_content.output_transcription.language_code})"
                    if server_content.output_transcription.language_code
                    else ""
                )
                print(f"[Translation{lang}] {server_content.output_transcription.text}", flush=True)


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
    client = genai.Client(http_options={"api_version": "v1beta"})

    config_kwargs = {
        "response_modalities": [types.Modality.AUDIO],
        "translation_config": types.TranslationConfig(
            echo_target_language=echo_target_language,
            target_language_code=target_lang,
        ),
        "input_audio_transcription": types.AudioTranscriptionConfig(),
        "output_audio_transcription": types.AudioTranscriptionConfig(),
    }
    if system_instruction:
        config_kwargs["system_instruction"] = types.Content(
            parts=[types.Part(text=system_instruction)]
        )
    if voice:
        config_kwargs["speech_config"] = types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=voice)
            )
        )

    config = types.LiveConnectConfig(**config_kwargs)
    print(f"[Info] Connecting to Gemini Live ({MODEL}, target={target_lang})...")

    try:
        async with client.aio.live.connect(model=MODEL, config=config) as session:
            print("[Info] Connected! Start speaking (headphones recommended; Ctrl+C to quit).")
            async with asyncio.TaskGroup() as tg:
                tg.create_task(listen_audio())
                tg.create_task(send_realtime(session))
                tg.create_task(receive_responses(session))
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
    parser = argparse.ArgumentParser(description="Real-time microphone translation CLI using Gemini 4 Live Translate")
    parser.add_argument("--target", default="en", help="Target translation language code (default: en)")
    parser.add_argument("--system-instruction", default=None, help="Optional setup-time system instruction for glossaries or formality")
    parser.add_argument("--voice", default=None, help="Optional preset voice name from the extended voice library (omit for default instant voice replication)")
    parser.add_argument("--no-echo-target-language", action="store_true", help="Do not echo input speech that is already in the target language")
    parser.add_argument("--list-voices", action="store_true", help="List available prebuilt preset voices and exit")
    args = parser.parse_args()

    if args.list_voices:
        client = genai.Client(http_options={"api_version": "v1beta"})
        list_prebuilt_voices(client)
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
