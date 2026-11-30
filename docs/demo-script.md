# Demo script (2 minutes 40 seconds)

Before recording: start the backend and frontend (or the Docker container), set the Bedrock key, open the upload screen at 1280px wide, and click **Explain this function** on `Library.add_book` once beforehand so the explanation is cached and appears instantly. Close other tabs.

## 0:00 to 0:20. The problem

> "A lot of student projects today are written by AI. In the viva, the student can't explain their own code. Teachers can't tell what the project really does, and asking a chatbot gives confident answers with made-up functions and wrong line numbers. Vibe Decoded fixes that: every claim it makes is tied to an exact file and line."

Show the upload screen: the heading, the drop area, the GitHub field.

## 0:20 to 1:50. Live

1. **Load (0:20).** Click **Try the sample project**.
   > "This is a messy, AI-style library manager: seven files, 55 functions, nine classes. Those counts come from Python's own parser, not from a model."
   Point at the Overview: the summary paragraph, entry points, totals.

2. **Click a chip (0:35).** In the functions table, click the chip `search.py 6-32`.
   > "Every reference in the app is a chip. Click it and the exact lines open and highlight."
   Then open **Concepts** and click the chip for `self.history`.
   > "It found that this list is used as a stack, because the code appends and pops. Inheritance, polymorphism, a heap, recursion: all tied to lines."

3. **Explain a function (0:55).** Select `Library.add_book` in the table. In the Notes pane, click **Explain this function**.
   > "Now the AI explains it. But it only gets this function's facts and its numbered source, and every line it cites is checked. If it cites a line outside the function, the citation is removed. You only ever see chips that are verified."
   Click one step's chip to show it lands on the right lines. Switch Language to **Roman Urdu** and click again.
   > "Same explanation, in Roman Urdu, for students who think in Urdu."

4. **Health and Security (1:20).** Open **Health**.
   > "Health finds real problems with line numbers: a bare except, a function with complexity 15, duplicated code, unused functions."
   Open **Security**.
   > "Thirteen named static security tests, each Passed, a number of issues, or Not run. Every finding has a severity, a confidence, a CWE, and exact lines. The sample's admin tools are deliberately unsafe so there is something to find."
   Click the **Hardcoded secret** chip `config.py 10`: the key is masked everywhere in the app.

5. **Practice (1:35).** Open **Practice**, keep `search.py`, click **Start practice**. Type a short answer and click **Check answer**.
   > "And this is the viva. Questions come from the student's own functions, the answer is graded against the code, and each module gets an understanding score."

## 1:50 to 2:20. Architecture and AWS

Switch to the README's architecture diagram (or a slide of it).

> "The design rule is: facts from static analysis, narrative from the AI. Python's ast module gives every count and line; Amazon Bedrock, through the Converse API with Amazon Nova, writes the words; a validator sits between them."

> "Every AWS service sits behind a one-file adapter. Bedrock in llm_provider.py, storage in storage.py with local disk or S3, and a speech adapter ready for Polly. Swapping a service doesn't touch the rest of the app. And if the model is down, every view except the explanations still works on pure analysis."

## 2:20 to 2:40. Close

> "Vibe Decoded: see how a project works, line by line. For students preparing for a viva, teachers reviewing projects, and developers joining new code."

End on the Overview with a chip highlighted.

## If something fails during recording

- No Bedrock key or a throttle: the app shows "AI explanations are unavailable. Showing analysis only." Say: "Even with the AI off, every fact and chip still works," and continue with Health and Practice (which falls back to analysis-based questions and self-marking).
- Slow network: everything except the AI text runs locally; the sample project needs no upload.
