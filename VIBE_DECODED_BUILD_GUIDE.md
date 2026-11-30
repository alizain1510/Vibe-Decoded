# Vibe Decoded: Complete Build Guide

This single file contains everything the AI coding assistant needs: how to behave, the full project specification, and the phase-by-phase tasks.

---

## 0. Instructions for the AI assistant (read first)

You are building the project described in this file, from scratch, inside an empty repository.

How to work:
1. Read this entire file before doing anything.
2. Start immediately with **Phase 0**. Do not ask the user what to build; everything is specified here.
3. Work on ONE phase at a time. When a phase is done, run its tests or checks, then STOP and give a short summary: what you built, what works, what was cut or uncertain, and the suggested git commit message.
4. After each summary, wait for the user to reply "next" (or give feedback). Then start the following phase.
5. Do not add features outside this file. If something is ambiguous, choose the simplest option that satisfies the spec and note your assumption in the summary.
6. If a phase prompt conflicts with the master specification (Section 2), the master specification wins.
7. If you are unsure whether an error is yours, run the tests and fix it before moving on. Never leave the repo in a broken state at the end of a phase.
8. Never commit secrets. Never execute analyzed (uploaded) code.

Context for your decisions: this is a 2-day hackathon build. Working software beats ambitious software. Correctness of line numbers and counts matters more than the number of features.

---

## 1. Hackathon context and schedule

- Event: National Hackathon 2026, co-hosted by the AWS Student Builder Group at COMSATS University Islamabad (Sahiwal Campus), ILC, and Devsinc.
- Build window: Nov 27 to Nov 30, 2026. Devpost submission deadline: Monday Nov 30, 2026.
- Judging (Round 1): Innovation and Creativity 25%, Technical Execution 30%, Real-World Impact and Usability 25%, Demo Clarity 20%.
- Finale (Dec 4, Devsinc): finalists receive an AWS service name by email and must integrate it on the spot into their existing project. All cloud calls therefore go behind adapters (see Section 2).
- All project code must be written during the window. Open-source libraries are allowed if documented in the README.

Suggested schedule:
- Sat Nov 28: Phases 0 to 3
- Sun Nov 29: Phases 4 to 6
- Mon Nov 30 (morning): Phases 7 and 8, then record the demo and submit on Devpost

---

## 2. Master specification

### 2.1 What you are building

**Vibe Decoded** takes a software project (GitHub URL or zip) and turns it into a navigable, verified explanation of how it works. It is for students who submit AI-generated ("vibe coded") projects they cannot explain, teachers who review them, and developers onboarding onto unfamiliar code.

Core principle: **facts come from static analysis, narrative comes from an LLM.**
- Python's `ast` module produces every count, structure, concept, and line number. These are exact and never guessed.
- The LLM only writes plain-language explanations, quiz questions, and docs, using the analyzer's facts as input. It never decides facts.
- EVERY finding in the product carries `file`, `start_line`, and `end_line`, and every reference in the UI is clickable and jumps to those highlighted lines.

Viva practice is ONE FEATURE TAB, not the concept. The product is code comprehension.

Pitch line: "Every count, concept, and claim in Vibe Decoded is tied to an exact file and line, verified by static analysis rather than guessed by an AI."

### 2.2 Constraints

- Supported analysis language: Python only. Do not half-build other languages; list them on the roadmap.
- Static analysis only. NEVER import or execute uploaded code. Defend against zip-slip and path traversal. Cap upload size (5 MB), file count (150), and per-file size.
- All cloud calls sit behind adapters so a service swap is a one-file change:
  - `llm_provider.py`: Amazon Bedrock through boto3 (Converse API)
  - `storage.py`: local disk by default, S3 implementation selectable by config
  - `speech.py`: optional, stub only
- No API keys in the repo. Provide `.env.example`. `.gitignore` must exclude `.env` and stored project data.
- The app must still work when the LLM is unavailable: all views except explanations run on pure analysis, and the explanation panel shows the analyzer facts with the note "AI explanations are unavailable. Showing analysis only."

### 2.3 Stack

- Backend: Python 3.11, FastAPI, `ast` (stdlib), `networkx`, `radon` (cyclomatic complexity), boto3, SQLite or JSON files for results, pytest.
- Frontend: React + Vite + TypeScript. Plain CSS with CSS variables (no component kit, no Tailwind default look). Code viewer: CodeMirror 6 with line decorations. Graph: Cytoscape.js.
- Bedrock: Converse API. Model ID and region in one config constant; start with an Amazon Nova model. Credentials from the `AWS_BEARER_TOKEN_BEDROCK` environment variable (or standard AWS credentials).

### 2.4 Analyzer specification (deterministic layer)

Parse every `.py` file with `ast`. Produce findings shaped like:

    { id, kind, name, file, start_line, end_line, details{} }

Include decorators in the line range (use the first decorator's `lineno` when present). Line numbers come straight from AST nodes, and source files are never reformatted, so the numbers match what the user sees.

Detect:
- **Functions and methods** (including async): params, defaults, return annotation, size in lines, cyclomatic complexity, docstring present, calls made, callers.
- **Classes**: bases, methods, class and instance attributes, decorators, dataclass usage.
- **OOP concepts**, each tied to lines: inheritance, method overriding, encapsulation (underscore attributes, `@property`), polymorphism (same method name across sibling subclasses), abstraction (ABC, `abstractmethod`), composition.
- **Data structures**, each use tied to lines and an inferred role where possible: list, dict, set, tuple, comprehensions, deque (queue), list used as stack (append/pop), heapq (priority queue), defaultdict, Counter, adjacency-dict graphs, recursive tree-like classes.
- **Algorithms and patterns**: direct recursion, memoization (lru_cache or manual dict cache), sorting and searching calls, generators, decorators, context managers, async/await.
- **Dependency graph** of project-internal imports, plus the list of external libraries used.
- **Call graph**: function-to-function edges across files where resolvable.
- **Entry points**: `if __name__ == "__main__"`, FastAPI/Flask route decorators, argparse/click CLIs.
- **Code health**: hardcoded secrets, bare `except`, functions with complexity above 10, functions longer than 60 lines, duplicated function bodies (normalized AST hash), unused functions and imports, missing error handling around file or network calls. Each issue has a severity and line range.
- **Summary**: totals per kind (files, functions, classes, each data structure, each OOP concept).

Prefer fewer, correct detections over many noisy ones. If a role cannot be inferred confidently, leave it null. Each detector is a small separate function with its own unit test against a fixture snippet, asserting exact line ranges.

### 2.5 LLM layer (narrative layer)

- Process ONE function or class at a time. Input: the analyzer facts for that node plus its source, with line numbers prefixed on every line.
- System prompt rules: explain purpose and logic in plain language; when referring to behavior, cite line numbers from the provided code only; never invent line numbers, counts, or names; say so when unsure.
- Output JSON: `{ summary, step_by_step[{text, lines:[start,end]}], concepts_used[], gotchas[] }`.
- **Validator**: after every response, parse defensively and check every cited line lies within the node's `start_line..end_line`. Drop any that do not and mark the step unverified. Never show an unverified line reference as a chip.
- Explanation levels: beginner, exam-ready, interviewer. Languages: English and Roman Urdu.
- Cache by (node hash, level, language). Cap tokens per call. Retry with backoff and return a typed "unavailable" result instead of raising.

### 2.6 Product views (tabs)

1. **Overview**: a short paragraph on what the project does (LLM, validated), entry points, and a plain totals table. No hero numbers or decorative stat tiles.
2. **Map**: interactive graph of files, classes, and functions. Node shape encodes type (square = file, rounded rectangle = class, circle = function). Selecting a node opens its explanation and code range.
3. **Concepts**: grouped list of data structures, OOP, and algorithms. Each group expands to every occurrence as a line reference chip (e.g. `utils.py 12-18`). Clicking jumps to the code.
4. **Flow**: the user picks an entry function; show the call chain step by step with the call-site line for each step.
5. **Health**: issues sorted by severity, each with file, lines, a plain explanation, and a suggested fix.
6. **Practice** (viva as a feature): questions generated from the user's own functions, each citing source lines. Text answers graded by the LLM against the code, with a per-module understanding score.
7. **Export**: Markdown (and PDF cheat sheet if time allows): README section, architecture overview, report-ready description, line-reference appendix.

### 2.7 API

- `POST /api/projects` (zip upload or repo URL) returns `project_id`
- `POST /api/projects/sample` loads the bundled sample project
- `GET /api/projects/{id}/summary`
- `GET /api/projects/{id}/findings?kind=&file=`
- `GET /api/projects/{id}/graph`
- `GET /api/projects/{id}/files/{path}` returns raw, unmodified source
- `POST /api/projects/{id}/explain` with `{node_id, level, language}`
- `GET /api/projects/{id}/flow?entry=`
- `POST /api/projects/{id}/practice/questions` and `POST .../practice/grade`
- `GET /api/projects/{id}/export?format=`

### 2.8 Design direction (follow strictly)

Subject: a reading tool for source code. Think of an annotated textbook: the code is the text, and explanations sit in the margin tied to exact lines. The memorable element is the **line reference**: every claim in the app has a reference chip that, when clicked, scrolls the code viewer to the range and highlights those lines with a marker-pen color. Spend the boldness there. Everything else is quiet, flat, and disciplined.

**Palette (CSS variables):**
- `--page: #EDF0F2` (fog, app background)
- `--sheet: #FFFFFF` (reading surfaces)
- `--ink: #18232D` (text)
- `--ink-soft: #5A6772` (secondary text)
- `--rule: #D0D7DD` (borders and dividers)
- `--accent: #1D6B61` (pine teal: links, active tab, primary button)
- `--marker: #F7E08A` (highlighter: ONLY for highlighted code lines and reference chip hover/focus)
- `--danger: #B42318` (errors, high-severity issues)

No gradients anywhere, ever. No glass effects, glows, or colored shadows. Do not use cream with terracotta, near-black with a neon accent, or purple-blue "AI" colors.

**Typography:**
- Newsreader: page titles and explanation prose (17px/1.6, max line length about 66 characters)
- IBM Plex Sans: UI controls, tables, labels (14px)
- IBM Plex Mono: code, file paths, and line references only (13px/1.55)
- Scale: 14 / 17 / 22 / 30 / 40. Sentence case everywhere. No ALL-CAPS labels, no tracked-out eyebrows above headings, no single accented word in a headline, no monospace "tech" labels for non-code text.

**Layout (desktop, left-aligned content):**

    +-----------+----------------------------------+----------------------+
    | Project   |  Code viewer                      |  Notes               |
    | tree      |  (line-number gutter, highlighted |  (explanation of the |
    | + tabs    |   ranges, file path bar)          |   selected node, its |
    |           |                                   |   references)        |
    +-----------+----------------------------------+----------------------+

- Panes are separated by 1px rules, not shadowed cards. Panes have no border radius; controls have 4px radius. No grid of identical rounded cards. Use tables, lists, and rules for structure.
- Tabs sit in a plain row under the project name; the active tab has an accent underline.
- The first screen is the tool itself, not a marketing hero: one upload area (drop a zip or paste a GitHub URL) plus a "Try the sample project" link. Heading: "See how a project works, line by line."
- Mobile: panes stack; the code viewer scrolls horizontally inside its own container, never the page.

**Components:**
- Reference chip: `utils.py 12-18` in IBM Plex Mono, 1px rule border, 4px radius, marker background on hover and focus. Always a real `<button>`.
- Code viewer: distinct line-number gutter; selected ranges shaded with `--marker` at about 60% opacity; the active range scrolls to the vertical middle.
- Severity in Health is shown with a text label and a thicker left rule, never color alone.
- Tables are the default for inventories (functions: name, file, lines, params, complexity).

**Motion:** only motion that answers a click. When a reference chip is clicked, the viewer scrolls to the range and the marker fades in over about 200ms. No entrance animations, no hover lifts, no count-up numbers. Respect `prefers-reduced-motion`.

**Copy:** plain verbs, active voice, sentence case, no filler or hype. Buttons: "Analyze project", "Explain this function", "Start practice", "Export docs". Keep action names consistent across the flow (the button says "Export docs", the confirmation says "Docs exported"). Errors state what went wrong and how to fix it, and never apologize. Empty states tell the person what to do next (e.g. "No issues found in this file. Pick another file or open the Health tab to see the whole project."). No emoji, no middle-dot meta strings, no arrows on buttons.

**Quality floor:** visible keyboard focus on every control, WCAG AA contrast, semantic HTML, responsive down to 360px.

**UI process:** before building, write a short design plan (tokens, type, layout) and check it against this brief for anything that looks like a generic template default; fix any that do. Build. Then review screenshots and remove one decoration.

### 2.9 Repo structure

    backend/app/
        main.py, config.py
        analyzer/ (parser.py, functions.py, classes.py, oop.py, structures.py,
                   algorithms.py, health.py, graph.py)
        llm_provider.py, storage.py, speech.py, prompts.py, validator.py
        routes/
    backend/tests/            (fixtures + one test per detector + validator test)
    frontend/src/             (components, views, styles/tokens.css, api.ts)
    sample_project/           (deliberately messy AI-style Python project, about 300 lines,
                               covering classes, inheritance, dict/list/deque/heap usage,
                               recursion, and one hardcoded secret; write it fresh during the hackathon)
    README.md
    .env.example
    .gitignore

### 2.10 Global acceptance criteria

- Running the app on `sample_project` shows correct function and class counts, and every finding has exact lines; clicking any reference highlights the right lines.
- The validator rejects at least one fabricated line citation in a test.
- With the Bedrock key removed, every view except explanations still works.
- No gradients, no all-caps labels, no shadowed card grids in the UI.
- README lists all libraries and datasets, and the commit history shows all work inside Nov 27 to 30.

---

## 3. Phases

Complete the phases in order. Each phase ends with a stop, a summary, and a wait for the user to say "next".

### Phase 0: Setup and design tokens (about 1 hour)

Tasks:
1. Create the repo structure from Section 2.9 with empty modules and a README stub.
2. Backend: FastAPI app with a `/api/health` route, `config.py` reading env vars, `.env.example`, and `.gitignore` (must exclude `.env` and uploaded project data).
3. Frontend: Vite + React + TypeScript. Create `styles/tokens.css` containing every color, font, type-scale, and spacing variable from Section 2.8. Load Newsreader, IBM Plex Sans, and IBM Plex Mono.
4. Build an empty app shell: left project tree pane, center code pane, right notes pane, tab row under the project name. Placeholder text only. Follow the design rules strictly: no gradients, no shadows on panes, 1px rules, sentence case.
5. Add the upload screen as described in Section 2.8 (heading, upload area, "Try the sample project" link), not yet functional.
6. The frontend dev server proxies `/api` to the backend.

Done when: both servers run, the shell renders at 1280px and 360px, keyboard focus is visible, and there are zero gradients in the CSS.

### Phase 1: Analyzer core (about 3 hours)

No API and no UI yet.

Tasks:
1. `parser.py`: walk a project folder, parse every `.py` file with `ast`, skip `venv`, `.git`, `node_modules`, `__pycache__`, and record parse errors without crashing.
2. Finding model: `{ id, kind, name, file, start_line, end_line, details }`. Include decorators in the line range using the first decorator's `lineno`.
3. `functions.py`: functions, methods, async functions. Capture params, defaults, return annotation, size in lines, cyclomatic complexity (radon), docstring presence, calls made, and a callers list resolved within the project.
4. `classes.py`: classes with bases, methods, class and instance attributes, decorators, dataclass usage.
5. A summary builder returning totals per kind and per file.
6. Tests: create `tests/fixtures/` with a small Python file and write tests asserting exact counts AND exact `start_line`/`end_line` values for functions and classes, including a decorated function and a nested function.

Rules: static analysis only; never import or execute analyzed code. Each detector is a separate small function. Line numbers come straight from AST nodes.

Done when: pytest passes and running the analyzer on the fixture prints a correct JSON summary.

### Phase 2: Concept detectors (about 3 hours)

Tasks:
1. `oop.py`: detect inheritance, method overriding, encapsulation, polymorphism, abstraction, composition. Each result carries file, line range, and an "evidence" field naming the exact classes and methods.
2. `structures.py`: detect list, dict, set, tuple, comprehensions, deque, heapq, defaultdict, Counter, list-as-stack, queue use, adjacency-dict graphs, recursive tree-like classes. Each occurrence has a line range and an inferred role where possible (e.g. "cache", "visited set", "stack").
3. `algorithms.py`: direct recursion, memoization, sorting and searching calls, generators, decorators, context managers, async/await.
4. `graph.py`: build a file dependency graph (project-internal imports) and a function call graph using networkx. Return external libraries separately.
5. Entry point detection: `__main__` blocks, FastAPI/Flask route decorators, argparse/click CLIs.
6. Tests for every detector with fixture snippets, asserting line ranges.

Rules: prefer fewer, correct detections over many noisy ones. If a role cannot be inferred confidently, leave it null rather than guessing.

Done when: tests pass and the analyzer run on the fixture lists every concept with correct lines. Mention any detection you were unsure about in your summary.

### Phase 3: Upload and API (about 2 hours)

Tasks:
1. `POST /api/projects` accepts a zip upload or a public GitHub URL. For zips: prevent zip-slip, cap size (5 MB), file count (150), and per-file size, and reject non-project content. For GitHub: download the repo archive over HTTPS (no `git clone` with hooks), with the same caps.
2. Store the project via `storage.py` (local disk by default, S3 implementation behind the same interface, selected by config). Run the analyzer and persist results.
3. Implement the endpoints from Section 2.7 except explain, practice, and export: summary, findings (filter by kind and file), graph, raw file source, and flow (call chain from a given entry function, with configurable max depth).
4. `GET files/{path}` returns the original, unmodified source so line numbers match exactly. Block path traversal.
5. A bundled sample project loaded by `POST /api/projects/sample`. Create `sample_project/` as described in Section 2.9.
6. API tests for upload limits, path traversal, and a full analyze-then-query flow.

Done when: curl against an upload of `sample_project` returns a correct summary, findings with line ranges, and raw source.

### Phase 4: Frontend, code viewer, and reference chips (about 4 hours)

Tasks:
1. Wire the upload screen: zip upload, GitHub URL, and "Try the sample project". Show clear progress and specific error messages (what went wrong and how to fix it; no apologies).
2. Project tree in the left pane from the file list.
3. Code viewer with CodeMirror 6: read-only, Python highlighting, a line-number gutter, and a function that highlights a line range with the `--marker` color and scrolls it to the vertical middle. The highlight fades in over about 200ms and respects `prefers-reduced-motion`.
4. `ReferenceChip` component: renders like `utils.py 12-18` in IBM Plex Mono, is a real button, and on click opens that file in the viewer with the range highlighted. Hover and focus use the marker background.
5. Functions inventory table in the Overview tab (name, file, lines as a ReferenceChip, params, complexity), sortable.
6. The Notes pane shows facts for the selected function or class (parameters, calls, called by) using ReferenceChips for every location.

Design rules from Section 2.8 apply: no gradients, no shadowed card grids, sentence case, tables for inventories.

Done when: uploading the sample project and clicking any chip jumps to and highlights the exact lines. Verify at 1280px and 360px.

### Phase 5: Bedrock explanations and validator (about 3 hours)

Tasks:
1. `llm_provider.py`: Bedrock Converse API through boto3, model ID and region in config, low temperature, max tokens cap, retry with backoff, and a typed "unavailable" result instead of raising.
2. `prompts.py`: grounded prompt templates per Section 2.5. Support levels (beginner, exam-ready, interviewer) and languages (English, Roman Urdu).
3. `validator.py`: parse the model JSON defensively, check every cited line is within the node's `start_line..end_line`, drop any that are not, and mark that step as unverified. Never surface an unverified line reference as a chip.
4. `POST /api/projects/{id}/explain` with caching keyed by (node hash, level, language).
5. Frontend: an "Explain this function" button in the Notes pane, level and language selectors, and the explanation rendered in Newsreader with each cited range as a ReferenceChip. If AI is unavailable, show the analyzer facts plus "AI explanations are unavailable. Showing analysis only."
6. Tests: the validator rejects a fabricated line number; the provider returns the unavailable result when no credentials exist.

Done when: explaining a sample function shows a correct summary with working chips, and removing the AWS key degrades gracefully with no crash.

### Phase 6: Map, Concepts, and Overview (about 4 hours)

Tasks:
1. Map tab: Cytoscape.js graph of files, classes, and functions. Node shape encodes type (square = file, rounded rectangle = class, circle = function). Keep it monochrome with the accent only for the selected node. Edges: calls and imports, with a filter toggle. Selecting a node opens it in the Notes pane and highlights its code range. Provide a keyboard-accessible list alternative to the graph.
2. Concepts tab: groups for data structures, OOP, and algorithms. Each group lists occurrences as ReferenceChips with the inferred role, plus a short plain-language definition of the concept. No decorative stat tiles.
3. Overview tab: an LLM-written paragraph on what the project does (same grounded and validated pipeline), entry points, and a plain totals table from the analyzer.
4. Keep every view fast on the sample project and graceful on large ones (cap nodes shown, with a "Show all" control).

Done when: all three tabs work on the sample project and every reference in them opens the correct lines.

### Phase 7: Health, Flow, Practice, Export (about 5 hours)

Do these in order and stop early if time runs out (cut from the bottom): Health, Flow, Practice, Export.

- **Health:** implement at least these checks with line ranges and severity: hardcoded secrets, bare except, complexity above 10, functions over 60 lines, unused functions and imports, duplicated function bodies (normalized AST hash). UI: list sorted by severity, a text severity label plus thicker left rule (not color alone), each issue with a plain explanation, suggested fix, and ReferenceChip.
- **Flow:** the user picks an entry function; show the call chain step by step with the call-site line for each step, depth-limited, handling recursion cycles.
- **Practice** (a feature tab, not the whole product): generate 5 questions per selected module from real functions, each citing its source lines. Text answers, graded by the LLM against the code with specific feedback. A per-module understanding score shown as a plain table, not a flashy gauge. Validate cited lines as in Phase 5.
- **Export:** Markdown export with README section, architecture overview, concepts summary, and a line-reference appendix; a one-page cheat sheet as PDF if time allows (otherwise Markdown).

Done when: each finished tab works on the sample project. List what was cut in your summary.

### Phase 8: Polish, README, deploy, and demo prep (about 3 hours)

Tasks:
1. Design audit against Section 2.8: search the CSS for gradients, box-shadows on panes, all-caps `text-transform`, and letter-spacing eyebrows; remove any. Check keyboard focus, AA contrast, the 360px layout, and reduced motion. Review screenshots of each tab, list anything that looks like a generic template default, and fix it.
2. Write `README.md`: the problem, solution, architecture diagram (ASCII or Mermaid), the "facts from analysis, narrative from AI" explanation, full tech stack, every library, API, and dataset used, setup steps, how to swap AWS services via the adapters, limitations (Python only, static analysis only), and roadmap.
3. Add a Dockerfile or simple deploy instructions for a live demo (EC2, Amplify, or Render); keep secrets out of the repo.
4. Verify the git history contains no keys.
5. Write a demo script for a 2 to 3 minute video: 20 seconds on the problem, about 90 seconds live (upload sample, click a chip, explain a function, show a Health issue, finish on Practice), and 30 seconds on architecture and the AWS adapter layer.
6. Draft the Devpost sections: overview, problem, solution, architecture, tech stack, challenges, what's next.

Done when: a fresh clone follows the README and runs. Provide the demo script and Devpost draft in your final summary.

---

## 4. Begin

Start now with **Phase 0**. When it is done, summarize and wait for the user to reply "next".
