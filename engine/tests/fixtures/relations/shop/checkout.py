from .payment import PaymentService, process_refund


def checkout(amount):
    service = PaymentService()
    service.process_payment(amount, "card")
    return process_refund(amount)
