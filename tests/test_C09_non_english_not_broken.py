"""CORRECTIONS C-09 (NEW-48): "¿Cómo consigo más clientes para mi coaching online?" -> "The programme doesn't cover this ... /
General best practice, not from your programme: / (nothing) / Di 'build ...' y lo armo", charged 12. Now: never an empty "General best
practice" section; an answer that says nothing beyond "not covered" is said in the member's language and is not charged (inside a chat
turn too). 20 questions in es/fr/de/pt. CONTROLLED: no network, no AI."""
import pytest

from operator_ai.agents import coach as CO

QS = {"es": ["¿Cómo consigo más clientes para mi coaching online?", "¿Qué precio pongo a mi programa?", "¿Cómo escribo un anuncio?",
             "¿Cómo hago seguimiento a un cliente?", "¿Cuál es mi mejor oferta?"],
      "fr": ["Comment trouver plus de clients pour mon coaching ?", "Quel prix pour mon programme ?", "Comment écrire une annonce ?",
             "Comment relancer un prospect ?", "Quelle est ma meilleure offre ?"],
      "de": ["Wie bekomme ich mehr Kunden für mein Coaching?", "Welchen Preis soll ich nehmen?", "Wie schreibe ich eine Anzeige?",
             "Wie fasse ich bei Interessenten nach?", "Was ist mein bestes Angebot?"],
      "pt": ["Como consigo mais clientes para o meu coaching?", "Que preço devo cobrar?", "Como escrevo um anúncio?",
             "Como faço o acompanhamento de um cliente?", "Qual é a minha melhor oferta?"]}


def test_C09_no_empty_best_practice_section():
    for body in ("", "Di 'build the programme's client acquisition & outreach' y lo armo desde tu perfil.", "_\n\n", "Say 'build it'."):
        out = CO.honest_not_covered(body, None, "¿Cómo consigo más clientes?")
        assert CO.NOT_COVERED_BP not in out, out


@pytest.mark.parametrize("lang,q", [(lg, q) for lg, qs in QS.items() for q in qs])
def test_C09_honest_line_in_their_language(lang, q):
    out = CO.not_covered_line(lang)
    assert out and out != CO.NOT_COVERED_LINE.format(what="this"), (lang, out)
    from operator_ai import translate
    assert translate.to_english_query(q)[0] == lang, (q, translate.to_english_query(q)[0])
