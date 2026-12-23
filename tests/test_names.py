from pmsgains.ledger.names import split_note


def test_trailing_note_is_split_off():
    assert split_note("Abc Ltd (bonus 1:5)") == ("Abc Ltd", "bonus 1:5")


def test_note_with_inner_brackets_and_two_notes():
    assert split_note("Abc Ltd (Previously X (India) Ltd) (bonus 1:5)") == (
        "Abc Ltd", "Previously X (India) Ltd; bonus 1:5")


def test_bracket_in_the_middle_is_part_of_the_name():
    assert split_note("Abc (India) Ltd") == ("Abc (India) Ltd", "")


def test_unclosed_bracket_is_left_alone():
    assert split_note("Abc Ltd (bonus 1:5") == ("Abc Ltd (bonus 1:5", "")


def test_extra_closing_bracket_is_ignored():
    assert split_note("ABC LTD (Bonus 1:1))") == ("ABC LTD", "Bonus 1:1")