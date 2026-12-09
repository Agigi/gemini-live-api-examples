# Typeless Web — Single-File Voice Dictation & AI Assistant (No GenAI SDK)

A zero-dependency, self-contained HTML web application (`typeless-no-genai-web.html`) powered by the **Gemini Live API** (`models/gemini-4-live`) over raw WebSockets—without any backend server or `google-genai` SDK.

Designed for long-form voice dictation and text polishing in the browser, it works both by double-clicking locally (`file:///`) and when deployed to static hosts like **Cloudflare Pages** (`*.pages.dev`).

## Features

- **Single Self-Contained HTML File**: All CSS, UI logic, WebSocket client, and 16kHz PCM16 microphone capture (`AudioWorklet` with automatic `ScriptProcessorNode` fallback for strict `file:///` origins) live inside `typeless-no-genai-web.html`.
- **Direct API Key & Draft Persistence**: Enter your `GEMINI_API_KEY` in the top bar (masked with show/hide toggle). Both the API key and editor draft are automatically saved to `localStorage` across page reloads.
- **Typeless Voice Dictation (`Alt+M` / Mic button)**:
  - Streams 16kHz mono PCM audio to `BidiGenerateContent` (`v1beta`) using `submit_transcript` non-blocking function calling.
  - Transcribes spoken audio into clean, punctuated Traditional Chinese with filler words removed, and smartly joins continuations (`continues_previous_sentence`) onto the end of existing text.
- **AI Voice Assistant (`助` button)**:
  - Works both when the editor is empty (pure knowledge Q&A, code generation, or drafting letters, articles, and poems) and when text already exists (modifying, translating, polishing, completing endings, explaining/debugging code, rewriting, or clearing via `submit_transcript(text="")`).
- **50-Step Undo / Redo History**: Coalesced typing history (`Ctrl+Z` / `Ctrl+Y` / `Ctrl+Shift+Z`) with IME composition awareness and cursor restoration.
- **Copy & Cut Actions**: One-click **Copy** (keeps text) and **Cut** (copies then clears, undoable via `Ctrl+Z`), with built-in Toastr-style notifications for status and errors.

## Usage

### Option 1: Local (`file:///`)

Double-click `typeless-no-genai-web.html` in your file explorer to open it in Chrome, then paste your `GEMINI_API_KEY` into the top-right input.

> **Note on `file:///` permissions**: Chrome does not persist microphone permissions across reloads or new `getUserMedia()` calls on `file:///` origins, so it may prompt for microphone access when starting a recording locally. Serving over HTTPS (such as Cloudflare Pages) resolves this completely.

### Option 2: Deploy to Cloudflare Pages (`*.pages.dev`)

- **Direct Upload**: Copy `typeless-no-genai-web.html` to a folder and rename the copy to `index.html`, then upload via Cloudflare Dashboard → **Workers & Pages** → **Pages** → **Direct Upload**.
- **Connect to Git**:
  - **Build command**: `cp typeless-no-genai-web/typeless-no-genai-web.html typeless-no-genai-web/index.html`
  - **Build output directory**: `typeless-no-genai-web`

## Keyboard Shortcuts

| Shortcut | Action |
| :--- | :--- |
| `Alt + M` | Start / cancel voice dictation |
| `Ctrl + Z` (or `Cmd + Z`) | Undo |
| `Ctrl + Y` / `Ctrl + Shift + Z` | Redo |
