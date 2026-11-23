from .db import db


class ByName:
    @classmethod
    def by_name(cls, name):
        return cls.query.filter_by(name=name).first()


class User(ByName, db.Model):
    id = db.Column(db.Integer, primary_key=True)

    @classmethod
    def find(cls, name):
        return cls.by_name(name)


class Log(db.Model):
    id = db.Column(db.Integer, primary_key=True)


class NyaaItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)


class SukebeiItem(db.Model):
    id = db.Column(db.Integer, primary_key=True)


Account = User

if db:
    Item = NyaaItem
else:
    Item = SukebeiItem
