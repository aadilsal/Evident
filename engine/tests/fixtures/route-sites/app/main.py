from fastapi import APIRouter, FastAPI

app = FastAPI()
router = APIRouter()


@router.get("/known")
def known():
    return {}


app.include_router(router)
