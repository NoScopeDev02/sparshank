# backend.py - Sparshank Flask Backend with Braille Logic & Speech Engine
# 
# BACKEND RESPONSIBILITIES:
# 1. Braille Pattern Recognition - Converts dot combinations to characters
# 2. Text-to-Speech Engine - Speaks questions, characters, and answers aloud
# 3. Exam State Management - Tracks questions, answers, progress
# 4. Score Calculation - Evaluates answers and computes final grade
# 5. Session Data - Maintains braille buffer and input mode per user
#
# FRONTEND (JS) RESPONSIBILITIES:
# 1. Keyboard Event Capture - Detects numpad and keyboard presses
# 2. UI Updates - Timer countdown, tactile Braille visualizer, minimalist feedback
# 3. API Communication - Sends requests to backend endpoints
# 4. User Interaction - Mode switching, navigation between questions

from flask import Flask, render_template, request, jsonify, session
from flask_cors import CORS
import threading
import queue
import os
import re
import sys
import ctypes

try:
    import comtypes.client
except ImportError:
    comtypes = None

try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
IS_SERVERLESS = bool(os.environ.get('VERCEL') or os.environ.get('AWS_LAMBDA_FUNCTION_NAME'))

app = Flask(__name__, template_folder=os.path.join(BASE_DIR, 'templates'))
app.secret_key = os.environ.get('SECRET_KEY', 'sparshank-accessible-braille-exam-secret-key')
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_HTTPONLY'] = True
CORS(app, supports_credentials=True)

PUNCTUATION_NAMES = {
    ',': 'comma',
    '.': 'period',
    '!': 'exclamation mark',
    '?': 'question mark',
}

SVSFlagsAsync = 1
SVSFPurgeBeforeSpeak = 2
SVSFIsNotXML = 16

# --- ROBUST AUDIO ENGINE ---
class SpeechEngine:
    def __init__(self, enabled=True):
        self.msg_queue = queue.Queue()
        self.is_running = enabled
        self.available = False
        self._lock = threading.Lock()
        self._generation = 0
        self._ready_event = threading.Event()
        self._init_error_logged = False
        if not enabled:
            self._ready_event.set()
            return
        self.worker_thread = threading.Thread(target=self._worker, daemon=True)
        self.worker_thread.start()
        self._ready_event.wait(timeout=2.0)

    def _create_sapi_voice(self):
        if sys.platform != 'win32' or comtypes is None:
            return None
        voice = comtypes.client.CreateObject("SAPI.SPVoice")
        # Verify at least one voice token exists before marking available
        if voice.GetVoices().Count == 0:
            raise RuntimeError("No SAPI5 voices installed")
        voice.Rate = 1
        voice.Volume = 100
        return voice

    def _create_pyttsx3_engine(self):
        if pyttsx3 is None:
            return None
        engine = pyttsx3.init()
        engine.setProperty('rate', 165)
        engine.setProperty('volume', 1.0)
        return engine

    def _init_backend(self):
        if sys.platform == 'win32' and comtypes is not None:
            try:
                return 'sapi5', self._create_sapi_voice()
            except Exception as e:
                if not self._init_error_logged:
                    print(f"⚠️ SAPI5 init failed ({e}), trying pyttsx3 fallback")
                    self._init_error_logged = True
        if pyttsx3 is not None:
            try:
                return 'pyttsx3', self._create_pyttsx3_engine()
            except Exception as e:
                if not self._init_error_logged:
                    print(f"⚠️ Speech init failed (falling back to browser TTS): {e}")
                    self._init_error_logged = True
        return None, None

    def _worker(self):
        com_initialized = False
        if sys.platform == 'win32':
            try:
                ctypes.windll.ole32.CoInitialize(None)
                com_initialized = True
            except Exception:
                pass

        backend_kind, driver = self._init_backend()
        self.available = driver is not None
        self._ready_event.set()

        try:
            while self.is_running:
                try:
                    item_gen, text = self.msg_queue.get(timeout=0.5)
                except queue.Empty:
                    continue

                try:
                    # Skip stale utterances superseded by a newer interrupt
                    if item_gen < self._generation:
                        continue

                    if driver is None:
                        backend_kind, driver = self._init_backend()
                        self.available = driver is not None
                        if driver is None:
                            continue

                    print(f"🔊 Speaking: {text}")
                    if backend_kind == 'sapi5':
                        driver.Speak(text, SVSFlagsAsync | SVSFIsNotXML)
                        while self.is_running:
                            if self._generation > item_gen:
                                driver.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                                break
                            if driver.WaitUntilDone(50):
                                break
                    else:
                        driver.say(text)
                        driver.runAndWait()
                except Exception as e:
                    self.available = False
                    driver = None
                    backend_kind = None
                    if not self._init_error_logged:
                        print(f"⚠️ Speech error (falling back to browser TTS): {e}")
                        self._init_error_logged = True
                finally:
                    self.msg_queue.task_done()
        finally:
            if backend_kind == 'sapi5' and driver is not None:
                try:
                    driver.Speak("", SVSFlagsAsync | SVSFPurgeBeforeSpeak)
                except Exception:
                    pass
            elif backend_kind == 'pyttsx3' and driver is not None:
                try:
                    driver.stop()
                except Exception:
                    pass
            if com_initialized:
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except Exception:
                    pass

    def speak(self, text, interrupt=False):
        if not text or not self.is_running:
            return
        with self._lock:
            if interrupt:
                self._generation += 1
                with self.msg_queue.mutex:
                    drained = len(self.msg_queue.queue)
                    self.msg_queue.queue.clear()
                    self.msg_queue.unfinished_tasks = max(0, self.msg_queue.unfinished_tasks - drained)
            self.msg_queue.put((self._generation, str(text)))

audio = SpeechEngine(enabled=not IS_SERVERLESS)

# --- BRAILLE CONFIGURATION ---
BRAILLE_MAP = {
    (1,): 'a', (1, 2): 'b', (1, 4): 'c', (1, 4, 5): 'd', (1, 5): 'e',
    (1, 2, 4): 'f', (1, 2, 4, 5): 'g', (1, 2, 5): 'h', (2, 4): 'i', (2, 4, 5): 'j',
    (1, 3): 'k', (1, 2, 3): 'l', (1, 3, 4): 'm', (1, 3, 4, 5): 'n', (1, 3, 5): 'o',
    (1, 2, 3, 4): 'p', (1, 2, 3, 4, 5): 'q', (1, 2, 3, 5): 'r', (2, 3, 4): 's',
    (2, 3, 4, 5): 't', (1, 3, 6): 'u', (1, 2, 3, 6): 'v', (2, 4, 5, 6): 'w',
    (1, 3, 4, 6): 'x', (1, 3, 4, 5, 6): 'y', (1, 3, 5, 6): 'z',
    (2,): ',', (2, 5, 6): '.', (2, 3, 5): '!', (2, 3, 6): '?'
}

QUESTIONS = [
    "Question 1. What is 5 plus 5?",
    "Question 2. What is the capital of India?",
    "Question 3. How many legs does a spider have?",
    "Question 4. Type the year we are in.",
    "Question 5. What is the color of the sky?"
]

CORRECT_ANSWERS = ["10", "delhi", "8", "2026", "blue"]

def new_exam_state():
    return {
        'current_question': 0,
        'answers': [''] * len(QUESTIONS),
        'braille_buffer': [],
        'input_mode': 'BRAILLE',
        'review_mode': False,
        'unanswered_questions': [],
        'review_index': 0,
        'completed': False
    }

def get_exam_state():
    state = session.get('exam_state')
    if not isinstance(state, dict) or 'answers' not in state or len(state['answers']) != len(QUESTIONS):
        state = new_exam_state()
        session['exam_state'] = state
    return state

def save_exam_state(state):
    session['exam_state'] = state
    session.modified = True

def get_answered_indices(state):
    return [i for i, ans in enumerate(state['answers']) if str(ans).strip()]

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/init', methods=['POST'])
def init_exam():
    state = new_exam_state()
    save_exam_state(state)
    speech = f"Welcome to Sparshank Accessible Exam System. {QUESTIONS[0]}"
    audio.speak(speech, interrupt=True)
    return jsonify({
        'question': QUESTIONS[0],
        'question_num': 0,
        'total_questions': len(QUESTIONS),
        'existing_answer': '',
        'answered_list': [],
        'review_mode': False,
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/speak', methods=['POST'])
def speak_text():
    data = request.get_json(silent=True) or {}
    text = data.get('text', '')
    interrupt = bool(data.get('interrupt', False))
    audio.speak(text, interrupt=interrupt)
    return jsonify({
        'status': 'speaking',
        'speech': text,
        'tts_backend': audio.available
    })

@app.route('/api/braille/add_dot', methods=['POST'])
def add_braille_dot():
    state = get_exam_state()
    data = request.get_json(silent=True) or {}
    dot = data.get('dot')
    
    print(f"📍 Add dot request: dot={dot}, mode={state['input_mode']}")
    
    if state['input_mode'] != 'BRAILLE':
        print(f"⚠️ Rejected: Not in BRAILLE mode")
        return jsonify({'status': 'numeric_mode'})

    if not isinstance(dot, int) or isinstance(dot, bool) or not (1 <= dot <= 6):
        return jsonify({'status': 'invalid_dot', 'dots': sorted(state['braille_buffer'])}), 400
    
    if dot not in state['braille_buffer']:
        state['braille_buffer'].append(dot)
        state['braille_buffer'].sort()
        save_exam_state(state)
        print(f"✅ Dot {dot} added. Buffer now: {state['braille_buffer']}")
    else:
        print(f"⚠️ Dot {dot} already in buffer")

    sorted_dots = sorted(state['braille_buffer'])
    preview_char = BRAILLE_MAP.get(tuple(sorted_dots), '')

    return jsonify({
        'dots': sorted_dots,
        'preview': preview_char
    })

@app.route('/api/braille/process', methods=['POST'])
def process_braille():
    """
    CORE BRAILLE LOGIC - This is the heart of the system!
    
    Takes the accumulated dot pattern (e.g., [1, 2, 4])
    and converts it to the corresponding letter using BRAILLE_MAP.
    
    Example: dots [1, 2] → 'b'
             dots [1, 4, 5] → 'd'
    
    This conversion ONLY happens in Python, never in JS!
    """
    state = get_exam_state()
    print(f"🔄 Process Braille request. Buffer: {state['braille_buffer']}")
    
    if not state['braille_buffer']:
        print(f"⚠️ Buffer is empty, cannot process")
        return jsonify({'char': '', 'status': 'empty', 'speech': '', 'tts_backend': audio.available})
    
    # Sort dots and create tuple for lookup
    sorted_dots = tuple(sorted(state['braille_buffer']))
    print(f"🔍 Looking up pattern: {sorted_dots}")
    
    # BRAILLE PATTERN RECOGNITION - Python does this!
    char = BRAILLE_MAP.get(sorted_dots, '?')
    print(f"✅ Pattern {sorted_dots} → '{char}'")
    
    # TEXT-TO-SPEECH - Python speaks the character
    if char != '?':
        spoken_char = PUNCTUATION_NAMES.get(char, char)
        audio.speak(spoken_char, interrupt=False)
    else:
        spoken_char = "Unknown pattern"
        audio.speak(spoken_char, interrupt=False)
    
    # Clear buffer for next character
    state['braille_buffer'] = []
    save_exam_state(state)
    print(f"🧹 Buffer cleared")
    
    return jsonify({
        'char': char,
        'status': 'success' if char != '?' else 'unknown',
        'speech': spoken_char,
        'tts_backend': audio.available
    })

@app.route('/api/braille/clear', methods=['POST'])
def clear_braille():
    state = get_exam_state()
    data = request.get_json(silent=True) or {}
    had_dots = len(state['braille_buffer']) > 0
    state['braille_buffer'] = []
    save_exam_state(state)
    speech = data.get('speech') or ("Braille cleared" if had_dots else "Delete")
    audio.speak(speech, interrupt=False)
    return jsonify({
        'status': 'cleared',
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/mode/toggle', methods=['POST'])
def toggle_mode():
    state = get_exam_state()
    state['braille_buffer'] = []
    if state['input_mode'] == 'BRAILLE':
        state['input_mode'] = 'NUMERIC'
        speech = "Switched to Number Mode"
        mode = 'NUMERIC'
    else:
        state['input_mode'] = 'BRAILLE'
        speech = "Switched to Braille Mode"
        mode = 'BRAILLE'
    save_exam_state(state)
    audio.speak(speech, interrupt=True)
    return jsonify({
        'mode': mode,
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/question/repeat', methods=['POST'])
def repeat_question():
    state = get_exam_state()
    q_idx = state['current_question']
    speech = ""
    if 0 <= q_idx < len(QUESTIONS):
        speech = QUESTIONS[q_idx]
        audio.speak(speech, interrupt=True)
    return jsonify({
        'status': 'repeated',
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/question/next', methods=['POST'])
def next_question():
    """
    EXAM LOGIC - Python manages question flow and scoring
    
    1. Saves the answer
    2. Provides audio feedback
    3. Moves to next question OR calculates final score
    4. Evaluates answers against correct answers
    """
    state = get_exam_state()
    if state['completed']:
        return finish_exam(state)

    data = request.get_json(silent=True) or {}
    answer = str(data.get('answer', '')).strip()
    curr = state['current_question']
    
    # Save answer in Python's session state (even if blank)
    if 0 <= curr < len(QUESTIONS):
        state['answers'][curr] = answer
    state['braille_buffer'] = []
    
    # Audio feedback - Python speaks
    if answer:
        msg = f"You answered: {answer}. "
    else:
        msg = "Question skipped. "

    if state['review_mode']:
        state['review_index'] += 1
        if state['review_index'] < len(state['unanswered_questions']):
            next_q = state['unanswered_questions'][state['review_index']]
            state['current_question'] = next_q
            save_exam_state(state)
            speech = f"{msg}Next unanswered question. {QUESTIONS[next_q]}"
            audio.speak(speech, interrupt=True)
            return jsonify({
                'question': QUESTIONS[next_q],
                'question_num': next_q,
                'status': 'next',
                'review_mode': True,
                'existing_answer': state['answers'][next_q],
                'answered_list': get_answered_indices(state),
                'speech': speech,
                'tts_backend': audio.available
            })
        else:
            return finish_exam(state, msg)
    
    # Normal mode: move to next question
    state['current_question'] += 1
    
    # Check if we've gone through all questions
    if state['current_question'] >= len(QUESTIONS):
        # Find unanswered questions
        unanswered = [
            i for i, ans in enumerate(state['answers'])
            if not str(ans).strip()
        ]
        
        if unanswered:
            # Start review mode
            state['review_mode'] = True
            state['unanswered_questions'] = unanswered
            state['review_index'] = 0
            state['current_question'] = unanswered[0]
            save_exam_state(state)
            
            speech = (
                f"{msg}You have {len(unanswered)} unanswered questions. "
                f"Starting review mode. {QUESTIONS[unanswered[0]]}"
            )
            audio.speak(speech, interrupt=True)
            
            return jsonify({
                'question': QUESTIONS[unanswered[0]],
                'question_num': unanswered[0],
                'status': 'review',
                'review_mode': True,
                'unanswered_count': len(unanswered),
                'unanswered_list': unanswered,
                'existing_answer': state['answers'][unanswered[0]],
                'answered_list': get_answered_indices(state),
                'speech': speech,
                'tts_backend': audio.available
            })
        else:
            # All questions answered - finish exam
            return finish_exam(state, msg)
    
    # Continue to next question
    next_q = state['current_question']
    save_exam_state(state)
    speech = f"{msg}{QUESTIONS[next_q]}"
    audio.speak(speech, interrupt=True)
    
    return jsonify({
        'question': QUESTIONS[next_q],
        'question_num': next_q,
        'status': 'next',
        'review_mode': False,
        'existing_answer': state['answers'][next_q],
        'answered_list': get_answered_indices(state),
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/question/previous', methods=['POST'])
def previous_question():
    """Go back to previous question"""
    state = get_exam_state()
    if state['completed']:
        return finish_exam(state)

    state['braille_buffer'] = []

    if state['review_mode']:
        if state['review_index'] > 0:
            state['review_index'] -= 1
            q_idx = state['unanswered_questions'][state['review_index']]
            state['current_question'] = q_idx
            save_exam_state(state)
            existing_answer = state['answers'][q_idx]
            speech = f"Previous question. {QUESTIONS[q_idx]}"
            if existing_answer:
                speech += f" Your saved answer is: {existing_answer}."
            audio.speak(speech, interrupt=True)
            return jsonify({
                'question': QUESTIONS[q_idx],
                'question_num': q_idx,
                'status': 'previous',
                'review_mode': True,
                'existing_answer': existing_answer,
                'answered_list': get_answered_indices(state),
                'speech': speech,
                'tts_backend': audio.available
            })
        else:
            save_exam_state(state)
            speech = "Already at first review question."
            audio.speak(speech, interrupt=True)
            return jsonify({
                'status': 'first_question',
                'speech': speech,
                'tts_backend': audio.available
            })

    if state['current_question'] > 0:
        state['current_question'] -= 1
        q_idx = state['current_question']
        save_exam_state(state)
        existing_answer = state['answers'][q_idx]
        speech = f"Previous question. {QUESTIONS[q_idx]}"
        if existing_answer:
            speech += f" Your saved answer is: {existing_answer}."
        audio.speak(speech, interrupt=True)
        
        return jsonify({
            'question': QUESTIONS[q_idx],
            'question_num': q_idx,
            'status': 'previous',
            'review_mode': False,
            'existing_answer': existing_answer,
            'answered_list': get_answered_indices(state),
            'speech': speech,
            'tts_backend': audio.available
        })
    else:
        save_exam_state(state)
        speech = "Already at first question."
        audio.speak(speech, interrupt=True)
        return jsonify({
            'status': 'first_question',
            'speech': speech,
            'tts_backend': audio.available
        })

@app.route('/api/question/goto', methods=['POST'])
def goto_question():
    """Jump to specific question number"""
    state = get_exam_state()
    if state['completed']:
        return finish_exam(state)

    data = request.get_json(silent=True) or {}
    q_num = data.get('question_num', 0)
    
    if isinstance(q_num, int) and not isinstance(q_num, bool) and 0 <= q_num < len(QUESTIONS):
        state['braille_buffer'] = []
        state['current_question'] = q_num
        save_exam_state(state)
        existing_answer = state['answers'][q_num]
        speech = QUESTIONS[q_num]
        audio.speak(speech, interrupt=True)
        
        return jsonify({
            'question': QUESTIONS[q_num],
            'question_num': q_num,
            'status': 'goto',
            'review_mode': state['review_mode'],
            'existing_answer': existing_answer,
            'answered_list': get_answered_indices(state),
            'speech': speech,
            'tts_backend': audio.available
        })
    else:
        return jsonify({'status': 'invalid_question'}), 400

@app.route('/api/exam/finish', methods=['POST'])
def submit_exam():
    """Save current answer and finish exam (e.g. when timer expires)"""
    state = get_exam_state()
    if not state['completed']:
        data = request.get_json(silent=True) or {}
        if 'answer' in data:
            curr = state['current_question']
            if 0 <= curr < len(QUESTIONS):
                state['answers'][curr] = str(data.get('answer', '')).strip()
        state['braille_buffer'] = []
        return finish_exam(state, "Time is up. ")
    return finish_exam(state)

def finish_exam(state, prefix_msg=""):
    """Calculate score and finish exam"""
    state['completed'] = True
    state['braille_buffer'] = []
    save_exam_state(state)

    # SCORING ALGORITHM - Python calculates the grade!
    score = 0
    results = []
    answers_map = {}
    for i, question in enumerate(QUESTIONS):
        ans = str(state['answers'][i]).strip()
        answers_map[str(i)] = ans
        expected = CORRECT_ANSWERS[i].lower() if i < len(CORRECT_ANSWERS) else ''
        is_correct = bool(expected and re.search(r'\b' + re.escape(expected) + r'\b', ans.lower()))
        if is_correct:
            score += 1
        results.append({
            'question_num': i + 1,
            'question': question,
            'answer': ans,
            'is_correct': is_correct
        })
    
    total = len(QUESTIONS)
    grade = "Excellent" if score == total else "Good" if score >= (total + 1) // 2 else "Needs improvement"
    speech = f"{prefix_msg}Exam completed. Your final score is {score} out of {total}. {grade}. Thank you for using Sparshank."
    audio.speak(speech, interrupt=True)
    
    return jsonify({
        'status': 'completed',
        'score': score,
        'total': total,
        'grade': grade,
        'answers': answers_map,
        'results': results,
        'speech': speech,
        'tts_backend': audio.available
    })

@app.route('/api/answer/read', methods=['POST'])
def read_answer():
    data = request.get_json(silent=True) or {}
    answer = str(data.get('answer', '')).strip()
    
    if answer:
        speech = f"Your answer is: {answer}"
    else:
        speech = "Answer field is empty"
    audio.speak(speech, interrupt=True)
    
    return jsonify({
        'status': 'spoken',
        'speech': speech,
        'tts_backend': audio.available
    })

if __name__ == '__main__':
    # Create templates folder if it doesn't exist
    if not os.path.exists('templates'):
        os.makedirs('templates')

    port = int(os.environ.get('PORT', 5000))
    is_cloud = 'PORT' in os.environ
    app.run(
        host='0.0.0.0' if is_cloud else '127.0.0.1',
        port=port,
        debug=not is_cloud,
        use_reloader=False
    )