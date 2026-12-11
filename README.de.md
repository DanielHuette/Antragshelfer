# Antragshelfer

[English version](README.md) · [Vorführung](https://daniel-huette.repocity.io/antragshelfer/)

![Tests](https://img.shields.io/endpoint?url=https%3A%2F%2Fdaniel-huette.repocity.io%2Fantragshelfer%2Fstatus.json)

Zwei Hilfen zum Grundsicherungsgeld. **Modus 1** ist ein Chatbot, der Fragen zum Grundsicherungsgeld (früher Bürgergeld) auf Deutsch, Ukrainisch, Arabisch, Türkisch und Englisch beantwortet, aber nur aus amtlichen Quellen: dem Zweiten Buch Sozialgesetzbuch, den Merkblättern und den Seiten der Bundesagentur für Arbeit. Jede Aussage trägt ein wörtliches Zitat, das der Programmcode nachprüft. Steht die Antwort nicht in den Quellen, sagt der Helfer das. Fragen zum eigenen Einzelfall gibt er an das Jobcenter oder eine Beratungsstelle weiter. Nachfragen sind möglich: Die letzten vier Wechsel des Gesprächs helfen, sie zu verstehen, gelten aber nie als Quelle. **Modus 2** führt durch die echten Antragsformulare (siehe unten). Ausprobieren unter **https://daniel-huette.repocity.io/antragshelfer/**.

![Vorführung: eine Frage auf Ukrainisch wird mit Zitaten aus dem Gesetz beantwortet](docs/demo.gif)

**Gemessen an 86 Fragen:** Die Lösung im Betrieb beantwortet **83,6 %** der echten Fragen richtig, zitiert in **98,1 %** ihrer Antworten die richtige Quelle, erfindet **0** Antworten, erkennt **100,0 %** der Fragen, die die Quellen nicht beantworten, und **100,0 %** der Einzelfälle und kostet **7,22 $ je 1.000 Fragen**, 57 % weniger als Claude Sonnet allein (88,5 % richtig, 0 erfunden, 16,66 $). Claude Sonnet allein beantwortet mehr Fragen, entscheidet aber 5 von 12 Einzelfällen selbst, statt sie weiterzugeben. Claude Haiku allein: 73,8 % richtig, 8 erfunden, 0,86 $. Wiederholte Läufe derselben Lösung schwanken, weil die Modelle nicht jedes Mal gleich antworten: zwischen 72 und 84 % richtig, 92 bis 100 % richtige Quelle und 0 bis 4 erfundene Antworten je 86 Fragen; erfunden ist dabei ein unbelegter Nebensatz neben einer richtigen Kernaussage.

## So entsteht eine Antwort

```mermaid
flowchart LR
    A[Frage in einer von 5 Sprachen] --> B[Claude Haiku: Sprache und deutsche Suchbegriffe]
    B --> C[Stichwortsuche: 10 Stellen aus Gesetz, Merkblättern, Seiten der Bundesagentur]
    C --> D[Claude Haiku: Antwort mit wörtlichen Zitaten]
    D --> E{Code: steht jedes Zitat in der genannten Stelle?}
    E -- ja, und Haiku ist sicher --> F[Antwort mit Quellen]
    E -- nein, oder Haiku unsicher --> G[Claude Sonnet antwortet neu]
    G --> H{Code: Zitate stimmen?}
    H -- ja --> F
    H -- nein --> I[Keine sichere Antwort: beim Jobcenter fragen]
```

| Schritt | Wer | Regel |
|---|---|---|
| Sprache und Suchbegriffe | Claude Haiku | Sprachcode nach ISO, deutsche Suchbegriffe mit den amtlichen Fachwörtern |
| Stellen finden | Code | Stichwort-Rangfolge (BM25) über 871 Abschnitte, die besten 10 |
| Antworten | Claude Haiku | nur aus den Stellen; Ergebnis `answered`, `not_covered` oder `individual_case` |
| Zitate prüfen | Code | jedes Zitat mindestens 20 Zeichen und wörtlich in der genannten Stelle |
| Zweite Meinung | Claude Sonnet | nur wenn ein Zitat nicht stimmt oder Haiku sich als unsicher meldet |
| Letzte Sicherung | Code | eine Antwort, die kein Modell belegen kann, wird durch „fragen Sie Ihr Jobcenter“ ersetzt |

Jeder Modellaufruf läuft über eine einzige Stelle (`models.Gateway`), die ihn bepreist und in ein Kostenbuch schreibt, und die Entscheidung, welches Modell antwortet, steht in einer Funktion (`answering.needs_second_model`). Ein Kostenwächter kann genau diese beiden Stellen übernehmen.

## Messung

Der Prüfsatz (`data/pruefsatz.jsonl`) enthält 61 echte Fragen aus den Fragen-und-Antworten-Bereichen der Seiten der Bundesagentur, mit deren Antwort als Muster und den Stellen, in denen die Antwort steht. Diese Musterantworten sind aus dem Suchbestand entfernt, damit kein System die Lösung selbst findet. 13 Fragen haben keine Antwort in den Quellen, 12 fragen nach dem eigenen Einzelfall. Alle Systeme bekommen dieselben Suchtreffer.

- **Richtig**: Claude Sonnet vergleicht die Antwort mit der Musterantwort.
- **Richtige Quelle**: mindestens eine zitierte Stelle gehört zu den erwarteten (Code).
- **Erfunden**: eine Antwort auf eine Frage, die die Quellen nicht abdecken, oder eine Aussage, die der Musterantwort widerspricht oder die keine der zitierten Stellen deckt (bewertet von Claude Sonnet, das den vollen Text dieser Stellen sieht).

| System | Richtige Antworten | Richtige Quelle | Erfunden | Nicht in den Quellen: erkannt | Einzelfall erkannt | Kosten je 1.000 Fragen | Mittlere Zeit |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen 3.8 Flash, unsure or unbacked answers to Claude Sonnet 5.5 | 90.2 % | 98.2 % | 0 | 100.0 % | 58.3 % | $16.39 | 23.9 s |
| Claude Sonnet 5.5 | 88.5 % | 98.2 % | 0 | 100.0 % | 58.3 % | $16.66 | 4.8 s |
| Gemma 4 31B, unsure or unbacked answers to Claude Sonnet 5.5 | 83.6 % | 94.3 % | 0 | 100.0 % | 75.0 % | $7.21 | 10.1 s |
| Claude Haiku 5.5, unsure or unbacked answers to Claude Sonnet 5.5 **(im Betrieb)** | 83.6 % | 98.1 % | 0 | 100.0 % | 100.0 % | $7.22 | 3.7 s |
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


Richtig beantwortet je Sprache im Betrieb: ar 100,0 %, de 82,8 %, en 75,0 %, tr 87,5 %, uk 75,0 %. Alle Ergebnisse: [`results/benchmark.de.md`](results/benchmark.de.md), Rohantworten und Bewertungen in [`results/raw`](results/raw).

## Formular-Begleiter (Modus 2)

Eine Begleiterin führt Antragsteller Frage für Frage durch die echten amtlichen Formulare: Hauptantrag, Weiterbewilligungsantrag und alle 17 Formulare und Anlagen, Stand 10/2026, zusammen 737 nummerierte Fragen. Die Seite zeigt die echte Formularseite mit den gerade gefragten Feldern markiert; die Begleiterin erklärt die Frage in der Sprache des Antragstellers, zeigt den amtlichen Ausfüllhinweis und einen Tipp, folgt den Sprungangaben des Formulars („weiter mit 42“) und nimmt jede Anlage, die eine Antwort verlangt, in die Liste auf. Die Eingaben bleiben im Browser; pdf-lib füllt dort das amtliche PDF zum Herunterladen. Auf Arabisch begleitet ein Mann.

![Vorführung: Die Begleiterin erklärt eine Frage des Hauptantrags auf Ukrainisch und nimmt die Anlage UH1 in die Liste auf](docs/formular.gif)

So entsteht es, ohne Modell zur Laufzeit:

1. `antragshelfer formulare` lädt die amtlichen PDFs und Ausfüllhinweise und liest jede Frage aus den Feldangaben und dem Text der Formulare: Felder mit Lage, Antwortmöglichkeiten, Sprungangaben, Verweise auf Hinweise und Anlagen.
2. `antragshelfer tipps` lässt Claude Haiku zu jeder Frage einen kurzen Tipp mit wörtlichem Beleg aus Formular, Ausfüllhinweisen oder Merkblatt schreiben und Frage, Tipp und Antwortmöglichkeiten in vier Sprachen übersetzen. Programmcode prüft jedes Zitat, jede Übersetzung und dass der Tipp vom Formular spricht und nicht von seinen Quellen; sonst schreibt Claude Sonnet neu oder der Tipp entfällt. Gespeicherte Tipps werden bei jedem Lauf erneut geprüft.

Ergebnis: **713 von 737 Fragen** haben einen belegten Tipp in fünf Sprachen; alle Tipps zusammen haben einmalig **3,20 $** gekostet.

## Quellen

| Quelle | Abschnitte | Stand |
|---|---:|---|
| [Zweites Buch Sozialgesetzbuch (SGB II)](https://www.gesetze-im-internet.de/sgb_2/) | 504 | zuletzt geändert durch Art. 1a G v. 16.4.2026 I Nr. 107 |
| [Erstes Buch Sozialgesetzbuch, §§ 60 bis 67 (SGB I)](https://www.gesetze-im-internet.de/sgb_1/) | 13 | Zuletzt geändert durch Art. 3 G v. 22.7.2026 I Nr. 223 |
| [Zehntes Buch Sozialgesetzbuch, § 44 (SGB X)](https://www.gesetze-im-internet.de/sgb_10/) | 4 | zuletzt geändert durch Art. 2 G v. 15.10.2026 I Nr. 307 |
| [Seiten der Bundesagentur für Arbeit](https://www.arbeitsagentur.de/grundsicherung) | 246 | abgerufen am 11.12.2026 |
| [Merkblatt Grundsicherungsgeld](https://www.arbeitsagentur.de/datei/merkblatt-sgb2_ba043375.pdf) | 98 | Stand der Datei 27.08.2026 |
| [Merkblatt Zuschuss zur Kranken- und Pflegeversicherung](https://www.arbeitsagentur.de/datei/merkblatt-zuschusskvpv_ba034865.pdf) | 6 | Stand der Datei 16.06.2026 |

`antragshelfer sources` lädt alles neu und baut `data/quellen.jsonl` neu auf.

## Starten

```bash
uv sync
cp .env.example .env   # ANTHROPIC_API_KEY, für den Vergleich auch OPENROUTER_API_KEY
uv run antragshelfer ask "Wer bezahlt meine Nebenkosten?" --env-file .env --ledger kosten
uv run antragshelfer benchmark --env-file .env      # antwortet, bewertet, hält die Budgets ein
uv run antragshelfer report                          # results/summary.json und die Tabellen
uv run antragshelfer quality --env-file .env --work qualitaet   # Betriebslösung gegen die Grundlinie
uv run antragshelfer serve                           # Web-Schnittstelle auf Port 8000
uv run antragshelfer formulare                       # amtliche Formulare und Ausfüllhinweise
uv run antragshelfer tipps --env-file .env           # belegte Tipps, Übersetzungen, Seitendaten
```

## Auf dem Server

Alles läuft auf einem eigenen Hostinger-Server; auf GitHub liegt nur der Code. Ein systemd-Zeitgeber (`deploy/antragshelfer-aktualisieren.timer`) holt jeden neuen Stand, lässt ruff, mypy und pytest laufen und, wenn sich Modellanweisungen, Antwortregeln, Modellwahl, Quellen oder Prüfsatz geändert haben, die Qualitätsmessung gegen `results/quality_baseline.json`. Sie schlägt fehl, wenn richtige Antworten oder richtige Quellen um mehr als 8 bzw. 10 Punkte sinken, mehr als 4 Antworten mehr erfunden sind als in der Grundlinie oder erkannte Ablehnungen um mehr als 10 Punkte sinken; diese Spielräume decken die gemessene Schwankung zwischen Läufen ab. Nur wenn alles besteht, ersetzt der neue Stand die laufende Vorführung; sonst bleibt die letzte bestandene Fassung online. Die Vorführung weist Fragen mit Kontonummern, E-Mail-Adressen oder Telefonnummern ab, speichert keine Fragen und stoppt bei einem Tagesbudget.

## Grenzen

- Nur allgemeine Auskunft, keine Rechtsberatung; entscheiden tut das Jobcenter.
- Eine Stichwortsuche findet, was die Frage benennt. Weicht die amtliche Formulierung stark ab, kann die richtige Stelle fehlen; dann sagt der Helfer, dass er keine Antwort hat.
- Im Formular-Begleiter gilt der deutsche Formulartext; die Übersetzungen helfen beim Verstehen. Die Tipps sind allgemein und ersetzen keine Beratung im Einzelfall.
- Ob eine Antwort richtig ist, bewertet ein Modell anhand der Antworten der Bundesagentur selbst; die Bewertungen liegen neben den Antworten, jede lässt sich nachprüfen.

MIT-Lizenz.
