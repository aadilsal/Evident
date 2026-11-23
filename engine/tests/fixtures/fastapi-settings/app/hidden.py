from fastapi import APIRouter

router = APIRouter()


@router.get("/hidden")
def hidden():
    return []
