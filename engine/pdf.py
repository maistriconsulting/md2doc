"""Motore PDF: markdown -> HTML -> WeasyPrint, con carta intestata via CSS @page."""
import html
import re
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlparse

from weasyprint import HTML, URLFetcher

from .config import footer_text
from .parser import md_instance, split_front_matter, parse_markdown, runs_text, pulisci_titoli
from .note import estrai_note, togli_segnaposto, SEGNAPOSTO, numera

MESI = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio",
        "agosto", "settembre", "ottobre", "novembre", "dicembre"]


def data_it(d=None):
    d = d or date.today()
    return f"{d.day} {MESI[d.month - 1]} {d.year}"


# spazio (mm) tra l'ultima riga di testo e la riga orizzontale del piede di pagina
DISTANZA_PIEDE_MM = 7


def _fetcher(allowed_dir):
    """Consente solo data:, https: e file dentro la cartella del marchio."""
    allowed_dir = Path(allowed_dir).resolve()

    class SafeFetcher(URLFetcher):
        def fetch(self, url, headers=None):
            if url.startswith(("data:", "https://")):
                return super().fetch(url, headers)
            if url.startswith("file://"):
                p = Path(unquote(urlparse(url).path)).resolve()
                if allowed_dir in p.parents:
                    return super().fetch(url, headers)
            raise ValueError(f"Risorsa bloccata: {url}")
    return SafeFetcher()


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "documento"


def _css(prof):
    c, f, m = prof["colori"], prof["font"], prof["modello"]["pdf"]
    tip = prof["modello"]["tipografia"]
    mt, mr, mb, ml = m["margini_mm"]
    s = prof["margine_sicurezza_mm"]
    if tip["intestazione"]:
        # il margine superiore deve contenere: distanza dal bordo + logo + riga e spazio sotto
        mt = max(mt, s + prof["logo_altezza_mm"] + 10)
        mb = max(mb, DISTANZA_PIEDE_MM + 15)      # il piede (2 righe) deve starci sotto la distanza
        bordi = f"""
  @top-left {{ content: element(hdr); width: 100%; vertical-align: top; }}
  @bottom-left {{ content: element(ftr); width: 78%; vertical-align: top; padding-top: {DISTANZA_PIEDE_MM}mm; }}
  {"@bottom-right { content: 'Pagina ' counter(page) ' di ' counter(pages); font: 8pt " + f['testo'] + ", sans-serif; color: " + c['tenue'] + "; vertical-align: top; padding-top: " + str(DISTANZA_PIEDE_MM) + "mm; }" if m['numera_pagine'] else ""}"""
    else:
        # impaginazione sobria: margini esatti, solo il numero di pagina in basso al centro
        bordi = ("@bottom-center { content: counter(page); font: " + str(m['corpo_pt'] - 2) + "pt '" + f['testo']
                 + "', serif; color: " + c['testo'] + "; }") if m['numera_pagine'] else ""
    tp = tip["titoli_pt"]
    titoli = ""
    if tp:
        titoli = (f"h1 {{ font-size: {tp[0]}pt; }} h2 {{ font-size: {tp[1]}pt; }} h3 {{ font-size: {tp[2]}pt; }}"
                  f" .titleblock h1.doc {{ font-size: {tp[0] + 4}pt; }}")
        if len(tp) > 3:
            titoli += f" h4 {{ font-size: {tp[3]}pt; color: {c['primario']}; }}"
    nota_pt = tip["note_pt"] or max(m["corpo_pt"] - 2, 7)
    rientro = (f"body > p {{ text-indent: {tip['rientro_prima_riga_mm']}mm; }}"
               if tip["rientro_prima_riga_mm"] else "")
    sobrio = "" if tip["intestazione"] else (
        "body { margin: 0; }"   # senza, il margine predefinito di 8px si somma a quelli della pagina
        " h1 { border-bottom: 0; padding-bottom: 0; }"
        " h4 { text-transform: none; letter-spacing: 0; }"
        + (" h3, h4 { font-style: italic; }" if tip["sottotitoli_corsivo"] else "")
        + " .titleblock .kind { letter-spacing: .05em; }")
    capitoli = "body > h1 { break-before: page; margin-top: 0; }" if tip["capitoli_nuova_pagina"] else ""
    note_css = f"""
@page {{ @footnote {{ border-top: 0.5pt solid {c['tenue']}; padding-top: 1.5mm; margin-top: 3mm; max-height: 60%; }} }}
.nota {{ float: footnote; font-size: {nota_pt}pt; line-height: 1.15; font-weight: normal;
        font-style: normal; color: {c['testo']}; text-indent: {tip['note_rientro_mm']}mm; margin-bottom: 1mm;
        font-family: '{f['testo']}', sans-serif;
        text-align: {'justify' if tip['giustificato'] else 'left'}; }}
.nota::footnote-call {{ content: attr(data-n); vertical-align: super; font-size: 65%; line-height: 0; }}
.nota::footnote-marker {{ content: attr(data-n) ". "; }}
.salto {{ break-after: page; height: 0; }}
"""
    # trattino di sillabazione: quello predefinito (U+2010) manca in Arial e arriverebbe da un altro font
    giust = ("p, li, blockquote, td { text-align: justify; hyphens: auto; hyphenate-character: '-'; }"
             " td, th { hyphens: manual; }") if tip["giustificato"] else ""
    lw = tip["frontespizio_logo_mm"]
    fronte = "" if not tip["frontespizio"] else f"""
@page fronte {{ margin: 0; @top-left {{ content: none; }} @bottom-left {{ content: none; }}
  @bottom-right {{ content: none; }} @bottom-center {{ content: none; }} }}
body {{ margin: 0; }}
.fronte {{ page: fronte; break-after: page; height: 297mm; position: relative; text-align: center;
          font: {'bold' if tip['frontespizio_grassetto'] else 'normal'} 14pt/1.15 '{tip['frontespizio_font'] or f['titoli']}', 'Times New Roman', serif; color: {c['testo']}; }}
.fronte > * {{ position: absolute; left: 0; right: 0; }}
.fronte .logo {{ top: 7mm; left: {(210 - lw) / 2}mm; width: {lw}mm; }}
.fronte .riga {{ left: 27mm; right: 23mm; border-top: 0.75pt solid {c['testo']}; }}
.fronte .r1 {{ top: 42.8mm; }} .fronte .r2 {{ top: 249.1mm; }}
.fronte .corso {{ top: 61.0mm; }}
.fronte .tipo {{ top: 86.8mm; }}
.fronte .titolo {{ top: 103.6mm; left: 25mm; right: 25mm; font-size: 16pt; line-height: 7.6mm; }}
.fronte .col {{ top: 159.6mm; text-align: left; line-height: 8.7mm; }}
.fronte .sx {{ left: 29mm; right: auto; width: 95mm; }}
.fronte .dx {{ left: 135mm; right: 10mm; }}
.fronte .dx .nome {{ margin-top: 4.9mm; }}
.fronte .dx .cor {{ margin-top: 6mm; }}
.fronte .anno {{ top: 257.7mm; }}
"""
    return f"""
@page {{
  size: {m['dimensione']};
  margin: {mt}mm {mr}mm {mb}mm {ml}mm;
  {bordi}
}}
@page cover {{
  margin: 0;
  @top-left {{ content: none; }} @bottom-left {{ content: none; }} @bottom-right {{ content: none; }}
}}
html {{ font-family: '{f['testo']}', 'Liberation Sans', 'DejaVu Sans', sans-serif;
        font-size: {m['corpo_pt']}pt; color: {c['testo']}; line-height: {m['interlinea']}; }}
#hdr {{ position: running(hdr); border-bottom: 1.2pt solid {c['primario']}; padding-top: {s}mm; padding-bottom: 3mm;
        display: flex; justify-content: space-between; align-items: flex-end; }}
#hdr img {{ height: {prof['logo_altezza_mm']}mm; }}
#hdr .brand {{ font: 8pt '{f['testo']}', sans-serif; color: {c['tenue']}; text-align: right; }}
#ftr {{ position: running(ftr); font: 8pt '{f['testo']}', sans-serif; color: {c['tenue']};
        border-top: 0.5pt solid {c['secondario']}; padding-top: 2mm; }}
h1, h2, h3, h4 {{ font-family: '{f['titoli']}', 'Liberation Sans', 'DejaVu Sans', sans-serif;
                  color: {c['primario']}; line-height: 1.2; break-after: avoid; }}
h1 {{ font-size: 1.7em; margin: 1.4em 0 .5em; border-bottom: 0.8pt solid {c['secondario']}; padding-bottom: .2em; }}
h2 {{ font-size: 1.35em; margin: 1.3em 0 .4em; }}
h3 {{ font-size: 1.12em; margin: 1.1em 0 .3em; }}
h4 {{ font-size: 1em; margin: 1em 0 .3em; text-transform: uppercase; letter-spacing: .03em; color: {c['secondario']}; }}
p {{ margin: 0 0 .7em; orphans: 3; widows: 3; }}
a {{ color: {c['secondario']}; }}
ul, ol {{ margin: 0 0 .8em 0; padding-left: 1.4em; }}
li {{ margin-bottom: .25em; }}
li > p {{ margin: 0 0 .3em; }}
blockquote {{ margin: .8em 0; padding: .4em 1em; border-left: 3pt solid {c['secondario']};
             background: {c['sfondo_chiaro']}; color: {c['tenue']}; break-inside: avoid; }}
blockquote p:last-child {{ margin-bottom: 0; }}
code {{ font-family: '{f['monospazio']}', 'DejaVu Sans Mono', monospace; font-size: .88em;
        background: {c['sfondo_chiaro']}; padding: 0 .25em; }}
pre {{ background: {c['sfondo_chiaro']}; padding: .6em .8em; border-left: 3pt solid {c['primario']};
       white-space: pre-wrap; word-wrap: break-word; break-inside: avoid; margin: .8em 0; }}
pre code {{ background: none; padding: 0; font-size: .85em; }}
hr {{ border: 0; border-top: 0.6pt solid {c['secondario']}; margin: 1.2em 0; }}
table {{ width: 100%; border-collapse: collapse; margin: .9em 0; font-size: .92em; }}
th {{ background: {c['primario']}; color: #fff; text-align: left; padding: .4em .6em; }}
td {{ padding: .35em .6em; border-bottom: 0.5pt solid #d6dae0; vertical-align: top; }}
tr {{ break-inside: avoid; }}
tbody tr:nth-child(even) td {{ background: {c['sfondo_chiaro']}; }}
thead {{ display: table-header-group; }}
img {{ max-width: 100%; }}
.titleblock {{ margin: 0 0 1.4em; }}
.titleblock .kind {{ font: 600 8.5pt '{f['testo']}', sans-serif; letter-spacing: .12em;
                     text-transform: uppercase; color: {c['secondario']}; }}
.titleblock h1.doc {{ font-size: 2em; border: 0; margin: .15em 0 .15em; padding: 0; }}
.titleblock .sub {{ font-size: 1.2em; color: {c['tenue']}; margin: 0 0 .5em; }}
.titleblock .meta {{ font-size: .85em; color: {c['tenue']}; border-top: 0.5pt solid #d6dae0;
                     padding-top: .5em; }}
.titleblock .meta span {{ margin-right: 1.6em; }}
/* copertina */
.cover {{ page: cover; break-after: page; height: 297mm; position: relative; }}
.cover .band {{ position: absolute; left: 0; top: 0; bottom: 0; width: 18mm; background: {c['primario']}; }}
.cover .inner {{ position: absolute; left: 38mm; right: 22mm; top: {max(36, s)}mm; }}
.cover img.logo {{ height: {prof['logo_altezza_mm'] * 1.6}mm; margin-bottom: 70mm; }}
.cover .kind {{ font: 600 10pt '{f['testo']}', sans-serif; letter-spacing: .15em;
                text-transform: uppercase; color: {c['secondario']}; }}
.cover h1 {{ font-size: 30pt; border: 0; margin: 4mm 0; padding: 0; color: {c['primario']}; }}
.cover .sub {{ font-size: 15pt; color: {c['tenue']}; }}
.cover .meta {{ position: absolute; top: 175mm; left: 0; font-size: 10pt; color: {c['tenue']}; line-height: 1.8; }}
.cover .foot {{ position: absolute; top: 235mm; left: 0; right: 0; font-size: 8pt; color: {c['tenue']};
                border-top: 0.5pt solid {c['secondario']}; padding-top: 3mm; }}
.toc {{ break-after: page; }}
.toc.qui {{ break-before: page; }}
.toc a::after {{ content: leader('.') target-counter(attr(href), page); }}
.toc li.l1 {{ font-weight: bold; }}
.toc h2 {{ margin-top: 0; }}
.toc ol {{ list-style: none; padding: 0; }}
.toc li {{ margin: .35em 0; }}
.toc a {{ text-decoration: none; color: {c['testo']}; }}
.toc li.l2 {{ margin-left: 1.2em; font-size: .95em; color: {c['tenue']}; }}
{titoli}
{sobrio}
{giust}
{capitoli}
{note_css}
{rientro}
.corsivo {{ font-style: italic; }}
{fronte}
"""


def _meta_line(meta, prof):
    items = []
    d = meta.get("date") or meta.get("data") or data_it()
    items.append(f"<span>{html.escape(str(d))}</span>")
    for key, lab in (("client", "Cliente"), ("cliente", "Cliente"), ("author", "A cura di"),
                     ("autore", "A cura di"), ("version", "Versione"), ("versione", "Versione")):
        if meta.get(key):
            items.append(f"<span>{lab}: {html.escape(str(meta[key]))}</span>")
    return "".join(items)


def _slugify_headings(html_body):
    """Aggiunge id ai titoli e restituisce (html, [(livello, testo, id)])."""
    out, toc, n = [], [], [0]

    def repl(mo):
        n[0] += 1
        lvl, attrs, inner = mo.group(1), mo.group(2), mo.group(3)
        hid = f"h{n[0]}"
        toc.append((int(lvl), togli_segnaposto(re.sub(r"<[^>]+>", "", inner)), hid))
        return f'<h{lvl} id="{hid}"{attrs}>{inner}</h{lvl}>'
    out = re.sub(r"<h([1-3])([^>]*)>(.*?)</h\1>", repl, html_body, flags=re.S)
    return out, toc


def dati_frontespizio(meta):
    """Campi del frontespizio di tesi, presi dall'intestazione del markdown."""
    g = lambda k, d="": str(meta.get(k) or d).strip()
    titolo = [r for r in g("title", "Titolo della tesi").split("\n") if r.strip()]
    sub = g("subtitle") or g("sottotitolo")
    if sub:
        titolo.append(sub)
    return {
        "corso": g("corso"),
        "tipo": g("doc_type") or g("tipo") or "TESI DI LAUREA",
        "titolo": titolo,
        "laureando_etichetta": g("laureando_etichetta", "LAUREANDO"),
        "laureando": g("laureando") or g("autore") or g("author"),
        "relatore_etichetta": g("relatore_etichetta", "RELATORE"),
        "relatore_titolo": g("relatore_titolo"),
        "relatore": g("relatore"),
        "correlatore_etichetta": g("correlatore_etichetta", "CORRELATORE"),
        "correlatore": g("correlatore"),
        "anno": g("anno_accademico"),
    }


def _frontespizio_html(meta, prof, logo_uri):
    d = {k: (html.escape(v) if isinstance(v, str) else [html.escape(x) for x in v])
         for k, v in dati_frontespizio(meta).items()}
    logo = f'<img class="logo" src="{logo_uri}">' if logo_uri else ""
    sx = (f'<div class="et">{d["laureando_etichetta"]}</div><div>{d["laureando"]}</div>') if d["laureando"] else ""
    dx = ""
    if d["relatore"]:
        dx = f'<div class="et">{d["relatore_etichetta"]}</div>'
        dx += f'<div>{d["relatore_titolo"]}</div><div class="nome">{d["relatore"]}</div>' if d["relatore_titolo"] \
            else f'<div>{d["relatore"]}</div>'
    if d["correlatore"]:
        dx += f'<div class="et cor">{d["correlatore_etichetta"]}</div><div>{d["correlatore"]}</div>'
    anno = (f'<div class="anno">ANNO ACCADEMICO<u>{"&nbsp;" * 7}{d["anno"]}{"&nbsp;" * 9}</u></div>'
            if d["anno"] else "")
    corso = f'<div class="corso">{d["corso"]}</div>' if d["corso"] else ""
    return (f'<section class="fronte">{logo}<div class="riga r1"></div>{corso}'
            f'<div class="tipo">{d["tipo"]}</div><div class="titolo">{"<br>".join(d["titolo"])}</div>'
            f'<div class="col sx">{sx}</div><div class="col dx">{dx}</div>'
            f'<div class="riga r2"></div>{anno}</section>')


def _sezioni_in_corsivo(body_html, titoli):
    """Il testo sotto i titoli di primo livello indicati (es. Prefazione) va in corsivo."""
    cercati = {str(x).strip().lower() for x in titoli or []}
    if not cercati:
        return body_html
    pezzi = re.split(r"(?=<h1[\s>])", body_html)
    for k, pz in enumerate(pezzi):
        m = re.match(r"<h1[^>]*>(.*?)</h1>", pz, re.S)
        if m and re.sub(r"<[^>]+>", "", m.group(1)).strip().lower() in cercati:
            pezzi[k] = re.sub(r"<p>", '<p class="corsivo">', pz)
    return "".join(pezzi)


def _toc_html(toc, meta, qui=False):
    titolo = html.escape(str(meta.get("indice_titolo") or "Indice"))
    items = "".join(f'<li class="l{2 if l > 1 else 1}"><a href="#{i}">{html.escape(t)}</a></li>'
                    for l, t, i in toc if l <= 2)
    return f'<section class="toc{" qui" if qui else ""}"><h2>{titolo}</h2><ol>{items}</ol></section>'


def build_pdf(md_text, prof):
    md_text, note = estrai_note(pulisci_titoli(md_text))
    meta, blocks, body = parse_markdown(md_text)
    model = prof["modello"]
    brand = prof["marchio"]
    md = md_instance()
    # se il titolo e' stato preso dal primo H1, lo si toglie dal corpo
    fm, raw = split_front_matter(md_text)
    if not fm.get("title"):
        raw = re.sub(r"^\s*#\s+.+\n?", "", raw, count=1)
    body_html = md.render(raw)
    body_html = re.sub(r"<thead>\s*<tr>\s*(?:<th[^>]*></th>\s*)+</tr>\s*</thead>\s*", "", body_html)
    # il simbolo dell'euro non va a capo staccato dalla cifra
    body_html = re.sub(r"€ (?=\d)", "€\u00a0", body_html)
    body_html = re.sub(r"<h([1-6])>\s*</h\1>\s*", "", body_html)     # titoli vuoti
    body_html, toc = _slugify_headings(body_html)
    body_html = _sezioni_in_corsivo(body_html, model["tipografia"]["corsivo_sezioni"])
    # [TOC] su una riga da sola: l'indice va li' invece che dopo la copertina
    toc_qui = "<p>[TOC]</p>" in body_html
    if toc_qui:
        body_html = body_html.replace("<p>[TOC]</p>", _toc_html(toc, meta, qui=True), 1)
    body_html = body_html.replace("<p>\\newpage</p>", '<div class="salto"></div>')
    if note:
        eventi = [("h1", None) if mo.group(0).startswith("<h1") else ("nota", int(mo.group(1)))
                  for mo in re.finditer(r"<h1[\s>]|" + SEGNAPOSTO.pattern, body_html)]
        num = numera(eventi, model["tipografia"]["note_per_capitolo"])
        body_html = SEGNAPOSTO.sub(
            lambda mo: f'<span class="nota" data-n="{num[int(mo.group(1))]}">'
                       f'{md.renderInline(note[int(mo.group(1)) - 1])}</span>', body_html)

    logo_uri = prof["logo_path"].as_uri() if prof["logo_path"] else ""
    logo_tag = f'<img src="{logo_uri}">' if logo_uri else f'<b>{html.escape(brand.get("nome", ""))}</b>'
    title = html.escape(str(meta.get("title", "Documento")))
    sub = html.escape(str(meta.get("subtitle") or meta.get("sottotitolo") or ""))
    kind = html.escape(str(meta.get("doc_type") or meta.get("tipo") or ""))
    footer = html.escape(footer_text(prof))

    parts = []
    if model["tipografia"]["intestazione"]:
        parts = [f'<div id="hdr">{logo_tag}<div class="brand">{html.escape(brand.get("nome", ""))}</div></div>',
                 f'<div id="ftr">{footer}</div>']

    if model["tipografia"]["frontespizio"]:
        parts.append(_frontespizio_html(meta, prof, logo_uri))
        if toc and not toc_qui and meta.get("indice", True):
            parts.append(_toc_html(toc, meta))
    elif model["copertina"]:
        parts.append(
            f'<section class="cover"><div class="band"></div><div class="inner">{logo_tag.replace("<img", "<img class=logo")}'
            f'<div class="kind">{kind}</div><h1>{title}</h1><div class="sub">{sub}</div>'
            f'<div class="meta">{_meta_line(meta, prof).replace("</span><span>", "<br>").replace("<span>", "").replace("</span>", "")}</div>'
            f'<div class="foot">{footer}</div></div></section>')
        if toc and not toc_qui and meta.get("indice", True):
            parts.append(_toc_html(toc, meta))
    else:
        parts.append(f'<div class="titleblock"><div class="kind">{kind}</div><h1 class="doc">{title}</h1>'
                     f'{f"<div class=sub>{sub}</div>" if sub else ""}<div class="meta">{_meta_line(meta, prof)}</div></div>')

    parts.append(body_html)
    doc = (f'<!doctype html><html lang="{prof["lingua"]}"><head><meta charset="utf-8">'
           f'<title>{title}</title><style>{_css(prof)}</style></head><body>{"".join(parts)}</body></html>')
    pdf = HTML(string=doc, base_url=str(prof["dir"]), url_fetcher=_fetcher(prof["dir"])).write_pdf()
    return pdf, _slug(str(meta.get("title", "documento")))
