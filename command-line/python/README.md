# Gemini Live API – Command Line (Python)

Minimal command-line applications that stream microphone audio to **Gemini 4 Live** (`gemini-4-live`) and play back responses in real time using Python.

> **Note:** Use headphones. These scripts use system default audio input and output, which often won't include echo cancellation. To prevent the model from interrupting itself, use headphones.

## Prerequisites

- Python 3.11+
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- A Gemini API key ([get one here](https://aistudio.google.com/apikey))
- PortAudio (`brew install portaudio` on macOS)

## Setup

```bash
# Create a virtual environment and activate it
uv venv
source .venv/bin/activate

# Install dependencies (google-genai >= 3.2.0 required; uses api_version="v1beta" for Live API)
uv pip install "google-genai>=3.2.0" pyaudio websockets
```

## Running the Examples

Set your Gemini API Key first:

```bash
export GEMINI_API_KEY="your-api-key"
```

### 1. Voice Chat Assistant (GenAI SDK) (`main.py`)

Uses the official `google-genai` SDK to handle connection and live session management:

```bash
python main.py
```

### 2. Pure WebSocket Voice Chat Assistant (`main-no-genai.py`)

Communicates directly with the Gemini Live API over WebSocket using standard `websockets` + `json` + `base64` without requiring the `google-genai` SDK:

```bash
python main-no-genai.py
```

You should see **"Connected to Gemini Live API!"** — speak into your microphone and Gemini will respond with audio in real time. Press `Ctrl+C` to quit.

## Typeless AI Voice Dictation (`typeless.py` & `typeless-no-genai.py`)

AI-powered voice dictation and text polishing tools inspired by Typeless. Unlike general AI assistants, these scripts do not engage in conversation or answer questions—they strictly transcribe spoken speech into clean, formatted, and punctuated Traditional Chinese text with filler words removed.

### 1. GenAI SDK Version (`typeless.py`)

```bash
python typeless.py
```

### 2. Pure WebSocket Version (`typeless-no-genai.py`)

```bash
python typeless-no-genai.py
```

### Command Line Flags & Options

Both `typeless.py` and `typeless-no-genai.py` support the following options:

- `--no-raw-asr`: Hide the real-time gray ASR preview (`[Listening...]`) and only show the final polished transcription result (`[Typeless Result]`).
- `--use-function-call`: Enable Function Calling mechanism, forcing Gemini to return the structured transcript via a `submit_transcript(text=...)` function call.
- `--vocab-file`: Path to custom vocabulary text file (default: `special_vocabulary.txt`). Terms listed in this file (one per line) will be injected into the prompt to ensure accurate spelling of specialized terms and proper nouns.

### Example Usage Commands

```bash
# Default mode (shows real-time ASR preview and loads special_vocabulary.txt)
python typeless-no-genai.py

# Hide raw real-time ASR preview and only output final polished text
python typeless-no-genai.py --no-raw-asr

# Enable Function Calling structured transcript output
python typeless-no-genai.py --use-function-call

# Use a custom vocabulary file
python typeless-no-genai.py --vocab-file my_custom_terms.txt
```

## Real-time Audio Stream Translation (`translate.py`)

A CLI script to translate any remote audio stream URL in real-time using **Gemini 4 Live Translate** (`gemini-4-live-translate`).

### Run Translation Script

```bash
python translate.py --target es
```

- `--url`: The audio stream URL you want to translate (defaults to a sample WAV audio file: `https://storage.googleapis.com/generativeai-downloads/gemini-cookbook/audio/gemini-live-translate-sample.wav`).
- `--target`: The target translation language code (e.g., `es` for Spanish, `fr` for French, `pl` for Polish). Defaults to `es`.
- `--original-volume`: Volume level for playing the original speaker's audio in the background (float from `0.0` to `1.0`, defaults to `0.08` or 8% volume). Set to `0.0` to disable background playback.
- `--system-instruction`: Optional setup-time system instruction for glossaries, terminology, or formality guidance.
- `--voice`: Optional preset voice name from the extended voice library (2,000+ preset voices). Omit to use the default **instant voice replication**, which mirrors each speaker's tone, pacing, and pitch. Custom voices created via the Voices API (`voice_...` / `voicekey_...`) are not supported on `gemini-4-live-translate`.
- `--no-echo-target-language`: Optional flag to disable echoing input speech that is already in the target language (`echo_target_language=False`).
- `--list-voices`: List available preset voices (`client.voices.list(type_=["prebuilt"])`) and exit.

The script will stream the audio, play the original speaker softly in the background, print both the source and translated transcripts with their language codes (e.g., `[Source (en)]` / `[Translation (es)]`), and play the translated audio stream in real-time.

## Real-time Microphone Translation (`translate-mic.py` & `translate-mic-no-genai.py`)

Simultaneous speech-to-speech translation directly from your microphone using **Gemini 4 Live Translate** (`gemini-4-live-translate`), without requiring `ffmpeg`. Use headphones to prevent feedback loops while speaking and listening concurrently.

### 1. GenAI SDK Version (`translate-mic.py`)

```bash
python translate-mic.py --target en
```

### 2. Pure WebSocket Version (`translate-mic-no-genai.py`)

```bash
python translate-mic-no-genai.py --target en
```

Both scripts support `--target` (defaults to `en`), `--system-instruction`, `--voice`, `--no-echo-target-language`, and `--list-voices`.
