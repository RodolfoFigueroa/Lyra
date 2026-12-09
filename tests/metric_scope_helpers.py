"""Shared location-scoped metric schemas."""

import pandera.pandas as pa


def identity_schema() -> pa.DataFrameSchema:
    return pa.DataFrameSchema(
        {
            "location_id": pa.Column(
                str, description="Column", metadata={"unit": None}
            ),
            "row_key": pa.Column(str, description="Column", metadata={"unit": None}),
        },
        strict=True,
        unique=["location_id", "row_key"],
    )
