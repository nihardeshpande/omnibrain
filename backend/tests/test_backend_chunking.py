from omnibrain.retrieval.chunking import chunk_pages, chunk_text, point_id


def test_chunk_text_matches_legacy_windowing():
    chunks = chunk_text("x" * 1200, chunk_size=500, overlap=50)
    assert [len(chunk) for chunk in chunks] == [500, 500, 300]


def test_chunk_pages_preserves_pages_and_skips_blank_pages():
    chunks = chunk_pages("sec-filing", [(1, "a" * 600), (2, "   "), (3, "hello")])
    assert [(chunk.page, chunk.chunk_index) for chunk in chunks] == [
        (1, 0),
        (1, 1),
        (3, 0),
    ]
    assert all(chunk.document == "sec-filing" for chunk in chunks)


def test_point_ids_are_deterministic():
    first = chunk_pages("sec-filing", [(1, "same text")])[0]
    second = chunk_pages("sec-filing", [(1, "same text")])[0]
    assert point_id(first) == point_id(second)
    assert point_id(first) != point_id(chunk_pages("other", [(1, "same text")])[0])
