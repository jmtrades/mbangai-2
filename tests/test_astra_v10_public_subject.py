from operator_ai import member_face


def test_news_subject():
    line = "OpenAI announced a DEMO partnership [1]."
    assert member_face.presentation(line, public_subjects=member_face.subjects(line)) == line
    assert "OpenAI" not in member_face.presentation("Written by OpenAI.")
