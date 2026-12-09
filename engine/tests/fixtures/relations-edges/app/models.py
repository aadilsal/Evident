import os


class Base:
    @classmethod
    def get(cls, key):
        return key


class NyaaTorrent(Base):
    pass


class SukebeiTorrent(Base):
    pass


if os.environ.get("SITE") == "sukebei":
    Torrent = SukebeiTorrent
else:
    Torrent = NyaaTorrent

User = NyaaTorrent
