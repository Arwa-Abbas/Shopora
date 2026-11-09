import pytest

from backend.app.services.retrieval import reciprocal_rank_fusion, vector_literal
from backend.pipelines.indexing.product_embeddings import content_hash, product_text


def test_rank_fusion_rewards_overlap_and_stable_ties() -> None:
    results = reciprocal_rank_fusion(["A", "B", "C"], ["B", "D", "A"], 4)
    assert [item.parent_asin for item in results] == ["B", "A", "D", "C"]
    assert results[0].score > results[2].score


def test_vector_literal_rejects_wrong_dimension() -> None:
    with pytest.raises(ValueError):
        vector_literal([0.1] * 3)
    assert vector_literal([0.0] * 384).startswith("[0.00000000,")


def test_index_text_and_hash_are_deterministic() -> None:
    class ProductStub:
        title = "Walking shoes"
        store = "Example"
        categories = ["Footwear"]
        description = "Comfortable shoes"
        features = ["Breathable"]

    body = product_text(ProductStub())
    assert "Walking shoes" in body
    assert "Footwear" in body
    assert content_hash(body) == content_hash(body)
