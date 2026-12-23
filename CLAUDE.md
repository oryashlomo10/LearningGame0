# CLAUDE.md - Conquest Project Context

## 1. What Conquest Is
- **Name:** Conquest — *Learn. Compete. Conquer.*
- **Problem:** Students struggle to study alone and stay motivated, and writing good practice questions from course material takes a lot of time.
- **Solution:** A competitive strategy game. Students join a study group for a course and upload course materials. An AI system turns the materials into questions. Players answer questions correctly to capture territories on a shared map and compete against classmates.
- **Team:** Uria Shlomo (product / programmer) and Shira Grinvald (AI-data / UI-UX). Course project, so keep things simple and demo-able.

## 2. Long-Term Vision
- Study groups per course, with a shared pool of materials.
- AI extracts text and topics from PDFs, slides and notes, then generates multiple-choice questions with correct answer, explanation, topic and difficulty (easy / medium / hard).
- Shared territory map: attack, defend, or practice. Rankings and group challenges.
- Learning progress per player: strong topics vs. topics to practice.
- Questions must be grounded in the uploaded material (show source, allow review/correction) to limit AI errors.

## 3. Current Project Structure
```
app.py             Streamlit UI: draws the screens (menu, map, question, result, end), wires buttons and map events
game_logic.py      Pure game rules/state (no Streamlit): territories, attacks, scoring, opponents, win/lose
question_bank.py   Loads + validates questions; approve/reject generated questions (data/approved_questions.json); `get_game_questions()` picks the game's source (only place that knows where questions come from)
qgen/extract.py    Text extraction from uploaded PDF/TXT (pypdf), page numbers kept, Hebrew error messages (no Streamlit)
qgen/chunking.py   Splits extracted text into overlapping chunks that remember page + character position (no Streamlit)
qgen/providers.py  LLM Provider interface (generate_text), OllamaProvider (local HTTP API, urllib), MockProvider (tests), provider_from_env (no Streamlit)
qgen/generate.py   Prompts (chunk text only), JSON parsing, validation (4 options, answer, difficulty, quote found in chunk), source page/chunk id (no Streamlit)
attempts.py        Appends each REAL answer attempt to data/attempts.jsonl (anonymous, never raises)
styles.py          All page CSS (palette variables)
map_geometry.py    Generates the world map shapes + territory adjacency (pure Python, computed at import)
components/world_map/index.html   Custom Streamlit component (plain HTML/JS, no build): draws and handles clicks on the SVG map
data/questions.json   24 sample Hebrew CS questions (course "מבוא למדעי המחשב") - DEMO mode only
data/approved_questions.json  questions generated from uploaded material and approved by a person (starts empty; this is the real file, tests never touch it)
tests/             unittest tests (`python -m unittest discover -s tests -t . -v`)
data/attempts.jsonl  Collected answer attempts (one JSON line each) - real players only
data/README.md     Notes about the data folder
requirements.txt   Dependencies (streamlit>=1.40)
.gitignore, README.md (Hebrew project definition), CLAUDE.md
```
Question schema (the contract for any future question source, e.g. AI): `id, question, options (exactly 4), correct_answer (exact text of one option), explanation, topic, difficulty (easy|medium|hard), points`.

## 4. Tech Stack
- Python, Streamlit (UI, session state), `pypdf` (PDF text extraction), `pandas` + `altair` (data dashboard), Git/GitHub.
- No database, no AI/API client.

## 4b. Data, Dashboard & Model (Milestones 2-3)
- **Goal:** predict whether a learner answers correctly on the next attempt in a topic (`correct`, binary). `m3_analysis.py` compares the M3 models and generates the public static report.
- **Dataset:** ASSISTments 2009-2010 skill-builder (corrected version), cleaned by `data_prep.py` into `data/assistments_clean.csv` (269,196 rows). Raw file (64MB) is not in the repo; the link is in README.md section 11. It is school math data in English, not CS in Hebrew: the model learns general answering patterns, not question content.
- **M2 deliverable (since 24/11 a notebook, not a dashboard):** `eda.ipynb`, saved WITH outputs, runs top to bottom (`jupyter nbconvert --to notebook --execute --inplace eda.ipynb`). It answers the 4 required questions (column types, quality, distributions incl. y, correlation with y + leakage check), each chart followed by a Hebrew conclusion, then a signal check (logistic regression, split by student, so no student is in both train and test), insight and baseline. Plot titles are English on purpose (matplotlib reverses Hebrew). If the data or cleaning changes, re-run the notebook and update the numbers quoted in its conclusions.
- **Signal check result:** baseline 65.4% on unseen students (66.1% on all data); topic + time + opportunity + a "<=5s" flag gives 67.5% accuracy / AUC 0.65 (a real but small gain); adding the leaking columns `hint_count`/`attempt_count` gives a fake 88% / AUC 0.89.
- **Dashboard (optional):** `dashboard.py` (run `streamlit run dashboard.py`; it is separate from the game `app.py`). It also appends `data/attempts.jsonl` (real game answers) if the file exists, marked `source = "Conquest (המשחק)"`. Column mapping: `topic -> skill_name`, `response_time_ms/1000 -> response_sec`, `is_correct -> correct`.
- **What we learned:** response time vs success is not linear: <=5s answers are right only 51% (about guessing), 5-10s best (74%), >80s drops to 57%. Topics range from ~45% to ~90% success. First attempt at a topic is the hardest (59.5% vs ~69% later).
- **M3 evaluation:** first split by student (fixed seed), then build prior-attempt/prior-accuracy topic features separately for train and test. Compare Logistic Regression, Decision Tree and Random Forest against majority baseline and a predeclared simple rule on one shared test set. Report FN/FP, accuracy, recall, precision, and train recall. Sample 30 test rows reproducibly without player identifiers. ASSISTments is development data only, never report its metrics as Conquest performance. The team, not code, chooses a model/rule according to which error is more costly. Details in `README.md` section 12.
- **Leakage warning:** `hint_count` and `attempt_count` are only known after the answer (hint use is almost always `correct=0`). Never use them as model features in M3.
- Rows without a skill (72,270) were dropped, not filled; times <=0 or >10 minutes were dropped; only the first attempt per student+problem is kept.

## 5. Implemented So Far
- Main menu (Hebrew RTL, game identity) with a working "התחלת משחק" button.
- Playable single-player demo on an interactive WORLD MAP: 16 irregular territories (14 mainland regions + 2 islands linked by sea lanes), organic coastline, mountains/forests/hills/rivers, owner colors (player teal with glow, opponents red/purple/orange, neutral stone with hatching), hover tooltip, gold selection outline, conquest flash animation, compass. Plus legend, stats row, progress bars, leaderboard, battle log.
- Every territory has real `neighbors` (symmetric adjacency from the geometry, `game_logic.neighbors_of`).
- **Knowledge regions:** `REGIONS` in `game_logic.py` groups the 16 territories into 8 regions of 2 bordering territories; each region is one course topic. A territory only asks questions of its region's topic (`pick_question`: same topic + difficulty, then same topic, then the oldest-used question of the topic is recycled; a topic missing from the bank falls back to difficulty). Holding a whole region = `REGION_BONUS` (+20) points. No player starts with a whole region. Side panel "אזורי ידע" shows them.
- **Adjacency rule:** you may only attack a territory that borders one of yours (islands through sea lanes). If you own nothing you may attack anywhere. Attackable territories get a dashed gold outline on the map (`attackable` in `map_state`).
- **Defense:** after each attack the demo opponents get `OPPONENT_MOVES` (2) moves, each with chance `OPPONENT_MOVE_CHANCE`, only against territories next to their own land. A neutral territory is taken at once; an attack on yours opens a defense question (`game["current"]["kind"] == "defend"`, does not cost an attack). Correct = you keep it, wrong = the opponent takes it. At most one defense per turn. Flow: attack result screen -> "להגנה" button -> question screen -> defense result -> map.
- Rules: easy/medium/hard territories worth 10/20/30; 12 attacks per game; cannot attack own territory; a correct answer captures the territory, a wrong one wastes the attack. Score = territory points + region bonuses.
- Balance (simulated, 3000 games per row): random guessing wins ~0%, 50% correct ~15-35%, 75% correct ~90-97%. Re-run a simulation after changing any rule constant.
- 3 SCRIPTED demo opponents (עידו, מאיה, תמר), labeled "הדגמה" in the UI.
- End: victory = hold 9 of 16 territories, or finish with the top score when attacks run out; defeat otherwise (or if a demo opponent gets 9). A pending defense is answered before the game ends. End screen with "משחק חוזר", including successful defenses and full regions.
- Questions are loaded from JSON, validated, and passed into the game as plain dicts.
- Upload screen (menu -> "העלאת חומר לימוד"): upload a PDF or TXT, see the extracted text (with page markers) and the chunks (page range, word count, overlap). Nothing is saved and no questions are generated yet. Bad files (empty, corrupt, encrypted, scanned/image-only, binary, too big/long) give a clear Hebrew message. Chunks are exact substrings of `full_text`, so a quote from a chunk can always be located again. Known limitation: lines that mix Hebrew with English/numbers can come out of PDFs in scrambled order (the screen warns about it); scanned PDFs need OCR, which does not exist.
- Data collection for the future ML model: every answer by the real player is appended to `data/attempts.jsonl` (fields: schema_version, attempt_id, player_id, session_id, timestamp, question_id, topic, difficulty, chosen_option, is_correct, response_time_ms). Simulated opponents are never recorded. ids are random (player_id per browser session, session_id per game); response time is measured on the server from the first display of the question. A save failure shows a warning and the game continues. Duplicate attempts are ignored.
- M3 evaluation/report (`m3_analysis.py`, `m3.ipynb`, `docs/index.html`): three model families plus baselines on one student-grouped split, with required error counts and 30 deterministic test examples. The page is static and contains no player ids. Submitted 23/12 and published with GitHub Pages (main, `/docs`): https://oryashlomo10.github.io/LearningGame0/ (PR #3, approved by Shira). The team chose **Logistic Regression**: the goal is learning, so the costlier error is a false alarm (FP = a too-hard question); LR has the fewest FP of the three models (15,033 vs ~16,300) with almost the same accuracy, at the cost of ~1,500 more FN. The simple rule was rejected (fewest FP but 3x the FN, below baseline). The page also explains the 30-row vs full-test gap and wrong row 2. **The team's text is hand-written in `docs/index.html`: re-running `m3.ipynb` regenerates the page and deletes it, so put it back after any re-run.**
- Question generation (upload screen, tab "יצירת שאלות (ניסיוני)"): button sends the first N chunks (one request per chunk) to a local Ollama model and shows the valid questions with answer, explanation, topic, difficulty, source quote, chunk id and page; rejected questions/chunks are listed with a Hebrew reason. Each question can be APPROVED (reviewer must pick a `game_topic` from the 8 REGIONS topics) or REJECTED (see "Question management" below). Config via env vars `CONQUEST_OLLAMA_MODEL` (required, no default), `CONQUEST_OLLAMA_URL` (default http://localhost:11434), `CONQUEST_OLLAMA_TIMEOUT` (seconds, default 180). Models are never downloaded automatically. The source quote must appear in the chunk (whitespace-insensitive); duplicate question texts are dropped; options are shuffled deterministically. Generated question = game schema + `source_quote, source_chunk_id, source_page, source_document`, id `gen-<chunk_id>-<n>`. Tested only with MockProvider and a fake local HTTP server, not with a real Ollama model yet.
- Question management (`question_bank.py`): `approve_question(generated, game_topic, game_topics)` saves a generated question to `data/approved_questions.json` (atomic write, survives reloads) with all fields incl. `source_quote, source_chunk_id, source_page, source_document`. `topic` = `game_topic` (so game rules and `attempts.jsonl` work unchanged); the model's free-text topic is kept in `original_topic`. Duplicates (same id or same question text, ignoring case/spacing) are refused. `reject_question(id)` removes an approved question. A corrupt approved file is never overwritten. Stored questions without a source or with an unknown game topic are ignored on load. `get_game_questions(game_topics)` returns approved questions ONLY if any exist (mode `approved`, no sample questions mixed in), otherwise the sample questions with mode `demo`; the UI shows a "שאלות לדוגמה · מצב הדגמה" chip and a menu note. `start_game` reads it fresh every game (not cached). Rejecting in the review screen is per session (not stored); only approval is persisted.
- State lives in `st.session_state` only (a full browser reload starts over), except approved questions and attempts, which are files.

## 6. Planned, NOT Implemented
Do not assume any of these exist:
- DOCX/PPTX upload and OCR for scanned PDFs
- Blind-solve / second-model reliability checks (`verify.py`), a minimum number of approved questions (even 1 works; few questions repeat often), editing a question's text before approval, paid or hosted LLM providers
- Real multiplayer, study groups, login/accounts, database/persistence
- Smarter opponents (personalities, opponents attacking each other), real players.
- 3D board (planned next: tilted tabletop map, relief height = difficulty, built from the `map_geometry.py` shapes).
- Model integration into the game UI; M3 evaluation uses ASSISTments development data only, and the lecture notes scheduled app integration for 30/12.
- Tests for the game rules / qgen / attempts (only question management has tests so far), per-topic progress tracking

## 7. Conventions & Guidelines
- **UI language:** Hebrew, RTL. Keep English only for "CONQUEST" and the tagline.
- Keep code simple and beginner-friendly: clear names, short functions, comments only where useful.
- Keep the layers separate: rules in `game_logic.py` (no `st.` calls), questions in `question_bank.py`, CSS in `styles.py`, drawing in `app.py`. Never hardcode questions in game logic.
- **The map is a custom component**, not Streamlit buttons: `app.py` sends `{geo: map_geometry.MAP, state: map_state(game)}` to `components/world_map/index.html`; clicks come back as `{type: "select" | "attack", id, n}` and are handled in `handle_map_event` (an `on_change` callback, so state is updated before the rerun). The SVG is built once in JS and only recolored on later renders.
- Territory ids are the contract between `map_geometry.py` (shapes: seeds 0-13, islands 14-15) and `TERRITORY_DEFS` / `START_OWNERS` / `REGIONS` in `game_logic.py`. Change them together.
- Region topics in `REGIONS` must be spelled exactly like the `topic` field of the questions. Every region/difficulty pair should have at least one question in the bank (the bank itself is Shira's area; tell her when a topic needs more questions).
- A question can be an attack or a defense: use `game["questions_asked"]` (not `game["attacks"]`) when something must be unique per question, e.g. widget keys.
- After changing seeds or noise in `map_geometry.py`, check that no outline self-intersects (a spike or loop on the coast) and look at the map in a browser. Territory shapes are weighted Voronoi cells; borders are bent by a function of position so neighbors always share the exact same border.
- Page CSS selectors (styles.py) depend on the Streamlit version (`data-testid`s). After changing `styles.py`, restart the server (it can serve a stale copy) and check the result visually.
- Build HTML strings without blank lines or 4-space-indented lines (markdown would break them) and escape dynamic text (`esc()` / `rich()` in `app.py`).
- Add a dependency only when it is actually needed, and add it to `requirements.txt`.
- Never commit secrets: API keys go in `.env` or `.streamlit/secrets.toml` (both git-ignored).
- Do not invent data or claim features work without running them. Do not present demo opponents as real users.

## 8. How to Run & Test
```powershell
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app.py        # opens http://localhost:8501
```
- Tests: `python -m unittest discover -s tests -t . -v` (question management + M3 evaluation; model tests use in-memory rows and temporary paths). After edits also run `python -m py_compile app.py game_logic.py question_bank.py styles.py m3_analysis.py`, validate `data/questions.json` through `question_bank.load_question_bank()`, then play a round in the browser. `streamlit.testing.v1.AppTest` works for scripted UI flows (buttons have stable keys such as `start_game`, `attack_btn`, `submit_btn`, `continue_btn`, `play_again`). AppTest cannot click the custom map component: set `game["selected"]` in session state instead, and test real map clicks in a browser (e.g. Playwright with `frame_locator("iframe")`, clicking `.label` positions).

## 9. Instructions for Future Development
- Work in small tasks, one feature at a time; do only what is asked.
- Read `README.md` and the relevant files before changing anything.
- Do not modify unrelated files. Do not delete or overwrite existing documentation; update docs (this file, README) when behavior changes.
- Do not commit or push unless explicitly asked.
- **Next milestone (AI):** a reliability check (blind-solve / second model) before approval. Human review and feeding approved questions to `new_game(questions)` already exist. Keep AI output validated (`question_bank.validate_question` is already applied in `qgen/generate.py`).
- **Tests must never touch `data/approved_questions.json` or `data/attempts.jsonl`:** they set `CONQUEST_APPROVED_PATH` / `CONQUEST_ATTEMPTS_PATH` to temporary files (the test module also checks the real files are unchanged).
- **Never write test data into `data/attempts.jsonl`** (it must contain real players only): tests set the `CONQUEST_ATTEMPTS_PATH` environment variable to a temporary file. Playing the game locally also appends there, so decide before committing that file (it is not git-ignored yet).
- Update sections 5 and 6 of this file whenever a feature moves from planned to implemented.
