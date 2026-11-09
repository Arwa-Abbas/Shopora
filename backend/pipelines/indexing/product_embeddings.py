"""Incremental, bounded-memory CPU embedding indexer.

Install the optional retrieval dependencies and apply the vector migration first.
"""

import argparse
import hashlib
from collections.abc import Sequence

from sqlalchemy import select, text

from backend.app.db.models import Product
from backend.app.db.session import SessionLocal
from backend.app.services.retrieval import MODEL_ID, MODEL_REVISION, MODEL_VERSION, vector_literal


def product_text(product: Product) -> str:
    parts = [product.title, product.store or "", " ".join(map(str, product.categories or []))]
    parts.extend([product.description or "", " ".join(map(str, product.features or []))])
    return "\n".join(part.strip() for part in parts if part.strip())[:4000]


def content_hash(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def embed_texts(model: object, values: Sequence[str]) -> list[list[float]]:
    vectors = model.encode(
        list(values), batch_size=32, normalize_embeddings=True, show_progress_bar=False
    )
    return [vector.tolist() for vector in vectors]


def index_products(limit: int, batch_size: int) -> int:
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_ID, revision=MODEL_REVISION, device="cpu")
    if model.get_sentence_embedding_dimension() != 384:
        raise ValueError("Embedding model dimension does not match the database")
    indexed = 0
    cursor = ""
    while indexed < limit:
        with SessionLocal() as db:
            products = db.scalars(
                select(Product)
                .where(Product.parent_asin > cursor)
                .order_by(Product.parent_asin)
                .limit(min(batch_size, limit - indexed))
            ).all()
            if not products:
                break
            cursor = products[-1].parent_asin
            pending = []
            for product in products:
                body = product_text(product)
                digest = content_hash(body)
                existing = db.execute(
                    text(
                        "SELECT content_hash, model_version FROM product_embeddings "
                        "WHERE parent_asin=:asin"
                    ),
                    {"asin": product.parent_asin},
                ).one_or_none()
                if existing is None or existing != (digest, MODEL_VERSION):
                    pending.append((product.parent_asin, body, digest))
            if pending:
                vectors = embed_texts(model, [body for _, body, _ in pending])
                for (asin, _, digest), vector in zip(pending, vectors, strict=True):
                    db.execute(
                        text("""INSERT INTO product_embeddings
                             (parent_asin, model_version, content_hash, embedding)
                             VALUES (:asin, :version, :digest, CAST(:embedding AS vector))
                             ON CONFLICT (parent_asin) DO UPDATE SET
                               model_version=EXCLUDED.model_version,
                               content_hash=EXCLUDED.content_hash,
                               embedding=EXCLUDED.embedding, updated_at=now()"""),
                        {
                            "asin": asin,
                            "version": MODEL_VERSION,
                            "digest": digest,
                            "embedding": vector_literal(vector),
                        },
                    )
                db.commit()
            indexed += len(products)
            print(f"Scanned {indexed} products; cursor {cursor}; updated {len(pending)}")
    return indexed


def main() -> None:
    parser = argparse.ArgumentParser(description="Index catalog embeddings on CPU")
    parser.add_argument("--limit", type=int, default=1000)
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()
    if args.limit < 1 or not 1 <= args.batch_size <= 128:
        parser.error("limit must be positive and batch-size must be between 1 and 128")
    print(f"Scanned {index_products(args.limit, args.batch_size)} products total")


if __name__ == "__main__":
    main()
