"""Converte le tabelle "a trattini" (sintassi Pandoc: semplici e multiriga)
in tabelle con le barre, le uniche lette da markdown-it.

Lavora sul testo prima dell'impaginazione, quindi vale per PDF e Word.
Se un blocco non corrisponde con certezza a una tabella, resta com'e'.
Le tabelle a griglia (+---+) non sono gestite."""
import re

# riga con almeno due gruppi di trattini: definisce le colonne
_COLONNE = re.compile(r"^ {0,3}-{2,}(?: +-{2,})+ *$")
# riga di trattini continua: apre o chiude una tabella multiriga
_CONTINUA = re.compile(r"^ {0,3}-{3,} *$")
_RECINTO = re.compile(r"^ {0,3}(`{3,}|~{3,})")


def _vuota(riga):
    return not riga.strip()


def _celle(riga, inizi):
    """Taglia la riga alle posizioni di inizio colonna. La prima colonna parte
    dal margine, l'ultima arriva a fine riga."""
    tagli = [0] + inizi[1:] + [None]
    return [riga[a:b].strip() for a, b in zip(tagli, tagli[1:])]


def _unisci(righe, inizi):
    """Piu' righe di testo che formano una sola riga di tabella."""
    colonne = zip(*(_celle(r, inizi) for r in righe))
    return [" ".join(p for p in parti if p) for parti in colonne]


def _allineamenti(riferimento, segmenti):
    """Regola Pandoc: conta se il testo di riferimento tocca il bordo sinistro
    e/o destro del gruppo di trattini."""
    esito = []
    for i, (a, b) in enumerate(segmenti):
        da = 0 if i == 0 else a
        fino = segmenti[i + 1][0] if i + 1 < len(segmenti) else None
        pezzi = [r[da:fino] for r in riferimento]
        pezzi = [(da + len(p) - len(p.lstrip()), da + len(p.rstrip())) for p in pezzi if p.strip()]
        if not pezzi:
            esito.append("---")
            continue
        sinistra = min(p[0] for p in pezzi) > a
        destra = max(p[1] for p in pezzi) < b
        if sinistra and destra:
            esito.append(":---:")
        elif sinistra:
            esito.append("---:")
        elif destra:
            esito.append(":---")
        else:
            esito.append("---")
    return esito


def _gruppi(righe):
    """Gruppi di righe consecutive separati da righe vuote."""
    gruppi, corrente = [], []
    for r in righe:
        if _vuota(r):
            if corrente:
                gruppi.append(corrente)
                corrente = []
        else:
            corrente.append(r)
    if corrente:
        gruppi.append(corrente)
    return gruppi


def _barre(testata, allinea, corpo):
    def riga(celle):
        return "| " + " | ".join(re.sub(r"(?<!\\)\|", r"\\|", c) for c in celle) + " |"
    return [riga(testata), "|" + "|".join(allinea) + "|"] + [riga(c) for c in corpo]


def _segmenti(riga):
    return [m.span() for m in re.finditer(r"-+", riga)]


def _fine_multiriga(righe, da):
    """Indice della riga che chiude: una riga di trattini seguita da riga vuota
    o dalla fine del testo. None se non c'e'."""
    for j in range(da, len(righe)):
        if (_CONTINUA.match(righe[j]) or _COLONNE.match(righe[j])) and \
                (j + 1 == len(righe) or _vuota(righe[j + 1])):
            return j
    return None


def _con_riga_continua(righe, i):
    """Tabella che inizia con una riga continua: multiriga con intestazione."""
    j = i + 1
    while j < len(righe) and not _vuota(righe[j]) and not _COLONNE.match(righe[j]):
        j += 1
    if j == i + 1 or j >= len(righe) or not _COLONNE.match(righe[j]):
        return None
    fine = next((k for k in range(j + 1, len(righe)) if _CONTINUA.match(righe[k])), None)
    if fine is None or not (fine + 1 == len(righe) or _vuota(righe[fine + 1])):
        return None
    segmenti = _segmenti(righe[j])
    inizi = [a for a, _ in segmenti]
    corpo = [_unisci(g, inizi) for g in _gruppi(righe[j + 1:fine])]
    if not corpo:
        return None
    testata = righe[i + 1:j]
    return _barre(_unisci(testata, inizi), _allineamenti(testata, segmenti), corpo), fine + 1


def _con_intestazione_semplice(righe, i):
    """Riga di intestazione seguita dalla riga delle colonne."""
    if i + 2 >= len(righe) or _vuota(righe[i]) or not _COLONNE.match(righe[i + 1]):
        return None
    if righe[i].startswith("    ") or "|" in righe[i + 1] or (i and not _vuota(righe[i - 1])):
        return None
    j = i + 2
    corpo = []
    while j < len(righe) and not _vuota(righe[j]) and not _COLONNE.match(righe[j]) \
            and not _CONTINUA.match(righe[j]):
        corpo.append(righe[j])
        j += 1
    if not corpo:
        return None
    if j < len(righe) and (_COLONNE.match(righe[j]) or _CONTINUA.match(righe[j])):
        j += 1
    segmenti = _segmenti(righe[i + 1])
    inizi = [a for a, _ in segmenti]
    return _barre(_celle(righe[i], inizi), _allineamenti([righe[i]], segmenti),
                  [_celle(r, inizi) for r in corpo]), j


def _senza_intestazione(righe, i):
    """Inizia direttamente con la riga delle colonne e deve avere una chiusura."""
    if not _COLONNE.match(righe[i]) or i + 1 >= len(righe) or _vuota(righe[i + 1]):
        return None
    fine = _fine_multiriga(righe, i + 1)
    if fine is None:
        return None
    dentro = righe[i + 1:fine]
    segmenti = _segmenti(righe[i])
    inizi = [a for a, _ in segmenti]
    if any(_vuota(r) for r in dentro):
        # multiriga: la chiusura deve essere una riga continua
        if not _CONTINUA.match(righe[fine]):
            return None
        gruppi = _gruppi(dentro)
        corpo, riferimento = [_unisci(g, inizi) for g in gruppi], gruppi[0]
    else:
        corpo, riferimento = [_celle(r, inizi) for r in dentro], dentro[:1]
    if not corpo:
        return None
    return _barre([""] * len(inizi), _allineamenti(riferimento, segmenti), corpo), fine + 1


def converti_tabelle(testo):
    righe = [r.expandtabs(4) for r in testo.split("\n")]
    originali = testo.split("\n")
    uscita = []
    recinto = None
    i = 0
    while i < len(righe):
        m = _RECINTO.match(righe[i])
        if recinto:
            if m and m[1][0] == recinto[0] and len(m[1]) >= len(recinto) \
                    and not righe[i][m.end():].strip():
                recinto = None
            uscita.append(originali[i])
            i += 1
            continue
        if m:
            recinto = m[1]
            uscita.append(originali[i])
            i += 1
            continue
        esito = None
        inizio_blocco = i == 0 or _vuota(righe[i - 1])
        if inizio_blocco and _CONTINUA.match(righe[i]):
            esito = _con_riga_continua(righe, i)
        if not esito:
            esito = _con_intestazione_semplice(righe, i)
        if not esito and inizio_blocco:
            esito = _senza_intestazione(righe, i)
        if esito:
            nuove, i = esito
            uscita += [""] + nuove + [""]
        else:
            uscita.append(originali[i])
            i += 1
    return "\n".join(uscita)
