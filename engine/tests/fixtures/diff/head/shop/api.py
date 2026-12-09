from fastapi import FastAPI

from .checkout import checkout
from .payment import refund_hook

app = FastAPI()


@app.post("/checkout")
def checkout_route():
    return checkout(10)


@app.post("/refund")
def refund_route():
    return refund_hook(5)
