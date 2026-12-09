from flask.views import MethodView

from . import models


class Upload(MethodView):
    pass


def upload():
    models.NyaaTorrent()
    models.Torrent()
    models.User()
    Upload.as_view("upload")
    return models.Base.get(1)
