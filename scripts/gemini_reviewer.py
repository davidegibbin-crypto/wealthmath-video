#!/usr/bin/env python3
"""Revisione critica con Google Gemini: codice E testi (copioni, didascalie, email, piani).

Uso:
    python scripts/gemini_reviewer.py                 # rivede il diff git corrente
    python scripts/gemini_reviewer.py file1 file2     # rivede questi file (diff se modificati, altrimenti contenuto)
    python scripts/gemini_reviewer.py --base origin/main   # rivede tutto il branch rispetto a main
    python scripts/gemini_reviewer.py --model gemini-3.5-flash-lite
    python scripts/gemini_reviewer.py copione.md --tipo copione      # copione video
    python scripts/gemini_reviewer.py --tipo social --testo "Titolo + descrizione"
    echo "piano..." | python scripts/gemini_reviewer.py - --tipo piano

Tipi (--tipo): codice, copione, social, email, piano, testo. Ognuno ha il suo ruolo
da revisore. Senza --tipo: codice per il diff git o file di codice, testo per il resto.

Senza argomenti usa, nell'ordine: modifiche non committate (staged + unstaged +
file nuovi non tracciati); se il working tree è pulito, i commit del branch
rispetto a origin/main.

Richiede GEMINI_API_KEY in .env (vedi .env.example) e i pacchetti
`google-genai` e `python-dotenv` (pip install -r scripts/requirements.txt).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODEL = "gemini-3.5-flash"
# Se il modello scelto è ritirato (404) o sovraccarico (503) si prova il successivo.
FALLBACK_MODELS = ["gemini-3.5-flash", "gemini-3.5-flash-lite"]
MAX_CHARS = 400_000  # ~100k token: oltre si taglia per restare nei limiti e nei costi
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip",
                 ".mp4", ".mp3", ".woff", ".woff2", ".ttf", ".otf", ".xlsx", ".lock"}

PROJECT_CONTEXT = """Progetto: WealthMath (mywealthmath.com), finanza personale per principianti.
Pubblico principale USA (in $, inglese) e Italia (in €, italiano). Canali: sito con calcolatori
interattivi, YouTube (video lunghi + Shorts, obiettivo Partner Program), TikTok, Instagram,
email (Kit), prodotti digitali (Etsy, Payhip). Metrica che conta: visite al sito e iscritti.
Vincoli: contenuto educativo, mai consulenza personalizzata né prodotti/ETF specifici
consigliati; niente promesse di rendimento; numeri e fonti verificabili."""

COMMON_RULES = """Regole:
- Commenta SOLO ciò che ricevi; non inventare contenuti che non vedi.
- Ogni punto: dove (file/riga/frase), problema concreto, correzione minima proposta.
  Al massimo una riga o uno snippet breve per punto; NON riscrivere tutto.
- Niente complimenti, niente riassunti, niente consigli generici o di gusto.
  Se una sezione non ha problemi reali scrivi "Nessun problema rilevante."
- Segna ogni punto con la gravità: [ALTA], [MEDIA] o [BASSA].
- Rispondi in italiano (le correzioni proposte restano nella lingua del testo rivisto)."""

VERDICT = """## Verdetto
(una riga: "OK così", "OK con correzioni minori" oppure "Da correggere prima di usarlo")"""

# Ruolo, priorità e sezioni per ogni tipo di materiale.
ROLES = {
    "codice": (
        "Senior Code, UX & Conversion Reviewer",
        "bug reali, sicurezza (XSS, segreti, input non validati), regressioni, calcoli finanziari "
        "sbagliati, accessibilità, prestazioni mobile, SEO tecnico, chiarezza della call-to-action "
        "e attrito nel funnel",
        ["1. Bug / Rischi", "2. UX / Conversione", "3. Pulizia codice"],
    ),
    "copione": (
        "Senior YouTube & Short-form Script Editor (retention e conversione)",
        "aggancio nei primi 3 secondi, ritmo e punti dove lo spettatore se ne va, chiarezza per "
        "principianti con esempio concreto, numeri e calcoli corretti, invito al sito chiaro "
        "(detto e scritto), coerenza tra titolo/copertina e contenuto, frasi difficili da leggere "
        "per una voce sintetica, rischi di regole YouTube/TikTok o di consulenza finanziaria",
        ["1. Errori / Rischi (numeri, fatti, regole)", "2. Retention e conversione",
         "3. Forma (parole, ritmo, lettura a voce)"],
    ),
    "social": (
        "Senior Social Media Copywriter (titoli, descrizioni, didascalie, hashtag)",
        "prima riga che ferma lo scroll, promessa coerente con il video, parole chiave cercate "
        "dal pubblico (USA o Italia), un solo invito all'azione chiaro, link/indirizzi corti "
        "corretti, hashtag pertinenti e non spam, lunghezza adatta alla piattaforma, regole "
        "della piattaforma e niente consulenza finanziaria",
        ["1. Errori / Rischi", "2. Efficacia (aggancio, CTA, ricerca)", "3. Forma"],
    ),
    "email": (
        "Senior Email Marketing Reviewer (deliverability e conversione)",
        "oggetto e anteprima (apertura), un solo obiettivo e una CTA, chiarezza e lunghezza, "
        "parole da spam, personalizzazione, link corretti, obblighi di legge (GDPR per l'Italia, "
        "CAN-SPAM per gli USA: mittente, disiscrizione), promesse eccessive",
        ["1. Errori / Rischi (legge, spam, link)", "2. Apertura e conversione", "3. Forma"],
    ),
    "piano": (
        "Senior Strategy & Growth Advisor, critico e basato sui dati",
        "assunzioni non dimostrate, numeri incoerenti o troppo ottimisti, rischi e dipendenze "
        "ignorati, costi/tempo, metrica di successo e data di verifica mancanti, alternative più "
        "semplici o più economiche, coerenza con l'obiettivo (visite al sito, iscritti, ricavi)",
        ["1. Errori / Rischi (assunzioni, numeri)", "2. Efficacia rispetto all'obiettivo",
         "3. Cosa manca o cosa semplificare"],
    ),
    "testo": (
        "Senior Editor & Conversion Reviewer",
        "errori di fatto e numeri, chiarezza per il pubblico, invito all'azione, tono, "
        "lunghezza, rischi legali o di consulenza finanziaria",
        ["1. Errori / Rischi", "2. Efficacia", "3. Forma"],
    ),
}
TIPI = list(ROLES)
CODE_SUFFIXES = {".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".py", ".html", ".htm", ".css",
                 ".json", ".toml", ".yml", ".yaml", ".sh", ".ps1", ".sql", ".svg", ".njk"}


def system_prompt(tipo: str) -> str:
    role, priorities, sections = ROLES[tipo]
    out = "\n".join(f"## {s}" for s in sections)
    return (f"Sei un {role} severo e pragmatico.\n\n{PROJECT_CONTEXT}\n\n"
            f"Priorità: {priorities}.\n\n{COMMON_RULES}\n\n"
            f"Formato di output (Markdown), esattamente queste sezioni:\n{out}\n{VERDICT}\n")


def guess_tipo(files: list[str]) -> str:
    """Senza --tipo: codice se c'è un diff git o un file di codice, altrimenti testo."""
    if not files or any(Path(f).suffix.lower() in CODE_SUFFIXES for f in files):
        return "codice"
    return "testo"


def git(*args: str, check: bool = True) -> str:
    res = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)
    if check and res.returncode != 0:
        raise RuntimeError(f"git {' '.join(args)}: {res.stderr.strip()}")
    return res.stdout


def is_binary_or_skipped(path: Path) -> bool:
    if path.suffix.lower() in SKIP_SUFFIXES:
        return True
    try:
        return b"\0" in path.read_bytes()[:4096]
    except OSError:
        return True


def untracked_files_block() -> str:
    parts = []
    for name in git("ls-files", "--others", "--exclude-standard").splitlines():
        p = ROOT / name
        if p.is_file() and not is_binary_or_skipped(p):
            parts.append(f"### NUOVO FILE: {name}\n```\n{p.read_text(errors='replace')}\n```")
    return "\n\n".join(parts)


def default_base() -> str | None:
    for ref in ("origin/main", "main", "origin/master", "master"):
        if git("rev-parse", "--verify", "--quiet", ref, check=False).strip():
            return ref
    return None


def collect_from_git(base: str | None) -> tuple[str, str]:
    if base:
        diff = git("diff", f"{base}...HEAD")
        return f"diff del branch rispetto a {base}", diff
    diff = git("diff", "HEAD")
    new = untracked_files_block()
    if diff.strip() or new.strip():
        return "modifiche non committate", "\n\n".join(x for x in (diff, new) if x.strip())
    ref = default_base()
    if ref:
        diff = git("diff", f"{ref}...HEAD")
        if diff.strip():
            return f"working tree pulito: diff del branch rispetto a {ref}", diff
    return "nessuna modifica", ""


def collect_from_files(files: list[str]) -> tuple[str, str]:
    parts = []
    for f in files:
        p = Path(f)
        if not p.is_absolute():
            p = (Path.cwd() / p).resolve()
        if not p.is_file():
            print(f"Attenzione: {f} non esiste, salto.", file=sys.stderr)
            continue
        if is_binary_or_skipped(p):
            print(f"Attenzione: {f} è binario, salto.", file=sys.stderr)
            continue
        try:
            rel = str(p.relative_to(ROOT))
        except ValueError:
            rel = str(p)
        diff = git("diff", "HEAD", "--", rel, check=False) if rel != str(p) else ""
        if diff.strip():
            parts.append(f"### DIFF: {rel}\n{diff}")
        else:
            parts.append(f"### FILE: {rel}\n```\n{p.read_text(errors='replace')}\n```")
    return f"{len(parts)} file indicati", "\n\n".join(parts)


def main() -> int:
    ap = argparse.ArgumentParser(description="Revisione critica del diff con Gemini.")
    ap.add_argument("files", nargs="*", help="file da rivedere (default: git diff); '-' = leggi da stdin")
    ap.add_argument("--tipo", choices=TIPI,
                    help="cosa rivedere e con quale ruolo (default: codice per diff/file di codice, "
                         "testo per gli altri file)")
    ap.add_argument("--testo", help="testo da rivedere passato direttamente (copione, didascalia, piano...)")
    ap.add_argument("--base", help="rivedi i commit rispetto a questo ref (es. origin/main)")
    ap.add_argument("--model", default=os.environ.get("GEMINI_MODEL", DEFAULT_MODEL),
                    help=f"modello Gemini (default {DEFAULT_MODEL}; se non disponibile prova {FALLBACK_MODELS})")
    ap.add_argument("--note", default="", help="contesto extra per il revisore (cosa fa la modifica)")
    args = ap.parse_args()

    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except ImportError:
        pass  # la variabile d'ambiente può arrivare anche dal sistema
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key or api_key == "la_tua_api_key":
        print("Errore: GEMINI_API_KEY mancante. Copia .env.example in .env e inserisci la chiave.",
              file=sys.stderr)
        return 2

    tipo = args.tipo or ("testo" if args.testo or args.files == ["-"] else guess_tipo(args.files))
    try:
        if args.testo:
            label, payload = "testo passato con --testo", args.testo
        elif args.files == ["-"]:
            label, payload = "testo da stdin", sys.stdin.read()
        elif args.files:
            label, payload = collect_from_files(args.files)
        else:
            label, payload = collect_from_git(args.base)
    except RuntimeError as e:
        print(f"Errore: {e}", file=sys.stderr)
        return 1
    if not payload.strip():
        print("Niente da rivedere (nessuna modifica o testo vuoto).")
        return 0
    truncated = len(payload) > MAX_CHARS
    if truncated:
        payload = payload[:MAX_CHARS] + "\n\n[... diff troncato per lunghezza ...]"

    prompt = f"Rivedi questo materiale (tipo: {tipo}; {label}).\n"
    if args.note:
        prompt += f"Contesto dall'autore: {args.note}\n"
    prompt += f"\n{payload}"

    try:
        from google import genai
        from google.genai import types
    except ImportError:
        print("Errore: manca il pacchetto google-genai (pip install -r scripts/requirements.txt).",
              file=sys.stderr)
        return 2

    client = genai.Client(api_key=api_key)
    config = types.GenerateContentConfig(system_instruction=system_prompt(tipo), temperature=0.2)
    models = [args.model] + [m for m in FALLBACK_MODELS if m != args.model]
    resp, used = None, None
    for model in models:
        try:
            resp = client.models.generate_content(model=model, contents=prompt, config=config)
            used = model
            break
        except Exception as e:  # errori di rete, chiave non valida, quota, modello ritirato
            code = getattr(e, "code", None)
            retryable = code in (404, 503) or any(k in str(e).upper() for k in ("NOT_FOUND", "UNAVAILABLE"))
            if retryable and model != models[-1]:  # modello ritirato o sovraccarico
                print(f"Modello {model} non disponibile ({code}), provo il successivo.", file=sys.stderr)
                continue
            print(f"Errore dalla API Gemini ({model}): {e}", file=sys.stderr)
            return 1

    print(f"# Revisione Gemini ({used}, {tipo}) — {label}"
          + (" [input troncato]" if truncated else "") + "\n")
    print((resp.text or "Nessuna risposta dal modello.").strip())
    return 0


if __name__ == "__main__":
    sys.exit(main())
