"""Fail closed on retained upstream orjson or an ineffective import adapter."""
import importlib.metadata
import json


def verify():
    try:
        importlib.metadata.distribution('orjson')
    except importlib.metadata.PackageNotFoundError:
        pass
    else:
        raise RuntimeError('UPSTREAM_ORJSON_MUST_NOT_BE_INSTALLED')
    import meteorjson
    import orjson
    if (importlib.metadata.version('meteorjson') != '3.13.0'
            or importlib.metadata.version('meteorjson-orjson') != '0.1.0'
            or orjson.dumps is not meteorjson.dumps
            or orjson.loads is not meteorjson.loads):
        raise RuntimeError('JSON_COMPATIBILITY_BACKEND_MISMATCH')
    sample = {'synthetic': 'čćšđž', 'amount': 20000, 'items': [None, True, 0, -1]}
    encoded = orjson.dumps(sample)
    if not isinstance(encoded, bytes) or json.loads(encoded) != sample or orjson.loads(encoded) != sample:
        raise RuntimeError('JSON_COMPATIBILITY_ROUNDTRIP_FAILED')
    print('JSON_BACKEND_VERIFIED: meteorjson=3.13.0; compatibility=0.1.0; upstream_orjson_absent')


if __name__ == '__main__':
    verify()
