"""
server/api/v1/accounts.py — Credential issuance, rotation, and revocation.

register_driver() is still not a real login system (no password, no email
verification) — see the module-level warning in DriverRegisterResponse.
What changed vs. the original dev-only version:

  - Registration can be gated behind GARAGE16_REGISTRATION_SECRET (server
    config), so a server reachable beyond localhost doesn't let anyone
    mint themselves a driver identity for free.
  - client_secret is encrypted at rest (server/core/crypto.py) instead of
    sitting in the DB in plaintext.
  - Tokens and secrets can now be revoked and rotated. Rotation (new
    credential, same identity, old one dies) is the everyday tool; revoke
    (kill the identity's only credential, no way back in) is for "this
    leaked" emergencies. Previously neither existed — a leaked token or
    secret was valid forever with no way to invalidate it.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Cookie,
    Depends,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts import identities
from server.accounts.auth import get_current_driver
from server.accounts.email_provider import get_email_provider
from server.accounts.names import (
    NAME_TAKEN_MESSAGE,
    InvalidName,
    clean_display_name,
    name_key,
    name_taken,
)
from server.accounts.password_security import (
    end_confirmation_links,
    end_other_access,
    linked_services,
    lock_driver,
    send_password_changed_mail,
)
from server.accounts.schemas import (
    AcceptTermsRequest,
    ChangePasswordRequest,
    DesktopLoginRequest,
    DesktopLoginResponse,
    DeviceOut,
    DriverRegisterResponse,
    EmailVerificationConfirmRequest,
    LoginResponse,
    PasswordResetConfirmRequest,
    PasswordResetRequestRequest,
    RotateSecretResponse,
    RotateTokenResponse,
    SetPasswordRequest,
    SignupRequest,
    SignupResponse,
    StatusResponse,
    WhoAmIOut,
    ProofRequest,
)
from server.accounts.sessions import SESSION_COOKIE_NAME
from server.core.config import settings
from server.core.crypto import decrypt_secret, encrypt_secret
from server.core.database import get_db
from server.core.models import (
    DeviceToken,
    Driver,
    EmailVerificationToken,
    PasswordResetToken,
)
from server.core.rate_limit import clear_key, count_key, enforce, key_blocked, limit_key, rate_limit
from server.core.security import (
    generate_secret,
    generate_token,
    hash_password,
    hash_token,
    is_valid_email,
    normalize_email,
    secret_matches,
    validate_password_strength,
    verify_password,
)

router = APIRouter(prefix="/accounts", tags=["accounts"])

# How long a password-reset link stays valid before it must be requested
# again — short enough that a leaked/intercepted email is a small window,
# long enough that a real person has time to actually check their inbox.
PASSWORD_RESET_TOKEN_LIFETIME = timedelta(minutes=30)

# V0.8-NAS §2 — longer than the password-reset window on purpose: a
# forgotten password is urgent (you're locked out right now); confirming
# an email is not, and a friend might not check that inbox for a day or
# two. 48 hours is generous without being indefinite.
EMAIL_VERIFICATION_TOKEN_LIFETIME = timedelta(hours=48)


def _send_verification_email(db: Session, driver: Driver, email: str) -> None:
    """Issues a fresh verification token for `email` and emails the link.
    Does not touch driver.email_verified itself — the caller (set_password)
    is responsible for resetting that when the email actually changes;
    this function only ever adds a new token + sends mail."""
    token = generate_token()
    db.add(EmailVerificationToken(
        token_hash=hash_token(token),
        driver_id=driver.id,
        email=email,
        expires_at=datetime.now(timezone.utc) + EMAIL_VERIFICATION_TOKEN_LIFETIME,
    ))
    verify_link = f"{settings.site_url()}/#/verify-email?token={token}"
    get_email_provider().send(
        to=email,
        subject="Garage16 — verify your email",
        body=(
            f"Confirm this email address for the Garage16 driver account \"{driver.display_name}\".\n\n"
            f"Only confirm if you made this account yourself. Otherwise somebody else used your address: ignore this email.\n\n"
            f"Verify: {verify_link}\n\n"
            f"This link expires in {int(EMAIL_VERIFICATION_TOKEN_LIFETIME.total_seconds() // 3600)} "
            f"hours.\n\n---\n\n"
            f"Bestätige diese E-Mail-Adresse für das Garage16-Konto „{driver.display_name}“ mit dem Link oben. Bestätige nur, wenn du "
            f"dieses Konto selbst angelegt hast. Sonst hat jemand anderes deine Adresse benutzt: Ignoriere diese E-Mail.\n"
        ),
    )


_DUMMY_PASSWORD_HASH: Optional[str] = None
_TOO_MANY_SIGN_INS = "Too many failed sign-ins for this account. Try again later."


def _sign_in_checked(db: Session, email: str, password: str) -> Driver:
    """The account behind email + password, or 401. Failed attempts are counted per address
    (`login_account`) on top of the per-IP limit; once the address used them up, even the right
    password waits (429) — so guessing from many IPs is capped too. A correct password never counts."""
    if key_blocked("login_account", email):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, _TOO_MANY_SIGN_INS)
    driver = db.query(Driver).filter(Driver.email == email).one_or_none()
    if not _password_ok(driver, password):
        count_key("login_account", email)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    # V1.0.9: a password change that was committed while this one was being checked wins. Otherwise a sign-in with the
    # OLD password could create its session just after the change ended all the others.
    checked_hash = driver.password_hash
    driver = lock_driver(db, driver.id)
    if driver is None or driver.password_hash != checked_hash:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password.")
    return driver


def _password_ok(driver: Optional[Driver], password: str) -> bool:
    """True if `driver` exists, has a password and it matches. For an unknown address a
    password is still hashed (against a fixed dummy), so the answer takes the same time and does
    not tell which addresses have accounts."""
    global _DUMMY_PASSWORD_HASH
    if driver is None or driver.password_hash is None:
        if _DUMMY_PASSWORD_HASH is None:
            _DUMMY_PASSWORD_HASH = hash_password("garage16-timing-equaliser-not-a-password")
        verify_password(password, _DUMMY_PASSWORD_HASH)
        return False
    return verify_password(password, driver.password_hash)


def terms_required(driver: Driver) -> bool:
    """The driver has not accepted the CURRENT terms (accounts from before V1.0 never did)."""
    from server.api.v1.legal import TERMS_VERSION

    return driver.terms_version != TERMS_VERSION


def _record_terms(driver: Driver) -> None:
    from server.api.v1.legal import TERMS_VERSION

    driver.terms_accepted_at = datetime.now(timezone.utc).replace(tzinfo=None)
    driver.terms_version = TERMS_VERSION


def _whoami(driver: Driver) -> WhoAmIOut:
    from server.api.v1.legal import TERMS_VERSION

    return WhoAmIOut(
        driver_id=driver.id, display_name=driver.display_name,
        email=driver.email, email_verified=bool(driver.email_verified),
        terms_version=driver.terms_version, current_terms_version=TERMS_VERSION,
        terms_required=terms_required(driver), is_admin=bool(driver.is_admin),
    )


def _login_response(driver: Driver) -> LoginResponse:
    return LoginResponse(driver_id=driver.id, display_name=driver.display_name,
                         email_verified=bool(driver.email_verified), terms_required=terms_required(driver))


def _clean_name(raw: str, db: Session, except_driver_id: Optional[int] = None) -> str:
    """The display name to store (server/accounts/names.py), or 400 / 409 with a message for the user."""
    try:
        name = clean_display_name(raw)
    except InvalidName as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if name_taken(db, name, except_driver_id=except_driver_id):
        raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN_MESSAGE)
    return name


def _send_already_registered_email(email: str) -> None:
    """Somebody signed up with an address that already has an account. The form answered
    as for a new address; the owner learns about it here, with the way back in."""
    get_email_provider().send(
        to=email,
        subject="Garage16 — you already have an account",
        body=(
            "Somebody (hopefully you) tried to create a Garage16 account with this email address.\n\n"
            "You already have one. Sign in here: "
            f"{settings.site_url()}/#/account\n"
            "Forgot your password? Reset it here: "
            f"{settings.site_url()}/#/account (\"Forgot password?\")\n\n"
            "If it wasn't you, you can ignore this email — nothing was changed."
        ),
    )


def _secret_matches(x_registration_secret: Optional[str]) -> bool:
    return secret_matches(x_registration_secret, settings.registration_secret)


def _check_registration_secret(x_registration_secret: Optional[str]) -> None:
    """POST /register (token-only accounts — admin tooling and tests since V1.0). With a secret
    configured it needs the secret. Without one it is open only on a development server: on an
    open production server (GARAGE16_OPEN_REGISTRATION=1) accounts are created through
    /accounts/signup, which records the acceptance of the terms — /register must not bypass it."""
    if settings.registration_secret is None:
        if settings.is_production:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Please create your account on the website's sign-up page.")
        return  # development: open (see config.py warning at startup)
    if not _secret_matches(x_registration_secret):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Missing or invalid registration secret.")


def _check_signup_allowed(x_registration_secret: Optional[str]) -> None:
    """POST /signup: open when the operator opened registration (or on a development server
    without a secret); otherwise the registration secret is required, as before."""
    if settings.open_registration:
        return
    if settings.registration_secret is None:
        if settings.is_production:  # unreachable: config refuses to start like this
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Registration is closed on this server.")
        return
    if not _secret_matches(x_registration_secret):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This server only accepts new drivers with its registration secret.")


@router.post("/register", response_model=DriverRegisterResponse)
def register_driver(
    display_name: str = Query(..., min_length=1, max_length=60),
    x_registration_secret: Optional[str] = Header(None),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("register")),
) -> DriverRegisterResponse:
    _check_registration_secret(x_registration_secret)

    display_name = _clean_name(display_name, db)

    token = generate_token()
    secret = generate_secret()
    driver = Driver(
        display_name=display_name,
        display_name_key=name_key(display_name),
        token_hash=hash_token(token),
        client_secret=encrypt_secret(secret),
    )
    db.add(driver)
    try:
        db.commit()
    except IntegrityError:   # the same name registered twice at the same moment
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN_MESSAGE)
    db.refresh(driver)
    return DriverRegisterResponse(
        driver_id=driver.id,
        display_name=driver.display_name,
        auth_token=token,
        client_secret=secret,
    )


@router.post("/signup", response_model=SignupResponse, status_code=status.HTTP_202_ACCEPTED)
def signup(
    body: SignupRequest,
    x_registration_secret: Optional[str] = Header(None),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("register")),
) -> SignupResponse:
    """The website's sign-up form: one step instead of register → copy token and secret →
    set email and password. Creates the account with email and password, records the accepted
    terms (server/api/v1/legal.py TERMS_VERSION) and sends the verification email. The desktop
    client connects with the same email and password (POST /accounts/desktop-login) once the email
    is confirmed.

    The answer is the same for a new address and for one that already has an account (that
    mailbox gets "you already have an account" instead) — before, a 409 told anybody which addresses
    are registered. The browser is no longer signed in here: confirm the email, then sign in.
    A driver name that is taken (in its compared form, server/accounts/names.py) is still a 409 — names are
    public anyway."""
    from server.accounts.driver_lifecycle import prune_unverified_signups
    from server.api.v1.legal import TERMS_VERSION

    _check_signup_allowed(x_registration_secret)
    if not body.accept_terms:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please accept the terms of use and the privacy policy.")
    if not body.confirm_min_age:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            f"Garage16 accounts are only for people aged {settings.min_age} or older.",
        )
    email = normalize_email(body.email)
    if not is_valid_email(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That doesn't look like a valid email address.")
    try:
        validate_password_strength(body.password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    # housekeeping first: an address whose earlier sign-up was never confirmed is free again
    prune_unverified_signups(db, settings.unverified_account_days)
    display_name = _clean_name(body.display_name, db)
    # how many emails one address may be sent — before the account check, so it says nothing either
    limit_key("email_to_address", email)

    if db.query(Driver).filter(Driver.email == email).one_or_none() is not None:
        _password_ok(None, body.password)          # the same work as hashing a new password
        _send_already_registered_email(email)
        return SignupResponse()

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    driver = Driver(
        display_name=display_name,
        display_name_key=name_key(display_name),
        email=email,
        email_verified=False,
        password_hash=hash_password(body.password),
        token_hash=hash_token(generate_token()),   # nobody sees it; each PC gets its own at desktop-login
        client_secret=encrypt_secret(generate_secret()),
        terms_accepted_at=now,
        terms_version=TERMS_VERSION,
    )
    db.add(driver)
    try:
        db.commit()
    except IntegrityError:   # the same email or name signed up twice at the same moment
        db.rollback()
        if db.query(Driver).filter(Driver.email == email).one_or_none() is not None:
            return SignupResponse()
        raise HTTPException(status.HTTP_409_CONFLICT, NAME_TAKEN_MESSAGE)
    db.refresh(driver)
    _send_verification_email(db, driver, email)
    db.commit()
    return SignupResponse()


def _desktop_refusal(code: str, message: str) -> HTTPException:
    """409 with a code the 1.0.1 client understands; clients 1.0.0 show the status as a general
    error (403 would make them say "account locked")."""
    return HTTPException(status.HTTP_409_CONFLICT, {"code": code, "message": message})


def clean_device_name(name: Optional[str]) -> str:
    return " ".join("".join(ch for ch in (name or "") if ch.isprintable()).split())[:80] or "PC"


def _issue_device_token(db: Session, driver: Driver, name: Optional[str]) -> str:
    """A new token for this PC (models.DeviceToken). More than GARAGE16_MAX_DEVICES connected:
    the PC used longest ago is disconnected."""
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    active = (db.query(DeviceToken)
              .filter(DeviceToken.driver_id == driver.id, DeviceToken.revoked_at.is_(None))
              .all())
    active.sort(key=lambda d: (d.last_used_at or d.created_at or now))
    while len(active) >= settings.max_devices:
        oldest = active.pop(0)
        oldest.revoked_at = now
    cleaned = clean_device_name(name)
    token = generate_token()
    db.add(DeviceToken(driver_id=driver.id, token_hash=hash_token(token), name=cleaned,
                       created_at=now, last_used_at=now))
    db.commit()
    return token


@router.post("/desktop-login", response_model=DesktopLoginResponse)
def desktop_login(
    body: DesktopLoginRequest,
    response: Response,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("login")),
) -> DesktopLoginResponse:
    """The desktop client's "Connect" with email + password. Returns a token for THIS PC and
    the account's client secret, so laps already waiting on this PC still upload. Same generic
    failure as /login (no hint which emails have accounts).

          * one token per PC (models.DeviceToken) — connecting the laptop no longer disconnects the rig;
      * only after the email was confirmed (GARAGE16_REQUIRE_EMAIL_VERIFICATION) → 409
        email_not_verified;
      * the current terms must be accepted — the client's checkbox sends accept_terms → otherwise
        409 terms_required;
      * failed attempts are also counted per address, not only per IP (`_sign_in_checked`)."""
    email = normalize_email(body.email)
    driver = _sign_in_checked(db, email, body.password)
    if driver.is_locked:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This account has been locked.")
    if settings.require_email_verification and not driver.email_verified:
        raise _desktop_refusal(
            "email_not_verified",
            "Please confirm your email address first — open the link we emailed you (check the spam "
            "folder). You can send a new link on the website under Account.",
        )
    if terms_required(driver):
        if not body.accept_terms:
            raise _desktop_refusal(
                "terms_required",
                "The terms of use and the privacy policy have changed. Please accept them (tick the box "
                "in this window, or sign in on the website), then connect again.",
            )
        _record_terms(driver)
        db.add(driver)
        db.commit()
    token = _issue_device_token(db, driver, body.device_name)
    background.add_task(identities.send_new_pc_mail, driver.id, driver.email, clean_device_name(body.device_name))   # V1.1
    response.headers["Cache-Control"] = "no-store"
    return DesktopLoginResponse(
        driver_id=driver.id,
        display_name=driver.display_name,
        auth_token=token,
        client_secret=decrypt_secret(driver.client_secret),
    )


@router.post("/accept-terms", response_model=WhoAmIOut)
def accept_terms(
    body: AcceptTermsRequest,
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> WhoAmIOut:
    """Accept the current terms of use and privacy policy — accounts from before V1.0, and
    everybody after the texts changed (legal.py TERMS_VERSION). The website asks right after
    signing in."""
    if not body.accept_terms:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please accept the terms of use and the privacy policy.")
    if not body.confirm_min_age:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            f"Garage16 accounts are only for people aged {settings.min_age} or older.")
    _record_terms(driver)
    db.add(driver)
    db.commit()
    return _whoami(driver)


@router.get("/devices", response_model=List[DeviceOut])
def list_devices(
    request: Request,
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> List[DeviceOut]:
    """The PCs connected with this account (desktop-login), newest use first."""
    current = getattr(request.state, "device_token_id", None)
    rows = (db.query(DeviceToken)
            .filter(DeviceToken.driver_id == driver.id, DeviceToken.revoked_at.is_(None))
            .all())
    rows.sort(key=lambda d: (d.last_used_at or d.created_at or datetime.min), reverse=True)
    return [DeviceOut(id=d.id, name=d.name, created_at=_iso(d.created_at), last_used_at=_iso(d.last_used_at),
                      is_current=(d.id == current),
                      client_version=d.client_version, last_upload_at=_iso(d.last_upload_at)) for d in rows]


@router.delete("/devices/{device_id}", response_model=StatusResponse)
def revoke_device(
    device_id: int,
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> StatusResponse:
    """Disconnect one PC — its client says "Reconnect account…" at its next upload."""
    device = (db.query(DeviceToken)
              .filter(DeviceToken.id == device_id, DeviceToken.driver_id == driver.id)
              .one_or_none())
    if device is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    if device.revoked_at is None:
        device.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
        db.add(device)
        db.commit()
    return StatusResponse(status="revoked")


@router.post("/rotate-token", response_model=RotateTokenResponse)
def rotate_token(
    body: Optional[ProofRequest] = None,
    driver: Driver = Depends(get_current_driver),
    session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> RotateTokenResponse:
    """Issue a new auth token for the authenticated driver and invalidate
    the old one immediately. Use this if a token may have leaked, or on a
    routine rotation schedule — no need to re-register (which would create
    a brand-new, disconnected driver identity).

    V1.1.2: the new token lasts and stands in no list, so it needs the password or a fresh sign-in (403
    reauth_required), like every other change of the ways in."""
    identities.require_proof(db, driver, session_cookie, body.current_password if body else None)
    new_token = _issue_fresh_token(driver, db)
    return RotateTokenResponse(auth_token=new_token)


@router.post("/rotate-secret", response_model=RotateSecretResponse)
def rotate_secret(
    body: Optional[ProofRequest] = None,
    driver: Driver = Depends(get_current_driver),
    session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> RotateSecretResponse:
    """Issue a new client_secret (the HMAC signing key used by the desktop
    client) for the authenticated driver. Run `python -m client.main
    --reconfigure` afterwards to save the new secret locally. V1.1.2: asks for the same proof as rotate-token."""
    identities.require_proof(db, driver, session_cookie, body.current_password if body else None)
    new_secret = generate_secret()
    driver.client_secret = encrypt_secret(new_secret)
    db.add(driver)
    db.commit()
    return RotateSecretResponse(client_secret=new_secret)


@router.post("/revoke", status_code=status.HTTP_204_NO_CONTENT)
def revoke_token(
    request: Request,
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> None:
    """Immediately invalidates the current auth token — every client using
    it (web session, desktop app, Discord link) is signed out on its next
    request. If this driver has no email/password set (see set_password
    below), this is terminal for the identity: there's no way back in via
    the desktop client afterwards — that specific credential is dead for
    good, so use this for "this token is compromised, kill it now" (lost
    device, leaked token), not for routine rotation, where rotate-token
    above is the one to use instead (issues a new token without cutting
    off access). A driver WITH a password set is NOT locked out of the
    WEB app by this, though: POST /accounts/login still works —
    it grants access via its own, fully independent session cookie (see
    server/accounts/sessions.py), never by reviving this token."""
    device_id = getattr(request.state, "device_token_id", None)
    if device_id is not None:
        # Called with a PC's own token — that PC is disconnected, the others stay
        device = db.query(DeviceToken).filter(DeviceToken.id == device_id).one_or_none()
        if device is not None:
            device.revoked_at = datetime.now(timezone.utc).replace(tzinfo=None)
            db.add(device)
            db.commit()
        return
    driver.token_revoked_at = datetime.now(timezone.utc)
    db.add(driver)
    db.commit()


def _issue_fresh_token(driver: Driver, db: Session) -> str:
    """Shared by login() and rotate_token(): mint a new bearer token for
    `driver`, invalidating whatever token it had before. Login uses this
    so a password-authenticated sign-in also recovers a driver whose
    token was previously revoked — same mechanism, different entry
    point."""
    new_token = generate_token()
    driver.token_hash = hash_token(new_token)
    driver.token_revoked_at = None
    db.add(driver)
    db.commit()
    return new_token


def _locked(db: Session, driver: Driver) -> Driver:
    """The signed-in driver, read again and locked: a reset or a second change at the same moment is over before
    this one looks at the password."""
    locked = lock_driver(db, driver.id)
    if locked is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid auth token.")
    return locked


@router.post("/set-password", response_model=StatusResponse)
def set_password(
    request: Request,
    body: SetPasswordRequest,
    background: BackgroundTasks,
    driver: Driver = Depends(get_current_driver),
    session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> StatusResponse:
    """Attach email+password to a token-only driver identity, or change
    the password on one that already has them (see SetPasswordRequest's
    docstring for why both share one endpoint). This is what turns a
    driver from "recoverable only by keeping the auth_token safe" into
    "recoverable via POST /accounts/login and password-reset" — see
    revoke_token's docstring above.

    V1.0.9: when there was a password before, every OTHER browser is signed out, open reset links
    end and the owner gets an email (server/accounts/password_security.py).
    """
    email = normalize_email(body.email)
    if not is_valid_email(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "That doesn't look like a valid email address.")

    driver = _locked(db, driver)
    old_email, had_password = driver.email, driver.password_hash is not None
    if had_password:
        # Already has credentials — this is a "change my password" call,
        # not a first-time setup. Require proof of the CURRENT password so
        # someone who merely stole a bearer token can't lock the real
        # owner out by attaching their own email/password over it.
        identities.check_password(driver, body.current_password)
    else:
        # V1.1: signs in with a service so far: a new sign-in there takes the place of the current password
        identities.require_proof(db, driver, session_cookie)

    try:
        validate_password_strength(body.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    if email != driver.email:       # V1.1.2: a mail goes to this address: the limits of every other such mail
        enforce(request, "email_verification", per_driver=True)
        limit_key("email_to_address", email)
    existing = (
        db.query(Driver)
        .filter(Driver.email == email, Driver.id != driver.id)
        .one_or_none()
    )
    if existing is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "That email address is already in use.")

    # V0.8-NAS §2: only reset verification state when the email is
    # actually NEW or different — a plain password change (same email,
    # already verified) must not silently un-verify a driver every time
    # they update their password.
    email_changed = driver.email != email
    driver.email = email
    driver.password_hash = hash_password(body.new_password)
    if email_changed:
        driver.email_verified = False
        driver.email_verified_at = None
    db.add(driver)
    services = linked_services(db, driver.id)
    # V1.1: also without a password before: a reset link or code may be on its way to the earlier address
    if had_password or services or (email_changed and old_email):
        end_other_access(db, driver.id, keep_session=session_cookie)
    if email_changed:
        end_confirmation_links(db, driver.id)
    db.commit()
    if had_password or services:
        background.add_task(send_password_changed_mail, driver.id, old_email, email if email_changed else None, services)
    if email_changed:
        _send_verification_email(db, driver, email)
        db.commit()
    return StatusResponse()


@router.post("/verify-email/resend", response_model=StatusResponse)
def resend_verification_email(
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("email_verification", per_driver=True)),
) -> StatusResponse:
    """Re-sends the verification link for the driver's CURRENT email.
    404s if there's no email set at all (nothing to verify) rather than
    silently succeeding — that's a real usage error the Account Settings
    UI shouldn't need to guess about. Already-verified is not an error
    either — it's the answer, sent back as a plain 200 status the
    frontend already checks."""
    if driver.email is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "No email set on this account yet.")
    if driver.email_verified:
        return StatusResponse(status="already_verified")
    limit_key("email_to_address", driver.email)
    _send_verification_email(db, driver, driver.email)
    db.commit()
    return StatusResponse()


@router.post("/verify-email/confirm", response_model=StatusResponse)
def confirm_email_verification(
    body: EmailVerificationConfirmRequest,
    db: Session = Depends(get_db),
) -> StatusResponse:
    """Public (no auth) — the link in the email is the proof, same as
    password-reset confirm. Rejects a token whose captured `email` no
    longer matches the driver's current email (see
    EmailVerificationToken's docstring): confirming a stale token from
    before a later email change must verify nothing."""
    token_hash = hash_token(body.token)
    verification = db.query(EmailVerificationToken).filter(
        EmailVerificationToken.token_hash == token_hash
    ).one_or_none()
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if (
        verification is None
        or verification.used_at is not None
        or verification.expires_at < now
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired verification link.")

    driver = db.query(Driver).filter(Driver.id == verification.driver_id).one_or_none()
    if driver is None or driver.email != verification.email:
        # Deleted account, or the email moved on since this link was
        # issued (see docstring) — same generic rejection either way.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired verification link.")

    driver.email_verified = True
    driver.email_verified_at = now
    verification.used_at = now
    db.add(driver)
    db.add(verification)
    db.commit()
    return StatusResponse()


# ---------------------------------------------------------------- desktop app
#
# The "Client + analysis app" edition shows the web analysis in its own window. That
# window must be signed in without asking for an email and password the driver may
# never have set (many drivers only have the desktop client's credentials). Two steps:
#
#   1. POST /accounts/app-session — called by the DESKTOP CLIENT with its own Bearer
#      auth token (never with a cookie: a browser must not be able to mint sessions
#      for itself this way). Creates an ordinary web session (same table, same 30-day
#      lifetime, listed under the account's sessions as the desktop app, revocable
#      there) and returns its raw token to the client.
#   2. POST /accounts/app-session/activate — called by the WINDOW (same origin as this
#      server) with that token; sets it as the usual HttpOnly cookie. From then on the
#      window is an ordinary signed-in browser and the token is no longer in any script.
#
# Step 2 grants nothing a holder of the token could not already do (the token IS the
# cookie value); it exists because an embedded window cannot set an HttpOnly cookie
# itself. It only answers same-origin requests, so another site cannot sign a visitor's
# browser into someone else's account (login CSRF).


@router.post("/change-password", response_model=StatusResponse)
def change_password(
    body: ChangePasswordRequest,
    background: BackgroundTasks,
    driver: Driver = Depends(get_current_driver),
    session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME),
    db: Session = Depends(get_db),
) -> StatusResponse:
    """V1.0.9: signs out every OTHER browser, ends open reset links and tells the owner by email
    (server/accounts/password_security.py). This browser and the connected PCs stay."""
    driver = _locked(db, driver)
    if driver.password_hash is None:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "No password set on this account yet — use POST /accounts/set-password first.",
        )
    identities.check_password(driver, body.current_password)
    try:
        validate_password_strength(body.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    driver.password_hash = hash_password(body.new_password)
    db.add(driver)
    end_other_access(db, driver.id, keep_session=session_cookie)
    services = linked_services(db, driver.id)
    db.commit()
    background.add_task(send_password_changed_mail, driver.id, driver.email, None, services)
    return StatusResponse()


@router.post("/password-reset/request", response_model=StatusResponse)
def request_password_reset(
    body: PasswordResetRequestRequest,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("password_reset")),
) -> StatusResponse:
    """Always returns 200/ok, whether or not that email belongs to an
    account with a password set — a response that varied by that would
    let anyone probe which emails are registered. The actual email (if
    any) is sent as a side effect, not reflected in the response."""
    email = normalize_email(body.email)
    # Per address too — for every address alike, so a 429 says nothing about an account
    limit_key("email_to_address", email)
    driver = db.query(Driver).filter(Driver.email == email).one_or_none()

    # V1.1: also without a password when the driver signs in with a service: his way back in when he loses that account
    # or the operator switches the service off
    if driver is not None and (driver.password_hash is not None or (driver.email_verified and linked_services(db, driver.id))):
        token = generate_token()
        db.add(PasswordResetToken(
            token_hash=hash_token(token),
            driver_id=driver.id,
            email=email,
            expires_at=datetime.now(timezone.utc) + PASSWORD_RESET_TOKEN_LIFETIME,
        ))
        db.commit()

        # V1.1: said before it happens (confirm_password_reset)
        unconfirmed = "" if driver.email_verified else (
            "\n\nThis address was never confirmed for the account. So the link also ends everything that opened it so far: linked "
            "sign-in services, the Discord bot, connected PCs and AI keys. You connect your PCs again afterwards.\n"
            "Diese Adresse wurde für das Konto nie bestätigt. Der Link beendet deshalb auch alle bisherigen Zugänge: verknüpfte "
            "Anmelde-Dienste, Discord-Bot, verbundene PCs und KI-Schlüssel. Deine PCs verbindest du danach neu.")
        reset_link = f"{settings.site_url()}/#/reset-password?token={token}"
        get_email_provider().send(
            to=email,
            subject="Garage16 — reset your password",
            body=(
                f"Someone (hopefully you) requested a password reset for your "
                f"Garage16 driver account.\n\n"
                f"Reset your password: {reset_link}\n\n"
                f"This link expires in {int(PASSWORD_RESET_TOKEN_LIFETIME.total_seconds() // 60)} "
                f"minutes and can only be used once. If you didn't request this, "
                f"you can ignore this email — your password hasn't changed.{unconfirmed}"
            ),
        )
    # else: silently do nothing — see docstring above for why.

    return StatusResponse()


@router.post("/password-reset/confirm", response_model=StatusResponse)
def confirm_password_reset(
    body: PasswordResetConfirmRequest,
    background: BackgroundTasks,
    db: Session = Depends(get_db),
    _rl: None = Depends(rate_limit("password_reset")),
) -> StatusResponse:
    """V1.0.9: a reset signs out every browser and ends every other open reset link of the account
    (server/accounts/password_security.py)."""
    token_hash = hash_token(body.token)
    reset_token = (
        db.query(PasswordResetToken)
        .filter(PasswordResetToken.token_hash == token_hash)
        .one_or_none()
    )
    driver = None
    if reset_token is not None:
        # The driver's row is the lock, then the link is read again: of two links (or one link twice) used at the
        # same moment only the first one counts
        driver = lock_driver(db, reset_token.driver_id)
        reset_token = (db.query(PasswordResetToken).filter(PasswordResetToken.token_hash == token_hash)
                       .populate_existing().one_or_none())
    # Same naive-vs-aware pitfall already fixed in discord_bot/bot.py's
    # link-code check: DateTime columns round-trip as naive (no
    # timezone=True) under SQLite AND PostgreSQL alike, so comparing
    # against an aware "now" raises TypeError. .replace(tzinfo=None)
    # keeps the UTC value, drops the tz marker.
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if (
        reset_token is None
        or reset_token.used_at is not None
        or reset_token.expires_at <= now
        or (reset_token.email is not None and (driver is None or driver.email != reset_token.email))
    ):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset token.")

    try:
        validate_password_strength(body.new_password)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc

    if driver is None:
        # Driver was deleted after the token was issued but before it was
        # used — the token is simply no longer redeemable.
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid or expired reset token.")

    new_hash = hash_password(body.new_password)
    reset_token.used_at = now
    db.add(reset_token)
    db.flush()                       # used_at first: the link just used counts as used, not as ended
    # V1.1: nobody ever confirmed the address of this account, so somebody else may have made it. The link proves whose
    # mailbox it is: like the emailed code, it ends every way in so far
    unproven = reset_token.email is not None and not driver.email_verified
    if unproven:
        identities.end_unproven_access(db, driver)
    else:
        end_other_access(db, driver.id)
        if body.end_all_access:
            identities.end_all_access(db, driver)
    driver.password_hash = new_hash
    db.add(driver)
    services = linked_services(db, driver.id)
    db.commit()
    background.add_task(send_password_changed_mail, driver.id, driver.email, None, services, unproven or body.end_all_access)
    # whoever tried the old password must not keep the owner from using the new one
    clear_key("login_account", driver.email or "")
    # Without end_all_access it does NOT touch driver.token_hash/client_secret — those
    # are a separate credential domain (desktop client auth, see
    # security.py's module docstring) from the web password. Resetting a
    # forgotten web password shouldn't silently disconnect a working
    # desktop client. If the reset was needed because of a full account
    # compromise, the driver ticks the box for it on the page.
    return StatusResponse(status="all_access_ended" if unproven else "ok")


# --- Discord account link -------------------------------------
# The logic lives in server/accounts/discord_link.py, shared with the Discord bot's
# /link and /unlink commands. Previously the only web endpoint was
# POST /teams/discord-link-code (still served — see teams.py — as an alias)
# and there was no status and no unlink at all.


def _iso(value):
    return value.isoformat() if value else None
