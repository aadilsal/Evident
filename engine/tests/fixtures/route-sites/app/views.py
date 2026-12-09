from flask_assets import Bundle, Environment
from rest_framework import routers, viewsets


class UserViewSet(viewsets.ModelViewSet):
    pass


drf_router = routers.DefaultRouter()
drf_router.register(r"users", UserViewSet)

assets = Environment()
assets.register("main_js", Bundle("a.js"))
