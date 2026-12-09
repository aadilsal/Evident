from unittest import mock


@mock.patch("requests.get")
def check(fake):
    return fake
