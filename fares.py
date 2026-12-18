"""RailReserve's simulated fare policy. Schedule-specific components take precedence."""

from decimal import Decimal, ROUND_HALF_UP

# https://ncr.indianrailways.gov.in/ministry/our-department/preview/217
# Reservation and supplementary charge per reserved passenger, in rupees.
CHARGES = {"SL": (20, 30), "CC": (40, 45), "3A": (40, 45), "2A": (50, 45), "1A": (60, 75)}
SUPERFAST = {"Rajdhani", "Shatabdi", "Superfast"}


def rupees(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def price(offer, count, method=None):
    base = rupees(offer["base_fare"]) * count
    if offer.get("reservation") is not None:
        reservation, supplement, gst = (
            rupees(offer[key]) * count for key in ("reservation", "superfast", "gst")
        )
        convenience = rupees(offer["convenience"])
    else:
        code = offer["class_code"]
        reservation, supplement = CHARGES[code]
        reservation *= count
        supplement = supplement * count if offer["train_type"] in SUPERFAST else 0
        # https://www.pib.gov.in/PressReleasePage.aspx?PRID=1494265
        ac = code != "SL"
        gst = rupees((base + reservation + supplement) * Decimal("0.05")) if ac else 0
        # One fee per order, including GST. UPI has a separate rate.
        # https://sansad.in/getFile/loksabhaquestions/annex/1711/AU1059.pdf
        fee = (20 if ac else 10) if method == "UPI" else (30 if ac else 15)
        convenience = rupees(fee * Decimal("1.18"))
    parts = dict(
        base_fare=base, reservation=reservation, superfast=supplement, gst=gst, convenience=convenience
    )
    parts["total"] = sum(parts.values())
    return {key: str(rupees(value)) for key, value in parts.items()}
