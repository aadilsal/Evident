from .models import Payment, session
from .plugins import make_hook


def validate_payment(amount):
    return amount > 0


def charge_card(amount):
    return amount


refund_hook = make_hook()


class PaymentService:
    def process_payment(self, amount):
        validate_payment(amount)
        charge_card(round(amount, 2))
        payment = session.get(Payment, 1)
        refund_hook(payment)
        return payment
