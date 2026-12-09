from .payment import PaymentService
from .plugins import legacy_fee


def checkout(amount):
    service = PaymentService()
    service.process_payment(amount)
    return legacy_fee(amount)
