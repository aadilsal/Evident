HANDLERS = {}


def run_job(kind, payload):
    return HANDLERS[kind](payload)
