# Devpost draft

## Name

Vibe Decoded

## Tagline

See how a project works, line by line. Every claim tied to an exact file and line.

## Overview

Vibe Decoded turns a Python project (a zip or a public GitHub link) into a navigable, verified explanation of how it works. It maps the functions, classes, data structures, object-oriented design, algorithms, call chains, and code health, and every count, concept, and claim in the app is tied to an exact file and line. Click any reference and the code viewer jumps to those lines and highlights them. An AI explains the code in plain language at three levels and in English or Roman Urdu, but it never decides the facts, and every line it cites is checked before you see it.

## Inspiration

AI assistants now write a large share of student projects. In the viva, many students cannot explain the code they submitted, and teachers have no fast way to see what a project really does. Asking a chatbot to "explain this repo" produces fluent text that can invent functions, miscount classes, or cite lines that do not exist. We wanted an explanation you can trust because you can check every sentence against the code.

## What it does

- **Overview:** a checked summary of what the project does, its entry points, a totals table, and a sortable table of every function.
- **Map:** an interactive graph of files, classes, and functions with call, import, and inheritance edges, plus a keyboard-friendly list view.
- **Concepts:** data structures with the role they play (stack, queue, cache, visited set, priority queue, tree), OOP concepts (inheritance, overriding, polymorphism, abstraction, encapsulation, composition), and algorithms (recursion, memoization, binary search, sorting, generators), each with a plain definition.
- **Flow:** the chain of calls from any entry point, with the exact line of every call.
- **Health:** bare `except`, high complexity, long functions, unused code, duplicated functions, and unguarded file or network calls, sorted by severity with a suggested fix.
- **Security:** 13 named static tests (secrets, committed .env files, injection, unsafe deserialization, weak crypto, insecure configuration, path handling, client-side web risks, auth heuristics, error leakage, dependency pinning, container and CI files, and intra-function taint tracking), each finding with severity, confidence, CWE, OWASP category, exact lines, masked secrets, and a fix; Bandit as an optional cross-check.
- **Practice:** viva questions written from the student's own functions, answers graded against the code, and an understanding score per module.
- **Export:** Markdown docs (README section, report-ready description, architecture, concepts, line-reference appendix) and a one-page cheat sheet.
- **Explain this function:** a plain-language walk-through at beginner, exam-ready, or interviewer level, in English or Roman Urdu, with a verified line chip for every step.

## How we built it

The core rule is **facts from static analysis, narrative from the LLM**.

- A static analyzer built on Python's `ast` module (with radon for complexity and networkx for graphs) produces every finding with `file`, `start_line`, and `end_line`. Uploaded code is parsed, never executed. Each detector is a small function with its own tests asserting exact line ranges.
- Amazon Bedrock (Converse API, Amazon Nova Lite) receives the facts for one function or class plus its source with real line numbers, and writes the explanation as JSON.
- A validator checks every response: citations outside the function are dropped and the step is marked unverified, line numbers in the prose are checked, and in the project summary any sentence with a wrong count is removed. Unverified references never become chips.
- FastAPI serves the API; React, TypeScript, and Vite power the interface; CodeMirror 6 renders the code with highlighted ranges; Cytoscape.js draws the map.
- Every AWS service sits behind a one-file adapter: `llm_provider.py` (Bedrock), `storage.py` (local disk or Amazon S3), and `speech.py` (ready for Amazon Polly). If the model is unavailable, every view except the AI text keeps working on pure analysis.
- One Docker image serves the API and the frontend together.

## Challenges we ran into

- **Making line numbers exactly right.** BOMs, encoding declarations, `\r\n` versus `\r` line endings, decorators, and nested functions all shift line numbers if handled carelessly. We read line numbers only from AST nodes, never reformat source, and split lines exactly like Python and CodeMirror do. Fixture tests assert exact ranges.
- **Stopping the AI from inventing facts.** Prompting alone was not enough, so we added a validator between the model and the screen and tested it against fabricated citations and wrong counts.
- **Resolving calls without running code.** Imports, relative imports, `self.` and `super()` calls, and repositories nested inside an extra top folder all need careful static name resolution; we chose to leave a call unresolved rather than guess.
- **Inferring roles without false positives.** A list is called a stack only when the code appends and pops it; testing on real libraries such as networkx caught cases like a results dictionary that looked like a graph.
- **Safe uploads.** Zip-slip, symlinks, zip bombs, and redirects away from GitHub are all blocked and tested.

## Accomplishments that we're proud of

- Every number and line reference in the product is verifiable with one click.
- The validator removes fabricated citations before the user sees them.
- The whole app still works without the AI, so a throttled model never breaks the demo.
- 215 backend tests, browser tests that click every chip and check the highlighted lines, WCAG AA contrast, and full keyboard access.

## What we learned

Grounding an LLM is not only a prompt problem. Giving the model exact facts and then checking its output against those facts produced explanations students can trust and teachers can verify.

## What's next for Vibe Decoded

- JavaScript, TypeScript, and Java support using the same findings model
- Read-aloud explanations with Amazon Polly through the speech adapter
- A teacher mode that generates a viva sheet per student and compares a student's explanation with the analysis
- Accounts and saved projects with Amazon Cognito and DynamoDB
- PDF export

## Built with

python, fastapi, amazon-bedrock, amazon-nova, amazon-s3, boto3, react, typescript, vite, codemirror, cytoscape.js, networkx, radon, docker

## Try it

- Repository: (link)
- Demo video: (link)
- Live demo: (link, if deployed)
