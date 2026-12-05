"""Lambda entry points. One container image; each function picks its entry with ImageConfig.Command."""
import json


def api(event, context):
    import api as _api
    return _api.handle(event)


def ingest(event, context):
    import worker
    worker.ingest_event(event)
    return {"ok": True}


def analyze(event, context):
    import worker
    worker.analyze(event)
    return {"ok": True}


def report(event, context):
    import costreport
    return costreport.report(event)


def stats(event, context):
    import usage
    return usage.aggregate()
