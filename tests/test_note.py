from engine.note import estrai_note, SEGNAPOSTO, togli_segnaposto


def test_note_numerate_in_ordine_di_comparsa():
    testo, note = estrai_note("Prima[^b] e poi[^a].\n\n[^a]: Nota A.\n[^b]: Nota *B*.\n")
    assert note == ["Nota *B*.", "Nota A."]
    assert [m.group(1) for m in SEGNAPOSTO.finditer(testo)] == ["1", "2"]
    assert "[^" not in testo and togli_segnaposto(testo).strip() == "Prima e poi."


def test_continuazione_rientrata_e_richiamo_senza_definizione():
    testo, note = estrai_note("Testo[^1] e[^x].\n\n[^1]: Riga uno\n    riga due\n\nAltro paragrafo.\n")
    assert note == ["Riga uno riga due"]
    assert "[^x]" in testo and "Altro paragrafo." in testo


def test_codice_non_toccato():
    testo, note = estrai_note("```\ncodice[^1]\n```\nfuori[^1]\n\n[^1]: N.\n")
    assert "codice[^1]" in testo and len(note) == 1


def test_senza_note():
    assert estrai_note("Solo testo.") == ("Solo testo.", [])


def test_richiamo_seguito_dai_due_punti():
    testo, note = estrai_note("*Titolo*[^1]: segue il testo.\n\n[^1]: Nota.\n")
    assert note == ["Nota."] and "[^1]" not in testo
