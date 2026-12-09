from fastapi import FastAPI

from .orders import create_order

app = FastAPI()


@app.post("/orders")
def post_order(item: str):
    return create_order(item)
