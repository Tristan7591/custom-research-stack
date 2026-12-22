"""Optional Windows trust store for the duration of a Yahoo request only."""

import os
import ssl
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def windows_ca(enabled):
    if not enabled:
        yield
        return
    if not hasattr(ssl, "enum_certificates"):
        raise ValueError("--windows-ca nécessite Windows")
    keys = ("REQUESTS_CA_BUNDLE", "CURL_CA_BUNDLE")
    previous = {key: os.environ.get(key) for key in keys}
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / "roots.pem"
        roots = [
            ssl.DER_cert_to_PEM_cert(der)
            for der, kind, trust in ssl.enum_certificates("ROOT")
            if kind == "x509_asn" and (trust is True or ssl.Purpose.SERVER_AUTH.oid in trust)
        ]
        if not roots:
            raise ValueError("Aucune autorité Windows pour TLS")
        bundle.write_text("".join(roots), encoding="ascii")
        try:
            for key in keys:
                os.environ[key] = str(bundle)
            yield
        finally:
            for key, value in previous.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value
