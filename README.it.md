# MD in documento

Trasforma i file markdown (anche quelli generati da un'intelligenza artificiale) in PDF o Word su carta intestata. L'applicativo non usa intelligenza artificiale e non fa chiamate esterne: applica regole di impaginazione definite una volta sola.

![Interfaccia di md2doc: markdown a sinistra, anteprima PDF a destra](docs/interfaccia.jpg)

## Avvio

- Windows: doppio clic su `avvia.bat`
- Mac o Linux: `./avvia.sh`

Alla prima esecuzione installa le librerie (serve Python 3.10 o superiore). Su Mac serve anche Pango per il PDF: `brew install pango`. Poi si apre `http://127.0.0.1:5055`: scegli marchio, modello e formato, incolla il markdown, scarica il file. Raggiungibile solo dal tuo computer.

### Icona su Mac

`./mac/crea-app.sh` crea "MD in documento.app" in `~/Applications`: doppio clic, parte il programma e si apre il browser (si trova anche con Spotlight). A ogni clic il programma viene riavviato, cosi' usa sempre il codice piu' recente. Se sposti la cartella del progetto, rilancia lo script. Per fermare il programma: `pkill -f app.py`. Il registro e' in `~/Library/Logs/md2doc.log`.

Da terminale: `python cli.py file.md --marchio mio-marchio --modello documento --formato pdf` (con `--elenco` mostra marchi e modelli).

## Se non trovi il programma

- Il progetto si chiama **md2doc**, l'applicazione e il titolo della pagina **MD in documento**: su Mac, con Spotlight, si cerca con il secondo nome (se hai creato l'icona).
- Quando e' avviato risponde su `http://127.0.0.1:5055`.
- Per sapere da quale cartella gira (Mac o Linux): `lsof -a -p "$(lsof -tiTCP:5055 -sTCP:LISTEN)" -d cwd`

## Test

```
.venv/bin/pip install pytest
.venv/bin/python -m pytest
```

I test generano PDF e Word per ogni elemento markdown (titoli, elenchi, tabelle, codice, citazioni, front matter) con tutti i modelli del marchio di esempio.

## Esempio

[`esempi/prova.md`](esempi/prova.md) e' un markdown di prova con tutti gli elementi supportati. [`esempi/prova.pdf`](esempi/prova.pdf) e' il risultato con il marchio fittizio di esempio e il logo generico (modello "proposta": copertina, indice, carta intestata, numeri di pagina). Per rigenerarlo:

```
python cli.py esempi/prova.md --marchio esempio-cliente --modello proposta --formato pdf
```

## Marchi e modelli

Nell'applicazione, scheda **Marchi e modelli**: si crea un marchio (partendo dalla copia di uno esistente), si modificano dati societari, logo, colori e font, si aggiungono, duplicano ed eliminano i modelli, e con "Salva e anteprima" si vede subito un PDF di prova. L'eliminazione di un marchio sposta la cartella in `templates/_eliminati/`, da dove si recupera. Il marchio di esempio e' un normale marchio: per i tuoi dati reali crea un nuovo marchio.

Sotto il cofano ogni marchio e' una cartella in `templates/` e si puo' modificare anche a mano:

```
templates/
  mio-marchio/
    brand.yaml     identita', colori, font, modelli
    logo.png
```

Dentro `brand.yaml`:

- `marchio`: nome, ragione sociale, indirizzo, P.IVA, C.F., REA (il footer si compone da qui, oppure scrivi `footer:` a mano)
- `colori`, `font`, `logo`, `logo_altezza_mm`
- `modelli`: uno o piu' modelli per marchio. Ogni modello puo' attivare la copertina, cambiare margini e dimensione del testo per PDF e Word, e perfino sovrascrivere colori e font del marchio.
- `tipografia` (facoltativa, dentro un modello, vale per PDF e Word): `intestazione: false` toglie logo, righe e dati societari e lascia solo il numero di pagina in basso al centro, con i margini esatti indicati; `giustificato: true` giustifica il testo; `titoli_pt: [16, 14, 12]` fissa la dimensione dei titoli di primo, secondo e terzo livello; `interlinea_word` imposta l'interlinea del file Word (1.5 = "1,5 righe"). Senza questa sezione l'aspetto resta quello di sempre. Si imposta a mano nel file: la scheda dell'applicazione la conserva ma non la mostra.
  Con `frontespizio: true` la prima pagina diventa un frontespizio di tesi (logo, corso, tipo, titolo, laureando e relatore su due colonne, anno accademico), senza numero di pagina; `frontespizio_logo_mm` ne fissa la larghezza del logo (predefinito 97.5). I dati vengono dall'intestazione del markdown:

  ```yaml
  ---
  title: "Titolo della tesi:\nseconda riga del titolo"   # \n va a capo
  corso: CORSO DI STUDI MAGISTRALE in PSICOLOGIA
  tipo: TESI DI LAUREA                                  # predefinito
  laureando_etichetta: LAUREANDA                        # predefinito LAUREANDO
  laureando: Nome Cognome
  relatore_etichetta: RELATRICE                         # predefinito RELATORE
  relatore_titolo: Chiar.ma Prof.ssa
  relatore: Nome Cognome
  correlatore: Nome Cognome                             # facoltativo
  anno_accademico: 2025/2026
  indice: true                                          # indice dopo il frontespizio (solo PDF)
  ---
  ```

  `capitoli_nuova_pagina: true` (sempre dentro `tipografia`) fa iniziare ogni titolo di primo livello su una pagina nuova.
  Altre chiavi di `tipografia`: `rientro_prima_riga_mm` (rientro dei paragrafi del testo), `sottotitoli_corsivo` (titoli di 3o e 4o livello in corsivo, predefinito si'), `note_pt` e `note_rientro_mm` (corpo e rientro delle note), `corsivo_sezioni: [Prefazione]` (testo in corsivo sotto quei titoli di primo livello), `frontespizio_font` e `frontespizio_grassetto`. `titoli_pt` accetta anche un quarto valore per i titoli di quarto livello.
  `note_per_capitolo: true` fa ripartire da 1 le note a ogni titolo di primo livello (nel Word ogni capitolo diventa una sezione, con la numerazione delle note che riparte a ogni sezione).

## Note, indice e salti pagina

- **Note a pie' di pagina**, come in Pandoc e GitHub: `testo[^1]` nel testo e `[^1]: testo della nota` su una riga a parte (le righe successive rientrate di 4 spazi continuano la nota). Le note sono numerate da 1 nell'ordine in cui compaiono, qualunque sia l'etichetta usata. Nel PDF vanno in fondo alla pagina, nel Word diventano note di Word.
- **Indice**: una riga con solo `[TOC]` mette li' l'indice dei titoli di primo e secondo livello, su una pagina a parte, con i numeri di pagina. Il titolo si cambia con `indice_titolo: Sommario` nell'intestazione. Nel Word e' un campo indice di Word: si compila all'apertura, rispondendo Si' alla richiesta di aggiornare i campi.
- **Salto pagina**: una riga con solo `\newpage`.
- **Titoli esportati da Google Docs**: le graffe in fondo ai titoli (`# Introduzione {#introduzione}`) sono identificativi di Pandoc e vengono ignorate; i titoli vuoti (`# ` senza testo) non producono nulla.

## Tabelle

Il formato consigliato e' quello con le barre. I due punti nella seconda riga decidono l'allineamento:

```
| Voce       | Descrizione           |  Importo |
|:-----------|:----------------------|---------:|
| Consulenza | Giornata in azienda   | € 500,00 |
```

Sono lette anche le tabelle "a trattini" di Pandoc, quelle che si ottengono per esempio convertendo un documento Word in markdown:

```
  Voce                      Importo
  ------------ --------------------
  Consulenza               € 500,00
```

- Sono gestite le tabelle semplici e quelle multiriga (testo di una cella su piu' righe, righe separate da una riga vuota), con o senza intestazione.
- La riga di trattini che definisce le colonne deve avere almeno due gruppi separati da spazi. La tabella deve essere preceduta da una riga vuota.
- L'allineamento segue la posizione dell'intestazione rispetto ai trattini.
- La conversione avviene prima dell'impaginazione, quindi vale per PDF e Word. Il file originale non viene modificato. I blocchi di codice non vengono toccati.
- **Non** sono gestite le tabelle a griglia (`+---+`). Un blocco che non corrisponde a una tabella completa resta com'e'.
- Il testo delle celle non viene riscritto: per esempio `--` resta `--` (Pandoc lo mostrerebbe come trattino lungo).

La larghezza delle colonne nel PDF e' calcolata in base al contenuto: le proporzioni dei trattini non contano. Se la tabella e' stretta, conviene togliere le colonne con lo stesso valore su tutte le righe.

## Intestazione opzionale nel markdown

In cima al file, tra due righe `---`: `title`, `subtitle`, `doc_type`, `date`, `client`, `author`, `version`. Senza `title` si usa il primo titolo di livello 1. Senza `date` si usa la data di oggi.

## Regole di conversione

- PDF e Word: titoli, elenchi annidati, tabelle (intestazione ripetuta nelle pagine successive), citazioni, codice, collegamenti, numero di pagina e carta intestata su ogni pagina.
- L'HTML grezzo dentro il markdown non viene eseguito. Nel PDF le immagini sono ammesse solo da indirizzi https o dalla cartella del marchio.

## Da sapere

- Logo, colori e dati in `esempio-cliente` sono fittizi: copia la cartella, poi sostituisci `logo.png` e i valori in `brand.yaml`. Le cartelle dei marchi reali restano fuori da Git: `.gitignore` esclude tutto in `templates/` tranne `esempio-cliente`.
- I font indicati devono essere installati sul computer che apre il file (Word) o che genera il PDF; altrimenti subentra un font di riserva.
- Sul PDF e' disponibile l'anteprima nel browser; Word si controlla aprendolo.

## Licenza

MIT, vedi il file `LICENSE`.
