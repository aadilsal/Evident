from .fees import legacy_fee


def bill(amount):
    return amount + legacy_fee(amount)
