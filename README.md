# Vibe Decoded

**See how a project works, line by line.**

Vibe Decoded takes a Python project (a zip or a public GitHub link) and turns it into a navigable, verified explanation of how it works: its functions, classes, data structures, object-oriented design, algorithms, entry points, call chains, and code health. Every count, concept, and claim is tied to an exact file and line, verified by static analysis rather than guessed by an AI.

Built for the National Hackathon 2026 (AWS Student Builder Group at COMSATS University Islamabad, Sahiwal Campus, with ILC and Devsinc).

## The problem

Students increasingly submit projects that an AI assistant wrote for them ("vibe coded"), then cannot explain them in a viva. Teachers have to work out what a project actually does before they can ask good questions. Developers joining an unfamiliar codebase face the same wall. Asking a chatbot "explain this repo" gives fluent text that may invent functions, miscount classes, or cite lines that do not exist, and the reader has no way to tell.

## What it does

Upload a project, or try the bundled sample, and get eight views. Every reference in every view is a **line reference chip** (for example `library.py 19-32`); clicking it opens the file and highlights exactly those lines.

| View | What it shows |
|---|---|
| Overview | What the project does (AI paragraph, checked), entry points, a totals table, a sortable Files table (role, purpose, size), and a sortable table of every function |
| Map | A graph of files, classes, and functions with call, import, and inheritance edges, plus a keyboard-friendly list view |
| Concepts | Data structures (with roles such as stack, queue, cache, visited set), OOP concepts, and algorithms, each with a plain definition |
| Flow | The chain of calls from any entry point, with the line of every call, handling recursion |
| Health | Bare `except`, complexity, length, unused code, duplicates, and unguarded file or network calls, sorted by severity with fixes |
| Security | 13 named static security tests in a plain table (Passed, N issues, or Not run), then every finding with severity, confidence, CWE, OWASP category, the flagged lines, and a fix |
| Practice | Viva questions written from your own functions, with answers graded against the code and a score per module |
| Export | Markdown docs (README section, report description, architecture, files and their purpose, concepts, security summary, line-reference appendix) and a one-page cheat sheet |

The Notes pane explains any selected function or class at three levels (beginner, exam-ready, interviewer), in English or Roman Urdu.

On screens 900px and wider the panes are resizable: drag any splitter (or focus it and use the arrow keys; double-click resets it), hide the files or notes pane to a thin rail, maximize the code, wrap long lines, and change the code size with A- and A+. The Layout menu in the app bar offers Balanced, Code focus, and Notes focus sizes and Reset layout. Sizes, hidden panes, code size, and wrapping are remembered in the browser (localStorage); narrower screens keep the stacked layout.

Every open file starts with a **Purpose** block above its code: the file's role, a one-sentence purpose, the project files it depends on and is used by, and its key classes and functions as line chips. The role (entry point, API layer, data models, database access, tests, UI and views, configuration, utilities) comes from evidence the analyzer found, such as a `__main__` block, route decorators, dataclasses, SQL strings, or environment reads, and each piece of evidence has its own chip. When the evidence is weak the role is "general" rather than a guess. The purpose sentence is written by the AI from those facts only, when the file is opened, and checked: a sentence that names a file or code name not in the facts, cites a line outside them, or states a wrong count is removed. Without the AI, the block shows a sentence built from the analysis, such as "Defines 8 classes (Person, Member, Librarian and 5 more) with 22 methods. Used by app.py and library.py."

## How it works: facts from analysis, narrative from AI

```mermaid
flowchart LR
    U[Zip or GitHub URL] --> I[Ingest<br/>zip-slip and size checks<br/>.py files only]
    I --> A[Static analyzer<br/>Python ast, radon, networkx]
    A --> F[(Findings<br/>every one has file, start_line, end_line)]
    F --> V1[Map, Concepts, Flow,<br/>Health, Export]
    F --> P[Grounded prompt<br/>facts plus line-numbered source]
    P --> L[Amazon Bedrock<br/>Nova via Converse API]
    L --> C{Validator}
    C -- citations inside the node --> E[Explanation with chips]
    C -- invented lines or wrong counts --> X[Dropped or marked unverified]
    S[(Storage adapter<br/>local disk or S3)] --- F
```

1. **Facts come from static analysis.** Python's `ast` module (tree-sitter for JavaScript, TypeScript, Java, C, and C++) produces every count, structure, concept, and line number. Uploaded code is parsed, never imported or run. Line numbers come straight from AST nodes, and the source is never reformatted, so they match what you see.
2. **Narrative comes from the LLM, and only narrative.** Amazon Bedrock receives the analyzer's facts for one function or class plus its source with the real line number in front of every line. It writes the explanation, quiz questions, and summary text, never the facts.
3. **A validator checks every answer before it reaches the screen.** Each cited line range must lie inside the function being explained; a citation that does not is dropped and the step is marked unverified, so it never becomes a chip. Line numbers written in the prose are checked too. In the project summary, any sentence that states a wrong count ("7 files" when there are 6) is removed.
4. **Without a key, everything except the AI text still works.** Explanations show "AI explanations are unavailable. Showing analysis only." with the analyzer facts, Practice falls back to questions built from the analysis with self-marking, and Overview and Export use a summary written from the analysis.

## Tech stack

- **Backend:** Python 3.12+ (3.13 recommended), FastAPI, the `ast` standard library module, radon (cyclomatic complexity), networkx (graphs), boto3 (Amazon Bedrock and S3), pytest
- **Frontend:** React, Vite, TypeScript, CodeMirror 6 (code viewer with line decorations), Cytoscape.js (map), plain CSS with design tokens
- **AWS:** Amazon Bedrock (Converse API, Amazon Nova Lite by default), optional Amazon S3 for storage

## Security tests

The Security tab runs a suite of named static checks. Nothing is executed: the tests read source text, Python `ast` trees, and tree-sitter trees. Every finding has a file, a start and end line, the exact source lines (secrets masked to their first 3 characters), a severity (critical, high, medium, low, info), a confidence (high, medium, low), a CWE, an OWASP Top 10 category, a plain explanation, why it matters, a fix, and a defensive safe example. The tab always says: "These are static checks. Results can include false positives and cannot find every issue."

| # | Test | What it checks | Covers |
|---|---|---|---|
| 1 | Hardcoded secrets | Key and token formats, private key blocks, passwords in connection strings, password-like assignments, with a randomness check; placeholders and test files get lower confidence | All source and config files |
| 2 | Committed environment files | `.env`, key files, `.npmrc` and similar that no `.gitignore` in the project excludes | Project files |
| 3 | Injection | SQL built with f-strings, concatenation, `%`, or `.format()` passed to execute-style calls; shell commands with `shell=True` or non-literal input; `eval`/`exec`/`compile` on non-literals | Python (AST); JavaScript, TypeScript, Java, C, C++ (tree-sitter, direct forms) |
| 4 | Unsafe deserialization | pickle, marshal, shelve, `yaml.load` without a safe loader, Java `ObjectInputStream`, node-serialize | Python; Java; JavaScript |
| 5 | Weak cryptography | MD5 or SHA-1 for passwords, DES / 3DES / RC4 / Blowfish, ECB mode, `random` or `Math.random` for tokens, keys and IVs in the code | Python; JavaScript, TypeScript; Java |
| 6 | Insecure configuration | Debug mode (and on `0.0.0.0`), `verify=False` and other TLS bypasses, wildcard CORS, framework secret keys in the code, CSRF turned off | Python; JavaScript, TypeScript; Java |
| 7 | Path and file handling | File open, send, and delete calls with paths from request data or route parameters and no path check; tar extraction without a filter; Java zip slip | Python; JavaScript, TypeScript; Java |
| 8 | Client-side web risks | `innerHTML`, `dangerouslySetInnerHTML`, `document.write`, `eval`, tokens in `localStorage` | JavaScript, TypeScript, JSX, TSX |
| 9 | Authentication heuristics | Plaintext password storage or comparison, JWT with `none` or a weak literal secret, admin / delete / update routes with no visible auth (a heuristic: low or medium confidence) | Python; JavaScript, TypeScript; routes in every language |
| 10 | Error handling and information leakage | Exception text or stack traces in responses, empty `except` / `catch` blocks, passwords or tokens in logs | Python; JavaScript, TypeScript, Java, C++ |
| 11 | Dependency pinning | Unpinned entries in `requirements*.txt` and `package.json` (npm ranges only without a lock file) | Python and npm manifests |
| 11b | Known vulnerabilities (OSV.dev) | Pinned versions looked up in the OSV.dev database | Python and npm manifests |
| 12 | Container and CI files | Dockerfiles running as root, `latest` or missing base tags, secrets in `ENV`/`ARG`, `curl \| sh`, privileged containers | Dockerfile, compose, CI files, shell scripts |
| 13 | Taint-lite | Request data, route parameters, `input()`, or `sys.argv` reaching SQL, shell, eval, deserialization, or file calls without a sanitizer, **inside one function only** | Python; JavaScript, TypeScript (Express) |

How it behaves:

- When two tests flag the same lines, each finding says "Also flagged by" the other, so one problem is not read as two.
- **Known vulnerabilities uses an external service** and is off by default. Set `SECURITY_OSV_CHECK=1` to send only package names, versions, and ecosystems (never source code) to `https://api.osv.dev` with an 8-second timeout. Turned off or offline, the test shows "Not run".
- **Bandit cross-check (optional):** when the `bandit` package is installed (it is in `requirements.txt`), it runs on the Python files as an independent check, and our findings on lines Bandit also reports are marked "Also flagged by Bandit". Bandit parses code and never runs it. If it is missing or fails, it is skipped silently; set `SECURITY_BANDIT=0` to turn it off.
- Opening a finding asks the AI for a plain explanation and a fix for that code. The AI sees the finding's facts and the lines around it with every secret masked; its line references are checked by the same validator as function explanations. Without the AI, the finding's own explanation and fix are shown with "AI explanations are unavailable. Showing analysis only."
- Uploads keep `.env`, `.gitignore`, `requirements*.txt`, `package.json`, Dockerfiles, CI files, and settings files (YAML, JSON, TOML, INI) for these tests. They are not counted as source files. `.env` and key files are stored with every value masked, so their line references open in the viewer without exposing secrets.
- Hardcoded secrets and empty `catch` blocks used to be Health checks; they now live only in the Security tab, so nothing is shown twice.
- `sample_project/admin.py`, `.env`, `Dockerfile`, and `requirements-dev.txt` hold **intentional** examples (each marked with an "Intentional" comment) so every applicable test has something real to find. `backend/tests/fixtures/security/` has a vulnerable and a safe fixture per test, and the tests assert exact line ranges for both.

## Libraries, APIs, and datasets

All project code was written during the hackathon. These open-source libraries are used as dependencies:

| Library | Version | License | Used for |
|---|---|---|---|
| FastAPI | 0.165.0 | MIT | HTTP API |
| Uvicorn | 0.55.0 | BSD-3-Clause | ASGI server |
| python-multipart | 0.0.34 | Apache-2.0 | Zip uploads |
| python-dotenv | 1.2.4 | BSD-3-Clause | Loading `.env` |
| networkx | 3.7 | BSD-3-Clause | Import and call graphs |
| radon | 6.0.1 | MIT | Cyclomatic complexity |
| boto3 | 1.44.13 | Apache-2.0 | Amazon Bedrock and S3 |
| tree-sitter (py-tree-sitter) | 0.27.0 | MIT | Parsing languages other than Python |
| tree-sitter-language-pack | 1.28.0 | MIT (grammars keep their upstream licenses) | Grammars for tree-sitter, downloaded once by the setup command |
| Bandit | 1.9.4 | Apache-2.0 | Optional cross-check for the Python security findings (skipped when missing) |
| pytest | 9.2.0 | MIT | Tests (development only) |
| httpx | 0.29.0 | BSD-3-Clause | Test client (development only) |
| React, React DOM | 19.3.1 | MIT | User interface |
| Vite, @vitejs/plugin-react | 8.4.0, 6.3.0 | MIT | Frontend build and dev server |
| TypeScript | 7.0.2 | Apache-2.0 | Type checking |
| CodeMirror (@codemirror/state, view, language, lang-python), @lezer/highlight | 6.x, 1.2.5 | MIT | Read-only code viewer with highlighted ranges |
| Cytoscape.js | 3.35.0 | MIT | Map graph |
| react-resizable-panels | 4.27.0 | MIT | Resizable, collapsible panes and keyboard-accessible splitters |
| Fontsource: IBM Plex Sans, IBM Plex Mono, Newsreader | 5.3.0 | OFL-1.1 (fonts) | Self-hosted fonts, no external font requests |

**APIs:** Amazon Bedrock Converse API (model `amazon.nova-lite-v1:0` by default), or the Google Gemini API (`generateContent`) when `LLM_PROVIDER=gemini`. GitHub's public repository archive download (`https://github.com/<owner>/<repo>/archive/...zip`) for GitHub links. OSV.dev vulnerability API (`https://api.osv.dev/v1/querybatch`), only when `SECURITY_OSV_CHECK=1`, with package names and versions only.

**Datasets:** none. The sample project in `sample_project/` was written for this hackathon and is deliberately messy, with one fake API key (`lm-live-...`, not a real credential) and a set of clearly marked intentional security weaknesses for the Security tab to find. None of the values are real credentials.

## Run it locally

Requirements: Python 3.12 or newer (3.13 recommended), Node.js 20.19 or newer (22 recommended), and Git.

```bash
git clone <this repository> vibe-decoded
cd vibe-decoded
```

**Backend** (terminal 1):

```bash
cd backend
python -m venv .venv      # on Windows, use "py -m venv .venv" if "python" is not found
# Windows: .venv\Scripts\activate      macOS/Linux: source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
```

**Frontend** (terminal 2):

```bash
cd frontend
npm ci
npm run dev
```

Open http://localhost:5173 and choose **Try the sample project**. The dev server proxies `/api` to the backend on port 8000.

**Language grammars (for languages other than Python):** Python is analyzed with the standard library and needs nothing extra. Other languages use tree-sitter grammars, which are downloaded once:

```bash
cd backend && python -m app.analyzer.languages.setup
```

See [Multi-language analysis](#multi-language-analysis) for how this works.

**Tests:**

```bash
cd backend && pytest        # 215 tests: every detector against fixtures with exact line ranges, the validator, the API
cd frontend && npm run build  # type checks, then builds
```

**AI explanations (optional):** copy `.env.example` to `.env` and set `AWS_BEARER_TOKEN_BEDROCK` (a Bedrock API key) or standard AWS credentials, with model access to Amazon Nova Lite enabled in your region. Then check the connection:

```bash
cd backend && python -m app.llm_provider
# "Bedrock is reachable with amazon.nova-lite-v1:0" or the exact reason it is not
```

If your account needs a cross-region inference profile, set `BEDROCK_MODEL_ID=us.amazon.nova-lite-v1:0`.

## Configuration

All settings are environment variables (see `.env.example`); `.env` is git-ignored.

| Variable | Default | Meaning |
|---|---|---|
| `AWS_BEARER_TOKEN_BEDROCK` | empty | Bedrock API key. Standard AWS credentials or an IAM role also work. |
| `AWS_REGION` | `us-east-1` | Region for Bedrock and S3 |
| `BEDROCK_MODEL_ID` | `amazon.nova-lite-v1:0` | Model used for all AI text |
| `LLM_MAX_TOKENS`, `LLM_TEMPERATURE` | `1200`, `0.2` | Per-call caps |
| `LLM_PROVIDER` | `bedrock` | `bedrock` or `gemini`: which LLM adapter writes the AI text |
| `GEMINI_API_KEY`, `GEMINI_MODEL` | empty, `gemini-3.5-flash-lite` | Google Gemini key (from Google AI Studio) and model, used when `LLM_PROVIDER=gemini` |
| `GEMINI_API_KEYS` | empty | Optional comma-separated backup keys. When a key is rate-limited (HTTP 429) the next one answers at once and the limited key rests for a minute; a refused key is skipped |
| `STORAGE_BACKEND` | `local` | `local` or `s3` |
| `DATA_DIR` | `backend/data` | Local storage folder |
| `S3_BUCKET`, `S3_PREFIX` | empty, `vibe-decoded/` | S3 location when `STORAGE_BACKEND=s3` |
| `MAX_UPLOAD_MB`, `MAX_FILES`, `MAX_FILE_KB` | `5`, `150`, `512` | Upload limits |
| `TREE_SITTER_GRAMMAR_DIR` | pack cache | Folder for tree-sitter grammars (the Docker image uses `/opt/grammars`) |
| `SECURITY_OSV_CHECK` | `0` | `1` lets the Security tab look up pinned dependency versions on OSV.dev (names and versions only) |
| `SECURITY_BANDIT` | `1` | `0` turns off the optional Bandit cross-check |

## Swapping AWS services: the adapter layer

Every cloud call goes through one small module, so changing a service is a one-file change and nothing else in the app moves.

| Adapter | Interface | Today | To swap |
|---|---|---|---|
| `backend/app/llm_provider.py` | `complete(system, user) -> LLMResult` | Bedrock Converse (default) or Google Gemini | Set `LLM_PROVIDER=gemini` (with `GEMINI_API_KEY`) to switch, change `BEDROCK_MODEL_ID` for another Bedrock model, or add a class with the same `complete` method and return it from `make_provider()` |
| `backend/app/storage.py` | `save_source`, `read_source`, `save_json`, `load_json`, `exists` | `LocalStorage`, `S3Storage` | Set `STORAGE_BACKEND=s3`, or add a class with these five methods (for example DynamoDB for the JSON documents) and select it in `get_storage()` |
| `backend/app/speech.py` | `synthesize(text, language) -> bytes or None` | Disabled stub | Implement with Amazon Polly (`synthesize_speech`) and return it from `get_speech()` |

Adapters never raise to their callers: an unavailable service returns a typed "unavailable" result and the UI falls back to analysis only.

## Multi-language analysis

Files are routed to a **language adapter** by extension (`backend/app/analyzer/languages/`). Every adapter returns the same finding shape, `{id, kind, name, file, start_line, end_line, details}`, with the language in `details.language`, so every view works the same way for every language. A project can mix languages. Files in unsupported languages are listed as skipped, never treated as errors.

- **Python** uses the original `ast` analyzer, unchanged (`python_adapter.py`).
- **Other languages** use one generic tree-sitter extractor (`treesitter.py`) driven by a per-language config in `configs/`. A config lists node types for functions, methods, classes, interfaces, calls, imports, and branch points (for complexity); type and constructor names that count as data structures; and OOP keywords such as extends, implements, override, abstract, private, and protected.
- **Line numbers** come from byte offsets, split on `\r\n`, `\r`, and `\n` exactly like the Python analyzer and the code viewer. tree-sitter's own rows are 0-based and ignore a lone `\r`, so they are not used.
- **Calls in other languages are matched by name**, so call edges are marked `approximate: true`.
- **Grammars are never downloaded during analysis.** `tree-sitter-language-pack` 1.x does not bundle grammars: its `get_parser()` downloads a missing grammar on first use. Vibe Decoded only loads grammars that are already installed (checked with `downloaded_languages()`, loaded with `get_language()` and a fresh `tree_sitter.Parser` per file) and downloads them only through `python -m app.analyzer.languages.setup` (which calls `download([...])`). A language whose grammar is missing is listed as skipped with that command as the fix.

Adding a language means writing one config file.

### Supported languages

| Feature | Python | JavaScript and TypeScript | Java | C and C++ |
|---|---|---|---|---|
| Extensions | `.py` | `.js` `.jsx` `.mjs` `.cjs` `.ts` `.tsx` `.mts` `.cts` | `.java` | `.c` `.h` (C); `.cpp` `.cc` `.cxx` `.hpp` `.hh` `.hxx` (C++); a `.h` header counts as C++ when the project has C++ sources |
| Parser | `ast` (standard library) | tree-sitter (`javascript`, `typescript`, `tsx` grammars) | tree-sitter (`java` grammar) | tree-sitter (`c` and `cpp` grammars) |
| Functions and methods | Yes, with decorators, nesting, parameters, return annotations | Yes: declarations, arrow functions and function expressions bound to a name, methods, getters and setters; decorators in TypeScript | Yes: methods, constructors (including record compact constructors), lambdas bound to a name; annotations such as `@Override` | Yes: function definitions (not bare declarations), methods inside a class and outside it (`double Circle::area() {...}`, in any file), lambdas bound to a name; `[[attributes]]` |
| Classes | Yes, including dataclasses and metaclasses | Yes, including abstract classes and TypeScript interfaces | Yes: classes, interfaces, abstract classes, enums, records, static nested classes | Yes: classes and structs with a body, including class templates; `typedef struct {...} Name` |
| OOP concepts | Inheritance, overriding, encapsulation, abstraction, polymorphism | `extends`, `implements`, overriding, `private`/`protected`/`#private`, abstract classes | `extends`, `implements` (also through several levels), `@Override`, `private`/`protected`, abstract classes and interfaces, polymorphism, composition by field type | Inheritance, `virtual` and `override` (read from the declaration in the class), pure virtual (`= 0`) as abstraction, `public:`/`protected:`/`private:` sections (class members private and struct members public by default), polymorphism |
| Data structures | list, dict, set, tuple, deque, heapq, Counter, and more, with roles | Array, Map, Set, WeakMap, WeakSet, array and object literals, with roles (stack, queue, visited set, cache) | ArrayList, LinkedList, HashMap, TreeMap, HashSet, TreeSet, Stack, Queue, Deque, ArrayDeque, PriorityQueue, arrays, with roles (stack, queue, priority queue, visited set, cache) | `std::vector`, `array`, `list`, `deque`, `stack`, `queue`, `priority_queue`, `map`, `unordered_map`, `set`, `unordered_set`, C arrays (not `char` buffers), with roles (stack, queue, priority queue, visited set, cache); structs that point to their own type as linked-list or tree nodes |
| Algorithms and patterns | Recursion, sorting, searching, async, and more | Recursion, sorting, searching, async/await, promises | Recursion, sorting (`Collections.sort`, `Arrays.sort`, `list.sort`), binary search | Recursion, sorting (`std::sort`, `qsort`), binary search (`std::binary_search`, `bsearch`), templates, manual memory (`malloc`/`free`, `new`/`delete`) as a noted pattern |
| Entry points | `__main__`, argparse, Flask, FastAPI, Django, click | `package.json` (`main`, `module`, `bin`, `node` start script), Express routes | `public static void main(String[] args)`, Spring `@GetMapping`, `@PostMapping`, `@RequestMapping` and similar in a `@RestController` or `@Controller` | `main()` |
| Framework concepts | None | React function and class components (Concepts tab) | Spring routes (Overview and Flow) | None |
| Complexity | radon | Branch count from the syntax tree (same rule as radon's cyclomatic complexity, not identical numbers) | Branch count from the syntax tree; `default:` labels do not count | Branch count from the syntax tree; `default:` labels do not count |
| Call graph and Flow | Resolved through imports, exact | Matched by name, marked approximate | Matched by name, marked approximate; `new Circle()` links to the constructor | Matched by name, marked approximate; `Item::describe()` uses its qualifier; `new Circle()` links to the constructor; a call through a pointer to a base class stays unresolved when several classes define the method |
| Health checks | Bare `except`, complexity, length, unused functions and imports, duplicates, unguarded file or network calls | Complexity, length, duplicates | Complexity, length, duplicates | Complexity, length, duplicates |
| Code viewer highlighting | Yes | Yes | Yes | Yes |

Not yet covered for JavaScript and TypeScript: unused-code and missing-error-handling checks, type-aware call resolution (calls on objects are matched by method name only), and frameworks other than React and Express. `samples/web-shop/` is a small mixed JavaScript and TypeScript project; zip that folder and upload it to try these features.

Not yet covered for Java: unused-code and missing-error-handling checks, type-aware call resolution (a call on a variable is matched by method name, and left unresolved when two classes share that name), frameworks other than Spring MVC, and Kotlin. `samples/task-board/` is a small Java project (an interface, an abstract class, collections with roles, a `main` method); zip that folder and upload it.

Not yet covered for C and C++: macros (they are not expanded, so code generated by a macro is not seen), unused-code and missing-error-handling checks, memory leaks (allocation and release are noted, never judged), type-aware call resolution, overload resolution (overloads share a name), and namespaces in names (`shop::fib` is shown as `shop.fib`, a namespace's functions as plain names). `samples/library-cpp/` is a small C++ project with one C file; zip that folder and upload it.

## Deploy

The `Dockerfile` builds one container in which FastAPI serves both the API and the built frontend on port 8000.

```bash
docker build -t vibe-decoded .
docker run -p 8000:8000 --env-file .env -v vibe-data:/data vibe-decoded
# open http://localhost:8000
```

- **Amazon EC2:** install Docker, run the command above, and open port 8000 (or put it behind a load balancer). Prefer an IAM instance role with `bedrock:InvokeModel` over a key in `.env`.
- **AWS App Runner:** push the image to Amazon ECR, create a service from it on port 8000, and attach an instance role for Bedrock. Use `STORAGE_BACKEND=s3` because the container disk is not permanent.
- **Render:** create a Web Service from this repository with the Docker runtime, add the environment variables in the dashboard, and attach a disk at `/data` (or use S3).

Secrets are never baked into the image: `.dockerignore` excludes `.env`, and all keys come from the environment.

## API

| Method and path | Purpose |
|---|---|
| `POST /api/projects` | Multipart `file` (.zip) or `url` (public GitHub repository) |
| `POST /api/projects/sample` | Load the bundled sample project |
| `GET /api/projects/{id}/summary` | Totals, files, each file's role and links (`file_info`), libraries, parse errors |
| `GET /api/projects/{id}/findings?kind=&file=` | Functions, classes, concepts, entry points, health issues |
| `GET /api/projects/{id}/graph` | Nodes and edges for the Map |
| `GET /api/projects/{id}/files/{path}` | Original, unmodified source (`.env` and key files: values masked) |
| `POST /api/projects/{id}/explain` | `{node_id, level, language}`; `node_id: "project"` for the project summary |
| `POST /api/projects/{id}/file-purpose` | `{path, level, language}`: what one file does, checked against its facts |
| `GET /api/projects/{id}/security` | Every security test (what it checks, languages, Passed / N issues / Not run) and all findings |
| `POST /api/projects/{id}/security/explain` | `{finding_id, level, language}`: a checked AI explanation and fix for one finding |
| `GET /api/projects/{id}/flow?entry=&max_depth=` | Call chain from an entry point or function |
| `POST /api/projects/{id}/practice/questions` and `/practice/grade` | Practice questions and grading |
| `GET /api/projects/{id}/export?format=markdown|cheatsheet&sections=` | Markdown docs |

## Security and limits

- Uploaded code is only parsed, never imported or executed.
- Zip members are validated one by one; `..`, absolute paths, and drive letters reject the whole archive. Symlinks, virtual environments, and `node_modules` are skipped. Only files of a supported language, plus the config files the security tests read, are kept; the rest are listed as skipped.
- Caps: 5 MB upload, 150 source files, 512 KB per file, enforced while reading so a forged zip header cannot bypass them.
- GitHub downloads go over HTTPS to github.com and codeload.github.com only; redirects anywhere else are refused. There is no `git clone`, so no hooks run.
- Raw source is served only for files in the project's manifest, so path traversal cannot reach other files.

## Limitations

- Python, JavaScript, TypeScript, Java, C, and C++ only. See [Supported languages](#supported-languages) for what each one covers.
- Calls in JavaScript, TypeScript, Java, C, and C++ are matched by name, so some call edges may point at the wrong function with the same name.
- Static analysis only: calls on objects whose type is only known at run time (for example `obj.method()` on a local variable) are left unresolved rather than guessed, so some call edges are missing.
- Data structures are counted where they are assigned to a name or attribute; roles are inferred only when usage shows them.
- There are no user accounts; anyone with a project link can open it. Do not upload private code to a public deployment.
- Practice scores are kept in the browser.
- Security tests are static and pattern-based: they can report false positives and miss real problems. Taint-lite follows values inside one function only, and the route-auth check cannot see authentication applied in another file.

## Roadmap

- C#, Go, PHP, and Dart, using the same findings model. New languages are added by writing one config file in `backend/app/analyzer/languages/configs/`.
- Read-aloud explanations through the speech adapter (Amazon Polly)
- Teacher mode: compare a student's explanation with the analysis and generate a viva sheet per student
- Accounts and saved projects backed by Amazon Cognito and DynamoDB
- PDF export of the cheat sheet

## Project structure

```
backend/app/
    main.py, config.py
    analyzer/        parser, functions, classes, oop, structures, algorithms, health, graph,
                     entrypoints, symbols (name resolution), summary, files (file roles), runner
    analyzer/languages/  adapter registry, Python adapter, tree-sitter extractor, configs/ per language
    analyzer/security/   one module per security test, the engine, redaction, Bandit cross-check
    llm_provider.py  Bedrock adapter        storage.py  local disk and S3 adapter
    speech.py        speech adapter (stub)   prompts.py  grounded prompt templates
    validator.py     citation and count checks
    explain.py, practice.py, export.py, flow.py, ingest.py, projects.py, security_explain.py
    routes/          API routes
backend/tests/       one test file per detector (fixtures with exact line ranges), validator, API
frontend/src/        components, views, state, styles/tokens.css, api.ts
sample_project/      the demo project (Python), with intentional security examples in admin.py
samples/web-shop/    a JavaScript and TypeScript sample
samples/task-board/  a Java sample
samples/library-cpp/ a C++ sample with one C file
docs/                demo script and Devpost draft
```
