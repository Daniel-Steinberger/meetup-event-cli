"""Test for the JWT assembly, the riskiest part, because Meetup answers wrong
claims with nothing but a generic "invalid_grant"."""

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from meetup_event_cli.auth import _build_assertion
from meetup_event_cli.config import JWT_AUDIENCE, Config


@pytest.fixture
def keypair(tmp_path):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    key_path = tmp_path / "private.pem"
    key_path.write_bytes(pem)
    return key_path, private_key.public_key()


def test_assertion_has_the_claims_meetup_expects(keypair):
    key_path, public_key = keypair
    config = Config(
        client_key="client-key-123",
        signing_key_id="signing-key-456",
        member_id="789",
        private_key_path=key_path,
    )

    assertion = _build_assertion(config)

    header = jwt.get_unverified_header(assertion)
    assert header["alg"] == "RS256"
    assert header["kid"] == "signing-key-456"

    claims = jwt.decode(assertion, public_key, algorithms=["RS256"], audience=JWT_AUDIENCE)
    assert claims["iss"] == "client-key-123"
    assert claims["sub"] == "789"
    assert claims["aud"] == JWT_AUDIENCE
    assert claims["exp"] > 0
