from .notes import router


def register_routes(application):
    application.include_router(router, prefix="/items/{item_id}")

    @application.get("/ping")
    def ping():
        return {}
