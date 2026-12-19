"""Local identity, a random access code, and certificate pinning."""

import datetime
import hashlib
import hmac
import json
import os
import secrets
import ssl
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

APP_DIR = Path(os.environ.get("APPDATA", Path.home())) / "LanLink"
CONFIG_PATH = APP_DIR / "config.json"
CERT_PATH = APP_DIR / "host.crt"
KEY_PATH = APP_DIR / "host.key"


def load_config():
    APP_DIR.mkdir(parents=True, exist_ok=True)
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise ValueError()
    except (OSError, ValueError):
        config = {}
    if not isinstance(config.get("access_code"), str) or len(config["access_code"]) < 20:
        config["access_code"] = secrets.token_hex(16)
    if not isinstance(config.get("trusted_hosts"), dict):
        config["trusted_hosts"] = {}
    save_config(config)
    return config


def save_config(config):
    APP_DIR.mkdir(parents=True, exist_ok=True)
    temp = CONFIG_PATH.with_suffix(".tmp")
    temp.write_text(json.dumps(config, indent=2), encoding="utf-8")
    os.replace(temp, CONFIG_PATH)


def ensure_certificate():
    if CERT_PATH.exists() and KEY_PATH.exists():
        return
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "LanLink local host")])
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=3650))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    APP_DIR.mkdir(parents=True, exist_ok=True)
    KEY_PATH.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    CERT_PATH.write_bytes(cert.public_bytes(serialization.Encoding.PEM))


def host_context():
    ensure_certificate()
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(str(CERT_PATH), str(KEY_PATH))
    return context


def viewer_context():
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # Identity is verified with the saved fingerprint.
    return context


def fingerprint(der_bytes):
    digest = hashlib.sha256(der_bytes).hexdigest().upper()
    return ":".join(digest[i:i + 2] for i in range(0, len(digest), 2))


def own_fingerprint():
    ensure_certificate()
    return fingerprint(ssl.PEM_cert_to_DER_cert(CERT_PATH.read_text(encoding="ascii")))


def auth_response(code, nonce):
    return hmac.new(code.encode("utf-8"), bytes.fromhex(nonce), hashlib.sha256).hexdigest()
