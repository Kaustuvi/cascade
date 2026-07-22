"""Unit tests for cascade.core.parser.

Requirements: 1.1, 1.2, 1.4
"""
import pytest
from cascade.core.parser import parse_schema_change, schema_change_to_description
from cascade.models.schemas import ChangeType, SchemaChange


# ---------------------------------------------------------------------------
# parse_schema_change — happy paths
# ---------------------------------------------------------------------------

class TestParseSchemaChangeHappyPaths:
    def test_drop_column(self):
        sc = parse_schema_change("urn:test", "drop_column", "amount")
        assert sc.change_type == ChangeType.DROP_COLUMN
        assert sc.column_name == "amount"
        assert sc.dataset_urn == "urn:test"
        assert sc.new_type is None
        assert sc.new_name is None

    def test_change_type(self):
        sc = parse_schema_change("urn:test", "change_type", "price", new_type="INTEGER")
        assert sc.change_type == ChangeType.CHANGE_TYPE
        assert sc.new_type == "INTEGER"

    def test_rename(self):
        sc = parse_schema_change("urn:test", "rename", "sku", new_name="product_code")
        assert sc.change_type == ChangeType.RENAME
        assert sc.new_name == "product_code"

    def test_make_nullable(self):
        sc = parse_schema_change("urn:test", "make_nullable", "customer_id")
        assert sc.change_type == ChangeType.MAKE_NULLABLE

    def test_permission_change(self):
        sc = parse_schema_change("urn:test", "permission_change", "customer_id")
        assert sc.change_type == ChangeType.PERMISSION_CHANGE

    def test_returns_schema_change_instance(self):
        sc = parse_schema_change("urn:test", "drop_column", "col")
        assert isinstance(sc, SchemaChange)

    def test_change_type_case_insensitive(self):
        sc = parse_schema_change("urn:test", "DROP_COLUMN", "col")
        assert sc.change_type == ChangeType.DROP_COLUMN

    def test_whitespace_trimmed_from_urn(self):
        sc = parse_schema_change("  urn:test  ", "drop_column", "col")
        assert sc.dataset_urn == "urn:test"

    def test_whitespace_trimmed_from_column(self):
        sc = parse_schema_change("urn:test", "drop_column", "  col  ")
        assert sc.column_name == "col"


# ---------------------------------------------------------------------------
# parse_schema_change — validation errors
# ---------------------------------------------------------------------------

class TestParseSchemaChangeValidation:
    def test_empty_dataset_urn_raises(self):
        with pytest.raises(ValueError, match="dataset_urn"):
            parse_schema_change("", "drop_column", "col")

    def test_whitespace_only_dataset_urn_raises(self):
        with pytest.raises(ValueError, match="dataset_urn"):
            parse_schema_change("   ", "drop_column", "col")

    def test_empty_column_name_raises(self):
        with pytest.raises(ValueError, match="column_name"):
            parse_schema_change("urn:test", "drop_column", "")

    def test_whitespace_only_column_name_raises(self):
        with pytest.raises(ValueError, match="column_name"):
            parse_schema_change("urn:test", "drop_column", "   ")

    def test_change_type_without_new_type_raises(self):
        with pytest.raises(ValueError, match="new_type"):
            parse_schema_change("urn:test", "change_type", "col")

    def test_rename_without_new_name_raises(self):
        with pytest.raises(ValueError, match="new_name"):
            parse_schema_change("urn:test", "rename", "col")

    def test_unknown_change_type_raises(self):
        with pytest.raises(ValueError, match="Invalid change_type"):
            parse_schema_change("urn:test", "bad_type", "col")


# ---------------------------------------------------------------------------
# schema_change_to_description — all change types
# ---------------------------------------------------------------------------

class TestSchemaChangeToDescription:
    def test_drop_column(self):
        sc = parse_schema_change(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.order_items,PROD)",
            "drop_column",
            "unit_price",
        )
        desc = schema_change_to_description(sc)
        assert "Drop column" in desc
        assert "unit_price" in desc
        assert "snowflake.ecommerce.order_items" in desc

    def test_change_type(self):
        sc = parse_schema_change(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.orders,PROD)",
            "change_type",
            "total_amount",
            new_type="INTEGER",
        )
        desc = schema_change_to_description(sc)
        assert "Change column" in desc
        assert "total_amount" in desc
        assert "INTEGER" in desc
        assert "snowflake.ecommerce.orders" in desc

    def test_rename(self):
        sc = parse_schema_change(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.products,PROD)",
            "rename",
            "product_sku",
            new_name="product_code",
        )
        desc = schema_change_to_description(sc)
        assert "Rename column" in desc
        assert "product_sku" in desc
        assert "product_code" in desc
        assert "snowflake.ecommerce.products" in desc

    def test_make_nullable(self):
        sc = parse_schema_change(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.customers,PROD)",
            "make_nullable",
            "customer_id",
        )
        desc = schema_change_to_description(sc)
        assert "nullable" in desc.lower()
        assert "customer_id" in desc

    def test_permission_change(self):
        sc = parse_schema_change(
            "urn:li:dataset:(urn:li:dataPlatform:snowflake,ecommerce.customers,PROD)",
            "permission_change",
            "customer_id",
        )
        desc = schema_change_to_description(sc)
        assert "permissions" in desc.lower()
        assert "customer_id" in desc

    def test_simple_urn_fallback(self):
        sc = parse_schema_change("urn:test", "drop_column", "amount")
        desc = schema_change_to_description(sc)
        assert "amount" in desc
        assert "urn:test" in desc

    def test_description_contains_column_name(self):
        """Key fields must survive into the description for partial reconstruction."""
        sc = parse_schema_change("urn:test", "drop_column", "my_col")
        desc = schema_change_to_description(sc)
        assert "my_col" in desc

    def test_description_is_string(self):
        sc = parse_schema_change("urn:test", "drop_column", "col")
        assert isinstance(schema_change_to_description(sc), str)
