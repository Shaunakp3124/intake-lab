"""Sample the smoke fixtures before any rendering or labelling takes place."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from hashlib import sha256
from random import Random
from typing import Literal

DATASET = "smoke-v1"
DEFAULT_SEED = 20261205
CURRENCY = "USD"
BANK_CURRENCY_POLICY = "statement-header-currency"


def document_seed(seed: int, group: str) -> int:
    return int.from_bytes(sha256(f"{DATASET}:{seed}:{group}".encode()).digest()[:8], "big")


def money(cents: int) -> str:
    return f"{Decimal(cents).scaleb(-2):.2f}"


def last4(rng: Random) -> str:
    return f"{rng.randrange(10_000):04d}"


@dataclass(frozen=True)
class Item:
    description: str
    quantity: int
    unit_price: int

    @property
    def amount(self) -> int:
        return self.quantity * self.unit_price


@dataclass(frozen=True)
class Adjustment:
    key: Literal["tax", "tip", "discount"]
    description: str
    amount: int  # Printed magnitude in cents.

    @property
    def signed_amount(self) -> int:
        return -self.amount if self.key == "discount" else self.amount


@dataclass(frozen=True)
class Sale:
    merchant: str
    date: date
    reference: str
    kind: Literal["receipt", "invoice"] = "receipt"
    items: tuple[Item, ...] = ()
    adjustments: tuple[Adjustment, ...] = ()
    base: int = 0  # Pre-adjustment amount for a non-itemized sale.
    method: Literal["cash", "card", "transfer"] | None = None
    card: str | None = None
    customer: str | None = None
    tendered: int | None = None
    terms_days: int | None = None
    amount_paid: int | None = None  # Only where explicitly printed.
    ambiguous_date: bool = False
    mask_total: bool = False

    @property
    def subtotal(self) -> int:
        return sum(item.amount for item in self.items) if self.items else self.base

    @property
    def total(self) -> int:
        return self.subtotal + sum(adjustment.signed_amount for adjustment in self.adjustments)

    @property
    def date_text(self) -> str:
        return self.date.strftime("%m/%d/%Y") if self.ambiguous_date else self.date.isoformat()

    @property
    def terms(self) -> str | None:
        return None if self.terms_days is None else f"Net {self.terms_days}"

    @property
    def due_date(self) -> date | None:
        return None if self.terms_days is None else self.date + timedelta(days=self.terms_days)

    @property
    def change(self) -> int | None:
        return None if self.tendered is None else self.tendered - self.total

    @property
    def amount_due(self) -> int | None:
        if self.amount_paid is not None and self.amount_paid < self.total:
            return self.total - self.amount_paid
        return None

    @property
    def state(self) -> Literal["paid", "partially_paid"]:
        return "partially_paid" if self.amount_due is not None else "paid"


@dataclass(frozen=True)
class BankRow:
    key: str
    date: date
    description: str
    amount: int
    balance: int
    reference: str
    card: str | None = None
    payment_of: str | None = None  # Source fixture identity from the sampled pairing.


@dataclass(frozen=True)
class Statement:
    bank: str
    owner: str
    account: str
    start: date
    end: date
    opening: int
    rows: tuple[BankRow, ...]
    page_break: int


@dataclass(frozen=True)
class SmokeFacts:
    sales: dict[str, Sale]
    statement: Statement
    letter_issuer: str
    letter_date: date
    rotation: float


def items(rng: Random, descriptions: tuple[str, ...], price_range: range) -> tuple[Item, ...]:
    return tuple(Item(name, rng.randint(1, 3), rng.choice(price_range)) for name in descriptions)


def statement_facts(seed: int, receipt: Sale, invoice: Sale) -> Statement:
    rng = Random(document_seed(seed, "bank-statement"))
    owner = invoice.customer
    assert owner is not None and owner == receipt.customer
    start = date(invoice.date.year, invoice.date.month, 1)
    end = start.replace(day=28)
    opening = rng.randrange(155_000, 225_000)
    balance = opening
    rows = []
    count = rng.randint(8, 12)
    other_transactions = (
        (1, "Incoming payment from Umberquill Cooperative"),
        (-1, "Bramblefern Studio supplies"),
        (-1, "Monthly account maintenance"),
        (1, "Incoming payment from Dapplefen Guild"),
        (-1, "Caldermoss Workshop supplies"),
        (-1, "Nightjarfold Studio postage"),
        (1, "Incoming payment from Inklefen Guild"),
        (-1, "Morrowquartz Guild supplies"),
        (-1, "Cairnfrond Studio supplies"),
    )
    receipt_posted = receipt.date + timedelta(days=1)
    postings = [
        (
            receipt_posted,
            "receipt-payment",
            receipt.merchant,
            -receipt.total,
            receipt.reference,
            receipt.card,
            "receipt-tip",
        ),
        (
            receipt_posted,
            "same-amount-decoy",
            "Briarvetch Locker rental",
            -receipt.total,
            f"LK-{rng.randrange(1000, 10_000)}",
            receipt.card,
            None,
        ),
        (
            invoice.date + timedelta(days=5),
            "invoice-payment",
            invoice.merchant,
            -invoice.total,
            invoice.reference,
            None,
            "invoice-discount",
        ),
    ]
    filler_days = [day for day in range(2, 28) if day not in {row[0].day for row in postings}]
    for index, day in enumerate(rng.sample(filler_days, count - len(postings)), 1):
        sign, description = other_transactions[index - 1]
        postings.append(
            (
                start.replace(day=day),
                f"other-{index:02}",
                description,
                sign * rng.randrange(450, 16_000),
                f"BK-{index:02}",
                None,
                None,
            )
        )
    for posted, key, description, amount, reference, card, payment_of in sorted(postings):
        balance += amount
        rows.append(BankRow(key, posted, description, amount, balance, reference, card, payment_of))
    return Statement(
        bank=rng.choice(("Vesperfen Bank", "Sablequill Bank")),
        owner=owner,
        account=last4(rng),
        start=start,
        end=end,
        opening=opening,
        rows=tuple(rows),
        page_break=(count + 1) // 2,
    )


def sample_smoke(seed: int) -> SmokeFacts:
    sales = {}

    rng = Random(document_seed(seed, "receipt-itemized"))
    lines = items(rng, ("Ink refill", "Pocket sketchbook", "Paper tabs"), range(250, 1900))
    tax = (sum(item.amount for item in lines) * rng.choice((5, 7, 8)) + 50) // 100
    sales["receipt-itemized"] = Sale(
        rng.choice(("Bristlefen Stationery", "Mossquill Paper Goods")),
        date(2026, rng.randint(2, 11), rng.randint(1, 24)),
        f"ST-{last4(rng)}",
        items=lines,
        adjustments=(Adjustment("tax", "Sales tax", tax),),
    )

    rng = Random(document_seed(seed, "invoice-discount"))
    owner = rng.choice(("Asterquill Studio", "Thimblefern Studio"))
    month = rng.randint(2, 11)
    lines = items(rng, ("Gallery panel layout", "Proof set", "Mounting strips"), range(900, 6800))
    discount = (sum(item.amount for item in lines) * rng.choice((5, 10, 15)) + 50) // 100
    sales["invoice-discount"] = Sale(
        rng.choice(("Loomvetch Printworks", "Cinderquill Printworks")),
        date(2026, month, rng.randint(3, 9)),
        f"IV-{last4(rng)}",
        kind="invoice",
        items=lines,
        adjustments=(Adjustment("discount", "Volume discount", discount),),
        customer=owner,
        terms_days=rng.choice((15, 30, 45)),
        method="transfer",
        amount_paid=sum(item.amount for item in lines) - discount,
    )

    rng = Random(document_seed(seed, "receipt-tip"))
    base = rng.randrange(2100, 5700)
    tip = (base * rng.choice((15, 18, 20)) + 50) // 100
    sales["receipt-tip"] = Sale(
        rng.choice(("Juniperloom Kitchen", "Coppicespun Bistro")),
        date(2026, month, rng.randint(8, 17)),
        f"POS-{last4(rng)}",
        base=base,
        adjustments=(Adjustment("tip", "Tip", tip),),
        method="card",
        card=last4(rng),
        customer=owner,
    )

    rng = Random(document_seed(seed, "receipt-cash"))
    total = rng.randrange(450, 1900)
    sales["receipt-cash"] = Sale(
        rng.choice(("Fernkettle Bakery", "Wrenflax Bread Shop")),
        date(2026, rng.randint(2, 11), rng.randint(1, 24)),
        f"CS-{last4(rng)}",
        base=total,
        method="cash",
        tendered=rng.choice((2000, 2500, 3000)),
    )

    rng = Random(document_seed(seed, "receipt-photo"))
    sales["receipt-photo"] = Sale(
        rng.choice(("Quillberry Tea Stall", "Marshspindle Tea Stall")),
        date(2026, rng.randint(2, 11), rng.randint(1, 24)),
        f"TE-{last4(rng)}",
        base=rng.randrange(750, 2200),
        mask_total=True,
    )
    rotation = rng.choice((-5.5, -4.5, 4.5, 5.5))

    rng = Random(document_seed(seed, "invoice-partial"))
    numeric_month, numeric_day = rng.sample(range(2, 12), 2)
    lines = items(rng, ("Display stand rental", "Fabric backdrop hire"), range(1800, 5900))
    sales["invoice-partial"] = Sale(
        rng.choice(("Kestrelmoss Displays", "Wickspindle Displays")),
        date(2026, numeric_month, numeric_day),
        f"IV-{last4(rng)}",
        kind="invoice",
        items=lines,
        customer=rng.choice(("Thornwick Workshop", "Maplequill Workshop")),
        amount_paid=rng.randrange(1500, 3000),
        ambiguous_date=True,
    )

    rng = Random(document_seed(seed, "email-receipt"))
    sales["email-receipt"] = Sale(
        rng.choice(("Pebbleskein Market", "Tansyglass Market")),
        date(2026, rng.randint(2, 11), rng.randint(1, 24)),
        f"WEB-{last4(rng)}",
        base=rng.randrange(950, 4900),
    )
    rng = Random(document_seed(seed, "marketing-letter"))
    return SmokeFacts(
        sales=sales,
        statement=statement_facts(seed, sales["receipt-tip"], sales["invoice-discount"]),
        letter_issuer=rng.choice(("Violetspindle Garden Club", "Wrenmoss Garden Club")),
        letter_date=date(2026, rng.randint(2, 11), rng.randint(1, 24)),
        rotation=rotation,
    )
