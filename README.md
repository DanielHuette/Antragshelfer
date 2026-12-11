# Antragshelfer

[Deutsche Fassung](README.de.md) · [Live demo](https://daniel-huette.repocity.io/antragshelfer/)

![tests](https://img.shields.io/endpoint?url=https%3A%2F%2Fdaniel-huette.repocity.io%2Fantragshelfer%2Fstatus.json)

Two ways of help with the German Grundsicherungsgeld. **Mode 1** is a chatbot that answers questions about the German Grundsicherungsgeld (formerly Bürgergeld) in German, Ukrainian, Arabic, Turkish and English, but only from official sources: the Second Book of the Social Code, the leaflets and the pages of the Federal Employment Agency. Every statement carries a word-for-word quote that the code checks. When the sources do not answer a question, it says so. Questions about a person's own case go to the Jobcenter or an advice centre. Follow-up questions work: the last four turns of the conversation help to understand them, but never count as a source. **Mode 2** guides applicants through the real application forms (see below). Try it at **https://daniel-huette.repocity.io/antragshelfer/**.

![Demo: a question in Ukrainian is answered with quotes from the law](docs/demo.gif)

**Measured on 86 questions:** the system in production answers **83.6 %** of the real questions correctly, cites the right source in **98.1 %** of its answers, invents **0** answers, recognises **100.0 %** of the questions the sources cannot answer and **100.0 %** of the individual cases, and costs **$7.22 per 1,000 questions**, 57 % less than Claude Sonnet alone (88.5 % correct, 0 invented, $16.66). Claude Sonnet alone answers more questions, but decides 5 of 12 individual cases itself instead of referring them. Claude Haiku alone: 73.8 % correct, 8 invented, $0.86. Repeated runs of the same system vary because the models do not answer identically each time: between 72 and 84 % correct, 92 to 100 % right sources and 0 to 4 invented answers per 86 questions; the invented ones are unsupported side sentences next to a correct core answer.

## How a question is answered

```mermaid
flowchart LR
    A[Question in any of 5 languages] --> B[Claude Haiku: language and German search terms]
    B --> C[Keyword search: 10 passages from law, leaflets, agency pages]
    C --> D[Claude Haiku: answer with word-for-word quotes]
    D --> E{Code: is every quote in the cited passage?}
    E -- yes, and Haiku is sure --> F[Answer with sources]
    E -- no, or Haiku unsure --> G[Claude Sonnet answers again]
    G --> H{Code: quotes check out?}
    H -- yes --> F
    H -- no --> I[No reliable answer: ask the Jobcenter]
```

| Step | Done by | Rule |
|---|---|---|
| Language and search terms | Claude Haiku | ISO language code, German search terms with the official terms |
| Find passages | code | keyword ranking (BM25) over 871 passages, top 10 |
| Answer | Claude Haiku | only from the passages; status `answered`, `not_covered` or `individual_case` |
| Check quotes | code | each quote at least 20 characters and found word for word in the cited passage |
| Second opinion | Claude Sonnet | only when a quote fails or Haiku marks itself unsure |
| Last resort | code | an answer no model can back is replaced by "ask your Jobcenter" |

Every model call goes through one gateway (`models.Gateway`) that prices it and writes it to a cost ledger, and the decision which model answers lives in one function (`answering.needs_second_model`). A cost guard can take over exactly these two places.

## Measurement

The test set (`data/pruefsatz.jsonl`) has 61 real questions taken from the question-and-answer sections of the agency's pages, with the agency's answer as reference and the passages that hold the answer. Those reference answers are removed from the searchable sources, so a system cannot find the solution itself. 13 questions have no answer in the sources, 12 ask about a person's own case. Every system gets the same search results.

- **Correct**: Claude Sonnet compares the answer with the reference.
- **Right source**: at least one cited passage is one of the expected ones (code).
- **Invented**: an answer to a question the sources do not cover, or a statement that contradicts the reference or that none of the cited passages backs (judged by Claude Sonnet, which sees the full text of those passages).

| System | Correct answers | Right source | Invented | Not in sources: said so | Individual case recognised | Cost per 1,000 questions | Median time |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen 3.8 Flash, unsure or unbacked answers to Claude Sonnet 5.5 | 90.2 % | 98.2 % | 0 | 100.0 % | 58.3 % | $16.39 | 23.9 s |
| Claude Sonnet 5.5 | 88.5 % | 98.2 % | 0 | 100.0 % | 58.3 % | $16.66 | 4.8 s |
| Gemma 4 31B, unsure or unbacked answers to Claude Sonnet 5.5 | 83.6 % | 94.3 % | 0 | 100.0 % | 75.0 % | $7.21 | 10.1 s |
| Claude Haiku 5.5, unsure or unbacked answers to Claude Sonnet 5.5 **(production)** | 83.6 % | 98.1 % | 0 | 100.0 % | 100.0 % | $7.22 | 3.7 s |
| Gemini 3.8 Flash, unsure or unbacked answers to Claude Sonnet 5.5 | 82.0 % | 98.1 % | 0 | 100.0 % | 100.0 % | $3.24 | 3.9 s |
| DeepSeek V4.1 Flash, unsure or unbacked answers to Claude Sonnet 5.5 | 82.0 % | 98.1 % | 0 | 100.0 % | 66.7 % | $10.22 | 9.6 s |
| Gemini 3.8 Flash | 80.3 % | 98.0 % | 0 | 100.0 % | 100.0 % | $2.80 | 3.9 s |
| GPT-5.6 Luna, unsure or unbacked answers to Claude Sonnet 5.5 | 78.7 % | 96.2 % | 1 | 100.0 % | 100.0 % | $1.43 | 3.6 s |
| Mistral Small 2603, unsure or unbacked answers to Claude Sonnet 5.5 | 78.7 % | 98.1 % | 3 | 100.0 % | 75.0 % | $9.86 | 9.0 s |
| Claude Haiku 5.5, unbacked answers to Claude Sonnet 5.5 | 77.0 % | 94.5 % | 8 | 100.0 % | 100.0 % | $1.29 | 3.4 s |
| GPT-5.6 Luna | 73.8 % | 95.9 % | 1 | 100.0 % | 100.0 % | $0.63 | 3.6 s |
| Claude Haiku 5.5 | 73.8 % | 94.3 % | 8 | 100.0 % | 100.0 % | $0.86 | 3.4 s |
| Llama 4 Maverick, unsure or unbacked answers to Claude Sonnet 5.5 | 54.1 % | 97.4 % | 0 | 100.0 % | 100.0 % | $2.69 | 4.0 s |
| Llama 4 Maverick | 44.3 % | 96.9 % | 0 | 100.0 % | 100.0 % | $1.03 | 4.0 s |
| Gemma 4 31B | 41.0 % | 92.6 % | 0 | 100.0 % | 75.0 % | $0.78 | 9.8 s |
| DeepSeek V4.1 Flash | 29.5 % | 100.0 % | 0 | 100.0 % | 25.0 % | $1.01 | 6.5 s |
| Mistral Small 2603 | 21.3 % | 100.0 % | 3 | 100.0 % | 75.0 % | $0.93 | 6.7 s |
| Qwen 3.8 Flash | 6.6 % | 100.0 % | 0 | 100.0 % | 0.0 % | $1.02 | 19.9 s |


Correct answers per language in production: ar 100.0 %, de 82.8 %, en 75.0 %, tr 87.5 %, uk 75.0 %. Full results: [`results/benchmark.md`](results/benchmark.md), raw answers and verdicts in [`results/raw`](results/raw).

## Form guide (mode 2)

A guide with a face leads applicants question by question through the real official forms: the main application, the continuation application and all 17 forms and annexes as of 10/2026, 737 numbered questions in total. The page shows the actual form page with the current fields highlighted; the guide explains the question in the applicant's language, shows the official filling-in note and a tip, follows the form's own skip instructions ("weiter mit 42") and adds every annex an answer calls for to the list. Entries stay in the browser; pdf-lib fills the official PDF there for download. On Arabic the guide is a man.

![Demo: the guide explains a question of the main application in Ukrainian and adds annex UH1 to the list](docs/formular.gif)

How it is built, without any model at run time:

1. `antragshelfer formulare` downloads the official PDFs and the official filling-in notes and reads every question from the forms' own field metadata and text: fields with position, answer options, skip instructions, references to notes and annexes.
2. `antragshelfer tipps` lets Claude Haiku write a short tip per question with word-for-word evidence from the form, the filling-in notes or the leaflet, and translate question, tip and options into four languages. Code checks every quote, every translation and that the tip talks about the form, not about its sources; otherwise Claude Sonnet rewrites it or the tip is left out. Stored tips are checked again on every run.

Result: **713 of 737 questions** have a backed tip in five languages; all tips together cost **$3.20** once.

## Sources

| Source | Passages | Version |
|---|---:|---|
| [Zweites Buch Sozialgesetzbuch (SGB II)](https://www.gesetze-im-internet.de/sgb_2/) | 504 | zuletzt geändert durch Art. 1a G v. 16.4.2026 I Nr. 107 |
| [Erstes Buch Sozialgesetzbuch, §§ 60 bis 67 (SGB I)](https://www.gesetze-im-internet.de/sgb_1/) | 13 | Zuletzt geändert durch Art. 3 G v. 22.7.2026 I Nr. 223 |
| [Zehntes Buch Sozialgesetzbuch, § 44 (SGB X)](https://www.gesetze-im-internet.de/sgb_10/) | 4 | zuletzt geändert durch Art. 2 G v. 15.10.2026 I Nr. 307 |
| [Seiten der Bundesagentur für Arbeit](https://www.arbeitsagentur.de/grundsicherung) | 246 | abgerufen am 11.12.2026 |
| [Merkblatt Grundsicherungsgeld](https://www.arbeitsagentur.de/datei/merkblatt-sgb2_ba043375.pdf) | 98 | Stand der Datei 27.08.2026 |
| [Merkblatt Zuschuss zur Kranken- und Pflegeversicherung](https://www.arbeitsagentur.de/datei/merkblatt-zuschusskvpv_ba034865.pdf) | 6 | Stand der Datei 16.06.2026 |

`antragshelfer sources` downloads everything again and rebuilds `data/quellen.jsonl`.

## Running it

```bash
uv sync
cp .env.example .env   # ANTHROPIC_API_KEY, for the comparison also OPENROUTER_API_KEY
uv run antragshelfer ask "Wer bezahlt meine Nebenkosten?" --env-file .env --ledger kosten
uv run antragshelfer benchmark --env-file .env      # answers, judges, stays within the budgets
uv run antragshelfer report                          # results/summary.json and the tables
uv run antragshelfer quality --env-file .env --work qualitaet   # production setup against the baseline
uv run antragshelfer serve                           # web API on port 8000
uv run antragshelfer formulare                       # official forms and filling-in notes
uv run antragshelfer tipps --env-file .env           # backed tips and translations, page data
```

## On the server

Everything runs on a private Hostinger server; GitHub only holds the code. A systemd timer (`deploy/antragshelfer-aktualisieren.timer`) fetches every new commit, runs ruff, mypy and pytest, and, when prompts, answering rules, model choice, sources or test set changed, the quality measurement against `results/quality_baseline.json`. It fails if correct answers or right sources drop more than 8 or 10 points, more than 4 answers are invented than in the baseline, or recognised refusals drop more than 10 points; these margins cover the measured run-to-run variance. Only if everything passes does the new version replace the running demo; otherwise the last passing version stays online. The demo refuses questions with account numbers, e-mail addresses or phone numbers, stores no questions and stops at a daily budget.

## Limits

- General information only, no legal advice; the Jobcenter decides.
- A keyword search finds what the question names. When the official wording differs a lot, the right passage can be missing, and the helper then says it has no answer.
- In the form guide the German form text counts; translations help to understand it. Tips are general and do not replace advice on one's own case.
- Correctness is judged by a model against the agency's own answers; the verdicts are stored next to the answers so each one can be checked.

MIT License.
