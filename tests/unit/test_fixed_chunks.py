from verbatim.evaluation.retrieval_metrics import covers
from verbatim.evaluation.testset import GoldRef
from verbatim.ingestion.models import Article, Block, Document, Recital
from verbatim.retrieval.chunking import fixed_chunks, median_words

AS_OF = "2026-11-27"


def _document(status: str) -> Document:
    consolidated = status == "consolidated"
    return Document(
        act="ai-act",
        celex="x",
        version_date="2026-07-27",
        status=status,
        language="en",
        url="u",
        articles=(
            Article("1", "Subject", None, None, None, None, (Block(("1",), "a b c d"),)),
            Article("2", "Scope", None, None, None, None, (Block(("1",), "e f g h"),)),
        )
        if consolidated
        else (),
        annexes=(),
        recitals=() if consolidated else (Recital("1", "r s t"),),
    )


def test_windows_have_a_fixed_length_overlap_and_run_across_articles() -> None:
    chunks = fixed_chunks([_document("consolidated")], AS_OF, words=4, overlap=1)
    assert [c.text for c in chunks] == ["(1) a b c", "c d (1) e", "e f g h"]
    assert chunks[1].covered == ("Art. 1(1)", "Art. 2(1)")
    assert [c.context for c in chunks] == ["AI Act"] * 3  # no article titles
    assert len({c.id for c in chunks}) == 3


def test_recitals_are_windowed_too() -> None:
    chunks = fixed_chunks([_document("official-journal")], AS_OF, words=2, overlap=0)
    assert [(c.text, c.covered) for c in chunks] == [
        ("r s", ("Recital 1",)),
        ("t", ("Recital 1",)),
    ]


def test_a_window_covers_a_reference_if_it_holds_text_of_it() -> None:
    chunks = fixed_chunks([_document("consolidated")], AS_OF, words=4, overlap=1)
    second = GoldRef("ai-act", "Art. 2")
    assert [covers(c, second) for c in chunks] == [False, True, True]
    assert not covers(chunks[0], GoldRef("gdpr", "Art. 1"))


def test_the_median_length_of_the_structured_chunks() -> None:
    assert median_words([_document("consolidated")], AS_OF) == 5  # "(1) a b c d"
