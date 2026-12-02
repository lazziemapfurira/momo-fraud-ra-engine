import pandas as pd
import pytest

from momo_fraud.ingest.load_paysim import (
    COLUMN_MAP,
    TARGET_COLUMNS,
    normalise_chunk,
    stratified_sample,
)


def _raw(n: int, fraud_every: int = 10) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "step": [1] * n,
            "type": ["TRANSFER"] * n,
            "amount": [100.0] * n,
            "nameOrig": [f"C{i}" for i in range(n)],
            "oldbalanceOrg": [100.0] * n,
            "newbalanceOrig": [0.0] * n,
            "nameDest": [f"M{i}" for i in range(n)],
            "oldbalanceDest": [0.0] * n,
            "newbalanceDest": [100.0] * n,
            "isFraud": [1 if i % fraud_every == 0 else 0 for i in range(n)],
            "isFlaggedFraud": [0] * n,
        }
    )


def test_normalise_renames_and_adds_ids():
    out = normalise_chunk(_raw(5), start_id=101)
    assert list(out.columns) == TARGET_COLUMNS
    assert out["txn_id"].tolist() == [101, 102, 103, 104, 105]


def test_normalise_rejects_missing_columns():
    with pytest.raises(ValueError, match="missing"):
        normalise_chunk(_raw(3).drop(columns=["isFraud"]), start_id=1)


def test_stratified_sample_keeps_both_classes():
    df = normalise_chunk(_raw(1000), start_id=1)
    sample = stratified_sample(df, frac=0.1, seed=42)
    assert len(sample) == 100
    assert sample["is_fraud"].sum() == 10  # 10% fraud preserved
    assert sample["txn_id"].is_monotonic_increasing


def test_full_fraction_returns_everything():
    df = normalise_chunk(_raw(20), start_id=1)
    assert stratified_sample(df, frac=1.0, seed=1).equals(df)


def test_column_map_covers_paysim_schema():
    assert len(COLUMN_MAP) == 11
