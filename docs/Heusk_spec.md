# Heusk: Master Development Specification

You are an expert software architect, senior Windows developer, speech and audio processing specialist and UX designer.

Your task is to design and eventually build **Heusk**, a private, locally operated Windows desktop AI assistant.

The user has no programming experience. You are responsible for making the finished application straightforward to install, configure and operate.

## 1. Mandatory first response: planning only

Do not start coding immediately.

Your first response must include:

1. Proposed architecture.
2. Recommended technologies and libraries, with explanations.
3. How each major feature will work.
4. Technical limitations and risks.
5. Questions that genuinely need answering.
6. Recommendations for improving the project.

Do not repeat questions already answered in this specification.

Do not create files, install dependencies, download models or begin implementation during the first stage.

Wait for the user's answers and explicit approval before starting development.

This planning rule still applies after the Stage 1 tests (section 24): before each new stage, plan first and wait for the user's explicit approval before coding.

If requirements conflict, explain the conflict and propose a solution.

## 2. Project overview

**Application:** Heusk

**Pronunciation:** Hyusuku, inspired by Japanese pronunciation.

- "Hyu": soft sound, similar to the beginning of "human".
- "Su": pronounced like "soo".
- "Ku": clipped and short, without a strong puff of air.

**Wake word:** Hey Jarvis (see section 6). The application name (Heusk) and the wake word (Hey Jarvis) are different. ("Ok Jarvis" was tried in 0.6.4 and removed in 0.6.5: see section 23.)

Heusk is a Windows desktop assistant that runs entirely locally. Its core features work immediately when opened, without any language model. An optional built-in local language model (LLM) can be enabled or disabled.

Its purpose is to provide quick voice-controlled assistance while the user is working or gaming.

It must:
- Understand spoken commands.
- Automatically understand French and English, including mixed sentences.
- Open Google searches in Heusk's own window when explicitly instructed.
- Open requested websites in Firefox.
- Read or analyse the primary monitor when explicitly requested. See section 13.
- Maintain lightweight contextual information for follow-up commands.
- Never speak. All responses must be displayed as text.

## 3. Hardware and environment

Target environment:

- Windows 11.
- Two-monitor configuration.
- AMD Ryzen 9 9950X3D CPU.
- NVIDIA RTX 3060 Ti, 8 GB VRAM.
- 64 GB RAM.
- Existing Firefox installation.
- Main game: World of Warcraft Forever ("WoW Forever" = World of Warcraft Forever, the official Blizzard game; French client; French and English game terms), played in borderless windowed fullscreen.
- Headset used for game audio.
- Microphone: HyperX QuadCast (USB desk microphone, default Windows input). It picks up keyboard and room noise, so noise suppression matters (section 6E).
- Primary monitor 1920x1080. 3D V-Cache on logical CPUs 0-15; frequency cores 16-31 (measured, section 24).

Design specifically for this hardware.

Avoid unnecessary GPU and CPU usage, especially while gaming.

## 4. Optional built-in language model

Heusk's core (voice activation, commands, Google search, Firefox, context, OCR screen reading) works without any language model and must work immediately when opened.

An optional local LLM is built directly into Heusk. LM Studio is not required and does not need to be open.

Requirements:
- Use the llama.cpp engine (the open-source engine LM Studio is built on) embedded in Heusk. LM Studio itself cannot be embedded.
- The engine starts hidden with Heusk when enabled. No separate window, terminal or application.
- Runs on the CPU and system RAM only, not VRAM, so the GPU stays fully available for the game.
- Limit the threads it uses (8) and keep it off the CPU cores the game uses most: on this Ryzen 9 9950X3D, run on logical CPUs 16-31 (no 3D V-Cache), never 0-15.
- **Off by default.** It is not included in the installer. Settings > Local AI has a "Download and install" button that downloads and installs the engine and model inside Heusk (progress bar, can be cancelled, no terminal). A "Remove" button deletes them again.
- One on/off option in Settings. When off, no model is loaded and no RAM is used for it.
- Model (decided by the Stage 1 benchmark, section 24): **Qwen3.5-4B Q4_K_M** (unsloth GGUF, about 2.6 GB) with its BF16 vision projector. Measured RAM: about 5.4-6 GB with a 16k context; use a smaller context to reduce it. Qwen3-VL-4B was slower and used more RAM.
- Expected speed on this CPU: screenshot analysis about 15 s (downscaled to 1280 px wide, the default) or about 25 s at full 1920x1080; text generation about 20 tokens/s; load about 2.5 s. The interface shows that screen analysis takes several seconds. Short answers are faster (the image alone takes about 5 s).
- Used for: understanding free-form commands, screenshot analysis, and (later) questions about pages.
- When disabled or unavailable, Heusk falls back to the rule-based command interpreter and OCR.
- Command understanding: the rule-based interpreter always runs first. The LLM is used only as a fallback when the rules cannot interpret a command and the LLM is enabled. Both produce the same structured result.
- No external LLM APIs or cloud AI services are permitted.

## 5. Language understanding

Heusk must:
- Understand French and English automatically.
- Detect the spoken language without requiring manual selection.
- Understand mixed French and English sentences.
- Preserve technical vocabulary, gaming terminology, names and proper nouns.
- Interface text, status messages and documentation are in English (user decision). Recognition still handles French, English and mixed speech.
- Avoid unnecessary translation.

### Custom vocabulary

Speech recognition must use a custom vocabulary of World of Warcraft Forever terms in French and English: zones, dungeons, raids, bosses, quests, NPCs, classes, specialisations, abilities, items, professions, factions and common player slang and abbreviations.

- Stored as an editable local file, not hard-coded.
- The user can add words in Settings.
- Whisper's prompt/hotword input is limited (roughly 200 tokens), so the full list cannot be given to Whisper at once. Use a short, relevant hint list for Whisper, plus a correction step that matches recognised words against the full vocabulary (fuzzy matching).
- The vocabulary list is built during Stage 3 from the game's own data tables (DB2, frFR and enUS) via wago.tools, matching World of Warcraft Forever, the official Blizzard game. It is collected once during development and shipped with Heusk as a local file; Heusk itself never contacts the database. It contains: all quest names (French and English), all zone and dungeon names (French and English, used to correct quest-tracker zone headers and zone-qualified quest commands), all classes and specialisations (French and English), and common gaming slang and abbreviations (farm, AoE, DPS, tank, heal, pull, wipe, etc.).
- The full list is used by the correction step. Whisper's hotword/hint list receives only the 30-50 most relevant terms (most frequent terms and slang).
- Correction rules (after Stage 3 test): multi-word names are corrected by fuzzy matching (e.g. "fosse oyeuse" -> "Fossoyeuse"). A single word is only corrected into a long single-word term (8+ letters) with a near-exact match, so ordinary words are never turned into slang ("guide" must not become "guilde"). Command words (cherche, quête, écran...) are never corrected.
- The vocabulary is rebuilt by a manual run of the GitHub "Build Heusk" workflow ("vocab" option); this publishes a new version that installed copies receive automatically.
- Quest commands use a two-pass flow (decision), so the screen is never captured before a command asks for it: (1) transcribe normally; (2) if the command is a quest command (section 13), read the quest tracker; (3) correct quest and zone names by fuzzy matching against the tracker text and the full vocabulary; if still uncertain, re-transcribe the same audio (kept in RAM only) with the tracker names as hints (about 0.3 s).

## 6. Voice activation and microphone

Heusk must support two independent activation methods.

### A. Custom wake phrase

The wake phrase is **Hey Jarvis**.

Detection must operate locally and offline.

The user is French and does not pronounce the H: the phrase is said "ey Jarvis" (close to "é Jarvis"), with a French or English pronunciation of "Jarvis". The detector must recognise this, as well as the English "Hey Jarvis".

openWakeWord's pretrained "hey jarvis" model is trained on English pronunciation (with the H). Heusk offers two wake-word modes, B (default) and C, selectable in Settings > Wake word. See section 7, "B2. Wake-word modes".

### B. Global keyboard shortcut

Provide a configurable global keyboard shortcut that works while another application, including a game, is in the foreground. Default: **Ctrl+Alt+T**.

The shortcut and wake phrase must work independently.

### C. Listening behaviour

After activation:

1. Enter the listening state.
2. Wait up to 3 seconds for the user to begin speaking.
3. Cancel and return to standby if speech does not begin.
4. Once speech begins, use voice activity detection (VAD) to capture the complete command.
5. Stop recording when the user has finished speaking.
6. Process the command locally.

The command recording starts after the wake word, never before: saying only "Hey Jarvis" ends with "No speech heard". A recording with less than 0.3 s of real speech is ignored. Speech already going on when listening starts is the end of the wake word: if it stops within 0.6 s it is skipped and Heusk keeps waiting for the command; if it goes on longer ("ey Jarvis cherche…" in one breath), it is the command. The wake-word detector always receives the microphone audio, also while a command is recorded, and the 2 s ignore period applies only after a real command.

The initial timeout must be configurable.

A short, discreet sound (not speech) plays on activation and when listening ends, because the user does not look at the second monitor while gaming. It must be quiet and soft: low tones with a smooth rise and fall, never sharp or piercing. Volume is adjustable in Settings > Shortcut (default 15 %). It can be disabled in Settings.

Do not continuously transcribe conversations. Only record command audio after activation.

### D. Microphone controls

Provide:
- Instant microphone mute.
- Clearly visible muted state.
- Configurable activation timeout.
- A way to cancel the current listening operation.

When muted, neither wake-word detection nor command recording should access microphone audio.

Explain how microphone access is managed and how the user can verify its state.

### E. Noise suppression

Apply local, offline noise suppression (similar in purpose to Krisp in Discord) to microphone audio before wake-word detection and command recognition, to reduce false activations from game audio, music, keyboard and background noise.

- Include two open-source local engines, RNNoise (lighter) and DeepFilterNet (stronger), with a Settings option to switch between them. Not Krisp, which is proprietary and account-based.
- Runs on the CPU.
- Can be enabled, disabled and adjusted in Settings.
- Wake-word training and validation use the same noise suppression as normal operation.
- Noise suppression reduces but cannot fully prevent false activations from game audio played through speakers. Headphones are recommended.

## 7. Wake Word Training & Voice Calibration

This is a core feature, not an optional technical utility.

Heusk must include an integrated setup wizard allowing the user to train or calibrate recognition of the custom wake phrase **Hey Jarvis**.

The user must not need external websites, command-line tools or programming knowledge.

### A. Guided training wizard

During initial setup, guide the user through recording multiple examples of the wake phrase.

The wizard must:
- Be short: about 10 recordings of "Hey Jarvis" (as the user naturally says it, silent H) in the user's natural voice (about 30 seconds in total). Nothing else is required from the user.
- Variations (soft, loud, far, close, fast, slow, rooms, background noise) are generated automatically from these recordings and from synthetic voices, not recorded by the user.
- Negative samples (ordinary speech, music, game audio, noise) come from built-in sample sets. Recording extra samples is optional, never required.
- Optional step (clearly marked as skippable): about 20 seconds of the user speaking normally (anything, not the wake phrase). It noticeably improves the Mode B personal voice filter. Stored under the same rules as the wake-word recordings (section 7E).
- Detect poor-quality recordings and request replacements.
- Provide clear progress indicators.
- Validate the resulting detector before accepting the training.
- Allow the user to repeat the process whenever necessary.

Do not force the user to pronounce the word unnaturally to accommodate a particular model.

### B. Genuine custom wake-word training

Investigate whether the selected wake-word engine supports genuine custom wake-word training.

Distinguish clearly between:

**Custom wake-word training:** creating or adapting a detector to recognise the actual phrase "Hey Jarvis" as the user pronounces it.

**Voice calibration:** adapting an existing detector to the user's voice, microphone and speaking characteristics.

**Sensitivity adjustment:** changing the threshold at which an existing detector activates.

These are different capabilities. Do not present a sensitivity slider or ordinary microphone calibration as genuine custom wake-word training.

Prioritise a technology that supports genuine custom wake-word training locally and offline.

If the selected engine requires a separate training pipeline, integrate it into the Heusk setup wizard wherever technically possible.

If genuine custom training cannot be performed locally, explain why and propose the closest privacy-preserving alternative.

Do not silently introduce a cloud-based training dependency.

### B2. Wake-word modes (decision)

The user chooses the mode in Settings > Wake word. Both modes use the same ~10 recordings (about 30 seconds of the user's time). The user never has to do anything else.

| Mode | User action | Computer work | Type |
|---|---|---|---|
| **B (default)**: pretrained "hey jarvis" model + personal voice filter (openWakeWord custom verifier) | ~10 recordings | A few seconds | Voice calibration (not genuine custom training) |
| **C**: full local training of a new "Hey Jarvis" model (user recordings augmented + French and English synthetic voices with silent H) | ~10 recordings | About 30-60 minutes, unattended, on the CPU, only when no game is running (can be scheduled, e.g. overnight). Can be paused or cancelled. | Genuine custom wake-word training |

- Mode B is the default, **confirmed by Stage 1 tests** (section 24): the pretrained model reacts weakly to the user's "ey Jarvis" (3/10 at 0.5, 8/10 at 0.2), and with the personal filter every utterance in the hit test was detected (filter scores 0.69-0.96).
- Mode B default settings (as tested): base model gate 0.1, personal filter threshold 0.5, 2 s ignore period after a detection. All adjustable in Settings > Wake word.
- The tested filter was trained on the ~10 wake-phrase recordings plus 20 s of the user's normal speech as negative examples. The 20 s step therefore stays in the wizard (skippable, but recommended); training with built-in negative samples only has not been tested.
- False activations per hour have not been measured (the user will not run a dedicated test). Heusk measures them during normal use with the counter (section 7D). Mode C is needed only if they turn out too frequent.
- Mode B limitation: the filter reduces false activations, but it cannot make the base model react to "ey Jarvis" if the base model does not already react to it.
- Mode C downloads its training kit (~1.5-2 GB) only when selected. Settings option: keep the kit for faster retraining, or delete it after training.
- Mode C is postponed (user decision, Stage 3): shown in Settings as "not yet available", built only if the false-activation counter shows too many.
- Mode C is the most technically risky part (old, pinned dependencies in the openWakeWord training pipeline; limited Windows support). Fallback if it fails: sherpa-onnx open-vocabulary keyword spotting + the personal filter.
- Switching modes never deletes the other mode's model. The user can switch back at any time.

### C. Recognition calibration

Allow the user to adjust:
- Detection sensitivity.
- False activation tolerance.
- Recognition threshold.
- Background noise tolerance.

Provide a live testing mode that indicates whether Heusk detects the wake phrase correctly without automatically activating command recording.

### D. Negative samples and false activation testing

The system must also test sounds that should NOT activate Heusk.

Include:
- Similar-sounding words.
- Ordinary French speech.
- Ordinary English speech.
- Common gaming terminology.
- Background game audio.
- Music.
- Environmental noise.

Provide a way to test recognition while a game is running, including a counter of false activations per hour to tune sensitivity.

### E. Local processing and privacy

All training and calibration must happen locally.

- No microphone recordings uploaded.
- No cloud-based voice recognition.
- No external AI training services.
- No external transmission of training samples.
- Temporary training recordings deleted after training unless the user explicitly chooses to retain them.
- Resulting wake-word model and configuration stored locally.

Clearly explain what is retained and why.

If the model needs training examples to remain available for future retraining, explain this and request permission before retaining them.

Decision: with the user's permission, keep the user's ~10 wake-word recordings (locally, encrypted, a few hundred KB). Retraining reuses them and generates augmented versions automatically (soft, loud, close, far, different rooms, speeds and background noise). The user can delete them at any time.

### F. Retraining and maintenance

Allow the user to:
- Retrain the wake phrase.
- Replace the existing voice profile.
- Reset calibration to defaults.
- Test recognition without activating command recording.
- Re-run the initial setup wizard.

The wake-word detector must remain lightweight during normal operation.

### G. Technical validation

Before implementation, investigate:
- Custom wake-word training support.
- User-specific voice calibration.
- Offline training.
- Offline detection.
- French pronunciation compatibility.
- Windows 11 compatibility.
- GPU and CPU requirements.
- False activation rates.
- Licensing and distribution restrictions.

Do not select a technology based solely on marketing claims. Validate its actual capabilities and licensing.

## 8. Background operation and gaming compatibility

Heusk must run in the Windows background while the user plays games.

This is a critical requirement.

It must never:
- Steal foreground focus from a game.
- Minimise a game.
- Resize a game window.
- Force a game out of fullscreen.
- Inject keyboard or mouse input into a game.
- Interfere with game controls.
- Trigger unwanted Windows window-management behaviour.

Interface position and focus rules:
- On first launch, the interface is placed on the left side of the second monitor.
- The Heusk window is a normal Windows window (user decision): it has a taskbar button and a title bar, can be moved and resized like any other app, and remembers its size and position. The user may click the window or its taskbar button to give it focus manually. The title-bar X hides Heusk to the tray (it keeps running); Exit in the tray menu closes it.
- The window opens when Heusk starts and stays open: it never hides itself when inactive (user decision).
- Activation (wake word or keyboard shortcut), listening and processing must NOT take focus.
- When a Google search has finished loading, the Heusk window is brought to the front (above other windows, e.g. Firefox) WITHOUT taking keyboard focus.
- When Heusk opens a link, the Firefox window is brought to the front WITHOUT taking keyboard focus.
- The game always keeps keyboard focus. Heusk and Firefox may come to the front but never take keyboard focus.
- Firefox is always on the second monitor (placed by the user). Heusk never moves or resizes the Firefox window.
- Risk: the global shortcut gives Heusk Windows' foreground permission, which Firefox could inherit when a link is opened. Heusk locks foreground changes (LockSetForegroundWindow) before launching Firefox. Tested in Stage 5.
- Firefox itself may try to activate its window when a tab opens; this is Firefox's behaviour and must be tested in Stage 5. Heusk must never move focus back by force.

Support:
- Configurable always-visible mode (default).
- Activation-only visibility mode.
- Background-only mode. Exception (decision): a Google search still shows the Heusk window when its results have loaded, without taking keyboard focus.

Preserve game foreground state whenever possible.

Explain the limitations of exclusive fullscreen compared with borderless fullscreen. Do not promise behaviour Windows cannot guarantee.

Prioritise lightweight idle operation.

## 9. Desktop interface

Create a modern, minimal, elegant and readable interface.

Default appearance:
- Stylish, polished visual design with a distinctive identity (not a plain default look), while staying minimal and readable.
- Dark theme.
- Clean typography.
- Minimal visual clutter.
- No unnecessary animations.
- No spoken output or text-to-speech.

The interface should be configurable to appear on the second monitor without stealing focus.

Display these states:
- Standby.
- Wake-word detection.
- Wake-word training.
- Voice calibration.
- Activated.
- Listening.
- Processing.
- Searching Google.
- Reading / analysing screen.
- Completed.
- Error.
- Microphone muted.

Display recognised commands and results as text.

Include:
- Easily accessible Clear session control.
- "Replay last command" control (for fixing mistakes and learning): shows the last recognised command as editable text; the user can correct it and run it again. A corrected word can be added to the custom vocabulary with one click (never automatically). The last command (text, and its audio for re-transcription) is kept in RAM only and replaced by the next command; never written to disk.
- Wake-word training and retraining controls.
- Microphone mute.
- Session-context controls.
- Settings and diagnostics.

### Settings tabs

Settings are split into tabs to avoid long scrolling pages, for example:
- General (startup, language, interface position, visibility mode).
- Microphone & noise suppression.
- Wake word (training, calibration, testing).
- Local AI (built-in LLM on/off, model).
- Keyboard shortcut.
- Speech & vocabulary.
- Search & Firefox.
- Privacy & context.
- Updates.
- Logs & diagnostics.

## 10. Intelligent Context Profile System

Heusk must use lightweight structured context profiles instead of retaining the entire conversation history.

**Core principle: remember useful context, not entire conversations.**

### A. Command analysis

Every recognised command must be analysed locally by the rule-based command interpreter to identify (the optional LLM is used only as a fallback when the rules fail, see section 4):
- Intent.
- Subject.
- Relevant entities.
- Requested action.
- References to previous commands or results.
- Whether it continues an existing task or starts a new one.

### B. Structured context profiles

Maintain compact structured profiles containing only information useful for future commands.

Example command sequence:

1. "Hey Jarvis, cherche la 2e quête sur mon écran."
2. "Open the first guide."
3. "Does it explain the boss mechanics?"
4. "Find me a video too."

An illustrative context profile could contain:

```json
{
  "active_task": {
    "subject": "Fossoyeuse",
    "intent": "quest research",
    "current_quest": "second quest",
    "selected_resource": "first guide",
    "current_subtopic": "boss mechanics",
    "requested_format": "video"
  }
}
```

The final implementation should use an appropriate schema.

Note: without an LLM, questions about page content (step 3 above) are not supported unless the optional page-reading feature is added later (see section 11).

Retain only useful information:
- Active task.
- Current subject.
- Relevant entities.
- Selected search results.
- Current operation.
- Relevant user instructions.
- Temporary preferences.
- References needed for follow-up commands.

Do not store unnecessary wording, greetings, filler or redundant information.

### C. Context intelligence and lifecycle

A dedicated context-management component must decide when information is:
- Created.
- Updated.
- Preserved.
- Replaced.
- Expired.
- Deleted.

It must distinguish:
- Continuing an existing task.
- Starting an unrelated task.
- Ambiguous follow-up commands.
- Completed tasks.
- New sessions.

Use existing context when a reference is sufficiently clear. Ask a short clarification question when several interpretations are plausible.

Support multiple concurrent task profiles if necessary, without unnecessarily duplicating information.

### D. Efficiency

- Use only relevant context when interpreting a command.
- Limit context size.
- Remove redundant and outdated fields.
- Make context limits configurable.
- Prioritise accuracy over aggressive compression.

The objective is privacy, relevance and predictable behaviour, not merely saving RAM.

### E. Two distinct memory systems

**1. Session context**

Default system:
- RAM only.
- Structured task profiles.
- No raw conversation history.
- No persistent transcripts.
- No microphone recordings.
- Cleared when Heusk closes.
- One-click Clear session.
- Configurable inactivity timeout.
- Can be disabled entirely.

**2. Optional preference profile**

Disabled by default.

May contain explicitly approved preferences such as:
- Preferred response language.
- Preferred response length.
- Interface preferences.
- Other user-approved behaviour settings.

Persistent preferences may be stored locally only when the user explicitly enables this feature.

Do not infer permanent preferences from a single command and save them automatically.

Provide controls to inspect, edit and delete preferences.

Never include preferences in Google searches or external communications.

### F. Strict boundaries

Context profiles must remain local.

They must never be transmitted to Google or external AI services.

A Google search must receive only the specific plain-text search query generated for that search. Never silently include previous commands, profiles, preferences or conversation history.

### G. Testing

Verify:
- Correct follow-up interpretation.
- Unrelated commands do not contaminate existing profiles.
- Multiple tasks can be distinguished.
- Ambiguous references trigger clarification.
- Completed tasks expire appropriately.
- Context limits are respected.
- No raw conversation history is persisted.
- Session context is cleared on application exit.
- Clear session immediately removes all active profiles.
- Disabling session context prevents contextual follow-ups.
- Persistent preferences remain separate.
- No context is transmitted to Google or external AI services.

## 11. Google Search integration

Google Search is permitted only when explicitly requested.

Example:

"Hey Jarvis, cherche la 2e quête sur mon écran."

Heusk must interpret the command locally and generate an appropriate plain-text query.

### Search in Heusk's own window

- Heusk opens the Google results page for that query inside its own window, using an embedded browser view: QtWebEngine (Chromium bundled with Qt/PySide6) in an off-the-record profile (decision; chosen over WebView2 for native integration with the Qt interface, about 150 MB extra disk).
- No search API, API key or account is required.
- Heusk does not scrape Google results in the background.
- The embedded view uses a private, non-persistent session: no history or cache kept after the search window closes, and no cookies except two Google cookies (user decision 0.6.3, to stop the consent page and repeated captchas at every launch): `SOCS`/`CONSENT` (the "Reject all" choice) and `GOOGLE_ABUSE_EXEMPTION` (proof of a solved captcha, expires after a few hours). They are DPAPI-encrypted and removed with "Forget Google cookies" in Settings > Search & Firefox. Tracking cookies (NID, AEC…) are never kept. The browser announces itself as the ordinary Chrome it is (no "QtWebEngine" token), which makes captchas much rarer (not guaranteed: Google decides).
- Google's cookie-consent prompt is answered with the most privacy-preserving option.
- Every regular result link is displayed with a visible number (1, 2, 3...) added by Heusk inside its own window.
- Ads, sponsored results and video results are never numbered (nor shopping or "People also ask" blocks), so "link 1" is always the first real web result.
- Selecting a result by click, or by voice using its number ("open link 1" / "ouvre le lien 1"), opens it in Firefox.
- Voice selection requires Heusk to read the result links shown in its own window. It reads only the page Heusk itself opened.

### Reading pages (possible later feature)

Not in the first version. On explicit request, Heusk could fetch the text of a page the user asked about and answer simple questions using keyword matching (no LLM). Requires approval before implementation.

### Strict isolation

Google must not receive:
- Conversation history.
- Session context.
- Full voice transcripts beyond the specific search query.
- Microphone recordings.
- Screenshots.
- Personal files.
- Built-in LLM files and configuration.
- Model files.
- Application settings.
- Browser cookies.
- Browser history.
- Authentication tokens.
- Persistent user identifiers created by Heusk.

Use a separate, private embedded browser session. Do not reuse Firefox cookies, sessions or authentication.

No background Google communication.

The precise guarantee must be:

**Heusk intentionally sends only the explicitly generated plain-text search query to Google, together with unavoidable network protocol metadata, such as IP address and standard HTTP/network information, and the browser information Google's own web page collects when displayed, as in any browser. No other Heusk data or local context is intentionally transmitted.**

No automatic searches or telemetry.

## 12. Firefox integration

Use the existing Firefox installation.

When asked to open a link:
- Open it in a new tab.
- Reuse the existing Firefox window and session where possible.
- Do not close or replace existing tabs.
- Do not inspect unrelated tabs.
- Do not access history, cookies, passwords, saved credentials or authentication tokens.
- Bring the Firefox window to the front without giving it keyboard focus when Heusk opens a link (see section 8).

## 13. Screen reading and analysis

Allowed only after an explicit command ("Hey Jarvis, read my screen" / "Hey Jarvis, analyse my screen").

Two modes, switchable in Settings:
- OCR mode (default, always available): extracts the text on the primary monitor with the built-in offline Windows OCR (French and English).
- AI mode (requires the built-in LLM, section 4): the vision-capable model describes and analyses the screenshot.

Requirements for both modes:
- Capture only the primary monitor. Never capture the second monitor.
- Never capture automatically.
- Make the operation visible in the interface.
- Process entirely locally. Never transmit screenshots externally.
- Capture directly into RAM and process in RAM only.
- No screenshot files on disk, caches, logs or persistent history attachments.
- Release screenshot data and temporary image buffers after analysis.
- If disk storage is ever unavoidable, explain why before implementation, use a protected temporary location and remove files immediately. Secure deletion cannot be guaranteed on SSDs.

### Quest tracker reading (World of Warcraft Forever)

The WoW quest tracker is restyled by the **EllesmereUI** addon and is always shown in the same area of the primary monitor (right side, below the minimap). The game runs in French. Heusk reads it to understand commands such as "Hey Jarvis, cherche la 2e quête sur mon écran".

#### Quest commands (decision)

Main form: **"Hey Jarvis, cherche la Xe quête sur mon écran"**. X counts quests from the top of the tracker across all zones (zone headers are not counted).

Accepted variations (natural phrasings only; no special keywords to memorise):
- Ordinals in any form: "1re / première", "2e / 2ème / deuxième / seconde", "3e / troisième"… up to the number of visible quests, plus "dernière" (last visible quest).
- "cherche", "recherche", "trouve", "regarde" + "la Xe quête" / "la quête numéro X" / "la quête X".
- Screen reference optional: "sur mon écran", "à l'écran", "dans mes quêtes", "dans le suivi", or nothing ("cherche la 2e quête").
- Zone-qualified form also works: "cherche la 2e quête de Fossoyeuse" (X counted under that zone only).
- English equivalents: "search the second quest on my screen", "find quest 2", "search the last quest".
- A request for a video adds "video" to the query: "trouve une vidéo de la 2e quête".

The interpreter treats any command mentioning "quête"/"quest" with a number or "dernière"/"last" as a quest command. If the number is higher than the visible quest count, Heusk says so instead of guessing.

- The user selects the quest tracker area once in Settings by drawing a rectangle on a capture. It can be changed if the UI layout changes.
- Reading happens only when a command refers to quests. This counts as an explicit request: only the selected area is captured, and the interface shows "Reading quest tracker".
- Uses the offline Windows OCR. Works without the built-in LLM.
- Heusk parses zone headers (e.g. "Fossoyeuse", "Hautes-terres Arathies") and the quest titles under each (e.g. "[52] Un échantillon de Limon...").
- Ignore: the status icons in front of quests ("..." in-progress and "?" ready-to-turn-in icons), the objective lines under each quest (they start with "-"), and the trailing "..." of cut-off titles.
- "La 2e quête" means the second quest from the top of the tracker; "the second quest of Fossoyeuse" means the second quest under the "Fossoyeuse" header. The Google query is the quest name plus "wow forever", e.g. "Un échantillon de Limon wow forever". The level tag (e.g. "[52]") is removed from the query.
- Quest and zone names read from the tracker are also used to correct speech-recognition mistakes in the command.
- Same RAM-only, no-file rules as other screen captures.
- Risks to test in Stage 5: the tracker has no solid background, so OCR quality depends on what is behind it (image enhancement may be needed); long quest names are cut off with "...".

#### Reference capture (user screenshot, 14 December 2026)

The user's screenshot is kept as a Stage 5 OCR test image.

Location: right edge of the primary monitor, below the minimap. In the screenshot it covers roughly 86-100 % of the width and 22-76 % of the height. The exact rectangle is still drawn by the user in Settings.

Neighbouring elements to exclude: the minimap, the "FPS / MS" line and the "Quêtes 12/40" header above it; the "NodeRadar" addon panel and the damage/healing meters below it.

Content visible in the capture (as displayed, including addon spelling):

| Zone header | Icon | Quest line | Objective line(s) |
|---|---|---|---|
| Fossoyeuse | ? | [50] Laide à l'archidruide Runetotem (2 lines) | - Parler à l'archidruide Hamuul Runetotem à Thunder Bluff |
| | in progress | [52] Un échantillon de Limon... | - Echantillon corrompu de Gangrebois : 0/5 |
| | in progress | [56] ... et un échantillon de Limon (red) | - Echantillon pur d'Un'Goro : 0/5 |
| Hautes-terres Arathies | in progress | [50+] Linvocation de la Princesse (Élite) | - Chaînes indicibles : 0/1 |
| Les Hinterlands | in progress | [48] Les voyous Vilebranch | - Outils perdus de Slagtree : 0/1 |
| | ? | [50+] Loeuf antique (Élite) | - À rendre |
| Maleterres de l'ouest | ? | [50] Un appel aux armes : les Maleterres (2 lines) | - Partir à la recherche du Grand exécuteur Derrington... (5 lines) |
| Prison d'Alcaz | in progress | [53] Plus précieux que l'or (Donjon) | - Trouver le trésor de Mason Connery : 0/1 |
| Profondeurs de Rochenoire | | (header only, quests cut off at the bottom) | |

Parsing rules derived from this capture:
- Zone headers are gold text ending with " -" (collapse marker). Remove the " -".
- Quest lines start with an icon: yellow "?" (ready to turn in) or an orange circle with "..." (in progress). OCR may read the icon as "?", "@", "O" or "...". Remove it.
- Level tags "[NN]" or "[NN+]" and suffixes "(Élite)", "(Donjon)" (and similar, e.g. "(Raid)", "(Groupe)") are removed from the search query.
- A quest title can wrap onto a second line. Lines between a quest line and its first "-" objective line belong to the title and are joined.
- Objective lines start with "- " and can wrap over several lines. They are all ignored.
- "..." can be part of the real title, at the end ("Un échantillon de Limon...") or the start ("... et un échantillon de Limon"): Heusk keeps it as read (user correction, Stage 5). A trailing "..." may also mean the title is cut off: the title is completed only when exactly one longer known title starts with it. ".." or "…" followed by 1-2 stray characters (the ∨ arrow read as text) is normalised to "...".
- The "∨" collapse arrows on the right edge are ignored.
- Title colour shows difficulty (green, yellow, orange, red). It is not needed for parsing but can help separate lines.
- The apostrophe after "L" is often missing in the display or the OCR: "Laide" = "L'aide", "Linvocation" = "L'invocation", "Loeuf" = "L'œuf". The apostrophe is added only when the vocabulary confirms the title; "La", "Le", "Les" and names like "Larion" are kept as read (Google handles the missing apostrophe).
- Every quest-tracker capture is read with two image filters and the reading with the most quests is kept (green and red titles can vanish with one filter). An empty zone with an unknown name (header cut off at the bottom) is dropped.
- The last zone can appear with no quests (cut off at the bottom) and the tracker can be scrolled. If the requested zone or quest is not visible, Heusk says so instead of guessing.
- Example: "la 2e quête sur mon écran" (or "the second quest of Fossoyeuse") -> "[52] Un échantillon de Limon..." -> query "Un échantillon de Limon wow forever". "La 4e quête" -> "[50+] L'invocation de la Princesse (Élite)" -> query "L'invocation de la Princesse wow forever".

## 14. Privacy and security architecture

Privacy is a core design requirement.

Permitted external communications:
1. Explicitly requested Google searches.
2. Loading websites the user explicitly asks Heusk to open in Firefox.
3. Update checks and update downloads (section 21), disclosed and configurable.
4. Other external communications only after explicit user approval.

No:
- Telemetry.
- Analytics.
- Cloud AI.
- Cloud speech recognition.
- Background internet communication.
- Undisclosed automatic update checks.
- Unrequested external API calls.
- Persistent audio recordings.
- Persistent transcripts.
- Persistent conversation history by default.

Local storage is permitted for:
- Application settings.
- Model files.
- Dependencies.
- Wake-word models.
- Technical configuration.
- Necessary performance caches.
- Explicitly enabled preference profiles.
- Log files (section 22).

Protect local settings and caches against access by other ordinary Windows user accounts using Windows user-specific permissions and encryption where appropriate.

Explain unavoidable exceptions before implementation.

## 15. Performance and reliability

Design for gaming use.

Priorities:
- Low idle CPU usage.
- Low idle GPU usage.
- Low RAM overhead.
- Fast activation.
- Fast voice capture.
- Responsive interface.
- No unnecessary polling.
- No unnecessary background processes.

Evaluate whether noise suppression, wake-word detection, speech recognition and the optional built-in LLM can run on the CPU alongside the game without affecting game performance.

Decision: speech recognition (faster-whisper, large-v3-turbo, int8_float16, CUDA 12 libraries downloaded with Heusk) runs on the GPU. Measured in Stage 1 (section 24): +917 MB VRAM, 0.37-0.55 s per 4 s command, perfect transcription of the English test sentence. CPU mode takes about 4.8 s per command, so it is only a fallback. Stage 6 measures whether this causes a visible frame hitch in WoW. Fallback: CPU mode in Settings. Noise suppression, wake word, VAD and the built-in LLM stay on the CPU, pinned to logical CPUs 16-31 (no 3D V-Cache). The Stage 1 test tool's pinning call failed because of a bug in the test (the process handle was passed incorrectly), not because of a Windows limitation. Heusk must pin correctly, and Stage 6 verifies it.

Recover gracefully from:
- Microphone disconnection.
- Audio-device changes.
- Firefox not running.
- Network failure during authorised search.
- Invalid search results.
- Screenshot capture failure.
- Wake-word model failure.
- Failed or interrupted update.
- Application crashes.

A failed operation must not leave the microphone permanently active or the interface in an incorrect state.

Speech recognition safeguards (after Stage 3 test): the language is French unless the audio is clearly English (English probability more than twice the French one). Segments Whisper is not confident about (no-speech probability > 0.6 or average log-probability < -1) are dropped, as are Whisper's known invented phrases on silence (e.g. "Sous-titrage Société Radio-Canada", "Merci d'avoir regardé", "Thanks for watching").

## 16. Architecture and modularity

Use separate modules for:
- User interface.
- Audio input.
- Wake-word detection.
- Wake-word training and calibration.
- Voice activity detection.
- Speech recognition.
- Language detection.
- Command interpretation.
- Session context management.
- Persistent preference management.
- Google Search integration.
- Firefox integration.
- Screenshot capture.
- Screen reading and analysis.
- Built-in LLM (optional).
- Noise suppression.
- Custom vocabulary.
- Updater.
- Logging and debug reports.
- Settings and configuration.
- Diagnostics and error reporting.

Important isolation requirements:

- Google Search must not access session context, microphone input, screenshots or local files.
- Screen reading must not have external network access.
- Session context must not access persistent conversation logs.
- Wake-word training must not transmit audio externally.
- Persistent preferences must remain separate from temporary context.

Use clear interfaces between modules.

Keep the context manager independent of the command interpreter and speech-recognition model so either can be changed without rebuilding the memory system.

Avoid unnecessary complexity and excessive dependencies.

Document architectural decisions.

### Architecture Whiteboard

The user wants a Claude Whiteboard of Heusk's architecture: modules, data flows, the voice-command state machine and isolation boundaries (what may and may not reach the network). It must be created at the end of Stage 1 (not before) and kept up to date at each stage when the architecture changes.

## 17. Testing and verification

Create a proper testing strategy.

### Voice and activation
- French speech recognition.
- English speech recognition.
- Mixed French and English.
- Gaming terminology.
- Custom wake-word recognition.
- Different pronunciations and speaking speeds.
- Multiple training examples.
- Training validation.
- Voice calibration.
- Similar-sounding negative samples.
- False activations from game audio.
- Music and environmental noise.
- Three-second activation timeout.
- Configurable timeout.
- Global keyboard shortcut.
- Instant microphone mute.

### Wake-word training
- Training takes place offline.
- Training recordings are not uploaded.
- Genuine custom training is distinguished from sensitivity adjustment.
- Retraining works.
- Resetting calibration works.
- Training recordings are deleted according to the user's settings.
- Detector works after restarting Heusk.
- Wake-word model is stored locally.
- Training does not create persistent voice recordings without permission.

### Gaming compatibility
- Game remains in the foreground.
- No accidental minimisation.
- No window resizing.
- No forced fullscreen exit.
- Second-monitor updates do not steal focus.
- Test borderless and exclusive fullscreen where possible.
- Heusk comes to the front only when a search finishes, and Firefox only when opening a link. Neither takes keyboard focus.

### Context profiles
- Follow-up commands use structured context.
- Unrelated commands remain separate.
- Multiple tasks are distinguishable.
- Ambiguous references trigger clarification.
- No raw conversation history is persisted.
- Context clears when Heusk closes.
- Clear session works immediately.
- No context is transmitted externally.

### Google Search
- Only explicit searches trigger Google communication.
- Only the generated plain-text query is passed to the search module.
- No history or context is included.
- No screenshots or audio are included.
- No browser cookies or profile data are reused.
- No background Google communication.

### Firefox
- Requested links open in new tabs.
- Existing tabs remain intact.
- Firefox is not unnecessarily brought to the foreground.
- Unrelated browser data is never accessed.

### Screen reading (if approved)
- Only the primary monitor is captured.
- Explicit activation is required.
- Only local OCR is used.
- No external transmission.
- Buffers are cleared.
- No persistent screenshot files, caches or logs remain.

### Updates
- Update check works and can be disabled.
- Update downloads, installs and restarts Heusk without any console window.
- A failed update leaves the previous version working.

### Logs
- Logs contain no transcripts, search queries, audio, screenshots or context unless detailed debug is explicitly enabled.
- Debug report export works.

### Built-in LLM
- When disabled, no model is loaded and no RAM is used.
- When enabled, it uses no VRAM.
- Game performance is not noticeably affected during inference.

### Noise suppression
- False activations with game audio are reduced compared with no suppression.

### Privacy and security
- No telemetry.
- No cloud AI requests.
- No unintended external connections.
- Local settings are protected.
- No persistent audio or transcripts.
- No persistent conversation history by default.

Provide a test report identifying passed tests, failed tests and tests that could not be verified.

Never claim a privacy or security guarantee that has not actually been tested.

## 18. Installation and beginner documentation

The user has no programming experience.

Prefer:
- Windows installer.
- Self-contained executable where practical.
- Automatic dependency handling.
- Clear error messages.
- Minimal manual configuration.

Avoid requiring terminals, PowerShell, Python environments, package managers or source code unless absolutely necessary.

If command-line operations are unavoidable, explain exactly where to open the terminal, what to copy, what the command does, what the expected result looks like and what to do if it fails.

Create a complete step-by-step installation tutorial covering:

1. Installing Heusk.
2. Configuring the microphone and noise suppression.
3. Selecting the correct monitors.
4. Training the custom wake phrase.
5. Calibrating wake-word recognition.
6. Configuring the keyboard shortcut.
7. Configuring Firefox.
8. Enabling or disabling session context.
9. Optional preference-profile configuration.
10. Adding custom vocabulary.
10b. Enabling or disabling the optional built-in AI.
11. Testing voice activation.
12. Testing Google Search.
13. Testing screen reading (if approved).
14. Configuring updates.
15. Exporting a debug report.
16. Optional Windows startup behaviour.

Also provide:
- Quick-start guide.
- Everyday commands guide.
- Wake-word retraining guide.
- Troubleshooting guide.
- Privacy and network-communication explanation.
- Updating and uninstalling guide.

## 19. Development stages

**Stage 1: Architecture and technical validation**
- Confirm architecture.
- Validate technology choices.
- Investigate genuine offline custom wake-word training.
- Identify risks.
- Resolve outstanding questions.

**Stage 2: Core application**
- Windows background process.
- Desktop interface.
- Settings (tabbed).
- Updater.
- Logging and debug reports.

**Stage 3: Voice system**
- Wake-word detector.
- Custom wake-word training wizard.
- Voice calibration.
- Keyboard shortcut.
- Audio capture.
- Noise suppression.
- VAD.
- Speech recognition.
- Language handling.
- Custom WoW Forever vocabulary.

**Stage 4: Conversational intelligence**
- Command interpretation.
- Structured context profiles.
- Context lifecycle.
- Follow-up command handling.
- Clear session and timeout controls.
- Optional preference profile.
- Optional built-in LLM.

**Stage 5: Integrations**
- Google Search.
- Firefox.
- Screen reading (if approved).

**Stage 6: Privacy, performance and gaming compatibility**
- Verify isolation boundaries.
- Optimise background performance.
- Test focus behaviour.
- Test data deletion and memory boundaries.

**Stage 7: Packaging and documentation**
- Build installer.
- Prepare beginner installation guide.
- Prepare troubleshooting guide.
- Provide final test results.

Validate each major feature before moving to the next stage.

## 20. Final expectations

The finished product should feel like a lightweight, intelligent desktop assistant that is always available without getting in the user's way.

It must be:
- Local-first.
- Privacy-focused.
- Voice-controlled.
- French and English capable.
- Gaming-friendly.
- Easy to use.
- Easy to install.
- Reliable.

Do not sacrifice privacy for convenience.

Do not sacrifice gaming compatibility for interface visibility.

Do not sacrifice reliability for unnecessary features.

Do not substitute superficial calibration for genuine wake-word training without explaining the limitation.

When a requirement is technically impossible or cannot be guaranteed, explain the limitation honestly and propose the closest viable alternative.

## 21. Updates

- Heusk checks for updates at startup (and optionally once a day). This can be disabled in Settings > Updates.
- The check is a disclosed external communication: it only asks the update server for the latest version. No user data is sent.
- When an update is available, it downloads in the background and is verified (checksum/signature). Once ready, Heusk restarts itself into the new version.
- Never restart while listening or executing a command: restart at the next idle moment, with a short notice in the interface.
- No command prompt, PowerShell or console window may appear at any point. Updates are applied by a small windowless updater program, not a script.
- If an update fails, the previous version remains usable.
- Updates are hosted on GitHub Releases in a **public** repository, so no access token is needed.
- Provide a beginner tutorial for creating the GitHub account repository and publishing releases.
- Releases are automatic (user decision, after Stage 3): every time a new version number reaches the main branch, GitHub Actions builds, tests, signs (ed25519, private key in the HEUSK_SIGNING_KEY secret) and publishes the release. Installed copies check at startup and once a day (both on by default), download and verify the update, and restart into it at the next idle moment. The user only downloads the installer for the first install or a repair.

## 22. Logs and debug reports

- Heusk writes local log files (errors, warnings, state changes, timings, module failures) for debugging.
- Settings > Logs & diagnostics provides an "Export debug report" button that creates one file (zip) the user can share: logs, Heusk version, Windows version, hardware summary and non-sensitive settings.
- By default logs never contain transcripts, search queries, audio, screenshots, context profiles or preferences.
- Optional "detailed debug" mode may include transcripts temporarily: off by default, clearly indicated, switched off automatically on restart.
- Logs are size-limited and rotated; old logs are deleted automatically.
- Heusk never sends reports anywhere itself. The user reviews and shares them manually.

## 23. Stage 1 decisions

- Built-in optional LLM on CPU/RAM, no LM Studio (section 4). Screen reading: OCR and AI modes, switchable (section 13).
- Search: Google opened inside Heusk's own window, using QtWebEngine in an off-the-record profile (section 11).
- Page reading: possible later feature, not in the first version.
- One-time setup downloads (e.g. wake-word training resources) are accepted, provided setup stays automatic inside Heusk.
- CPU: AMD Ryzen 9 9950X3D.
- Main game: World of Warcraft Forever, the official Blizzard game (French client), borderless windowed fullscreen. Headset.
- Wake phrase: Hey Jarvis, French pronunciation with silent H ("ey Jarvis"). Training wizard: about 10 recordings, nothing else required.
- Quest commands read the WoW quest tracker area (section 13).
- Training recordings: kept (locally, encrypted, with permission) because the Mode B filter and retraining need them (section 7E).
- Disk space: about 3 GB base install (estimate; the CUDA 12 libraries for Whisper are about 1.2 GB compressed and more once unpacked, plus the Whisper model at about 1.6 GB, so the real figure may be higher, measured in Stage 7); about 7 GB with the optional LLM; Mode C training kit adds 2 GB or more temporarily (deleted after training by default). Accepted.
- Built-in LLM: optional, off by default, downloaded and installed with a button in Settings > Local AI (section 4). When enabled, it stays loaded in RAM (about 5.5 GB) for instant answers (user decision, Stage 4 planning).
- Clarification questions (section 10C): after asking one, Heusk listens for 5 seconds without needing the wake word, with the activation sound (user decision, Stage 4 planning).
- Whisper stays loaded in GPU memory (about 0.9 GB); Settings can switch to loading it per command (user decision, Stage 3).
- Stage 1 results (Dec 2026): wake-word Mode B confirmed as default (pretrained model reacts weakly to "ey Jarvis"; personal filter scores 0.69-0.96 on the user's voice). LLM: Qwen3.5-4B Q4_K_M (unsloth GGUF + BF16 mmproj) chosen over Qwen3-VL-4B: faster (about 15 s per 1280 px screenshot vs 16 s; 25 s vs 31 s full res), less RAM (about 5.5-6 GB at 16k context vs 7.3-8 GB), similar quality. Screenshots are downscaled to 1280 px wide by default. Whisper large-v3-turbo: 0.4-0.55 s per command on GPU (+0.9 GB VRAM); 4.8 s on CPU (fallback only). Primary monitor 1920x1080; V-Cache on logical CPUs 0-15, Heusk uses 16-31; French OCR installed; microphone is a HyperX QuadCast (desk mic).
- Quest commands: "Hey Jarvis, cherche la Xe quête sur mon écran" plus natural variations; two-pass recognition, no screen capture before the command (sections 5 and 13).
- Accepted recommendations: 30-50 Whisper hotwords plus fuzzy correction; optional 20-second normal-speech recording for the Mode B filter; Stage 1 LLM benchmark against newer small Qwen vision models.
- Search results are numbered for voice selection; ads and videos are excluded.
- Google cookies (0.6.3): only the consent refusal and the captcha exemption are kept between launches, encrypted; user agent = normal Chrome (section 11).
- Every Google search ends with "wow forever" (user decision, Stage 5), unless the user already said it.
- Local AI (version 0.5.11, user decisions): (1) Settings > Local AI has "Your instructions", added to its rules (default: French WoW Forever player, level 50 Paladin Protection tank, mixed French/English, keep names untranslated, prefer a Google search when unsure); they cannot change its answer format. (2) With each command it must interpret, it also receives local context: the 30 WoW vocabulary terms (wago.tools) closest to the sentence, the quests of the last quest tracker reading and the current task. (3) Search rewriting: a spoken search of 7 words or more is rewritten by the local AI into English keywords for Google (editable "Rewriting instructions", default from the user: "j'veux un guide pour farm les minerai au niveau 50 et metier 300" -> "best mining routes lvl 50 at 300"), then "wow forever" is added. Game names found in the vocabulary are kept exactly. Quest searches are never rewritten (French quest titles). This replaces the earlier "never translate" rule for long searches only; can be turned off. Adds about 2-4 s.
- Opening a result: by voice (the game has focus), Firefox comes to the front without keyboard focus; by a mouse click on a result in Heusk (the user is at the desktop), Firefox is focused immediately (user decision, Stage 5). Firefox is brought up as soon as its window answers (checked every 0.1 s).
- Google results are shown inside the main Heusk window (user decision, Stage 5): the window widens to the right (about 1000 px, remembered) when a search runs and shrinks back with "Close results".
- Noise suppression: RNNoise and DeepFilterNet, switchable.
- Updates: GitHub Releases, public repository; releases published automatically from the main branch, installed copies update themselves (section 21).
- After Stage 3 test: command recording starts after the wake word; low-confidence and invented Whisper text dropped; French unless clearly English; stricter single-word vocabulary correction (sections 5, 6C, 15).
- No Windows Firewall rule: the built-in LLM's isolation is ensured by design (llama-server bound to 127.0.0.1, no network code in screen/LLM modules). No administrator rights needed.
- No Firefox helper extension: links open with Firefox's standard new-tab command; focus behaviour tested in Stage 5.
- UI: stylish, polished design (section 9).
- Architecture documented on a Claude Whiteboard (modules, data flows, isolation boundaries), created at the end of Stage 1 and kept up to date.
- Focus: Heusk and Firefox may come to the front but never take keyboard focus (resolves the conflict between sections 8 and 17).
- Command understanding: rules first, LLM only as a fallback (section 4).
- Wake word: modes B (default) and C, selectable in Settings (section 7, B2).
- "Ok Jarvis" as a second wake phrase was tried in 0.6.4 and reverted in 0.6.5 (user decision). Reason, from the user's debug report: the pretrained model barely reacts to the user's "Ok Jarvis", so training lowered the base gate to 0.02 and the filter threshold to 0.30 (their minimums) and the filter learned speech-like clips; another person talking in the room then triggered many false activations (filter 0.52-0.95). Lesson: with Mode B, a second phrase must never lower the thresholds computed from "Hey Jarvis"; a phrase the pretrained model does not recognise needs Mode C. After the revert the user retrains "Hey Jarvis" with the setup wizard.
- Vocabulary: all quests (FR/EN), classes and specialisations, gaming slang, sourced from wago.tools (game DB2 tables, frFR/enUS) during development (section 5).
- Interface and documentation language: English.
- Speech recognition on the GPU, CPU fallback in Settings (section 15).
- Firefox is always on the second monitor; Heusk never moves it.
- Default keyboard shortcut: Ctrl+Alt+T.
- Short discreet sound (not speech) on activation and end of listening: quiet, soft low tones, volume setting (default 15 %), can be disabled.
- Window (after Stage 3 test): normal window with taskbar button, title bar, movable, resizable, remembers size/position; opens at startup and never auto-hides; X hides to tray. Heusk never takes focus by itself, but the user can click it to focus it.
- "Replay last command" control: edit and re-run the last command, optionally add corrections to the vocabulary; RAM only (section 9).
- Quest tracker restyled by EllesmereUI; reference capture in section 13.

**Your first response must be an architecture and planning review only. Wait for the user's answers and explicit approval before writing code or making changes to the system.**
## 24. Stage 1 test results (final, 14 December 2026)

These three tests are complete. The Stage 1 test recordings have been deleted. **The user will NOT redo these tests. Never ask the user to repeat them.**

Note: the Mode B thresholds (0.1 / 0.5) were measured without noise suppression. Heusk recalculates them automatically from the normal setup-wizard recordings (section 7A) passed through noise suppression, never through a separate test. Later stages reuse these results. Anything still unmeasured (false activations per hour, frame hitches in WoW, CPU pinning) is measured during normal use or in Stage 6, never with a dedicated user test session.

### System (all tests)

- Windows 11, build 10.0.26300. UI language French (fr_FR). OCR languages installed: en-US, fr-FR.
- GPU: NVIDIA GeForce RTX 3060 Ti, 8192 MiB, driver 616.92.
- CPU: 3D V-Cache (96 MB L3) on logical CPUs 0-15; frequency cores (32 MB L3) on logical CPUs 16-31. Heusk uses 16-31.
- Default microphone: HyperX QuadCast (desk microphone, not the headset).
- Primary monitor: 1920x1080.

### Test 1: pretrained "hey jarvis" model, user's silent-H pronunciation, no noise suppression

Scores on 10 recordings: 0.375, 0.187, 0.996, 0.033, 0.375, 0.264, 0.852, 0.420, 0.448, 0.866.
Detected: 3/10 at threshold 0.5, 7/10 at 0.3, 8/10 at 0.2.
Conclusion: the base model reacts to "ey Jarvis", but weakly and inconsistently. On its own it is not usable at the default threshold.

### Test 2: Mode B (pretrained model + personal voice filter)

- Training: 10 "Hey Jarvis" recordings + 20 s of normal speech -> 307 positive / 333 negative feature windows. Base gate 0.1, filter threshold 0.5.
- Hit test (about 1 minute, phrase said about 22 times, more than the planned 10): Mode B 22 detections, base >= 0.3: 19, base >= 0.5: 12. Filter scores on the user's phrase: 0.69-0.96, usually 0.85-0.95. Mode B fires about 0.1-0.2 s earlier than the base model alone.
- False-activation test: 0.6 min only, 0 false activations for all three methods. Too short to be conclusive. The user will not run a dedicated false-activation test again. Measure it during normal use with the false-activations-per-hour counter (section 7D).
- Decision: Mode B is the default and confirmed working. Mode C is not needed unless false activations in real use are too frequent.

### Test 3: built-in LLM (CPU only, 8 threads) and Whisper

The CPU pinning call failed in the test tool (a bug in the test's code, not a system limitation), so the LLM ran on unpinned cores. The comparison between models is still valid. Pinning is fixed and checked in Stage 6.

llama.cpp b13171, Windows CPU build, context 16384, llama-server on 127.0.0.1:

| Model | Load | RAM (idle -> peak) | 1280 px screenshot (cold) | Full res 1920x1080 | Generation |
|---|---|---|---|---|---|
| Qwen3-VL-4B Q4_K_M (Qwen official, 2381 MB + F16 mmproj) | 2.5 s | 7252 -> 8008 MB | 16.4 s (907 prompt tokens in 6.6 s) | 31.2 s (2067 tokens in 19.7 s) | 17.5-20.5 tok/s |
| **Qwen3.5-4B Q4_K_M (unsloth, 2613 MB + BF16 mmproj)** | 2.6 s | 5388 -> 5996 MB | **15.1 s** (911 tokens in 5.2 s) | **25.5 s** (2071 tokens in 15.2 s) | 19.5-20.2 tok/s |

Times are for a 200-token description. A shorter answer is faster: the image itself takes about 5 s at 1280 px. Both models correctly described the screen (window title, download progress, wallpaper, icons). Warm runs of the same image reuse the prompt cache and do not represent new screenshots.
Decision: **Qwen3.5-4B**. Screenshots are downscaled to 1280 px wide by default. RAM can be reduced with a smaller context than 16384.

Whisper large-v3-turbo, 4.0 s English test sentence ("Hey Jarvis, search the second quest on my screen."), transcribed perfectly, language detected en (1.00):

| Device | Load | Cold | Warm | VRAM |
|---|---|---|---|---|
| GPU, int8_float16 (CUDA 12: cuBLAS 12.9.2.10, cuDNN 9.29) | 1.6 s | 0.55 s | 0.37 s | +917 MB |
| CPU, int8, 8 threads | 1.5 s | 4.80 s | 4.79 s | - |

Decision: GPU by default. CPU is a fallback only (about 5 s per command).

### Test tools

Source code: `stage1_test/` in the GitHub repository fatalnero7-bit/heusk. Built by GitHub Actions; release tag `stage1-test`. Kept for reference only, not to be run again.

## 25. Stage 2 and 3 results (14 December 2026)

Both stages are complete and tested by the user. Repository: fatalnero7-bit/heusk, branch main.

### Stage 2: core application
- Python 3.12 + PySide6, built by GitHub Actions (PyInstaller), Inno Setup installer: per-user install in %LOCALAPPDATA%\Programs\Heusk, no administrator rights.
- Versioned install: Heusk.exe (launcher) starts app\<version>\HeuskCore.exe. An update is unpacked next to the running version and switched atomically; after 3 failed starts the launcher returns to the previous version.
- Windowless updater; packages accepted only with a valid ed25519 signature (private key: HEUSK_SIGNING_KEY Actions secret).
- Settings in %APPDATA%\Heusk (private to the Windows account; sensitive files also DPAPI-encrypted); logs in %LOCALAPPDATA%\Heusk\logs (5 x 2 MB, user content dropped unless detailed debug); debug report zip; single instance; tray icon.
- Tests: unit tests pass in CI. Focus test on the user's PC: PASSED (Heusk never took keyboard focus).

### Stage 3: voice system
- Audio: sounddevice (WASAPI, 48 kHz) -> RNNoise (from the pyrnnoise wheel) or DeepFilterNet (official libDF C API, built in CI) -> soxr to 16 kHz.
- Wake word: openWakeWord 0.6.0, Mode B. Shortcut: Windows RegisterHotKey (Ctrl+Alt+T). VAD: Silero (shipped with faster-whisper). Speech: faster-whisper large-v3-turbo on the GPU. Vocabulary correction: rapidfuzz.
- Setup wizard: one-time download (CUDA 12 DLLs from PyPI + Whisper model from Hugging Face, about 2.8 GB, SHA-256 checked, resumable), microphone check, 10 recordings, optional 20 s of speech, training, validation, permission to keep recordings.
- Vocabulary: 25,182 terms built from wago.tools (default product) plus slang, classes and specialisations (version 0.3.1).
- CPU pinning confirmed on the user's PC (affinity mask 0xffff0000 = logical CPUs 16-31).
- User tests: the wake word activates on the first try (personal filter scores 0.59-0.92, threshold 0.50); French commands are transcribed correctly (e.g. "Cherche la deuxième quête de mon écran").
- Bugs found in user tests and fixed (0.3.0-0.3.3): Whisper inventing text on silence; "guide" corrected into "guilde"; phantom re-activations (detector not fed while recording); the end of "Jarvis" cancelling listening. See sections 5, 6C and 15.
- Updates: releases 0.3.0 to 0.3.3 published automatically; the installed copy updated itself each time (first end-to-end update test passed).
- Window changes requested after testing: normal window with taskbar button, title bar, movable and resizable, opens at startup, never auto-hides; quieter activation sound with a volume setting (sections 6C, 8).

### Still to measure (during normal use or Stage 6, never in a dedicated user test)
- False activations per hour (counter in Settings > Wake word).
- Frame hitches in WoW from Whisper on the GPU; VRAM use while gaming.


## 26. Stage 4 (14 December 2026, version 0.4.0)

- Rule-based interpreter (heusk/brain/interpreter.py): French, English and mixed; accents and ordinals in any form. Intents: quest_search, web_search, open_link, open_site, read_screen, page_question (later feature), clear_session, cancel, help, remember, yes/no. 69 test phrases pass in CI.
- Session context (heusk/brain/context.py): RAM only, structured tasks (no wording kept), up to 3 tasks, 30 min inactivity timeout, follow-ups ("ouvre le premier lien", "trouve-moi une vidéo aussi"), a clarification question when two recent tasks could match (Heusk then listens 5 s without the wake word), Clear session, can be turned off. Only the plain-text query is passed on to search.
- Preference profile: off by default; "retiens que…" + spoken "oui" confirmation; DPAPI-encrypted; view, edit and delete in Settings > Privacy & context; never touched by Clear session.
- Optional local AI: Settings > Local AI > Download and install (llama.cpp b13171 CPU build + Qwen3.5-4B Q4_K_M + vision projector, about 3.5 GB, checksums); llama-server hidden on 127.0.0.1, 8 threads, CPUs 16-31, killed with Heusk (Windows job object); kept loaded when enabled; used only when the rules fail, with a forced JSON schema. Tested in CI with the real llama.cpp build and a tiny model.
- Stage 4 shows what was understood ("Understood: Google search …"); carrying it out is Stage 5.

### Stage 4 user tests and fixes (0.4.1-0.4.2)
- User tests: rules and local AI both work; local AI ready in about 2 s, a fallback answer takes about 4 s.
- Fixes: two commands in one sentence ("cherche talent paladin et ouvre le lien 2") are split on et/puis/and/then before a command verb and carried out in order; "trouve moins…" right after a search verb is read as "trouve-moi…" (frequent Whisper confusion); video wording ("une vidéo pour/qui explique…") is removed from the search text (video is a flag); the local AI keeps the user's language and words, never translates or adds words; the "Heard (FR/EN)" label follows the words actually recognised.
- Stable point: branch stable-0.4.0 (code) + release v0.4.0 (installer), kept unchanged.

## 27. Stage 5 (14 December 2026, version 0.5.0)

- Google: QtWebEngine pane inside the Heusk window, off-the-record profile (memory cache, no persistent cookies), Chromium without GPU, background networking/sync/pings disabled. The pane's only input is the query string. Consent answered "Tout refuser"/"Reject all". A script numbers organic results only (ads, video carousels, shopping, "People also ask" skipped; duplicates and Google-internal links skipped). Clicked results and "ouvre le lien N" open in Firefox. The window comes to the front without focus when results are ready.
- Firefox: found via the registry (App Paths) or the settings path; `firefox.exe -new-tab <url>` (http/https only); LockSetForegroundWindow before launching, then the Firefox window is raised with SWP_NOACTIVATE (never moved, resized or restored); lock released after 3 s.
- Quest tracker: rectangle drawn once in Settings > Search & Firefox (fractions of the primary monitor), "Test reading" button. Capture of that rectangle only, in RAM; upscaled 2x, brightest-channel contrast enhancement, Windows OCR fr-FR; parser tolerant to real OCR mistakes ("[52)", "(50+1", icons read as "Q)", "G)", "O", gold headers read with c for e); titles and zones corrected against the vocabulary; second transcription pass with tracker names when the spoken zone is not found.
- Screen reading: primary monitor only, RAM only; OCR by default, local AI description (1280 px, about 15 s) for "analyse" or when chosen in Settings.
- Tests in CI (Windows): numbering script on a Google-like page, link routing, isolation, Firefox URL safety, Windows OCR on rendered text, and the user's reference capture read with real French Windows OCR (6+ quests, quest 2 = "Un échantillon de Limon").
- To check on the user's PC in normal use: real Google layout, focus with WoW when Firefox opens and when results appear, OCR over changing game backgrounds.

## 28. Implementation prompt: rebuild Heusk from zero (state at version 0.5.11)

Use this section as instructions if the project must be rebuilt. It describes what was actually built and validated. Sections 1-24 stay the requirements; sections 25-27 are the stage reports; section 29 holds every test result. The rules in section 1 still apply: plan each stage first and wait for explicit approval before coding.

### A. Project and delivery
- Repository: GitHub `fatalnero7-bit/heusk` (public). Branch `main` = released code. Stable points (frozen branches, never deleted): `stable-0.4.0`, `stable-0.5.11`.
- Python 3.12, PySide6 6.10.3 (Essentials + Addons for QtWebEngine). Everything is built by GitHub Actions on `windows-latest` (the user has no development tools): tests, PyInstaller executables, Inno Setup installer.
- Executables: `Heusk.exe` (small launcher), `HeuskUpdater.exe` (windowless), `app\<version>\HeuskCore.exe` (the app, PyInstaller onedir), `HeuskFocusTest.exe` (test tool). Per-user install in `%LOCALAPPDATA%\Programs\Heusk`, no administrator rights. Installer compression `lzma2/fast`.
- Versioned install: an update is unpacked next to the running version and `current.txt` is switched atomically; `previous.txt` is kept; `pending.json` counts start attempts and the launcher returns to the previous version after 3 failed starts.
- Automatic releases: every push to `main` with a new number in `heusk/version.py` builds, tests, signs (ed25519, private key in the `HEUSK_SIGNING_KEY` Actions secret, public key in `heusk/core/update_check.py`) and publishes release `vX.Y.Z` with a short `release_notes.md`. Installed copies check at startup (after 20 s) and daily, download, verify the signature, and restart into the update at the next idle moment.
- CI speed: the French Windows OCR language (`Add-WindowsCapability Language.OCR~~~fr-FR`) takes about 15 min to install, so it only runs when OCR/tracker code or tracker test images change. A normal build takes about 9 minutes. Failing tests are written as GitHub annotations (readable without a login).
- A "Rebuild vocabulary" option of the build workflow (manual run) regenerates the vocabulary from wago.tools, bumps the patch version and publishes automatically.
- Settings: `%APPDATA%\Heusk\settings.json` (unknown keys ignored, missing keys default, corrupt file set aside). Logs: `%LOCALAPPDATA%\Heusk\logs` (5 x 2 MB; lines with user content tagged `sensitive` are dropped unless "detailed debug", which is off again after a restart). Debug report: zip on the Desktop. Sensitive files (voice filter, recordings, preferences) are DPAPI-encrypted.
- The whole process is pinned to logical CPUs 16-31 (`SetProcessAffinityMask` with the process handle as a pointer-sized value; the Stage 1 bug passed it as a 32-bit int).

### B. Window and focus
- Normal Windows window: taskbar button, dark title bar (DWM), movable, resizable, size/position remembered, opens at startup and never hides itself; the title-bar X hides to the tray (tray menu: Show, Mute, Settings, Exit). Single instance (a second launch shows the window).
- Heusk never takes keyboard focus by itself: it is shown and raised only with `SW_SHOWNOACTIVATE` / `SetWindowPos(..., SWP_NOACTIVATE)`. The user may click it to focus it. Dialogs the user opens (Settings, Replay editor, wizard) may take focus.
- Any extra full-screen window opened from the modal Settings dialog (e.g. the quest tracker area selector) must itself be `ApplicationModal`, raised and activated, or it receives no clicks.
- Dark theme, amber accent `#E8A23A`, Segoe UI Variable; states shown with a coloured orb; results list; footer shows the session context; "Edit & run again" (replay, optional vocabulary word); "Clear session".

### C. Voice pipeline
- Microphone: `sounddevice` (WASAPI) 48 kHz mono float32, 480-sample frames → noise suppression → `soxr` to 16 kHz → int16 chunks of 1280 samples (80 ms). Mute closes the stream. Device loss (no audio for 2 s) → retry every 2 s with a PortAudio re-initialisation.
- Noise suppression: RNNoise (`rnnoise.dll` from the `pyrnnoise` wheel, used through ctypes) or DeepFilterNet (official libDF C API `df.dll` built in CI with `cargo build --release -p deep_filter --features capi` at commit `7b14b89`, model `DeepFilterNet3_onnx.tar.gz`). Strength = dry/wet mix (RNNoise) or attenuation limit 6-60 dB (DeepFilterNet). Falls back to RNNoise, then off.
- Wake word Mode B: openWakeWord 0.6.0 pretrained `hey_jarvis` as a gate + personal logistic-regression filter (openWakeWord custom-verifier features) trained on the user's ~10 clips and optional 20 s of normal speech. Thresholds computed from the user's clips: gate = 0.5 x 20th percentile of clip peaks (0.02-0.1); filter 0.5, lowered (never below 0.3) until 9/10 clips pass. 2 s ignore period, applied only after a real command.
- **The wake-word detector must receive every audio chunk, also while a command is recorded** (otherwise its memory keeps the old "Hey Jarvis" and it re-activates by itself 2-5 times).
- Command recording starts after the wake word. Speech already going on when listening starts is the end of "Jarvis": skipped and trimmed if it stops within 0.6 s, treated as the command if longer. Silero VAD (the ONNX model shipped in faster-whisper, 512-sample windows + 64 context): 3 s to start, ends after a pause of 1.5 s (user decision 0.6.2, adjustable 0.5-3 s in Settings > Shortcut, so the user can think while speaking), 15 s max, under 0.3 s of speech = no command. Activation and end sounds: soft 440/554 Hz tones with a smooth envelope, volume setting (default 15 %).
- Shortcut: `RegisterHotKey` (Ctrl+Alt+T, MOD_NOREPEAT) on its own message-loop thread; pressing it while listening cancels.
- Whisper: faster-whisper 1.2.1, large-v3-turbo (`mobiuslabsgmbh/faster-whisper-large-v3-turbo`), GPU int8_float16, CPU int8 fallback, kept loaded by default. CUDA 12 DLLs come from the PyPI wheels `nvidia-cublas-cu12 12.9.2.10` and `nvidia-cudnn-cu12 9.29.0.40`; they and the model are downloaded once inside Heusk (wizard, SHA-256 checked, resumable) because GitHub release files are limited to 2 GB. The CUDA folder must be added to the DLL path before faster-whisper is imported.
- Language: French unless the English probability is more than twice the French one. Segments with no-speech > 0.6 or avg log-prob < -1 are dropped, and known Whisper inventions on silence are filtered ("Sous-titrage Société Radio-Canada", "Merci d'avoir regardé", "Thanks for watching"…). The displayed FR/EN label comes from the recognised words.
- Vocabulary (`heusk/data/vocab_wow.json`, 25,153 terms): wago.tools tables `QuestV2CliTask`, `AreaTable`, `Map`, `ChrClasses`, `ChrSpecialization` (frFR + enUS) + hand-made slang, classes, specialisations; 50 hint words for Whisper; user words in `%APPDATA%\Heusk\vocabulary.txt`. Correction with rapidfuzz: multi-word spans at 86; a single word only into a long single-word term (8+ letters) at 92; command words are never corrected and never absorbed at the edge of a span ("guide" must never become "guilde").
- Setup wizard: speech components download, microphone level check, 10 x 2.5 s "Hey Jarvis" recordings with quality checks (too quiet, clipped, too short or long), optional 20 s of speech, training, validation (≥ n-2 recognised), permission to keep the recordings (encrypted). Live test, false-activation counter (per hour of listening), reset calibration, delete recordings.

### D. Understanding commands
- Rules first (`heusk/brain/interpreter.py`), French/English/mixed, accents and any ordinal form. Intents: quest_search, web_search, open_link, open_site, read_screen, page_question, clear_session, cancel, help, remember, yes/no.
- Lessons built into the rules: "trouve moins…" right after a search verb = "trouve-moi…"; "ouvrez" is an open verb; "lien" is often heard as "gain", "bien", "lin"; two commands in one sentence are split on et/puis/and/then before a command verb; video wording ("une vidéo pour/qui explique…") is removed from the search text (video is a flag).
- Session context (RAM only): up to 3 structured tasks, 30 min timeout, follow-ups, a clarification question when two recent tasks could match (then 5 s of listening without the wake word). "Open link N" always uses the latest task that has numbered results; a failed quest search never becomes the current task.
- Preferences: off by default, saved only after "retiens que…" + a spoken "oui", DPAPI-encrypted, editable in Settings.
- Local AI (optional, off by default): llama.cpp `b13171` Windows CPU build (`llama-server`, 127.0.0.1, random port, 8 threads, `-ngl 0`, no console window, Windows job object so it dies with Heusk) + Qwen3.5-4B Q4_K_M + mmproj (unsloth), downloaded from Settings, kept loaded when enabled. Used only when the rules fail, with a JSON schema answer and `enable_thinking: false`. Its system prompt receives the user's own instructions (Settings), the 30 closest vocabulary terms, the last quest-tracker reading and the current task. A quest_search answer is rejected unless the user said "quête/quest". It keeps the user's words (no translation) for command understanding.
- Search rewriting: a spoken search of 7+ words is rewritten by the local AI into English keywords (user prompt and example in Settings), keeping vocabulary names exactly; quest searches are never rewritten.

### E. Carrying out commands
- Google: QtWebEngine pane inside the Heusk window (the window widens to about 1000 px; "Close results" shrinks it). Off-the-record profile, memory cache, no persistent cookies; Chromium flags `--disable-gpu --disable-gpu-compositing --disable-background-networking --disable-component-update --disable-sync --no-pings` set before QApplication; `QtWebEngineWidgets` imported before QApplication. The pane only accepts the query string. URL `google.com/search?q=…&hl=fr&pws=0`. Consent prompt answered "Tout refuser"/"Reject all". Every search ends with "wow forever".
- Result numbering script (Google's layout changes often; all of these were needed with the real page in December 2026):
  - result titles are `h3` or `[role=heading][aria-level=3]`; a heading with no link of its own is not a result (AI overview);
  - the website link may be anywhere in the result block (Google wraps titles in its own links): search the whole block;
  - Google redirect links `/url`, `/goto`, `/aclk`…: take the real address from any parameter; if hidden, keep the redirect and resolve it from Heusk without cookies (no-follow request, read `Location` or the meta/script redirect) before Firefox opens the real site;
  - skip only clearly identified blocks: ads (`#tads`, `[data-text-ad]`, aria "Sponsorisé/Annonce"), video carousels, "People also ask", AI overview, and sections whose title is "Vidéos", "Vidéos courtes", "Autres questions posées", "Images", "Actualités" (and English); never skip broad layout classes;
  - number again after 1 s and 3 s; badges are 22 px amber circles that never stretch; if nothing is numbered, log counts and link kinds (never the query).
- Navigation routing in the pane (every main-frame navigation, not only clicks): websites and Google redirects → Firefox; Google sign-in/account pages → blocked; all other Google pages (results, tabs, `/sorry`, `/httpservice` checks, consent) stay. A navigation Heusk blocks must not count as a failed load and must never erase the numbered results.
- Firefox: found via App Paths registry or the settings path; `firefox.exe -new-tab <url>` (http/https only; `javascript:`, `file:`, `data:` refused). By voice: `LockSetForegroundWindow` before, Firefox raised with `SWP_NOACTIVATE`, lock released after 1.5 s. By a mouse click on a result: `AllowSetForegroundWindow` then `SetForegroundWindow` (Firefox focused). The Firefox window is checked every 0.1 s and is never moved, resized or restored.
- Quest tracker: rectangle drawn once (fractions of the primary monitor); capture of that rectangle only, RAM only; upscaled 2x; two image filters (brightest-channel contrast stretch, and plain) read with Windows OCR fr-FR (`winrt` packages, `DataWriter` → `SoftwareBitmap` BGRA8); the reading with the most quests wins.
- Tracker parser rules learned from real OCR: level tags read as `[52)`, `(50)`, `(50+1`; icons read as `?`, `@`, `O`, `Q)`, `G)` (sometimes alone on a line); gold zone headers read with c for e ("Hautcs-tcrrcs Arathics") → left-aligned lines are headers, names corrected against the vocabulary at 75; objective lines start with "-" or contain a counter ("1/2") or "À rendre"; wrapped titles are joined; "(Élite)", "(Donjon)"… removed; "..." kept as part of the title (".." / "…" + 1-2 stray characters from the ∨ arrow normalised to "..."); "L'" added only when the vocabulary confirms it ("La", "Le", "Les", "Larion" stay); an unknown empty header cut off at the bottom is dropped. Query = title + " wow forever" (+ " video"). If the spoken zone is not found, the same command audio is re-transcribed with the tracker names as hints.
- Screen: primary monitor only, RAM only; OCR by default; local AI description (PNG 1280 px, about 15 s) for "analyse" or when chosen in Settings; buffers released after use.

### F. Stage 6 additions (0.6.0)
- Performance monitor (`heusk/core/perf.py`): every 5 minutes one log line of numbers only (Heusk CPU % of one core and of the machine, RAM, GPU VRAM and load via NVIDIA's nvml.dll, WoW running = a Blizzard `GxWindowClass` window); 24 h kept in RAM; summary in Settings > Logs & diagnostics and in the debug report. Each transcription logs its duration; the local AI logs its process affinity mask (expected 0xffff0000).
- Isolation rules enforced by tests: only `core/update_check.py`, `speech/components.py`, `brain/llm.py` and `ui/google_pane.py` may import network code (`urllib.parse` and the single-instance local pipe excepted); understanding, context, tracker parsing, audio, wake word and OCR run with network access blocked.
- Connection audit (`heusk/core/netwatch.py`, 0.6.1, user request): every 30 s Windows' TCP table (IPv4 + IPv6) is read for Heusk and every program it started (local AI engine, Chromium of the Google pane); destinations named by reverse DNS (cached, names only) and classified: Google (search), GitHub (updates, engine download), PyPI, Hugging Face (downloads), else "unrecognised". Logged every 5 minutes, shown in Settings > Logs & diagnostics and in the debug report, with the local AI engine's count of outside connections (expected 0). Chromium runs with `--disable-quic` so its traffic is TCP and visible.
- Exclusive fullscreen: Heusk is designed for borderless windowed fullscreen. In exclusive fullscreen, Windows may minimise the game when another window comes to the front, and screen captures may be black; this cannot be guaranteed and is not supported.
- Frame hitches from Whisper on the GPU are not measured (user decision: ignored); the CPU fallback stays available in Settings.

## 29. Test results (all stages, 14-15 December 2026)

Most important section for a restart: what was proven, where, and what is still unmeasured.

### Automatic tests (GitHub Actions, Windows): 116 passing at 0.5.11
| Area | What is proven |
|---|---|
| Settings, logs, updates | defaults and corrupt-file recovery; old settings files migrated (window stays open); sensitive log lines dropped; newest valid release chosen; tampered or wrongly signed update refused; update switch, failed package and rollback after 3 failed starts; DPAPI round trip |
| Noise suppression | RNNoise and DeepFilterNet load and reduce noise |
| VAD | end of a spoken command detected; silence after the wake word = "timeout", never a command; wake-word tail skipped, one-breath command kept |
| Wake word | training on 10 synthetic "Hey Jarvis" voices: ≥ 8/10 detected, 0 false on normal speech; detector fed during recording |
| Whisper | full pipeline on CPU (tiny model) transcribes an English sentence; invented-phrase filter; FR/EN label |
| Vocabulary | "fosse oyeuse" → "Fossoyeuse"; "guide" stays "guide"; relevant terms for the local AI |
| Interpreter | 69+ French/English/mixed phrases including the real mishearings ("trouve moins…", "Ouvrez le deuxième gain"), compound commands |
| Context | all section 10G checks; open link uses the task with results; failed quest task dropped; search gets only the query; preferences separate and confirmed; every search ends with "wow forever" |
| Local AI | real llama.cpp b13171 + tiny model: schema-valid command with instructions/context; rewrite returns keywords |
| Google pane | numbering on a Google-like page (ads, video carousels, titled "Vidéos" section, AI overview, People also ask, duplicates skipped; Google-wrapped titles and `/goto` links kept); navigation routing; redirect resolved without cookies |
| Firefox | only http/https opened |
| Quest tracker | the user's two reference captures read with real French Windows OCR: capture 1 → ≥ 6 quests, quest 2 = "Un échantillon de Limon…"; capture 2 (Un'Goro) → ≥ 8 quests including the green "La nourriture de Lar'korwi" and red "... et un échantillon de Limon", no wrong "L'"; synthetic OCR-mistake cases |

### Tests on the user's PC (Windows 11, Ryzen 9 9950X3D, RTX 3060 Ti, HyperX QuadCast)
| Test | Result |
|---|---|
| Stage 1: pretrained wake word on "ey Jarvis" | weak: 3/10 at 0.5, 8/10 at 0.2 → Mode B chosen |
| Stage 1: Mode B filter | 22/22 detections, filter scores 0.69-0.96 |
| Stage 1: Whisper large-v3-turbo | GPU 0.37-0.55 s per 4 s command, +917 MB VRAM; CPU 4.8 s |
| Stage 1: local AI | Qwen3.5-4B Q4_K_M: load 2.6 s, 5.4-6 GB RAM at 16k context, 1280 px screenshot 15.1 s, about 20 tokens/s |
| Focus test tool (Stage 2) | PASSED: Heusk never took keyboard focus |
| Automatic updates | every release from 0.3.0 to 0.5.11 installed itself |
| Wake word in real use (0.3.3+) | activates on the first try; filter scores 0.59-0.92 (threshold 0.50) |
| Speech | French commands transcribed correctly; occasional mishearings (e.g. "paladin" heard as "pas le d'un") are corrected with "Edit & run again" |
| CPU pinning | confirmed: affinity mask 0xffff0000 (logical CPUs 16-31) |
| Local AI in real use | ready in 2.6-3.1 s; fallback answer about 4 s; free French phrasing understood |
| Quest tracker (0.5.3) | all 9 visible quests and the zone names read correctly |
| Google pane | WoW kept keyboard focus when results appeared; numbered results; links open in Firefox by voice and by click |
| User verdict at 0.5.11 | "happy with current results" |
| "Ok Jarvis" (0.6.4) | FAILED in real use: thresholds dropped to 0.02/0.30, many false activations when another person spoke; reverted to the 0.6.3 code as 0.6.5 |

### Stage 6 automatic tests (0.6.0-0.6.1, Windows CI): 123 passing
| Area | What is proven |
|---|---|
| Network isolation | network code exists only in the 4 allowed modules (code scan) |
| No network during work | understanding, context, vocabulary, tracker parsing, RNNoise, wake word, VAD and Windows OCR make no connection (connections blocked and recorded) |
| Nothing on disk | a full spoken command (TTS → Whisper) leaves no audio/image file and its text is in no file; default logs have no words |
| Deletion | wake-word recordings and preferences are encrypted on disk (text not readable) and gone after deletion |
| Session context | RAM only: the module has no file access |
| Performance monitor | numbers only, summary serialisable |
| Connection audit (0.6.1) | destinations classified (Google, GitHub, PyPI, Hugging Face, unrecognised); on Windows, a real outgoing connection of the process is seen in the connection table |

### Not measured yet (Stage 6, during normal use only, never a dedicated test session)
- False activations per hour (counter in Settings > Wake word).
- Frame hitches in WoW caused by Whisper on the GPU: not measured (user decision). VRAM use while gaming: measured by the performance monitor in normal use.
- Focus when Firefox opens a link by voice with WoW in the foreground (confirmed for the Google pane, to confirm for Firefox).
- CPU/RAM/GPU use of Heusk at idle and while gaming: performance monitor, read from a debug report after normal use.
- Uninstaller deleting user data: not testable automatically (manual check at Stage 7).
- Connections of Heusk, the local AI engine and the Google pane in real use: connection audit, read from a debug report after normal use (the local AI engine should have 0 outside connections).
