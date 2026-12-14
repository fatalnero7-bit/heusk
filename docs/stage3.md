# Stage 3: voice system

Flow: microphone (48 kHz) → noise suppression (RNNoise or DeepFilterNet) → 16 kHz →
wake word (Mode B) or shortcut → listening (Silero VAD: 3 s to start, ends after 0.7 s of silence, 15 s max)
→ Whisper large-v3-turbo (GPU, CPU fallback; French/English only) → vocabulary correction → text.

- The whole process runs on logical CPUs 16-31 (`heusk/core/cpu.py`; Stage 1 pinning bug fixed).
- Mute closes the microphone stream: Windows' microphone indicator disappears.
- Command audio stays in RAM, replaced by the next command. Never written to disk.
- Wake-word recordings: kept only with permission, DPAPI-encrypted (`%APPDATA%\Heusk\voice`).
- False-activation counter: `%LOCALAPPDATA%\Heusk\wake_stats.json` (counts only).
- One-time download (setup wizard): CUDA 12 DLLs from PyPI + Whisper model from Hugging Face,
  SHA-256 checked, resumable, into `%LOCALAPPDATA%\Heusk`.
- Vocabulary: `heusk/data/vocab_wow.json` (built by the "Build vocabulary" workflow from wago.tools)
  + the user's `%APPDATA%\Heusk\vocabulary.txt`.
- Mode C (full local training) is postponed (user decision): shown as "not yet available".
