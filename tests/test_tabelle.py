import pytest

from engine.parser import parse_markdown
from engine.tabelle import converti_tabelle

MULTIRIGA = """\
  ---------------------------------------------
       Mese Voce           Testo        Importo
  --------- -------------- ----------- --------
         10 Consulenza     Prima parte   € 1,50
            tecnica        del testo

         10 Trasferta      Breve         € 3,50

                           **TOTALE**   **€ 5,00**
  ---------------------------------------------
"""

SEMPLICE = """\
  Categoria                         Importo
  ------------------------ ----------------
  Consulenza                       € 100,00
  **Totale**                     **€ 100,00**
"""


def tabelle(md):
    return [b for b in parse_markdown(md)[1] if b["type"] == "table"]


def celle_testo(riga):
    return ["".join(r["text"] for r in c) for c in riga]


def test_multiriga():
    t, = tabelle(converti_tabelle(MULTIRIGA))
    assert celle_testo(t["header"]) == ["Mese", "Voce", "Testo", "Importo"]
    assert celle_testo(t["rows"][0]) == ["10", "Consulenza tecnica", "Prima parte del testo", "€ 1,50"]
    assert celle_testo(t["rows"][2]) == ["", "", "TOTALE", "€ 5,00"]
    assert t["aligns"] == ["right", "left", "left", "right"]


def test_semplice():
    t, = tabelle(converti_tabelle(SEMPLICE + "\nTesto dopo.\n"))
    assert celle_testo(t["header"]) == ["Categoria", "Importo"]
    assert [celle_testo(r) for r in t["rows"]] == [["Consulenza", "€ 100,00"], ["Totale", "€ 100,00"]]
    assert t["aligns"] == ["left", "right"]


@pytest.mark.parametrize("md", [
    "------- -------\nuno     due\ntre     quattro\n------- -------\n",
    "------- -------\nuno     due\n\ntre     quattro\n---------------\n",
])
def test_senza_intestazione(md):
    t, = tabelle(converti_tabelle(md))
    assert celle_testo(t["header"]) == ["", ""]
    assert [celle_testo(r) for r in t["rows"]] == [["uno", "due"], ["tre", "quattro"]]


def test_barra_nel_testo():
    t, = tabelle(converti_tabelle("Nome      Valore\n--------- ------\na|b       1\n"))
    assert celle_testo(t["rows"][0]) == ["a|b", "1"]


@pytest.mark.parametrize("md", [
    "Titolo\n------\n\nTesto.\n",
    "Prima.\n\n---\n\nDopo.\n\n---\n",
    "Testo\n\n- - -\n\nAltro\n",
    "| a | b |\n|---|---|\n| 1 | 2 |\n",
    "a | b\n-- | --\n1 | 2\n",
    "```\n" + SEMPLICE + "```\n",
    "---\ntitle: Prova\n---\n\nTesto.\n",
    "-------- --------\nriga senza chiusura\n",
])
def test_resto_invariato(md):
    assert converti_tabelle(md) == md
