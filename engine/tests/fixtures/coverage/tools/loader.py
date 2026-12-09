import importlib

from .gone import thing


def load(name):
    return importlib.import_module(name), thing
