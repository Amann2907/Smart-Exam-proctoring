"""
Standards-compliant OAuth 2.0 / OpenID Connect (OIDC) SSO Service.
Supports per-college OIDC Discovery, PKCE (S256), and JWKS ID-Token validation.
"""

import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request
import jwt
from jwt import PyJWKClient


def generate_pkce_pair() -> tuple[str, str]:
    """Generate (code_verifier, code_challenge_S256) for OIDC PKCE."""
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b'=').decode('ascii')
    digest = hashlib.sha256(verifier.encode('ascii')).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b'=').decode('ascii')
    return verifier, challenge


def fetch_oidc_discovery(issuer_url: str) -> dict:
    """Fetch .well-known/openid-configuration from the college identity provider."""
    base = issuer_url.rstrip('/')
    discovery_url = (
        base if base.endswith('/.well-known/openid-configuration')
        else f"{base}/.well-known/openid-configuration"
    )
    req = urllib.request.Request(discovery_url, headers={'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=10) as resp:
        return json.loads(resp.read().decode('utf-8'))


def build_authorization_url(discovery: dict, client_id: str, redirect_uri: str,
                            state: str, nonce: str, code_challenge: str,
                            scopes: str = 'openid profile email') -> str:
    """Construct the OIDC Authorization Code + PKCE redirect URL."""
    auth_endpoint = discovery.get('authorization_endpoint')
    if not auth_endpoint:
        raise ValueError("OIDC discovery metadata missing authorization_endpoint")
    params = urllib.parse.urlencode({
        'response_type': 'code',
        'client_id': client_id,
        'redirect_uri': redirect_uri,
        'scope': scopes,
        'state': state,
        'nonce': nonce,
        'code_challenge': code_challenge,
        'code_challenge_method': 'S256',
    })
    sep = '&' if '?' in auth_endpoint else '?'
    return f"{auth_endpoint}{sep}{params}"


def exchange_code_and_verify_id_token(
    discovery: dict,
    client_id: str,
    client_secret: str | None,
    code: str,
    redirect_uri: str,
    code_verifier: str,
    expected_nonce: str | None = None,
) -> dict:
    """Exchange authorization code for tokens and verify the OIDC ID Token via JWKS."""
    token_endpoint = discovery.get('token_endpoint')
    jwks_uri = discovery.get('jwks_uri')
    if not token_endpoint or not jwks_uri:
        raise ValueError("OIDC discovery metadata missing token_endpoint or jwks_uri")

    form = {
        'grant_type': 'authorization_code',
        'code': code,
        'redirect_uri': redirect_uri,
        'client_id': client_id,
        'code_verifier': code_verifier,
    }
    if client_secret:
        form['client_secret'] = client_secret

    req = urllib.request.Request(
        token_endpoint,
        data=urllib.parse.urlencode(form).encode('utf-8'),
        headers={'Accept': 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'},
        method='POST',
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        token_payload = json.loads(resp.read().decode('utf-8'))

    id_token = token_payload.get('id_token')
    if not id_token:
        raise ValueError("OIDC token response did not include id_token")

    jwk_client = PyJWKClient(jwks_uri)
    signing_key = jwk_client.get_signing_key_from_jwt(id_token)
    claims = jwt.decode(
        id_token,
        signing_key.key,
        algorithms=['RS256', 'RS384', 'RS512', 'ES256'],
        audience=client_id,
        issuer=discovery.get('issuer'),
    )

    if expected_nonce and claims.get('nonce') != expected_nonce:
        raise ValueError("OIDC ID token nonce mismatch")

    return claims
