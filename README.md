# Sparshank

**Sparshank** is an accessible, audio-first Braille keyboard and examination web application built for visually impaired students. It turns a standard numeric keypad (or regular number keys) into a 6-dot Braille input device paired with real-time voice prompting, a live tactile Braille cell visualizer, automatic unanswered-question review mode, and instant automated grading.

---

## Key Features

- **6-Dot Numpad Braille Input (Python-Driven)**
  - Maps standard keyboard/numpad keys (`7, 4, 1, 9, 6, 3`) directly to Braille dots `1–6`.
  - Decodes Grade-1 English Braille letters (`a–z`) and punctuation (`,`, `.`, `!`, `?`) on the Flask backend (`BRAILLE_MAP`), with live candidate character preview as dots are toggled.
- **Reliable Dual-Layer Text-to-Speech (TTS)**
  - **Windows Desktop:** Uses `SAPI.SPVoice` (`comtypes`) on a dedicated COM-initialized worker thread with instant mid-speech interruption (`interrupt=True`) when switching questions or modes.
  - **Cross-Platform / Cloud Fallback:** Falls back to `pyttsx3` on desktop or the browser's `window.speechSynthesis` API automatically when server-side TTS is unavailable (e.g., Linux cloud deployments).
- **Braille Mode & Numeric Mode**
  - Press `/` to switch seamlessly between **Braille Mode** (letter & punctuation entry) and **Numeric Mode** (direct digit entry with spoken digit confirmation).
- **Accessible Exam Workflow**
  - Automatic voice welcome and readout of Question 1 on launch.
  - Spoken feedback when advancing (`+`), going back (`-`, including reading any saved answer), repeating the question (`*`), or reading back your typed answer (`5` in Braille mode, `Enter` in Numeric mode).
  - **Review Mode:** Automatically collects any skipped/unanswered questions at the end of the pass and walks the student through only those questions while preserving previously saved answers.
  - **5-Minute Exam Timer:** Speaks a 1-minute warning at `01:00` and auto-submits the current answer when time expires.
- **Landing Portal & Role-Based Login**
  - Clean landing page with **Student Login** and **Teacher Login** tabs plus one-click demo credential fill.
  - **Teacher Question Studio:** Add custom questions with multiple comma-separated accepted answers (e.g., `10, ten` or `delhi, new delhi`), remove questions, or reset to defaults.
- **Minimalist High-Contrast UI**
  - Live 2×3 Braille cell visualizer showing active dots (`1–6`), dot array, and decoded character preview.
  - Numbered question stepper showing current, answered, and remaining questions.
  - End-of-exam summary screen with total score, grade (`Excellent`, `Good`, `Needs improvement`), and a question-by-question answer breakdown.

---

## Demo Credentials

| Role | Username | Password | Access |
| :--- | :--- | :--- | :--- |
| **Student** | `student` | `sparshank123` | Braille & Numeric exam interface |
| **Teacher** | `teacher` | `sparshank123` | Teacher Question Studio (create/remove questions & accepted answers) |

---

## Keyboard Controls

| Key / Numpad | Mode | Action |
| :--- | :--- | :--- |
| `7`, `4`, `1` | Braille | Dots `1`, `2`, `3` (left column) |
| `9`, `6`, `3` | Braille | Dots `4`, `5`, `6` (right column) |
| `Enter` | Braille | Decode dot pattern into character & speak it |
| `Enter` | Numeric | Read current answer aloud |
| `0` or `Space` | Braille | Insert space |
| `.` or `Backspace` | Braille | Clear pending Braille dots (if active), or delete last character |
| `5` | Braille | Read current answer aloud |
| `/` | Both | Toggle between **Braille Mode** and **Numeric Mode** |
| `*` | Both | Repeat current question aloud |
| `+` | Both | Save answer and go to next question (or enter Review Mode / finish) |
| `-` | Both | Go to previous question |
| `R` | Summary | Start a new exam |

### Braille Numpad Layout

```text
  Left Column       Right Column
  [ 7 ] Dot 1       [ 9 ] Dot 4
  [ 4 ] Dot 2       [ 6 ] Dot 5
  [ 1 ] Dot 3       [ 3 ] Dot 6
```

---

## Project Structure

```text
Braille Keyboard/
├── app.py               # Vercel zero-config Flask entrypoint exporting `app`
├── backend.py           # Flask server, Braille decoder, SpeechEngine, signed session exam state & scoring
├── templates/
│   └── index.html       # Minimalist accessible UI, global keyboard handler, Braille cell visualizer, Web Speech fallback
├── requirements.txt     # Python dependencies
├── .gitignore
└── README.md
```

---

## Quick Start (Clone & Run Locally)

### Prerequisites
- **Python 3.10+** (tested on Python 3.12)
- Modern web browser (Google Chrome, Microsoft Edge, or Firefox)
- Windows SAPI5 voices (built into Windows) for native server TTS, or browser Web Speech API on macOS/Linux

### 1. Clone the Repository

```bash
git clone <your-repo-url>
cd <repo-folder>
```

### 2. Create a Virtual Environment (Recommended)

**Windows (PowerShell):**
```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
```

**macOS / Linux:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install Dependencies

```bash
pip install -r requirements.txt
```

### 4. Run the Application

```bash
python backend.py
```

### 5. Open in Browser

Navigate to:
```text
http://127.0.0.1:5000
```

> **Stateless & Multi-User Ready:** Exam state (`braille_buffer`, `current_question`, `answers`, `input_mode`, `review_mode`) is stored in signed Flask session cookies (`SECRET_KEY`), so multiple users can run exams simultaneously and serverless deployments never lose progress between requests.

---

## Deploy to Vercel

Sparshank uses Vercel's zero-config Flask detection via [app.py](app.py):

1. Push this repository to GitHub.
2. Import the repository in [vercel.com/new](https://vercel.com/new) (Framework Preset: **Flask** or **Other**).
3. *(Optional)* Add an environment variable `SECRET_KEY` (any random string) under **Project Settings → Environment Variables**.
4. Click **Deploy**.

On Vercel (serverless Linux), `backend.py` automatically skips the desktop `SpeechEngine` thread and routes all voice prompts to the visitor's browser via `window.speechSynthesis`.

*(For Render or other traditional Python hosts, you can also run `gunicorn backend:app`.)*

---

## Backend API Endpoints

| Endpoint | Method | Purpose |
| :--- | :--- | :--- |
| `/` | `GET` | Serves Sparshank landing, teacher studio, and student exam UI |
| `/api/auth/me` | `GET` | Returns current signed-in user session |
| `/api/auth/login` | `POST` | Authenticates `student` or `teacher` demo account |
| `/api/auth/logout` | `POST` | Clears current user & exam session |
| `/api/teacher/questions` | `GET` / `POST` | Lists or saves custom exam questions & accepted answers (teacher only) |
| `/api/teacher/reset` | `POST` | Restores default 5 demo questions (teacher only) |
| `/api/init` | `POST` | Resets exam state and speaks welcome + Question 1 |
| `/api/braille/add_dot` | `POST` | Adds dot `1–6` to buffer and returns live character preview |
| `/api/braille/process` | `POST` | Converts buffered dots via `BRAILLE_MAP`, speaks character, clears buffer |
| `/api/braille/clear` | `POST` | Clears pending Braille dot buffer |
| `/api/mode/toggle` | `POST` | Switches between `BRAILLE` and `NUMERIC` input modes |
| `/api/question/repeat` | `POST` | Repeats the active question aloud |
| `/api/question/next` | `POST` | Saves answer and advances to next question, Review Mode, or final score |
| `/api/question/previous` | `POST` | Navigates to the previous question with saved answer |
| `/api/question/goto` | `POST` | Jumps to a specific question index |
| `/api/answer/read` | `POST` | Speaks the current answer field aloud |
| `/api/speak` | `POST` | Speaks arbitrary feedback text |
| `/api/exam/finish` | `POST` | Saves current answer and computes final score (used on timer expiry) |

---

## Demo Question Set

The current showcase includes 5 preset questions covering both **Braille** and **Numeric** entry:
1. *What is 5 plus 5?* (`10`)
2. *What is the capital of India?* (`delhi`)
3. *How many legs does a spider have?* (`8`)
4. *Type the year we are in.* (`2026`)
5. *What is the color of the sky?* (`blue`)
