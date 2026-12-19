from functools import lru_cache

import jwt
from django.conf import settings
from rest_framework import authentication
from rest_framework.exceptions import AuthenticationFailed


SUPPORTED_SIGNING_ALGORITHMS = {"ES256", "RS256", "EdDSA"}


class SupabaseUser:
    is_active = True

    def __init__(self, subject, claims):
        self.pk = subject
        self.supabase_user_id = subject
        self.claims = claims
        self.is_authenticated = True
        self.is_anonymous = False
        self.role = (claims.get("app_metadata") or {}).get("role")

    def __str__(self):
        return self.supabase_user_id


@lru_cache(maxsize=4)
def get_jwk_client(jwks_url):
    return jwt.PyJWKClient(jwks_url, cache_keys=True, lifespan=600)


class SupabaseTokenVerifier:
    def verify(self, token):
        try:
            unverified_header = jwt.get_unverified_header(token)
        except jwt.InvalidTokenError as exc:
            raise AuthenticationFailed("Malformed bearer token.") from exc

        algorithm = unverified_header.get("alg")
        if algorithm not in SUPPORTED_SIGNING_ALGORITHMS:
            raise AuthenticationFailed("Unsupported token signing algorithm.")

        try:
            signing_key = get_jwk_client(settings.SUPABASE_JWKS_URL).get_signing_key_from_jwt(token)
        except (jwt.PyJWKClientError, jwt.PyJWKError) as exc:
            raise AuthenticationFailed("Unable to verify bearer token.") from exc

        if signing_key.algorithm_name != algorithm:
            raise AuthenticationFailed("Token signing key mismatch.")

        try:
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=[algorithm],
                audience=settings.SUPABASE_JWT_AUDIENCE,
                issuer=settings.SUPABASE_JWT_ISSUER,
                options={
                    "require": ["exp", "iss", "sub", "aud"],
                    "verify_exp": True,
                    "verify_iss": True,
                    "verify_aud": True,
                    "verify_signature": True,
                },
            )
        except jwt.ExpiredSignatureError as exc:
            raise AuthenticationFailed("Bearer token has expired.") from exc
        except jwt.InvalidTokenError as exc:
            raise AuthenticationFailed("Invalid bearer token.") from exc

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise AuthenticationFailed("Bearer token subject is missing.")

        if claims.get("role") != "authenticated":
            raise AuthenticationFailed("Bearer token is not authenticated.")

        return claims


class SupabaseJWTAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        authorization = request.headers.get("Authorization", "")
        if not authorization:
            return None

        scheme, separator, token = authorization.partition(" ")
        if not separator or scheme.lower() != "bearer" or not token.strip():
            raise AuthenticationFailed("Invalid Authorization header.")

        claims = SupabaseTokenVerifier().verify(token.strip())
        subject = claims["sub"]
        user = SupabaseUser(subject, claims)

        request.supabase_claims = claims
        request.supabase_user_id = subject
        return user, claims

    def authenticate_header(self, request):
        return "Bearer"
