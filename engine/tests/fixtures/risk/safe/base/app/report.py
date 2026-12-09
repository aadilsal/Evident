from .fmt import money


def monthly_report(total):
    return "Total: " + money(total)
