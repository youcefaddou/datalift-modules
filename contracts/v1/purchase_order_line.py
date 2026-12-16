"""Purchase order line contract (ADR-013), from the documented IFS PurchaseOrderLineNopartSet."""

from decimal import Decimal

from pydantic import Field

from contracts.v1.base import CommonModel

SOURCE = "mocks/specs/ifs/SOURCE.md: PurchaseOrderHandling/PurchaseOrderLineNopartSet"


class PurchaseOrderLine(CommonModel):
    order_no: str = Field(alias="OrderNo", min_length=1, json_schema_extra={"source": SOURCE})
    line_no: str = Field(alias="LineNo", min_length=1, json_schema_extra={"source": SOURCE})
    release_no: str = Field(
        default="1", alias="ReleaseNo", min_length=1, json_schema_extra={"source": SOURCE}
    )
    description: str | None = Field(
        default=None, alias="Description", json_schema_extra={"source": SOURCE}
    )
    buy_qty_due: Decimal | None = Field(
        default=None, alias="BuyQtyDue", ge=0, json_schema_extra={"source": SOURCE}
    )
    buy_unit_price: Decimal | None = Field(
        default=None, alias="BuyUnitPrice", json_schema_extra={"source": SOURCE}
    )
    net_amt_curr: Decimal | None = Field(
        default=None,
        alias="NetAmtCurr",
        json_schema_extra={"source": f"{SOURCE}; docs/CONVENTIONS.md (Decimal)"},
    )
    gross_amt_curr: Decimal | None = Field(
        default=None,
        alias="GrossAmtCurr",
        json_schema_extra={"source": f"{SOURCE}; docs/CONVENTIONS.md (Decimal)"},
    )
    currency_code: str | None = Field(
        default=None, alias="CurrencyCode", json_schema_extra={"source": SOURCE}
    )
    purchase_order_datalift_id: str = Field(
        min_length=1,
        description="Order this line belongs to (link purchase_order.lines).",
        json_schema_extra={"source": "docs/decisions/ADR-005-ontologie-liens-actions.md"},
    )
