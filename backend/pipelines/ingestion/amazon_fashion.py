"""Bounded-memory Amazon Fashion JSONL ingestion; run explicitly, never on API startup."""

import argparse
import hashlib
import json
import re
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from backend.app.db.models import IngestionCheckpoint, Product, ProductImage, Review
from backend.app.db.session import SessionLocal

DATASET_DIR = Path("dataset")
FILES = {"metadata": "meta_Amazon_Fashion.jsonl", "reviews": "Amazon_Fashion.jsonl"}
PRICE_PATTERN = re.compile(r"^\s*\$?\s*([\d,]+(?:\.\d{1,2})?)\s*$")


def _text(value: object) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


def _price(value: object) -> Decimal | None:
    if isinstance(value, int | float) and not isinstance(value, bool):
        raw = str(value)
    elif isinstance(value, str):
        match = PRICE_PATTERN.fullmatch(value)
        raw = match.group(1).replace(",", "") if match else ""
    else:
        return None
    try:
        amount = Decimal(raw)
        return amount.quantize(Decimal("0.01")) if 0 <= amount < 10**10 else None
    except InvalidOperation:
        return None


def parse_product(raw: dict) -> tuple[dict, list[dict]]:
    asin = _text(raw.get("parent_asin"))
    title = _text(raw.get("title"))
    if not asin or len(asin) > 20 or not title:
        raise ValueError("product needs parent_asin and title")
    descriptions = raw.get("description")
    description = (
        "\n".join(str(item) for item in descriptions if item)
        if isinstance(descriptions, list)
        else _text(descriptions)
    )
    product = {
        "parent_asin": asin,
        "title": title,
        "main_category": (_text(raw.get("main_category")) or "")[:200] or None,
        "store": (_text(raw.get("store")) or "")[:300] or None,
        "description": description,
        "features": raw.get("features") if isinstance(raw.get("features"), list) else [],
        "categories": raw.get("categories") if isinstance(raw.get("categories"), list) else [],
        "details": raw.get("details") if isinstance(raw.get("details"), dict) else {},
        "historical_price": _price(raw.get("price")),
        "average_rating": raw.get("average_rating")
        if isinstance(raw.get("average_rating"), int | float) and 0 <= raw["average_rating"] <= 5
        else None,
        "rating_number": raw.get("rating_number")
        if isinstance(raw.get("rating_number"), int) and raw["rating_number"] >= 0
        else None,
        "source": "amazon_fashion_2023",
    }
    images = []
    for position, image in enumerate(raw.get("images") or []):
        if not isinstance(image, dict):
            continue
        images.append(
            {
                "parent_asin": asin,
                "position": position,
                "variant": (_text(image.get("variant")) or "")[:40] or None,
                "thumb_url": _text(image.get("thumb")),
                "large_url": _text(image.get("large")),
                "hi_res_url": _text(image.get("hi_res")),
            }
        )
    return product, images


def parse_review(raw: dict) -> dict:
    asin = _text(raw.get("parent_asin"))
    rating = raw.get("rating")
    if (
        not asin
        or len(asin) > 20
        or isinstance(rating, bool)
        or not isinstance(rating, int | float)
        or not 1 <= rating <= 5
    ):
        raise ValueError("review needs parent_asin and a rating from 1 to 5")
    timestamp = raw.get("timestamp")
    reviewed_at = None
    if isinstance(timestamp, int | float) and not isinstance(timestamp, bool):
        try:
            reviewed_at = datetime.fromtimestamp(timestamp / 1000, tz=UTC)
        except (OverflowError, OSError, ValueError):
            pass
    user_id = _text(raw.get("user_id"))
    title = _text(raw.get("title"))
    body = _text(raw.get("text"))
    identity = json.dumps(
        [asin, raw.get("asin"), user_id, timestamp, title, body],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return {
        "id": hashlib.sha256(identity.encode("utf-8")).hexdigest(),
        "parent_asin": asin,
        "asin": (_text(raw.get("asin")) or "")[:20] or None,
        "source_user_id": (user_id or "")[:50] or None,
        "rating": rating,
        "title": title,
        "body": body,
        "review_timestamp": reviewed_at,
        "helpful_vote": max(0, raw.get("helpful_vote", 0))
        if isinstance(raw.get("helpful_vote", 0), int)
        else 0,
        "verified_purchase": raw.get("verified_purchase")
        if isinstance(raw.get("verified_purchase"), bool)
        else None,
        "images": raw.get("images") if isinstance(raw.get("images"), list) else [],
    }


def _batch_records(stage: str, lines: list[bytes], stats: dict) -> tuple[dict, dict]:
    products: dict[str, dict] = {}
    images: dict[str, list[dict]] = {}
    reviews: dict[str, dict] = {}
    for line in lines:
        stats["lines"] += 1
        try:
            raw = json.loads(line)
            if not isinstance(raw, dict):
                raise ValueError("JSON object expected")
            if stage == "metadata":
                product, product_images = parse_product(raw)
                products[product["parent_asin"]] = product
                images[product["parent_asin"]] = product_images
                stats["missing_price"] += product["historical_price"] is None
                stats["missing_images"] += not product_images
            else:
                review = parse_review(raw)
                reviews[review["id"]] = review
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError):
            stats["invalid"] += 1
    return (products, images) if stage == "metadata" else (reviews, {})


def _write_batch(session, stage: str, lines: list[bytes], stats: dict) -> None:
    rows, images = _batch_records(stage, lines, stats)
    if stage == "metadata":
        if not rows:
            return
        statement = insert(Product).values(list(rows.values()))
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[Product.parent_asin],
                set_={
                    key: getattr(statement.excluded, key)
                    for key in rows[next(iter(rows))]
                    if key != "parent_asin"
                }
                | {"updated_at": datetime.now(UTC)},
            )
        )
        session.execute(delete(ProductImage).where(ProductImage.parent_asin.in_(rows)))
        image_rows = [image for group in images.values() for image in group]
        if image_rows:
            session.execute(insert(ProductImage).values(image_rows))
        stats["upserted"] += len(rows)
        stats["images"] += len(image_rows)
        return
    if not rows:
        return
    available = set(
        session.scalars(
            select(Product.parent_asin).where(
                Product.parent_asin.in_({r["parent_asin"] for r in rows.values()})
            )
        )
    )
    found = [row for row in rows.values() if row["parent_asin"] in available]
    missing = [row for row in rows.values() if row["parent_asin"] not in available]
    stats["orphaned"] += len(missing)
    for row in missing:
        if (
            len(stats["orphan_examples"]) < 10
            and row["parent_asin"] not in stats["orphan_examples"]
        ):
            stats["orphan_examples"].append(row["parent_asin"])
    if found:
        statement = insert(Review).values(found)
        session.execute(
            statement.on_conflict_do_update(
                index_elements=[Review.id],
                set_={key: getattr(statement.excluded, key) for key in found[0] if key != "id"},
            )
        )
    stats["upserted"] += len(found)


def ingest(
    stage: str, path: Path, batch_size: int = 500, limit: int | None = None, restart: bool = False
) -> dict:
    """Commit each batch and its byte-offset checkpoint in the same transaction."""
    if stage not in FILES:
        raise ValueError(f"unknown stage: {stage}")
    if batch_size < 1 or limit is not None and limit < 1:
        raise ValueError("batch size and limit must be positive")
    path = path.resolve(strict=True)
    info = path.stat()
    with SessionLocal() as session:
        checkpoint = session.get(IngestionCheckpoint, stage)
        if (
            checkpoint
            and not restart
            and (checkpoint.source_path, checkpoint.source_size, checkpoint.source_mtime_ns)
            != (str(path), info.st_size, info.st_mtime_ns)
        ):
            raise ValueError(
                f"{stage} source changed; use --restart-stage after reviewing the new file"
            )
        if stage == "reviews":
            metadata = session.get(IngestionCheckpoint, "metadata")
            if metadata is None or metadata.next_offset < metadata.source_size:
                raise ValueError("complete metadata ingestion before reviews")
        offset = 0 if restart or checkpoint is None else checkpoint.next_offset
        line_number = 0 if restart or checkpoint is None else checkpoint.line_number
        stats = (
            {
                "lines": 0,
                "invalid": 0,
                "upserted": 0,
                "images": 0,
                "missing_price": 0,
                "missing_images": 0,
                "orphaned": 0,
                "orphan_examples": [],
            }
            if restart or checkpoint is None
            else dict(checkpoint.stats)
        )
    processed = 0
    with path.open("rb") as stream:
        stream.seek(offset)
        while limit is None or processed < limit:
            lines = []
            while len(lines) < batch_size and (limit is None or processed + len(lines) < limit):
                line = stream.readline()
                if not line:
                    break
                lines.append(line)
            if not lines:
                break
            next_offset = stream.tell()
            with SessionLocal.begin() as session:
                _write_batch(session, stage, lines, stats)
                values = {
                    "stage": stage,
                    "source_path": str(path),
                    "source_size": info.st_size,
                    "source_mtime_ns": info.st_mtime_ns,
                    "next_offset": next_offset,
                    "line_number": line_number + len(lines),
                    "stats": stats.copy(),
                    "updated_at": datetime.now(UTC),
                }
                statement = insert(IngestionCheckpoint).values(values)
                session.execute(
                    statement.on_conflict_do_update(
                        index_elements=[IngestionCheckpoint.stage],
                        set_={
                            key: getattr(statement.excluded, key)
                            for key in values
                            if key != "stage"
                        },
                    )
                )
            line_number += len(lines)
            processed += len(lines)
            offset = next_offset
            print(
                f"{stage}: {line_number:,} lines, {stats['upserted']:,} upserted, "
                f"{stats['invalid']:,} invalid, {stats['orphaned']:,} orphaned",
                flush=True,
            )
    return {
        "stage": stage,
        "source": str(path),
        "next_offset": offset,
        "source_size": info.st_size,
        "complete": offset == info.st_size,
        **stats,
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Import Amazon Fashion JSONL into local PostgreSQL"
    )
    parser.add_argument("--stage", choices=["metadata", "reviews", "all"], default="all")
    parser.add_argument("--dataset-dir", type=Path, default=DATASET_DIR)
    parser.add_argument("--batch-size", type=int, default=500)
    parser.add_argument("--limit", type=int, help="Maximum lines per stage in this invocation")
    parser.add_argument(
        "--restart-stage",
        action="store_true",
        help="Re-read chosen stage(s) from byte zero with idempotent upserts",
    )
    parser.add_argument("--report", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    stages = list(FILES) if args.stage == "all" else [args.stage]
    results = [
        ingest(
            stage, args.dataset_dir / FILES[stage], args.batch_size, args.limit, args.restart_stage
        )
        for stage in stages
    ]
    report = json.dumps(results, indent=2)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(report + "\n", encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
