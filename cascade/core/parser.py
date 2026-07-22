"""Schema change parser for Cascade.

Converts raw tool inputs into validated SchemaChange objects and formats
them back into human-readable descriptions.

Requirements: 1.1, 1.2, 1.4, 8.4
"""

from __future__ import annotations

from cascade.models.schemas import ChangeType, SchemaChange


def parse_schema_change(
    dataset_urn: str,
    change_type: str,
    column_name: str,
    new_type: str | None = None,
    new_name: str | None = None,
) -> SchemaChange:
    """Parse raw tool inputs into a validated :class:`SchemaChange` object.

    Args:
        dataset_urn:  DataHub URN of the source dataset being changed.
        change_type:  String matching a :class:`ChangeType` enum value
                      (e.g. ``"drop_column"``, ``"change_type"``).
        column_name:  Name of the column being changed.
        new_type:     Required when *change_type* is ``"change_type"``.
        new_name:     Required when *change_type* is ``"rename"``.

    Returns:
        A fully validated :class:`SchemaChange` object.

    Raises:
        ValueError: If *dataset_urn* or *column_name* is empty.
        ValueError: If *change_type* is ``"change_type"`` and *new_type* is ``None``.
        ValueError: If *change_type* is ``"rename"`` and *new_name* is ``None``.
        ValueError: If *change_type* is not a recognised :class:`ChangeType` value.

    Requirements: 1.1, 1.2
    """
    # Validate required string fields.
    if not dataset_urn or not dataset_urn.strip():
        raise ValueError("dataset_urn must not be empty.")
    if not column_name or not column_name.strip():
        raise ValueError("column_name must not be empty.")

    # Normalise and validate change_type.
    try:
        parsed_change_type = ChangeType(change_type.lower().strip())
    except ValueError:
        valid = ", ".join(ct.value for ct in ChangeType)
        raise ValueError(
            f"Invalid change_type '{change_type}'. Must be one of: {valid}."
        )

    # Validate that conditional fields are present.
    if parsed_change_type == ChangeType.CHANGE_TYPE and new_type is None:
        raise ValueError(
            "new_type is required when change_type is 'change_type'."
        )
    if parsed_change_type == ChangeType.RENAME and new_name is None:
        raise ValueError(
            "new_name is required when change_type is 'rename'."
        )

    return SchemaChange(
        dataset_urn=dataset_urn.strip(),
        change_type=parsed_change_type,
        column_name=column_name.strip(),
        new_type=new_type,
        new_name=new_name,
    )


def _extract_dataset_name(dataset_urn: str) -> str:
    """Return a short, readable dataset name from a DataHub URN.

    For URNs like ``urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.order_items,PROD)``
    this returns ``"snowflake.ecommerce.order_items"``.  For simpler URNs or
    arbitrary strings the original value is returned unchanged so the
    description is still useful.
    """
    # Handle the standard DataHub dataset URN format.
    if dataset_urn.startswith("urn:li:dataset:("):
        inner = dataset_urn[len("urn:li:dataset:("):]
        inner = inner.rstrip(")")
        parts = inner.split(",")
        if len(parts) >= 2:
            platform_urn = parts[0].strip()
            dataset_path = parts[1].strip()
            # Extract platform name from "urn:li:dataPlatform:<name>"
            if "dataPlatform:" in platform_urn:
                platform_name = platform_urn.split("dataPlatform:")[-1]
                return f"{platform_name}.{dataset_path}"
            return dataset_path

    # Fallback: use the raw URN (still informative).
    return dataset_urn


def schema_change_to_description(change: SchemaChange) -> str:
    """Format a :class:`SchemaChange` into a human-readable sentence.

    Examples:

    * DROP_COLUMN  → ``"Drop column 'unit_price' from dataset 'snowflake.ecommerce.order_items'"``
    * CHANGE_TYPE  → ``"Change column 'total_amount' type to 'INTEGER' in dataset '...'"``
    * RENAME       → ``"Rename column 'product_sku' to 'product_code' in dataset '...'"``
    * MAKE_NULLABLE → ``"Make column 'customer_id' nullable in dataset '...'"``
    * PERMISSION_CHANGE → ``"Change permissions on column 'customer_id' in dataset '...'"``

    Requirements: 1.4
    """
    dataset_name = _extract_dataset_name(change.dataset_urn)
    col = change.column_name

    match change.change_type:
        case ChangeType.DROP_COLUMN:
            return f"Drop column '{col}' from dataset '{dataset_name}'"

        case ChangeType.CHANGE_TYPE:
            new_type = change.new_type or "unknown"
            return (
                f"Change column '{col}' type to '{new_type}'"
                f" in dataset '{dataset_name}'"
            )

        case ChangeType.RENAME:
            new_name = change.new_name or "unknown"
            return (
                f"Rename column '{col}' to '{new_name}'"
                f" in dataset '{dataset_name}'"
            )

        case ChangeType.MAKE_NULLABLE:
            return f"Make column '{col}' nullable in dataset '{dataset_name}'"

        case ChangeType.PERMISSION_CHANGE:
            return (
                f"Change permissions on column '{col}'"
                f" in dataset '{dataset_name}'"
            )

        case _:
            # Defensive branch — should never be reached because ChangeType is
            # exhaustive, but keeps mypy and runtime both happy.
            return (
                f"Apply '{change.change_type.value}' to column '{col}'"
                f" in dataset '{dataset_name}'"
            )
