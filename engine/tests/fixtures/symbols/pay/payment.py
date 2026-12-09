def normal_function():
    return 1


class PaymentService:
    def refund(self):
        return 2


def create_handler():
    return normal_function


handler = create_handler()
handler()

logger = create_handler()

name = "dyn_" + "refund"
globals()[name] = normal_function
