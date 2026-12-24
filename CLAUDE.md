# CLAUDE.md

Istruzioni operative per Claude in questo repository (video WealthMath: Short, video lunghi, code di pubblicazione, dashboard).

## Revisione automatica con Gemini (per TUTTO, non solo il codice)

Regola di Davide (19/12): ci si confronta con Gemini su ogni lavoro: codice, pagine, copioni video, titoli/descrizioni/didascalie, email, piani e decisioni.

Setup: `pip install -r scripts/requirements.txt`. La chiave `GEMINI_API_KEY` è già una variabile dell'ambiente cloud; in locale copia `.env.example` in `.env` e mettila lì (`.env` è in `.gitignore`, non va mai committato).

- Ogni volta che completi un lavoro significativo, prima di pubblicarlo o di dirlo finito, fallo rivedere a Gemini con `python scripts/gemini_reviewer.py`, scegliendo il ruolo giusto con `--tipo`:
  - `codice` (default per il diff git): script di generazione video, code di pubblicazione, dashboard. Senza argomenti rivede le modifiche non committate (file nuovi inclusi); se è tutto già committato, il branch rispetto a `origin/main`.
  - `copione`: copioni di video lunghi e Short.
  - `social`: titoli, descrizioni, didascalie, hashtag, commenti fissati.
  - `email`: email e sequenze (Kit).
  - `piano`: piani, strategie, decisioni, proposte a Davide.
  - `testo`: qualsiasi altro testo.
  - Input: file (`python scripts/gemini_reviewer.py copione.md --tipo copione`), testo diretto (`--testo "..."`) o stdin (`-`). Altre opzioni: `--base origin/main`, `--note "contesto"`, `--model <nome>` (default `gemini-3.5-flash`; i 2.5 non sono più disponibili per le chiavi nuove; se un modello sparisce lo script passa da solo al successivo).
- Leggi criticamente il feedback di Gemini: accetta solo i suggerimenti che migliorano realmente qualità, sicurezza, UX o conversione; scarta quelli ridondanti o fuori contesto (Gemini a volte crede che i modelli 3.x non esistano o ignora le regole del progetto: scarta).
- Applica i miglioramenti scelti e, nel tuo riepilogo finale all'utente, indica brevemente cosa hai accettato e cosa hai scartato dal feedback di Gemini.
- Se lo script esce con errore (chiave mancante, quota, rete), dillo nel riepilogo e non bloccare il lavoro.
