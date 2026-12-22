"""Bodycount TU1 identity and streaming file checks shared by setup and local builds."""
import hashlib

TU1 = "21ca201478b7f1bc7701ce59c2d5b299fca2545c"


def digest(source):
    if isinstance(source, bytes):
        return hashlib.sha256(source).hexdigest()
    sha = hashlib.sha256()
    with source.open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()
