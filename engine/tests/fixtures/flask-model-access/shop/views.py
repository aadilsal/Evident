from flask import Blueprint

from . import models
from .db import db

bp = Blueprint("shop", __name__)


@bp.get("/inherited")
def inherited():
    return models.User.find("a")


@bp.get("/query")
def query():
    return db.session.query(models.User).all()


@bp.post("/inline")
def inline():
    db.session.add(models.Log(id=1))


@bp.post("/loaded")
def loaded():
    user = models.Account.by_name("a")
    db.session.delete(user)


@bp.get("/ambiguous")
def ambiguous():
    return models.Item.query.all()
