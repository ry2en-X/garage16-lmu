"""identities.py — accounts at Google, Discord and Steam that sign a driver in (V1.1).

The protocols are in sign_in_services.py, the addresses in server/api/v1/auth_providers.py. This module decides who
gets in, and it owns three rules:

  * A service is recognised by its fixed user id alone (models.DriverIdentity). A matching email never signs anybody
    in and never joins two accounts: that takes a sign-in the account already has, or a code sent to its mailbox.
  * There is always one way in left: the last one cannot be unlinked, also not by two requests at the same moment.
  * A code from an email belongs to the address it went to and the account that had this address (SignInFlow.code_email,
    driver_id). When either changes, it is over; the same goes for reset links (PasswordResetToken.email).
  * Whoever changes the ways in proves first who he is (require_proof): the password, or a new sign-in at a linked
    service in this browser. A session left open is not enough. (How much the second one asks is up to the service:
    while the browser is still signed in there, it may be one click. The email to the owner is what remains then.)

One sign-in, step by step (models.SignInFlow):
  start    a random `state` for the address and a random cookie for this browser; only their hashes are stored
  take     the browser comes back: both must match, once, within ten minutes
  then     known user id: signed in. Unknown: a "pending" row and a new cookie, until the driver filled in the form,
           entered the emailed code or signed in to the account he already has

The bot's link (drivers.discord_user_id) signs nobody in. But one driver has one Discord id: a Discord account the bot
knows as somebody else's is not linked here, and a driver whose bot link names another Discord account neither.

An account whose email was never confirmed may have been made by somebody else with this address, waiting for its owner
to join it. So when the owner proves the mailbox, everything that account could be entered with ends first
(end_unproven_access). The same for a reset link of such an account.

Locks: the driver's row first (lock_driver), then flows, codes and PC sign-ins, everywhere; so two of them never wait
for each other. Whoever acts for a session looks after the lock whether it still exists (session_open): a password reset
may just have ended it.
"""

from __future__ import annotations

import hmac
import logging
from datetime import datetime, timedelta, timezone
from typing import List, Optional, Tuple

from fastapi import HTTPException, status
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from server.accounts import email_provider, sign_in_services
from server.accounts.discord_link import format_code, generate_code, normalize_code
from server.accounts.names import name_key
from server.accounts.password_security import end_devices, end_other_access, lock_driver
from server.accounts.sessions import create_session, revoke_session
from server.accounts.sign_in_services import NAMES, Person, ServiceError
from server.core.config import settings
from server.core.crypto import encrypt_secret
from server.core.models import ApiKey, ClientSignIn, DeviceToken, Driver, DriverIdentity, LinkCode, SignInFlow
from server.core.models import Session as WebSession
from server.core.rate_limit import count_key, key_blocked, limit_key
from server.core.request_context import current_request_id
from server.core.security import generate_secret, generate_token, hash_token, verify_password
from server.ops import audit

logger = logging.getLogger("garage16.sign_in")

START_LIFETIME = timedelta(minutes=10)
PENDING_LIFETIME = timedelta(minutes=30)
PROOF_LIFETIME = timedelta(minutes=10)
MAX_WRONG_CODES = 5
KEEP_FINISHED = timedelta(hours=1)          # longer than sign_in_services.NONCE_AGE: a used nonce must still be there
KEEP_CLIENT_SIGN_INS = timedelta(days=1)
KEEP_ENDED_ACCESS = timedelta(days=30)      # named in the privacy policy (web/js/legal/)


class SignInRefused(HTTPException):
    """An error answer with a `code` next to the text (server/main.py _http_error)."""

    def __init__(self, code: str, message: str, status_code: int = status.HTTP_409_CONFLICT) -> None:
        super().__init__(status_code, message)
        self.code = code


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is(raw: Optional[str], stored_hash: Optional[str]) -> bool:
    return bool(raw and stored_hash) and hmac.compare_digest(hash_token(raw), stored_hash)


def sweep(db: Session) -> None:
    """Removes sign-ins that are over or were never finished. Commits."""
    now = utcnow()
    db.query(SignInFlow).filter(SignInFlow.expires_at < now - KEEP_FINISHED).delete(synchronize_session=False)
    # nobody comes back to a pending one, and it holds an email
    db.query(SignInFlow).filter(SignInFlow.kind == "pending", or_(SignInFlow.expires_at < now, SignInFlow.used_at.isnot(None))).delete(synchronize_session=False)
    db.query(ClientSignIn).filter(ClientSignIn.expires_at < now - KEEP_CLIENT_SIGN_INS).delete(synchronize_session=False)
    db.commit()


def sweep_cycle(_stop=None) -> None:
    from server.core.database import SessionLocal

    with SessionLocal() as db:
        sweep(db)
        forget_ended_access(db)


def forget_ended_access(db: Session) -> None:
    """V1.1.1: web sessions that ended (expired, signed out) and PCs disconnected more than 30 days ago are deleted,
    not kept until the account is. Neither gives access any more. Commits."""
    before = utcnow() - KEEP_ENDED_ACCESS
    db.query(WebSession).filter(or_(WebSession.expires_at < before, WebSession.revoked_at < before)).delete(synchronize_session=False)
    db.query(DeviceToken).filter(DeviceToken.revoked_at < before).delete(synchronize_session=False)
    db.commit()


# ---------------------------------------------------------------- to the service and back

def start(db: Session, provider: str, purpose: str, *, driver_id: Optional[int] = None, session_token: Optional[str] = None,
          return_to: Optional[str] = None) -> Tuple[str, str]:
    """(address of the service, value of the browser's cookie). Commits."""
    sweep(db)
    state, browser = generate_token(), generate_token()
    now = utcnow()
    db.add(SignInFlow(kind="start", token_hash=hash_token(state), browser_hash=hash_token(browser), provider=provider,
                      purpose=purpose, driver_id=driver_id, session_hash=hash_token(session_token) if session_token else None,
                      return_to=return_to, created_at=now, expires_at=now + START_LIFETIME))
    db.commit()
    return sign_in_services.authorize_url(provider, browser, state, again=purpose != "login"), browser


def take(db: Session, provider: str, state: str, browser: Optional[str]) -> SignInFlow:
    """Uses up the start this browser made. Detached and committed: the service is asked without a transaction open.
    Raises ServiceError("state") for an unknown, used, expired or foreign one."""
    flow = db.query(SignInFlow).filter(SignInFlow.token_hash == hash_token(state), SignInFlow.kind == "start").one_or_none()
    if flow is None or flow.provider != provider or not _is(browser, flow.browser_hash):
        raise ServiceError("state", "unknown state, or not this browser's")
    db.expunge(flow)
    now = utcnow()
    taken = (db.query(SignInFlow).filter(SignInFlow.id == flow.id, SignInFlow.used_at.is_(None), SignInFlow.expires_at > now)
             .update({SignInFlow.used_at: now}, synchronize_session=False))
    db.commit()
    if taken != 1:
        raise ServiceError("state", "state used or expired")
    return flow


def use_nonce(db: Session, flow: SignInFlow, nonce: str) -> None:
    """Steam's response_nonce counts once, whatever state it comes with. Commits."""
    try:
        db.query(SignInFlow).filter(SignInFlow.id == flow.id).update({SignInFlow.nonce_hash: hash_token(nonce)}, synchronize_session=False)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ServiceError("refused", "answer used before") from None


def _identity(db: Session, provider: str, subject: str) -> Optional[DriverIdentity]:
    return (db.query(DriverIdentity).filter(DriverIdentity.provider == provider, DriverIdentity.subject == subject)
            .populate_existing().one_or_none())


def sign_in(db: Session, person: Person, user_agent: Optional[str]) -> Optional[str]:
    """The raw session token when this account at the service belongs to a driver, None when to nobody. Commits."""
    found = _identity(db, person.provider, person.subject)
    if found is None:
        return None
    driver = lock_driver(db, found.driver_id)
    found = _identity(db, person.provider, person.subject)      # unlinked in the meantime?
    if driver is None or found is None or found.driver_id != driver.id:
        db.rollback()
        return None
    if driver.is_locked:
        db.rollback()
        raise ServiceError("locked", "locked driver")
    found.last_used_at = utcnow()
    token = create_session(db, driver, user_agent=user_agent, proven=True)
    db.commit()
    return token


def prove(db: Session, driver: Driver, session_token: str, person: Person) -> None:
    """Purpose "reauth": it has to be an account linked to the signed-in driver. Commits."""
    found = _identity(db, person.provider, person.subject)
    if found is None or found.driver_id != driver.id:
        raise ServiceError("wrong_account", "another account of the service")
    now = utcnow()
    found.last_used_at = now
    db.query(WebSession).filter(WebSession.session_token_hash == hash_token(session_token)).update(
        {WebSession.reauth_at: now}, synchronize_session=False)
    db.commit()


# ---------------------------------------------------------------- linking

def session_open(db: Session, driver_id: int, session_token: Optional[str]) -> bool:
    """Asked again after the driver's row was locked."""
    return bool(session_token) and db.query(WebSession.id).filter(
        WebSession.session_token_hash == hash_token(session_token), WebSession.driver_id == driver_id, WebSession.revoked_at.is_(None),
        WebSession.expires_at > utcnow()).first() is not None


def link(db: Session, driver_id: int, provider: str, subject: str, *, session_token: Optional[str] = None) -> Driver:
    """Links the account to the driver, or ServiceError with the reason. `session_token`: the session that does it must
    still be open. The caller commits."""
    driver = lock_driver(db, driver_id)
    if driver is None:
        raise ServiceError("state", "driver is gone")
    if driver.is_locked:
        raise ServiceError("locked", "locked driver")
    if session_token is not None and not session_open(db, driver.id, session_token):
        raise ServiceError("session", "the session has ended in the meantime")
    found = _identity(db, provider, subject)
    if found is not None:
        if found.driver_id == driver.id:
            return driver
        raise ServiceError("already_linked", "linked to another driver")
    if db.query(DriverIdentity.id).filter(DriverIdentity.driver_id == driver.id, DriverIdentity.provider == provider).first():
        raise ServiceError("provider_linked", "the driver has another account of this service")
    if provider == "discord":
        now = utcnow()                          # a bot code from before must not bring in another Discord account
        db.query(LinkCode).filter(LinkCode.driver_id == driver_id, LinkCode.used_at.is_(None), LinkCode.expires_at > now).update(
            {LinkCode.expires_at: now}, synchronize_session=False)
        if driver.discord_user_id not in (None, subject):
            raise ServiceError("discord_mismatch", "the bot knows the driver with another Discord account")
        if db.query(Driver.id).filter(Driver.discord_user_id == subject, Driver.id != driver.id).first():
            raise ServiceError("already_linked", "the bot knows this Discord account as another driver")
    db.add(DriverIdentity(driver_id=driver.id, provider=provider, subject=subject, created_at=utcnow(), last_used_at=utcnow()))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise ServiceError("already_linked", "linked at the same moment") from None
    _log(db, "signin.linked", driver.id, provider)
    return driver


def _log(db: Session, kind: str, driver_id: int, provider: str) -> None:
    audit.append(db, kind, actor="driver", driver_id=driver_id, request_id=current_request_id(), detail={"service": provider})


def linked(db: Session, driver_id: int) -> List[DriverIdentity]:
    return db.query(DriverIdentity).filter(DriverIdentity.driver_id == driver_id).order_by(DriverIdentity.id).all()


def ways_left(db: Session, driver: Driver, without: str) -> int:
    """How many ways to sign in on the website the driver has without this service. One the operator switched off is none."""
    services = [i.provider for i in linked(db, driver.id) if i.provider != without and i.provider in sign_in_services.enabled()]
    return len(services) + (1 if driver.password_hash and driver.email else 0)


def unlink(db: Session, driver_id: int, provider: str, session_token: Optional[str]) -> Driver:
    """Other browsers are signed out: one of them may have come in through this service. Commits."""
    driver = lock_driver(db, driver_id)         # two unlinks at the same moment come one after the other
    if driver is not None and not session_open(db, driver_id, session_token):
        raise SignInRefused("session_required", "Please sign in on the website for this.", status.HTTP_403_FORBIDDEN)
    found = None if driver is None else (db.query(DriverIdentity).filter(DriverIdentity.driver_id == driver_id, DriverIdentity.provider == provider)
                                         .populate_existing().one_or_none())
    if driver is None or found is None:
        raise SignInRefused("not_linked", "This service is not linked to your account.", status.HTTP_404_NOT_FOUND)
    if ways_left(db, driver, provider) == 0:
        raise SignInRefused("last_way", "This is your last way to sign in. Set a password or link another service first.")
    db.delete(found)
    end_other_access(db, driver.id, keep_session=session_token)
    _log(db, "signin.unlinked", driver.id, provider)
    db.commit()
    return driver


def require_proof(db: Session, driver: Driver, session_token: Optional[str], password: Optional[str] = None) -> None:
    """Before the ways in are changed or a password-less account is deleted. A driver with neither password nor service
    (only a client token, from before V1.0) has nothing to prove it with; for him it stays as it was."""
    if driver.password_hash is None and not linked(db, driver.id):
        return
    if password and driver.password_hash:
        return check_password(driver, password)
    if not recently_proven(db, driver, session_token):
        raise SignInRefused("reauth_required", "Please confirm that it is you: sign in again first.", status.HTTP_403_FORBIDDEN)


def check_password(driver: Driver, password: Optional[str]) -> None:
    """The current password of somebody signed in already, or 401 wrong_password. An open session must not be a place to
    guess, so wrong ones are counted; apart from failed sign-ins, which strangers can use up."""
    key = str(driver.id)
    if key_blocked("session_password", key):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed sign-ins for this account. Try again later.")
    if password and verify_password(password, driver.password_hash):
        return
    if password:
        count_key("session_password", key)
    raise SignInRefused("wrong_password", "Current password is incorrect.", status.HTTP_401_UNAUTHORIZED)


def recently_proven(db: Session, driver: Driver, session_token: Optional[str]) -> bool:
    now = utcnow()
    return bool(session_token) and db.query(WebSession.id).filter(
        WebSession.session_token_hash == hash_token(session_token), WebSession.driver_id == driver.id, WebSession.revoked_at.is_(None),
        WebSession.expires_at > now, WebSession.reauth_at > now - PROOF_LIFETIME).first() is not None


# ---------------------------------------------------------------- nobody's account yet

def remember(db: Session, person: Person, return_to: Optional[str]) -> str:
    """Keeps who the service said it is until the driver has decided. Returns the browser's new cookie. Commits."""
    token, now = generate_token(), utcnow()
    db.add(SignInFlow(kind="pending", token_hash=hash_token(token), provider=person.provider, purpose="login", return_to=return_to,
                      subject=person.subject, email=person.email, email_verified=person.email is not None, display_name=person.name,
                      created_at=now, expires_at=now + PENDING_LIFETIME))
    db.commit()
    return token


def pending(db: Session, token: Optional[str]) -> SignInFlow:
    """This browser's unfinished sign-in, locked until the transaction ends."""
    flow = None
    if token:
        flow = (db.query(SignInFlow).filter(SignInFlow.token_hash == hash_token(token), SignInFlow.kind == "pending", SignInFlow.used_at.is_(None),
                                            SignInFlow.expires_at > utcnow()).with_for_update().one_or_none())
    if flow is None or flow.provider not in sign_in_services.enabled():
        raise SignInRefused("no_pending", "This sign-in has expired. Please start again.", status.HTTP_404_NOT_FOUND)
    return flow


def existing_account(db: Session, flow: SignInFlow) -> Optional[Driver]:
    """The account this person already has: the one the bot knows him as, or the one with his confirmed email. An address
    somebody only typed says nothing here, or the form would tell who is registered."""
    if flow.provider == "discord":
        known = db.query(Driver).filter(Driver.discord_user_id == flow.subject).one_or_none()
        if known is not None:
            return known
    if flow.email and flow.email_verified:
        return db.query(Driver).filter(Driver.email == flow.email).one_or_none()
    return None


def stage(db: Session, flow: SignInFlow) -> str:
    if existing_account(db, flow) is not None:
        return "existing_account"
    return "code" if flow.code_hash and not flow.email_verified else "signup"


def pending_for_code(db: Session, token: Optional[str]) -> SignInFlow:
    """pending() for entering a code: the account the code went to is locked first (see "Locks" above)."""
    driver_id = db.query(SignInFlow.driver_id).filter(SignInFlow.token_hash == hash_token(token or ""), SignInFlow.kind == "pending").scalar()
    if driver_id is not None:
        lock_driver(db, driver_id)
    return pending(db, token)


def new_code(db: Session, flow: SignInFlow, email: str, account: Optional[Driver]) -> str:
    """A fresh code for this browser's sign-in, for `email` and the account that has it (None: nobody's yet); an older
    one ends. With driver_id set, end_other_access ends it, too. Commits."""
    code = generate_code()
    flow.code_hash, flow.attempts = hash_token(code), 0
    flow.code_email, flow.driver_id = email, account.id if account is not None else None
    db.commit()
    return format_code(code)


def redeem_code(db: Session, flow: SignInFlow, raw: str) -> Optional[Driver]:
    """The account whose mailbox the right code proves, None for a new one. Over when the address belongs to another
    account by now or the account has another address."""
    _check_code(db, flow, raw)
    if flow.code_email == flow.email:
        flow.email_verified = True              # the typed address: from here on it may tell that there is an account
    account = existing_account(db, flow)
    if ((account.id, account.email) if account is not None else (None, flow.email)) != (flow.driver_id, flow.code_email):
        db.commit()
        raise SignInRefused("code_ended", "Please have a new code sent to you.")
    return account


def _check_code(db: Session, flow: SignInFlow, raw: str) -> None:
    """Commits a wrong try, so it counts whatever happens next."""
    if not flow.code_hash:
        raise SignInRefused("code_ended", "Please have a new code sent to you.")
    if _is(normalize_code(raw), flow.code_hash):
        flow.code_hash = None
        return
    flow.attempts += 1
    if flow.attempts >= MAX_WRONG_CODES:
        flow.code_hash = None
    left = MAX_WRONG_CODES - flow.attempts
    db.commit()
    if left <= 0:
        raise SignInRefused("code_ended", "Too many wrong codes. Please have a new code sent to you.")
    raise SignInRefused("wrong_code", "That code is not right.", status.HTTP_400_BAD_REQUEST)


def finish(db: Session, flow: SignInFlow, driver: Driver, user_agent: Optional[str], replaces: Optional[str] = None) -> str:
    """The pending sign-in is done: its data goes, the browser is signed in. `replaces`: the session this browser had
    until now, which ends. Commits; returns the raw session token."""
    db.delete(flow)
    if replaces:
        revoke_session(db, replaces)
    token = create_session(db, driver, user_agent=user_agent, proven=True)
    db.commit()
    return token


def join(db: Session, flow: SignInFlow, driver: Driver, *, mailbox_proven: bool, session_token: Optional[str] = None) -> Driver:
    """Links the pending service to an account that exists. The caller proved that this is the owner, and commits."""
    if mailbox_proven and not driver.email_verified:
        locked = lock_driver(db, driver.id)
        if locked is not None and not locked.is_locked and not locked.email_verified:
            end_unproven_access(db, locked, discord_id=flow.subject if flow.provider == "discord" else None)
    return link(db, driver.id, flow.provider, flow.subject, session_token=session_token)


def end_unproven_access(db: Session, driver: Driver, *, discord_id: Optional[str] = None) -> None:
    """See the module's docstring. The account keeps its name, laps and teams; the one who proved the mailbox owns it.
    `discord_id`: the Discord account he came with; a bot link to any other one ends. The caller commits."""
    driver.password_hash = None
    driver.client_secret = encrypt_secret(generate_secret())
    driver.email_verified, driver.email_verified_at = True, utcnow()
    end_other_access(db, driver.id)
    end_all_access(db, driver, discord_id=discord_id)


def end_all_access(db: Session, driver: Driver, *, discord_id: Optional[str] = None) -> None:
    """Unlinks every service and the bot (it answers as the driver whom it knows), disconnects every PC, ends the AI keys.
    Sessions, links and codes are end_other_access. The caller sets a password or links a service, and commits."""
    if driver.discord_user_id != discord_id:
        driver.discord_user_id = None
    services = [i.provider for i in linked(db, driver.id)]
    db.query(DriverIdentity).filter(DriverIdentity.driver_id == driver.id).delete(synchronize_session=False)
    end_devices(db, driver)
    db.flush()
    for provider in services:
        _log(db, "signin.unlinked", driver.id, provider)


def ways_in(db: Session, driver: Driver) -> Tuple[str, str]:
    """What opens this account now, for the emails: ("password, Google, 1 connected PC", the same in German)."""
    services = [NAMES[i.provider] for i in linked(db, driver.id)]
    pcs = db.query(DeviceToken.id).filter(DeviceToken.driver_id == driver.id, DeviceToken.revoked_at.is_(None)).count()
    keys = db.query(ApiKey.id).filter(ApiKey.driver_id == driver.id, ApiKey.revoked_at.is_(None)).count()
    en = (["password"] if driver.password_hash else []) + services + ([f"{pcs} connected PC{'s' if pcs > 1 else ''}"] if pcs else []) + (
        [f"{keys} AI key{'s' if keys > 1 else ''}"] if keys else [])
    de = (["Passwort"] if driver.password_hash else []) + services + ([f"{pcs} verbundene{'r' if pcs == 1 else ''} PC{'s' if pcs > 1 else ''}"] if pcs else []) + (
        [f"{keys} KI-Schlüssel"] if keys else [])
    return ", ".join(en), ", ".join(de)


# A client's token from before V1.0.1 or from "rotate token" is one more way in, but whether anybody has it is not known
MORE_WAYS = ("There may be more, for example a copied client token. If you do not know one of them, use \"Forgot password?\" and "
             "tick the box there: that ends all of them.",
             "Es kann weitere geben, zum Beispiel ein kopiertes Client-Token. Kennst du einen davon nicht, nutze „Passwort "
             "vergessen?“ und setze dort den Haken: Das beendet alle.")


def create_driver(db: Session, flow: SignInFlow) -> Driver:
    """A new account without a password, its email confirmed. The caller checked name, terms, age and whether sign-up is
    open, and commits. Raises SignInRefused when name or email was taken in the meantime."""
    now = utcnow()
    name, email, provider, subject = flow.display_name, flow.email, flow.provider, flow.subject
    driver = Driver(display_name=name, display_name_key=name_key(name), email=email, email_verified=True, email_verified_at=now,
                    token_hash=hash_token(generate_token()), client_secret=encrypt_secret(generate_secret()),
                    terms_accepted_at=now, terms_version=flow.terms_version)
    db.add(driver)
    try:
        db.flush()
        db.add(DriverIdentity(driver_id=driver.id, provider=provider, subject=subject, created_at=now, last_used_at=now))
        db.flush()
    except IntegrityError:
        db.rollback()
        if _identity(db, provider, subject) is not None:
            raise SignInRefused("already_linked", "This account is already linked. Please sign in with it.") from None
        if db.query(Driver.id).filter(Driver.email == email).first():
            raise SignInRefused("existing_account", "There is already a Garage16 account with this email address.") from None
        raise SignInRefused("name_taken", "That driver name is already taken — please choose another one.") from None
    _log(db, "signin.created", driver.id, provider)
    return driver


# ---------------------------------------------------------------- emails

def send_code_mail(email: str, provider: str, code: str, account: Optional[Driver], ways: Tuple[str, str] = ("", "")) -> None:
    """`account`: the code links the service to this account; None: it confirms the address of a new one. The website shows
    the same either way for an address somebody typed. Raises when it cannot be sent."""
    name = NAMES[provider]
    minutes = int(PENDING_LIFETIME.total_seconds() // 60)
    if account is None:
        what_en = f"Your code to finish your new Garage16 account with {name}:"
        what_de = f"Dein Code, um dein neues Garage16-Konto mit {name} fertigzustellen:"
        warn_en = "You did not start this? Then ignore this email, no account is created."
        warn_de = "Du hast das nicht gestartet? Dann ignoriere diese E-Mail, es entsteht kein Konto."
    else:
        what_en = f"You already have a Garage16 account ({account.display_name}). This code links {name} to it:"
        what_de = f"Du hast schon ein Garage16-Konto ({account.display_name}). Dieser Code verknüpft {name} damit:"
        warn_en = (f"Whoever enters this code can sign in to YOUR account with his {name} account from then on. Never pass it on. "
                   "You did not start this? Then ignore this email, nothing changes.")
        warn_de = (f"Wer diesen Code eingibt, kann sich danach mit seinem {name}-Konto in DEINEM Konto anmelden. Gib ihn nie weiter. "
                   "Du hast das nicht gestartet? Dann ignoriere diese E-Mail, es ändert sich nichts.")
        if not account.email_verified:
            warn_en += f"\nThis address was never confirmed for that account. So the code also ends every way into it so far ({ways[0] or 'none'})."
            warn_de += f"\nDiese Adresse wurde für das Konto nie bestätigt. Der Code beendet deshalb auch alle bisherigen Zugänge ({ways[1] or 'keine'})."
        else:
            warn_en += f"\nWays into the account so far: {ways[0] or 'none'}. {MORE_WAYS[0]}"
            warn_de += f"\nBisherige Zugänge zum Konto: {ways[1] or 'keine'}. {MORE_WAYS[1]}"
    email_provider.get_email_provider().send(
        to=email, subject="Garage16: Your code / Dein Code",
        body=(f"{what_en}\n\n    {code}\n\nEnter it only at {settings.site_url()} in the browser where you started. "
              f"It is valid for {minutes} minutes at most.\n{warn_en}\n\n---\n\n"
              f"{what_de}\n\n    {code}\n\nGib ihn nur auf {settings.site_url()} ein, in dem Browser, in dem du angefangen hast. "
              f"Er gilt höchstens {minutes} Minuten.\n{warn_de}\n"))


def limit_mails_to(email: str) -> None:
    limit_key("email_to_address", email)


def send_change_mail(driver_id: int, email: Optional[str], what_en: str, what_de: str, bucket: str = "sign_in_mail") -> None:
    """Tells the owner about a new or removed way in. Never raises; runs after the answer (BackgroundTasks)."""
    if not email or key_blocked(bucket, str(driver_id)):
        return
    count_key(bucket, str(driver_id))
    account = f"{settings.site_url()}/account"
    when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    try:
        email_provider.get_email_provider().send(
            to=email, subject="Garage16: Your sign-in was changed / Deine Anmeldung wurde geändert",
            body=(f"{what_en} ({when})\nWas it you? Then there is nothing to do.\n"
                  f"It was not you? Open {account}, unlink what you do not know, disconnect unknown PCs and set a new password.\n\n---\n\n"
                  f"{what_de} ({when})\nWarst du das? Dann musst du nichts tun.\n"
                  f"Warst du das nicht? Öffne {account}, trenne, was du nicht kennst, trenne unbekannte PCs und lege ein neues Passwort fest.\n"))
    except Exception:  # noqa: BLE001 — the change is done already
        logger.exception("Could not send the sign-in email to driver %s", driver_id)


def send_new_pc_mail(driver_id: int, email: Optional[str], name: str) -> None:
    send_change_mail(driver_id, email, f"A PC was connected to your Garage16 account. The name it gave: {name}.",
                     f"Ein PC wurde mit deinem Garage16-Konto verbunden. Name laut PC: {name}.", bucket="new_pc_mail")


def linked_texts(provider: str, ways: Tuple[str, str]) -> Tuple[str, str]:
    name = NAMES[provider]
    return (f"{name} was linked to your Garage16 account. You can sign in with it from now on. Ways into the account now: {ways[0]}. {MORE_WAYS[0]}",
            f"{name} wurde mit deinem Garage16-Konto verknüpft. Du kannst dich ab jetzt damit anmelden. Zugänge zum Konto jetzt: {ways[1]}. {MORE_WAYS[1]}")


def unlinked_texts(provider: str) -> Tuple[str, str]:
    name = NAMES[provider]
    return (f"{name} was unlinked from your Garage16 account. Other browsers were signed out.",
            f"{name} wurde von deinem Garage16-Konto getrennt. Andere Browser wurden abgemeldet.")
