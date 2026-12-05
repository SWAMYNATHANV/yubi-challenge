"""Batch valuation: order-preserving, isolated records, optional process pool."""
import os
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from .engine import input_hash, price_record
from . import __version__


def price_batch(records: list, workers: int = 1) -> list:
    """Results are returned in input order and are identical for any worker count."""
    ids = Counter(r.get("bond_id") for r in records
                  if isinstance(r, dict) and isinstance(r.get("bond_id"), str))
    duplicated = {k for k, v in ids.items() if v > 1}
    results, pending = [None] * len(records), []
    for i, record in enumerate(records):
        bond_id = record.get("bond_id") if isinstance(record, dict) else None
        if isinstance(bond_id, str) and bond_id in duplicated:
            # Reject every copy so the outcome does not depend on input order.
            results[i] = {"bond_id": bond_id, "engine_version": __version__,
                          "input_sha256": input_hash(record), "status": "ERROR",
                          "error": {"code": "DUPLICATE_BOND_ID", "field": "bond_id",
                                    "message": "bond_id appears more than once in the batch"}}
        else:
            pending.append(i)
    todo = [records[i] for i in pending]
    if workers == 0:
        workers = os.cpu_count() or 1
    if workers > 1 and len(todo) > 1:
        chunk = max(1, len(todo) // (workers * 8))
        with ProcessPoolExecutor(max_workers=workers) as pool:
            priced = pool.map(price_record, todo, chunksize=chunk)
            for i, result in zip(pending, priced):
                results[i] = result
    else:
        for i, record in zip(pending, todo):
            results[i] = price_record(record)
    return results
