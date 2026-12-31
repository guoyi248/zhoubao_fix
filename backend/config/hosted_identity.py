"""Sign a published private-app viewer into the weekly-report session."""

import hashlib
import os
from functools import lru_cache

import jwt
from django.contrib.auth import login
from jwt import PyJWKClient

from accounts.models import AccountStatus, User, UserRole
from organizations.models import Department

_PERSON_HEADER = "HTTP_X_CURSOR_IDENTITY"
_PERSON_HEADER_V2 = "HTTP_X_CURSOR_IDENTITY_V2"
_OWNER_EMAIL = "g3107282038@gmail.com"


def hosted_identity_enabled():
    return bool(os.environ.get("CURSOR_APP_ID") and os.environ.get("CURSOR_APP_IDENTITY_ISSUER"))


def _token_from_request(request):
    """Return the signed identity token. Plain profile headers are ignored."""
    token = request.META.get(_PERSON_HEADER_V2) or request.META.get(_PERSON_HEADER) or ""
    return token.strip(), bool(request.META.get(_PERSON_HEADER_V2))


@lru_cache(maxsize=1)
def _jwk_client(issuer):
    return PyJWKClient(issuer.rstrip("/") + "/keys", cache_keys=True)


def verify_hosted_token(token, *, v2=False):
    app_id = os.environ.get("CURSOR_APP_ID", "").strip()
    issuer = os.environ.get("CURSOR_APP_IDENTITY_ISSUER", "").strip()
    if not token or not app_id or not issuer:
        return None
    try:
        signing_key = _jwk_client(issuer).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            signing_key.key,
            algorithms=["RS256"],
            audience=app_id,
            issuer=issuer,
            leeway=60,
            options={"require": ["exp", "iat", "sub", "aud", "iss"]},
        )
    except jwt.PyJWTError:
        return None
    if v2 and (claims.get("ver") != 2 or claims.get("kind") not in {"person", "key"}):
        return None
    kind = claims.get("kind") or "person"
    if kind != "person":
        return None
    subject = claims.get("sub")
    if not isinstance(subject, str) or not subject:
        return None
    email = claims.get("email") if isinstance(claims.get("email"), str) else ""
    return {
        "sub": subject,
        "name": claims.get("name") if isinstance(claims.get("name"), str) else "",
        "email": email.strip(),
        "email_verified": claims.get("email_verified") is True,
    }


def _username_for(subject):
    digest = hashlib.sha256(subject.encode("utf-8")).hexdigest()[:24]
    return f"hosted-{digest}"


def _role_for(identity):
    email = (identity.get("email") or "").strip().lower()
    if identity.get("email_verified") and email == _OWNER_EMAIL:
        return UserRole.ADMIN
    return UserRole.MEMBER


def user_for_hosted_identity(identity):
    username = _username_for(identity["sub"])
    role = _role_for(identity)
    user = User.objects.filter(username=username).first()
    if user is not None:
        if not user.is_active or user.account_status != AccountStatus.ACTIVE:
            return None
        updates = []
        if user.role != role:
            user.role = role
            updates.append("role")
        email = (identity.get("email") or "")[:254]
        if email and user.email != email:
            user.email = email
            updates.append("email")
        if updates:
            user.save(update_fields=updates)
        return user
    department, _ = Department.objects.get_or_create(name="技术部", defaults={"code": "tech"})
    display_name = (identity.get("name") or "").strip() or ("管理员" if role == UserRole.ADMIN else "成员")
    user = User(
        username=username,
        display_name=display_name[:150],
        email=(identity.get("email") or "")[:254],
        role=role,
        account_status=AccountStatus.ACTIVE,
        department=department,
    )
    user.set_unusable_password()
    user.save()
    return user


class HostedIdentityMiddleware:
    """On the published host, turn a verified Grok Bot viewer into a session."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if hosted_identity_enabled() and not getattr(request.user, "is_authenticated", False):
            token, v2 = _token_from_request(request)
            identity = verify_hosted_token(token, v2=v2)
            if identity is not None:
                user = user_for_hosted_identity(identity)
                if user is not None:
                    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
                    request.user = user
        return self.get_response(request)
