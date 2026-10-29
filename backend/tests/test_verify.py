from paper_audit.textclean import clean_text
from paper_audit.verify import find_number_warnings, locate_quote

PARAGRAPHS = [
    "We ran a qualitative study with 8 participants.",
    "Overall, all participants completed the ranking tasks within minutes.",
    "Slope lines become cluttered when rank differences are large.",
]


def highlighted(location, paragraphs=PARAGRAPHS):
    return [paragraphs[s["paragraph"]][s["start"]:s["end"]] for s in location.segments]


def test_exact_match_is_case_insensitive():
    location = locate_quote("QUALITATIVE study with 8 participants", PARAGRAPHS)
    assert location.status == "verified"
    assert highlighted(location) == ["qualitative study with 8 participants"]


def test_ligatures_and_curly_quotes_are_normalized():
    paragraphs = [clean_text("The efﬁcient method is “fast”.")]
    location = locate_quote("efficient method is \"fast\"", paragraphs)
    assert location.status == "verified"


def test_quote_spanning_two_paragraphs():
    location = locate_quote("with 8 participants. Overall, all participants", PARAGRAPHS)
    assert location.status == "verified"
    assert highlighted(location) == ["with 8 participants.", "Overall, all participants"]


def test_loose_match_ignores_punctuation():
    location = locate_quote("Overall all participants completed the ranking-tasks", PARAGRAPHS)
    assert location.status == "verified_loose"
    assert highlighted(location) == ["Overall, all participants completed the ranking tasks"]


def test_fabricated_quote_is_not_found():
    location = locate_quote("reduced task time by 40% compared to spreadsheets", PARAGRAPHS)
    assert location.status == "not_found"
    assert location.segments == []


def test_empty_quote_is_not_found():
    assert locate_quote(None, PARAGRAPHS).status == "not_found"
    assert locate_quote("   ", PARAGRAPHS).status == "not_found"


def test_number_warnings():
    assert find_number_warnings("Evaluated with 8 participants.", "study with 8 participants") == []
    assert find_number_warnings("Users were 40% faster.", "users were faster") == ["40%"]
    assert find_number_warnings("Accuracy 92.5 on 3 datasets", "accuracy of 92.5% on three datasets") == ["3"]


def test_clean_text_keeps_hyphen_at_line_breaks():
    assert clean_text("the evalu-\nation was  done") == "the evalu-ation was done"
    assert clean_text("WMT 2014 English-\nto-German") == "WMT 2014 English-to-German"
    assert clean_text("state-of-the-art") == "state-of-the-art"


def test_split_word_still_matches_loosely():
    paragraphs = [clean_text("complex recurrent sequence transduc-\ntion models")]
    assert locate_quote("sequence transduction models", paragraphs).status == "verified_loose"
    assert locate_quote("sequence transduc-tion models", paragraphs).status == "verified"
