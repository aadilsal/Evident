from django.views.decorators.http import require_GET


@require_GET
def login(request): ...


@require_GET
def one(request): ...


@require_GET
def two(request): ...


@require_GET
def edit(request): ...


@require_GET
def remove(request): ...


def computed():
    return "x"
