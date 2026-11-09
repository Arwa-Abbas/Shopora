"""Evaluate retrieval modes against explicit catalog relevance judgments."""

import argparse
import json
from pathlib import Path

from backend.app.db.session import SessionLocal
from backend.app.services.retrieval import MODEL_ID, MODEL_REVISION, retrieve


def precision_at_k(returned: list[str], relevant: set[str], k: int) -> float:
    return len(set(returned[:k]) & relevant) / k


def recall_at_k(returned: list[str], relevant: set[str], k: int) -> float:
    return len(set(returned[:k]) & relevant) / len(relevant) if relevant else 0.0


def evaluate(judgments: list[dict], k: int) -> dict:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device="cpu")

    def embed(query: str) -> list[float]:
        return model.encode(query, normalize_embeddings=True).tolist()

    rows = []
    with SessionLocal() as db:
        for judgment in judgments:
            query = judgment["query"]
            relevant = set(judgment["relevant_asins"])
            if not query or not relevant:
                raise ValueError("Each judgment needs a query and relevant_asins")
            metrics = {"query": query, "relevant_count": len(relevant)}
            for mode in ("lexical", "vector", "hybrid"):
                result = retrieve(db, query, mode, k, embed)
                asins = [item.parent_asin for item in result]
                metrics[mode] = {
                    "precision_at_k": precision_at_k(asins, relevant, k),
                    "recall_at_k": recall_at_k(asins, relevant, k),
                    "returned_asins": asins,
                }
            rows.append(metrics)
    return {
        "k": k,
        "queries": rows,
        "mean": {
            mode: {
                metric: sum(row[mode][metric] for row in rows) / len(rows)
                for metric in ("precision_at_k", "recall_at_k")
            }
            for mode in ("lexical", "vector", "hybrid")
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("judgments", type=Path, help="JSON array of query/relevant_asins pairs")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.k < 1 or args.k > 100:
        parser.error("k must be between 1 and 100")
    judgments = json.loads(args.judgments.read_text(encoding="utf-8"))
    if not isinstance(judgments, list) or not judgments:
        parser.error("judgments must be a non-empty JSON array")
    report = evaluate(judgments, args.k)
    payload = json.dumps(report, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(payload + "\n", encoding="utf-8")
    print(payload)


if __name__ == "__main__":
    main()
