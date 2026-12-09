HANDLERS = {}


def run_job(kind, payload):
    payload = dict(payload, retries=3)
    return HANDLERS[kind](payload)
