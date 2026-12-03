"""Note a piè di pagina nel formato markdown di Pandoc e GitHub.

Nel testo:      ...una frase[^1].
Definizione:    [^1]: Testo della nota, anche con *corsivo*.
                    righe successive rientrate di 4 spazi continuano la nota

Le definizioni vengono tolte dal testo; ogni richiamo diventa un segnaposto con il
numero progressivo della nota (in ordine di comparsa, come fanno Word e LaTeX),
che i motori PDF e Word sostituiscono con la nota vera. Un richiamo senza definizione
resta com'e', cosi' l'errore si vede nel documento.
"""
import re

# caratteri dell'area privata Unicode: non compaiono in un testo normale e
# attraversano markdown-it senza modifiche
APRI, CHIUDI = "", ""
SEGNAPOSTO = re.compile(APRI + r"(\d+)" + CHIUDI)

_DEF = re.compile(r"^\[\^([^\]\s]+)\]:[ \t]*(.*)$")
# le definizioni sono gia' tolte quando si cercano i richiami: "testo[^1]: altro" e' un richiamo
_RICHIAMO = re.compile(r"\[\^([^\]\s]+)\]")


def estrai_note(md_text):
    """Ritorna (testo con segnaposto, [testo markdown della nota 1, della nota 2, ...])."""
    righe = md_text.split("\n")
    definizioni, resto = {}, []
    i = 0
    in_codice = False
    while i < len(righe):
        r = righe[i]
        if r.lstrip().startswith(("```", "~~~")):
            in_codice = not in_codice
        m = None if in_codice else _DEF.match(r)
        if not m:
            resto.append(r)
            i += 1
            continue
        parti = [m.group(2).strip()]
        i += 1
        # continuazione: righe rientrate (anche dopo una riga vuota)
        while i < len(righe):
            if righe[i].startswith(("    ", "\t")):
                parti.append(righe[i].strip())
                i += 1
            elif not righe[i].strip() and i + 1 < len(righe) and righe[i + 1].startswith(("    ", "\t")):
                i += 1
            else:
                break
        definizioni.setdefault(m.group(1), " ".join(p for p in parti if p))

    note = []

    def sostituisci(mo):
        testo = definizioni.get(mo.group(1))
        if testo is None:
            return mo.group(0)
        note.append(testo)
        return f"{APRI}{len(note)}{CHIUDI}"

    testo = "\n".join(resto)
    if not definizioni:
        return testo, []
    # i richiami dentro il codice restano testo
    pezzi = re.split(r"(^```.*?^```|^~~~.*?^~~~)", testo, flags=re.S | re.M)
    testo = "".join(p if k % 2 else _RICHIAMO.sub(sostituisci, p) for k, p in enumerate(pezzi))
    return testo, note


def togli_segnaposto(s):
    return SEGNAPOSTO.sub("", s)


def numera(eventi, per_capitolo):
    """eventi: sequenza di ("h1", None) e ("nota", n) nell'ordine del documento.
    Ritorna {n: numero da mostrare}; con per_capitolo la numerazione riparte da 1 a ogni h1."""
    out, k = {}, 0
    for tipo, n in eventi:
        if tipo == "h1":
            if per_capitolo:
                k = 0
        else:
            k += 1
            out[n] = k
    return out
