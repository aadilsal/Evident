import os

from flask import Blueprint

API_ROOT = os.environ.get("API_ROOT", "/api")
VERSION = "/v1"

users = Blueprint("users", __name__, url_prefix=VERSION)


@users.get("/users")
def list_users():
    return []


def init_app(app):
    app.register_blueprint(users, url_prefix=API_ROOT + "/public")
