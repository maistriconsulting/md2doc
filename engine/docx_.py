"""Motore DOCX con python-docx."""
import io
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.section import WD_SECTION
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor

from .config import footer_text
from .parser import parse_markdown, runs_text, md_instance, inline_runs, pulisci_titoli
from .note import estrai_note, SEGNAPOSTO
from docx.opc.constants import CONTENT_TYPE as CT, RELATIONSHIP_TYPE as RT
from docx.opc.packuri import PackURI
from docx.opc.part import XmlPart
from docx.oxml import parse_xml
from docx.text.paragraph import Paragraph
from .pdf import data_it, _slug, dati_frontespizio


def _rgb(h):
    h = h.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _set_font(style_or_run, name, size=None, bold=None, color=None, italic=None):
    f = style_or_run.font
    f.name = name
    rpr = style_or_run.element.get_or_add_rPr() if hasattr(style_or_run.element, "get_or_add_rPr") else None
    if rpr is not None:
        rf = rpr.find(qn("w:rFonts"))
        if rf is None:
            rf = OxmlElement("w:rFonts")
            rpr.append(rf)
        for a in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            rf.set(qn(a), name)
    if size:
        f.size = Pt(size)
    if bold is not None:
        f.bold = bold
    if italic is not None:
        f.italic = italic
    if color:
        f.color.rgb = _rgb(color)


def _shade(cell_or_par_pr, fill):
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill.lstrip("#"))
    cell_or_par_pr.append(shd)


def _border(parent, side, color, sz=6, space=1, val="single"):
    b = parent.find(qn("w:pBdr"))
    if b is None:
        b = OxmlElement("w:pBdr")
        parent.append(b)
    e = OxmlElement(f"w:{side}")
    e.set(qn("w:val"), val)
    e.set(qn("w:sz"), str(sz))
    e.set(qn("w:space"), str(space))
    e.set(qn("w:color"), color.lstrip("#"))
    b.append(e)


def _field(par, instr, font, size, color):
    def mk(t):
        r = par.add_run()
        _set_font(r, font, size, color=color)
        fc = OxmlElement("w:fldChar")
        fc.set(qn("w:fldCharType"), t)
        r._r.append(fc)
        return r
    mk("begin")
    r = par.add_run()
    _set_font(r, font, size, color=color)
    it = OxmlElement("w:instrText")
    it.set(qn("xml:space"), "preserve")
    it.text = f" {instr} "
    r._r.append(it)
    mk("separate")
    r = par.add_run("1")
    _set_font(r, font, size, color=color)
    mk("end")


def _add_link(par, text, url, font, size, color, bold=False, italic=False):
    rid = par.part.relate_to(url, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink",
                             is_external=True)
    h = OxmlElement("w:hyperlink")
    h.set(qn("r:id"), rid)
    r = OxmlElement("w:r")
    rpr = OxmlElement("w:rPr")
    rf = OxmlElement("w:rFonts")
    for a in ("w:ascii", "w:hAnsi"):
        rf.set(qn(a), font)
    rpr.append(rf)
    if bold:
        rpr.append(OxmlElement("w:b"))
    if italic:
        rpr.append(OxmlElement("w:i"))
    c = OxmlElement("w:color")
    c.set(qn("w:val"), color.lstrip("#"))
    rpr.append(c)
    u = OxmlElement("w:u")
    u.set(qn("w:val"), "single")
    rpr.append(u)
    sz = OxmlElement("w:sz")
    sz.set(qn("w:val"), str(int(size * 2)))
    rpr.append(sz)
    r.append(rpr)
    t = OxmlElement("w:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    h.append(r)
    par._p.append(h)


_ORDER = {
    "pPr": "pStyle keepNext keepLines pageBreakBefore framePr widowControl numPr suppressLineNumbers pBdr shd tabs suppressAutoHyphens kinsoku wordWrap overflowPunct topLinePunct autoSpaceDE autoSpaceDN bidi adjustRightInd snapToGrid spacing ind contextualSpacing mirrorIndents suppressOverlap jc textDirection textAlignment textboxTightWrap outlineLvl divId cnfStyle rPr sectPr pPrChange".split(),
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang eastAsianLayout specVanish oMath".split(),
    "trPr": "cnfStyle divId gridBefore gridAfter wBefore wAfter cantSplit trHeight tblHeader tblCellSpacing jc hidden".split(),
    "tcPr": "cnfStyle tcW gridSpan hMerge vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign hideMark".split(),
    "tblPr": "tblStyle tblpPr tblOverlap bidiVisual tblStyleRowBandSize tblStyleColBandSize tblW jc tblCellSpacing tblInd tblBorders shd tblLayout tblCellMar tblLook".split(),
}


def _fix_order(root):
    """Word e' rigido sull'ordine degli elementi figli: li riordina secondo lo schema."""
    for tag, order in _ORDER.items():
        for el in root.iter(qn(f"w:{tag}")):
            kids = list(el)
            def key(k):
                name = k.tag.split("}")[1]
                return order.index(name) if name in order else len(order)
            srt = sorted(kids, key=key)
            if srt != kids:
                for k in kids:
                    el.remove(k)
                for k in srt:
                    el.append(k)


def _prima_di_compat(settings, el):
    """settings.xml ha un ordine fisso: updateFields e footnotePr stanno prima di compat."""
    dopo = [qn(f"w:{n}") for n in ("hdrShapeDefaults", "footnotePr", "endnotePr", "compat", "docVars", "rsids")]
    if el.tag == qn("w:footnotePr"):
        dopo = dopo[2:]
    for c in settings:
        if c.tag in dopo:
            c.addprevious(el)
            return
    settings.append(el)


class _Builder:
    def __init__(self, prof):
        self.p = prof
        self.c = prof["colori"]
        self.f = prof["font"]
        self.m = prof["modello"]["docx"]
        self.body_pt = self.m["corpo_pt"]
        self.tip = prof["modello"]["tipografia"]
        tp = self.tip["titoli_pt"] or (18, 14, 12)
        self.h_pt = {1: tp[0], 2: tp[1], 3: tp[2], 4: tp[3] if len(tp) > 3 else self.body_pt}
        self._corsivo = False       # True: siamo sotto un titolo elencato in corsivo_sezioni
        self.doc = Document()
        self.note, self.meta = [], {}
        self._note_xml = None       # parte word/footnotes.xml, creata alla prima nota
        self._pb = False            # True: il prossimo paragrafo comincia su pagina nuova
        self._contenuto = False     # True: la sezione corrente contiene gia' qualcosa
        self._setup()

    def _setup(self):
        d, c, f = self.doc, self.c, self.f
        mt, mr, mb, ml = self.m["margini_mm"]
        sec = d.sections[0]
        sec.page_width, sec.page_height = Mm(210), Mm(297)
        s = self.p["margine_sicurezza_mm"]
        if self.tip["intestazione"]:
            mt = max(mt, s + self.p["logo_altezza_mm"] + 8)
            mb = max(mb, 25)          # spazio tra testo e piede di pagina
        sec.top_margin, sec.right_margin, sec.bottom_margin, sec.left_margin = Mm(mt), Mm(mr), Mm(mb), Mm(ml)
        sec.header_distance, sec.footer_distance = Mm(s), Mm(10)
        st = d.styles
        _set_font(st["Normal"], f["testo"], self.body_pt, color=c["testo"])
        st["Normal"].paragraph_format.space_after = Pt(6)
        st["Normal"].paragraph_format.line_spacing = self.tip["interlinea_word"]
        if self.tip["giustificato"]:
            st["Normal"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        for name, size, before, after in (("Heading 1", self.h_pt[1], 16, 6), ("Heading 2", self.h_pt[2], 14, 4),
                                          ("Heading 3", self.h_pt[3], 12, 3), ("Heading 4", self.h_pt[4], 10, 2)):
            s = st[name]
            _set_font(s, f["titoli"], size, bold=True, color=c["primario"] if name != "Heading 4" else c["secondario"])
            s.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
            s.paragraph_format.space_before = Pt(before)
            s.paragraph_format.space_after = Pt(after)
            s.paragraph_format.keep_with_next = True
            if name == "Heading 1" and self.tip["capitoli_nuova_pagina"]:
                s.paragraph_format.page_break_before = True
        for name in ("List Bullet", "List Bullet 2", "List Bullet 3"):
            _set_font(st[name], f["testo"], self.body_pt, color=c["testo"])
            st[name].paragraph_format.space_after = Pt(2)
        self._header_footer(sec)

    def _header_footer(self, sec):
        c, f = self.c, self.f
        if not self.tip["intestazione"]:
            # impaginazione sobria: nessuna intestazione, solo il numero di pagina in basso al centro
            if self.p["modello"]["pdf"].get("numera_pagine", True):
                fp = sec.footer.paragraphs[0]
                fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
                _field(fp, "PAGE", f["testo"], self.body_pt - 2, c["testo"])
            return
        hp = sec.header.paragraphs[0]
        hp.paragraph_format.space_after = Pt(0)
        if self.p["logo_path"]:
            hp.add_run().add_picture(str(self.p["logo_path"]), height=Mm(self.p["logo_altezza_mm"]))
        else:
            r = hp.add_run(self.p["marchio"].get("nome", ""))
            _set_font(r, f["titoli"], 12, bold=True, color=c["primario"])
        _border(hp._p.get_or_add_pPr(), "bottom", c["primario"], sz=10, space=4)
        fp = sec.footer.paragraphs[0]
        fp.paragraph_format.space_before = Pt(0)
        _border(fp._p.get_or_add_pPr(), "top", c["secondario"], sz=4, space=4)
        r = fp.add_run(footer_text(self.p))
        _set_font(r, f["testo"], 7.5, color=c["tenue"])
        fp2 = sec.footer.add_paragraph()
        fp2.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        r = fp2.add_run("Pagina ")
        _set_font(r, f["testo"], 7.5, color=c["tenue"])
        _field(fp2, "PAGE", f["testo"], 7.5, c["tenue"])
        r = fp2.add_run(" di ")
        _set_font(r, f["testo"], 7.5, color=c["tenue"])
        _field(fp2, "NUMPAGES", f["testo"], 7.5, c["tenue"])

    # --- inline ---
    # --- note a pie' di pagina ---
    def _parte_note(self):
        if self._note_xml is None:
            w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
            sep = ('<w:footnote w:type="{t}" w:id="{i}"><w:p><w:pPr><w:spacing w:after="0" w:line="240" '
                   'w:lineRule="auto"/></w:pPr><w:r><w:{e}/></w:r></w:p></w:footnote>')
            xml = (f'<w:footnotes xmlns:w="{w}">'
                   + sep.format(t="separator", i=-1, e="separator")
                   + sep.format(t="continuationSeparator", i=0, e="continuationSeparator")
                   + '</w:footnotes>')
            part = XmlPart(PackURI("/word/footnotes.xml"), CT.WML_FOOTNOTES, parse_xml(xml),
                           self.doc.part.package)
            self.doc.part.relate_to(part, RT.FOOTNOTES)
            self._note_xml = part.element
            # come fa Word: i due separatori dichiarati nelle impostazioni
            fpr = OxmlElement("w:footnotePr")
            for i in ("-1", "0"):
                e = OxmlElement("w:footnote")
                e.set(qn("w:id"), i)
                fpr.append(e)
            _prima_di_compat(self.doc.settings.element, fpr)
        return self._note_xml

    def _nota(self, par, n, size):
        """Richiamo nel testo e testo della nota n (numerata da Word)."""
        root = self._parte_note()
        fid = str(n)
        if root.find(f'{qn("w:footnote")}[@{qn("w:id")}="{fid}"]') is None:
            fn = OxmlElement("w:footnote")
            fn.set(qn("w:id"), fid)
            root.append(fn)
            p_el = OxmlElement("w:p")
            fn.append(p_el)
            fp = Paragraph(p_el, par._parent)
            pf = fp.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing = Pt(0), Pt(2), 1.0
            if self.tip["note_rientro_mm"]:
                pf.first_line_indent = Mm(self.tip["note_rientro_mm"])
            pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY if self.tip["giustificato"] else WD_ALIGN_PARAGRAPH.LEFT
            nsize = self.tip["note_pt"] or max(self.body_pt - 2, 7)
            r = fp.add_run()
            _set_font(r, self.f["testo"], nsize, color=self.c["testo"])
            r.font.superscript = True
            r._r.append(OxmlElement("w:footnoteRef"))
            r = fp.add_run(" ")
            _set_font(r, self.f["testo"], nsize, color=self.c["testo"])
            toks = md_instance().parseInline(self.note[n - 1])
            for x in inline_runs(toks[0]) if toks else []:
                rr = fp.add_run(x["text"])
                _set_font(rr, self.f["monospazio"] if x["code"] else self.f["testo"], nsize,
                          bold=x["bold"] or None, italic=x["italic"] or None, color=self.c["testo"])
        run = par.add_run()
        _set_font(run, self.f["testo"], size, color=self.c["testo"])
        run.font.superscript = True
        ref = OxmlElement("w:footnoteReference")
        ref.set(qn("w:id"), fid)
        run._r.append(ref)

    def runs(self, par, runs, size=None, color=None, italic_all=False):
        size = size or self.body_pt
        if self.note and any(SEGNAPOSTO.search(r["text"]) for r in runs):
            spezzati = []
            for r in runs:
                for k, pezzo in enumerate(SEGNAPOSTO.split(r["text"])):
                    if k % 2:
                        spezzati.append(dict(r, nota=int(pezzo), text=""))
                    elif pezzo:
                        spezzati.append(dict(r, text=pezzo))
            runs = spezzati
        for r in runs:
            if r.get("nota"):
                self._nota(par, r["nota"], size)
                continue
            txt = r["text"]
            if r["href"]:
                _add_link(par, txt, r["href"], self.f["testo"], size, self.c["secondario"], r["bold"], r["italic"])
                continue
            run = par.add_run(txt)
            font = self.f["monospazio"] if r["code"] else self.f["testo"]
            _set_font(run, font, size * (0.9 if r["code"] else 1), bold=r["bold"] or None,
                      italic=(r["italic"] or italic_all) or None, color=color)
            if r["strike"]:
                run.font.strike = True
            if r["code"]:
                _shade(run._r.get_or_add_rPr(), self.c["sfondo_chiaro"])

    # --- blocchi ---
    def _salto(self, p):
        if self._pb:
            p.paragraph_format.page_break_before = True
            self._pb = False

    def sommario(self):
        """Campo TOC di Word (titoli di livello 1 e 2); Word chiede di aggiornarlo all'apertura."""
        titolo = str(self.meta.get("indice_titolo") or "Indice")
        p = self.doc.add_paragraph()
        # subito dopo il frontespizio la pagina e' gia' nuova: un altro salto la lascerebbe bianca
        p.paragraph_format.page_break_before = self._contenuto or self._pb
        p.paragraph_format.space_after = Pt(12)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        self._pb = False
        r = p.add_run(titolo)
        _set_font(r, self.f["titoli"], self.h_pt[1], bold=True, color=self.c["primario"])
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        def fld(kind):
            r = p.add_run()
            e = OxmlElement("w:fldChar")
            e.set(qn("w:fldCharType"), kind)
            if kind == "begin":
                e.set(qn("w:dirty"), "true")
            r._r.append(e)
        fld("begin")
        r = p.add_run()
        it = OxmlElement("w:instrText")
        it.set(qn("xml:space"), "preserve")
        it.text = ' TOC \\o "1-2" \\h \\z \\u '
        r._r.append(it)
        fld("separate")
        r = p.add_run("Il sommario si compila aprendo il file in Word: rispondere Si' alla richiesta "
                      "di aggiornare i campi (oppure tasto destro qui, Aggiorna campo).")
        _set_font(r, self.f["testo"], self.body_pt, italic=True, color=self.c["tenue"])
        fld("end")
        self._contenuto = True
        upd = OxmlElement("w:updateFields")
        upd.set(qn("w:val"), "true")
        _prima_di_compat(self.doc.settings.element, upd)
        self._pb = True

    def blocks(self, blocks, level=0, in_quote=False):
        for b in blocks:
            t = b["type"]
            if t == "paragraph" and level == 0 and not in_quote:
                testo = runs_text(b["runs"]).strip()
                if testo == "[TOC]":
                    self.sommario()
                    continue
                if testo == "\\newpage":
                    self._pb = True
                    continue
            if t == "heading":
                lvl = min(b["level"], 4)
                nuova_sezione = (lvl == 1 and level == 0 and self.tip["note_per_capitolo"] and self._contenuto)
                if nuova_sezione:
                    # ogni capitolo e' una sezione: le note ripartono da 1 (numRestart in finish)
                    self.doc.add_section(WD_SECTION.NEW_PAGE)
                    self._pb = False
                p = self.doc.add_paragraph(style=f"Heading {lvl}")
                self._salto(p)
                if lvl == 1 and level == 0:
                    self._corsivo = runs_text(b["runs"]).strip().lower() in {
                        str(x).strip().lower() for x in self.tip["corsivo_sezioni"] or []}
                if nuova_sezione:
                    p.paragraph_format.page_break_before = False   # il salto lo fa gia' la sezione
                self.runs(p, b["runs"], size=self.h_pt[lvl],
                          color=self.c["primario"] if lvl < 4 else self.c["secondario"])
                for r in p.runs:
                    r.font.bold = True
                    r.font.name = self.f["titoli"]
                    if lvl >= 3 and not self.tip["intestazione"] and self.tip["sottotitoli_corsivo"]:
                        r.font.italic = True
            elif t == "paragraph":
                p = self.doc.add_paragraph()
                self._salto(p)
                if in_quote:
                    self._quote_fmt(p)
                elif level == 0 and self.tip["rientro_prima_riga_mm"]:
                    p.paragraph_format.first_line_indent = Mm(self.tip["rientro_prima_riga_mm"])
                self.runs(p, b["runs"], color=self.c["tenue"] if in_quote else None,
                          italic_all=self._corsivo and level == 0)
            elif t == "list":
                self.lst(b, level)
            elif t == "quote":
                self.quote(b)
            elif t == "code":
                self.code(b["text"])
            elif t == "hr":
                p = self.doc.add_paragraph()
                _border(p._p.get_or_add_pPr(), "bottom", self.c["secondario"], sz=6, space=1)
            elif t == "table":
                self.table(b)
            if level == 0:
                self._contenuto = True

    def _quote_fmt(self, p):
        pf = p.paragraph_format
        pf.left_indent = Mm(6)
        pf.space_before = Pt(4)
        pf.space_after = Pt(4)
        ppr = p._p.get_or_add_pPr()
        _border(ppr, "left", self.c["secondario"], sz=24, space=8)
        _shade(ppr, self.c["sfondo_chiaro"])

    def quote(self, b):
        self.blocks(b["blocks"], in_quote=True)

    def code(self, text):
        for line in text.split("\n") or [""]:
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.space_after = Pt(0)
            pf.line_spacing = 1.0
            pf.left_indent = Mm(3)
            ppr = p._p.get_or_add_pPr()
            _border(ppr, "left", self.c["primario"], sz=18, space=6)
            _shade(ppr, self.c["sfondo_chiaro"])
            r = p.add_run(line if line else " ")
            _set_font(r, self.f["monospazio"], self.body_pt * 0.85, color=self.c["testo"])
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    def lst(self, b, level):
        for idx, it in enumerate(b["items"], 1):
            first = True
            for sub in it["blocks"]:
                if first and sub["type"] == "paragraph":
                    if b["ordered"]:
                        p = self.doc.add_paragraph()
                        pf = p.paragraph_format
                        pf.left_indent = Mm(7 + 6 * level)
                        pf.first_line_indent = Mm(-6)
                        pf.space_after = Pt(2)
                        r = p.add_run(f"{idx}.\t")
                        _set_font(r, self.f["testo"], self.body_pt, color=self.c["primario"], bold=True)
                        pf.tab_stops.add_tab_stop(Mm(7 + 6 * level))
                    else:
                        style = "List Bullet" if level == 0 else f"List Bullet {min(level + 1, 3)}"
                        p = self.doc.add_paragraph(style=style)
                    self.runs(p, sub["runs"])
                    first = False
                elif sub["type"] == "list":
                    self.lst(sub, level + 1)
                else:
                    self.blocks([sub], level=level + 1)
                    first = False

    def table(self, b):
        ncol = max(len(b["header"]), max((len(r) for r in b["rows"]), default=0))
        if ncol == 0:
            return
        t = self.doc.add_table(rows=0, cols=ncol)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        tblPr = t._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
            e = OxmlElement(f"w:{side}")
            e.set(qn("w:val"), "single")
            e.set(qn("w:sz"), "4")
            e.set(qn("w:color"), "D6DAE0")
            borders.append(e)
        tblPr.append(borders)
        aligns = b["aligns"] or ["left"] * ncol
        amap = {"left": WD_ALIGN_PARAGRAPH.LEFT, "center": WD_ALIGN_PARAGRAPH.CENTER,
                "right": WD_ALIGN_PARAGRAPH.RIGHT}

        def add_row(cells, header=False, zebra=False):
            row = t.add_row()
            if header:  # ripete l'intestazione sulle pagine successive
                trpr = row._tr.get_or_add_trPr()
                th = OxmlElement("w:tblHeader")
                th.set(qn("w:val"), "true")
                trpr.append(th)
            cs = OxmlElement("w:cantSplit")
            row._tr.get_or_add_trPr().append(cs)
            for i in range(ncol):
                cell = row.cells[i]
                par = cell.paragraphs[0]
                par.paragraph_format.space_after = Pt(2)
                par.paragraph_format.space_before = Pt(2)
                al = aligns[i] if i < len(aligns) else "left"
                par.alignment = amap.get(al, WD_ALIGN_PARAGRAPH.LEFT)
                runs = cells[i] if i < len(cells) else []
                if header:
                    for r in runs:
                        r = dict(r, bold=True)
                        self.runs(par, [r], size=self.body_pt * 0.92, color="#FFFFFF")
                    _shade(cell._tc.get_or_add_tcPr(), self.c["primario"])
                else:
                    self.runs(par, runs, size=self.body_pt * 0.92)
                    if zebra:
                        _shade(cell._tc.get_or_add_tcPr(), self.c["sfondo_chiaro"])
        if any(b["header"]):  # tabelle senza intestazione: nessuna riga colorata vuota
            add_row(b["header"], header=True)
        for k, r in enumerate(b["rows"]):
            add_row(r, zebra=(k % 2 == 1))
        self.doc.add_paragraph().paragraph_format.space_after = Pt(2)

    # --- frontespizio di tesi ---
    def frontespizio(self, meta):
        """Stesse posizioni del PDF (misurate sul frontespizio Unicusano), in una sezione propria
        con margini stretti e senza numero di pagina; il resto del documento resta com'e'."""
        d, c, f = dati_frontespizio(meta), self.c, self.f
        doc = self.doc
        LOGO_TOP, SX, DX = 7, 27, 23              # mm
        ff, fb = self.tip["frontespizio_font"] or f["titoli"], self.tip["frontespizio_grassetto"]
        cur = [LOGO_TOP]

        def par(cap_mm, size, text="", align=WD_ALIGN_PARAGRAPH.CENTER, container=None, underline=None):
            # interlinea singola: con Times il bordo alto delle maiuscole sta 0,229 em sotto l'inizio della riga
            em = size * 25.4 / 72
            top = cap_mm - 0.229 * em
            p = (container or doc).add_paragraph()
            pf = p.paragraph_format
            pf.space_before, pf.space_after = Mm(max(top - cur[0], 0)), Pt(0)
            pf.line_spacing, pf.alignment, pf.keep_with_next = 1.0, align, False
            if text:
                r = p.add_run(text)
                _set_font(r, ff, size, bold=fb, color=c["testo"])
            if underline:
                r = p.add_run(underline)
                _set_font(r, ff, size, bold=fb, color=c["testo"])
                r.font.underline = True
            cur[0] = top + 1.107 * em
            return p

        def riga(y):
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.space_before, pf.space_after, pf.line_spacing = Mm(max(y - cur[0], 0)), Pt(0), Pt(1)
            _border(p._p.get_or_add_pPr(), "top", c["testo"], sz=6, space=0)
            cur[0] = y + 0.35

        p = doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_after, p.paragraph_format.line_spacing = Pt(0), 1.0
        lw = self.tip["frontespizio_logo_mm"]
        if self.p["logo_path"]:
            pic = p.add_run().add_picture(str(self.p["logo_path"]), width=Mm(lw))
            cur[0] = LOGO_TOP + pic.height / 36000 + 1
        riga(42.8)
        if d["corso"]:
            par(62.1, 14, d["corso"])
        par(87.9, 14, d["tipo"])
        for i, line in enumerate(d["titolo"]):
            par(105.3 + 7.6 * i, 16, line)

        # due colonne con una tabulazione: laureando a sinistra (29 mm), relatore a destra (135 mm)
        sx = [d["laureando_etichetta"], d["laureando"]] if d["laureando"] else []
        dx = []
        if d["relatore"]:
            dx = [d["relatore_etichetta"]] + ([d["relatore_titolo"], "", d["relatore"]]
                                              if d["relatore_titolo"] else [d["relatore"]])
        if d["correlatore"]:
            dx += ["", d["correlatore_etichetta"], d["correlatore"]]
        y = 162.2
        for k in range(max(len(sx), len(dx))):
            a = sx[k] if k < len(sx) else ""
            b = dx[k] if k < len(dx) else ""
            if a or b:
                q = par(y, 14, f"{a}\t{b}", WD_ALIGN_PARAGRAPH.LEFT)
                q.paragraph_format.left_indent = Mm(2)
                q.paragraph_format.tab_stops.add_tab_stop(Mm(135 - SX))
            y += 8.7 if (a or b) else 4.9
        riga(249.1)
        if d["anno"]:
            par(258.8, 14, "ANNO ACCADEMICO", underline="\u00a0" * 7 + d["anno"] + "\u00a0" * 9)

        doc.add_section(WD_SECTION.NEW_PAGE)
        fs = doc.sections[0]
        # python-docx lascia intestazione e piede sulla sezione copiata (il frontespizio):
        # si spostano sulla sezione del testo, cosi' il frontespizio resta senza numero
        dst = doc.sections[-1]._sectPr
        for ref in [e for e in fs._sectPr if e.tag in (qn("w:headerReference"), qn("w:footerReference"))]:
            fs._sectPr.remove(ref)
            dst.insert(0, ref)
        fs.top_margin, fs.bottom_margin, fs.left_margin, fs.right_margin = Mm(LOGO_TOP), Mm(10), Mm(SX), Mm(DX)
        fs.header_distance = fs.footer_distance = Mm(5)
        self._contenuto = False

    # --- titolo / copertina ---
    def title_block(self, meta):
        c, f = self.c, self.f
        if self.tip["frontespizio"]:
            self.frontespizio(meta)
            return
        title = str(meta.get("title", "Documento"))
        sub = str(meta.get("subtitle") or meta.get("sottotitolo") or "")
        kind = str(meta.get("doc_type") or meta.get("tipo") or "")
        meta_items = [str(meta.get("date") or meta.get("data") or data_it())]
        for key, lab in (("client", "Cliente"), ("cliente", "Cliente"), ("author", "A cura di"),
                         ("autore", "A cura di"), ("version", "Versione"), ("versione", "Versione")):
            if meta.get(key):
                meta_items.append(f"{lab}: {meta[key]}")
        cover = self.p["modello"]["copertina"]
        if cover:
            for _ in range(7):
                self.doc.add_paragraph()
        if kind:
            p = self.doc.add_paragraph()
            r = p.add_run(kind.upper())
            _set_font(r, f["testo"], 9, bold=True, color=c["secondario"])
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(4)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        r = p.add_run(title)
        tsize = 30 if cover else 24
        if self.tip["titoli_pt"]:
            tsize = self.h_pt[1] + 4
        _set_font(r, f["titoli"], tsize, bold=True, color=c["primario"])
        if sub:
            p = self.doc.add_paragraph()
            r = p.add_run(sub)
            _set_font(r, f["testo"], 14, color=c["tenue"])
        p = self.doc.add_paragraph()
        _border(p._p.get_or_add_pPr(), "top", "D6DAE0", sz=4, space=4)
        r = p.add_run("    ".join(meta_items))
        _set_font(r, f["testo"], 9, color=c["tenue"])
        if cover:
            self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    def _sezioni_capitoli(self):
        """Piede di pagina sulla prima sezione del testo (le successive lo ereditano) e note
        numerate da 1 in ogni sezione."""
        secs = list(self.doc.sections)
        primo = 1 if self.tip["frontespizio"] and len(secs) > 1 else 0
        tipi = (qn("w:headerReference"), qn("w:footerReference"))
        refs = {}
        for s in secs:
            for e in [e for e in s._sectPr if e.tag in tipi]:
                refs.setdefault((e.tag, e.get(qn("w:type"))), e)
                s._sectPr.remove(e)
        for e in reversed(list(refs.values())):
            secs[primo]._sectPr.insert(0, e)
        for s in secs:
            fpr = OxmlElement("w:footnotePr")
            nr = OxmlElement("w:numRestart")
            nr.set(qn("w:val"), "eachSect")
            fpr.append(nr)
            dopo = [c for c in s._sectPr if c.tag not in tipi]
            (dopo[0].addprevious(fpr) if dopo else s._sectPr.append(fpr))

    def finish(self):
        if self.tip["note_per_capitolo"] and len(self.doc.sections) > 1:
            self._sezioni_capitoli()
        sec = self.doc.sections[-1]
        for root in (self.doc.element, sec.header._element, sec.footer._element,
                     self.doc.styles.element) + ((self._note_xml,) if self._note_xml is not None else ()):
            _fix_order(root)
        buf = io.BytesIO()
        self.doc.save(buf)
        return buf.getvalue()


def build_docx(md_text, prof):
    md_text, note = estrai_note(pulisci_titoli(md_text))
    meta, blocks, _ = parse_markdown(md_text)
    b = _Builder(prof)
    b.note, b.meta = note, meta
    b.title_block(meta)
    # come nel PDF: senza [TOC] l'indice va dopo il frontespizio o la copertina
    ha_toc = any(x["type"] == "paragraph" and runs_text(x["runs"]).strip() == "[TOC]" for x in blocks)
    if (not ha_toc and meta.get("indice", True)
            and (prof["modello"]["tipografia"]["frontespizio"] or prof["modello"]["copertina"])
            and any(x["type"] == "heading" and x["level"] <= 2 for x in blocks)):
        b.sommario()
    b.blocks(blocks)
    return b.finish(), _slug(str(meta.get("title", "documento")))
