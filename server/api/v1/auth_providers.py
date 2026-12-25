"""Sign-in with Google, Discord and Steam, linking them to an account, and the desktop client's sign-in in the browser (V1.1).

  GET    /auth/providers                 what is set up; nothing set up = the website looks as before
  GET    /auth/{provider}/start          to the service (a plain link)
  GET    /auth/{provider}/callback       back from it; always answers with a redirect to a page of the website
  GET    /auth/pending                   the service knows the person, Garage16 does not (yet): what is missing
  POST   /auth/pending/signup            driver name, terms, age, for Steam an email
  POST   /auth/pending/send-code         a code to the mailbox of the account that exists already
  POST   /auth/pending/code              the code from the email
  POST   /auth/pending/link              link it to the account signed in to in the meantime
  DELETE /auth/pending                   leave it
  GET    /auth/identities                the driver's ways to sign in
  POST   /auth/{provider}/link, /reauth  the address of the service, for linking / to prove who it is
  DELETE /auth/{provider}/link           unlink
  POST   /auth/client/start, /poll               the desktop client
  POST   /auth/client/lookup, /approve, /deny    the page where the driver confirms its code

The rules are in server/accounts/identities.py, sign_in_services.py and client_sign_in.py. A redirect goes to
GARAGE16_FRONTEND_URL plus a path from this file or one that _return_to accepted; errors are fixed words, never text
from the request.
"""

from __future__ import annotations

import logging
import re
from typing import List, Optional
from urllib.parse import urlencode, urlsplit

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Header, HTTPException, Request, Response, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from server.accounts import client_sign_in, identities, sign_in_services
from server.accounts.auth import get_current_driver
from server.accounts.identities import SignInRefused
from server.accounts.password_security import lock_driver
from server.accounts.schemas import StatusResponse
from server.accounts.sessions import SESSION_COOKIE_NAME, get_driver_for_session_token
from server.accounts.sign_in_services import NAMES, PROVIDERS, ServiceError
from server.api.v1.accounts import _check_signup_allowed, _clean_name, _issue_device_token, clean_device_name, terms_required
from server.api.v1.web_sessions import _set_session_cookie
from server.core.config import settings
from server.core.crypto import decrypt_secret
from server.core.database import get_db
from server.core.models import Driver
from server.core.rate_limit import count_key, enforce, key_blocked, rate_limit
from server.core.security import hash_token, is_valid_email, normalize_email
from server.ops import audit

logger = logging.getLogger("garage16.sign_in")
router = APIRouter(prefix="/auth", tags=["auth"])

START_COOKIE = "garage16_sign_in"
PENDING_COOKIE = "garage16_sign_in_pending"
COOKIE_PATH = "/api/v1/auth"
AFTER_SIGN_IN = "/dashboard"

# what the callback's errors mean when they happen on a page (the callback itself only sends the word)
_TEXT = {
    "locked": "This account has been locked.",
    "already_linked": "This account is already linked to another Garage16 driver.",
    "provider_linked": "Another account of this service is already linked. Unlink it first.",
    "discord_mismatch": "The Discord bot knows you with a different Discord account. Use that one, or unlink the bot first.",
}
CONFIRM_HINT = ("Only confirm a code that you see in the Garage16 client on your own PC right now. Whoever sent you a code or a "
                "link wants to get into your account. The PC chooses its name itself, so the name proves nothing.")


# ---------------------------------------------------------------- helpers

def _provider(provider: str) -> str:
    if provider not in sign_in_services.enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    return provider


def _own_page(request: Request) -> None:
    """Refuses a request that a browser made for another website. The cookies are SameSite=Lax already; this is the second lock."""
    origin, site = request.headers.get("origin"), request.headers.get("sec-fetch-site")
    if origin is not None:
        own = {o.rstrip("/") for o in settings.cors_origins} | {"{0.scheme}://{0.netloc}".format(urlsplit(settings.site_url()))}
        host = request.headers.get("x-forwarded-host") or request.headers.get("host")
        if origin not in own and (not host or urlsplit(origin).netloc != host):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-site request refused.")
    elif site not in (None, "same-origin", "none"):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Cross-site request refused.")


def _return_to(raw: Optional[str]) -> Optional[str]:
    """A page of this website or None. It is appended to the site's own address, so it cannot name another host."""
    if not raw or len(raw) > 300 or not re.fullmatch(r"/(?![/\\])[A-Za-z0-9/_.~%?=&#+:,-]*", raw) or raw.startswith("/api"):
        return None
    return raw


def _cookie(response: Response, name: str, value: str, seconds: float) -> None:
    """Like the session cookie. Lax, not Strict: the browser comes back from another website and must bring it."""
    response.set_cookie(key=name, value=value, max_age=int(seconds), httponly=True, secure=settings.require_https, samesite="lax", path=COOKIE_PATH)


def _drop(response: Response, name: str) -> None:
    response.delete_cookie(name, path=COOKIE_PATH, httponly=True, secure=settings.require_https, samesite="lax")


def _redirect(address: str) -> RedirectResponse:
    response = RedirectResponse(address, status_code=status.HTTP_303_SEE_OTHER)
    response.headers["Cache-Control"] = "no-store"
    return response


def _to_site(path: str) -> RedirectResponse:
    return _redirect(settings.site_url() + path)


def _to_account(**query: str) -> RedirectResponse:
    return _to_site("/account?" + urlencode(query))


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


def _signed_in_here(request: Request, driver: Driver, db: Session) -> str:
    """The session token of this browser. A PC's token (Bearer) is not enough where the ways in are changed."""
    token = request.cookies.get(SESSION_COOKIE_NAME)
    owner = get_driver_for_session_token(db, token) if token and not request.headers.get("authorization") else None
    if owner is None or owner.id != driver.id:
        raise SignInRefused("session_required", "Please sign in on the website for this.", status.HTTP_403_FORBIDDEN)
    return token


def _refused(exc: ServiceError) -> SignInRefused:
    return SignInRefused(exc.code, _TEXT.get(exc.code, "This did not work. Please start again."),
                         status.HTTP_403_FORBIDDEN if exc.code == "locked" else status.HTTP_409_CONFLICT)


# ---------------------------------------------------------------- what is offered

class ProviderOut(BaseModel):
    id: str                 # google | discord | steam
    name: str


class ProvidersOut(BaseModel):
    providers: List[ProviderOut]
    client_browser_sign_in: bool        # the desktop client may offer "sign in in the browser"


@router.get("/providers", response_model=ProvidersOut)
def providers() -> ProvidersOut:
    ready = sign_in_services.enabled()
    return ProvidersOut(providers=[ProviderOut(id=p, name=NAMES[p]) for p in ready], client_browser_sign_in=bool(ready))


# ---------------------------------------------------------------- unfinished sign-ins (before /{provider}/...)

class PendingOut(BaseModel):
    """`stage`: "signup" (fill in the form), "code" (enter the emailed code), "existing_account" (there is an account
    already: sign in to it, or have a code sent to its mailbox)."""

    stage: str
    provider: str
    email: Optional[str] = None             # from the service, or as typed
    email_needed: bool = False              # the form has to ask for an email, and a code confirms it
    display_name: Optional[str] = None      # a suggestion for the form
    code_possible: bool = False             # existing_account: it has a mailbox
    bot_link: bool = False                  # existing_account: found because the Discord bot knows this Discord account
    code_sent: bool = False
    expires_in: int
    return_to: Optional[str] = None


class PendingSignupRequest(BaseModel):
    display_name: str = Field(min_length=1, max_length=60)
    email: Optional[str] = Field(default=None, max_length=254)      # ignored when the service confirmed one
    accept_terms: bool = False
    confirm_min_age: bool = False


class CodeRequest(BaseModel):
    code: str = Field(min_length=1, max_length=32)


class PendingResult(BaseModel):
    status: str                             # code_sent | signed_in
    created: bool = False                   # a new account
    linked: bool = False                    # the service was linked to an existing one
    driver_id: Optional[int] = None
    display_name: Optional[str] = None
    return_to: Optional[str] = None


@router.get("/pending", response_model=PendingOut)
def show_pending(response: Response, cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE), db: Session = Depends(get_db)) -> PendingOut:
    flow = identities.pending(db, cookie)
    account = identities.existing_account(db, flow)
    _no_store(response)
    return PendingOut(stage=identities.stage(db, flow), provider=flow.provider, email=flow.email, email_needed=not flow.email_verified,
                      display_name=flow.display_name, code_possible=bool(account is not None and account.email),
                      bot_link=bool(account is not None and flow.provider == "discord" and account.discord_user_id == flow.subject),
                      code_sent=flow.code_hash is not None, expires_in=int((flow.expires_at - identities.utcnow()).total_seconds()),
                      return_to=flow.return_to)


@router.delete("/pending", response_model=StatusResponse, dependencies=[Depends(_own_page)])
def leave_pending(response: Response, cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE), db: Session = Depends(get_db)) -> StatusResponse:
    try:
        db.delete(identities.pending(db, cookie))
        db.commit()
    except SignInRefused:
        db.rollback()
    _drop(response, PENDING_COOKIE)
    return StatusResponse()


@router.post("/pending/signup", response_model=PendingResult, dependencies=[Depends(_own_page), Depends(rate_limit("auth_pending"))])
def pending_signup(
    body: PendingSignupRequest,
    request: Request,
    response: Response,
    cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE),
    x_registration_secret: Optional[str] = Header(None),
    db: Session = Depends(get_db),
) -> PendingResult:
    """The same conditions as POST /accounts/signup. With an email the service confirmed the account exists right away;
    otherwise a code goes to the typed address first, and the answer is the same whether that has an account or not."""
    from server.accounts.driver_lifecycle import prune_unverified_signups
    from server.api.v1.legal import TERMS_VERSION

    identities.pending(db, cookie)                  # nothing under way: say so before anything else is counted
    _check_signup_allowed(x_registration_secret)
    if not body.accept_terms:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Please accept the terms of use and the privacy policy.")
    if not body.confirm_min_age:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Garage16 accounts are only for people aged {settings.min_age} or older.")
    enforce(request, "register")
    db.commit()
    prune_unverified_signups(db, settings.unverified_account_days)
    flow = identities.pending(db, cookie)
    if identities.existing_account(db, flow) is not None:
        raise SignInRefused("existing_account", "There is already a Garage16 account with this email address.")
    name = _clean_name(body.display_name, db)
    email = flow.email
    if not flow.email_verified:
        email = normalize_email(body.email or "")
        if not (is_valid_email(email) and email.isprintable()):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That doesn't look like a valid email address.")
        identities.limit_mails_to(email)
    flow.display_name, flow.email, flow.terms_version = name, email, TERMS_VERSION
    if flow.email_verified:
        return _create(db, flow, request, response)
    provider = flow.provider
    account = db.query(Driver).filter(Driver.email == email).one_or_none()
    code = identities.new_code(db, flow, email, account)
    _send_code(db, email, provider, code, account)
    _no_store(response)
    return PendingResult(status="code_sent")


@router.post("/pending/send-code", response_model=PendingResult, dependencies=[Depends(_own_page), Depends(rate_limit("auth_pending"))])
def pending_send_code(response: Response, cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE), db: Session = Depends(get_db)) -> PendingResult:
    flow = identities.pending(db, cookie)
    account = identities.existing_account(db, flow)
    if account is None or not account.email:
        raise SignInRefused("no_mailbox", "There is no email address a code could be sent to.")
    email, provider = account.email, flow.provider
    identities.limit_mails_to(email)
    code = identities.new_code(db, flow, email, account)
    _send_code(db, email, provider, code, account)
    _no_store(response)
    return PendingResult(status="code_sent")


@router.post("/pending/code", response_model=PendingResult, dependencies=[Depends(_own_page), Depends(rate_limit("auth_pending"))])
def pending_code(
    body: CodeRequest,
    request: Request,
    response: Response,
    background: BackgroundTasks,
    cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE),
    db: Session = Depends(get_db),
) -> PendingResult:
    flow = identities.pending_for_code(db, cookie)
    account = identities.redeem_code(db, flow, body.code)
    if account is not None:
        mine = request.cookies.get(SESSION_COOKIE_NAME)     # signed in to this account already: that session is replaced
        if not (mine and identities.session_open(db, account.id, mine)):
            mine = None
        return _join(db, flow, account, request, response, background, mailbox_proven=True, session=mine)
    return _create(db, flow, request, response)


@router.post("/pending/link", response_model=PendingResult, dependencies=[Depends(_own_page), Depends(rate_limit("auth_pending"))])
def pending_link(
    request: Request,
    response: Response,
    background: BackgroundTasks,
    cookie: Optional[str] = Cookie(None, alias=PENDING_COOKIE),
    driver: Driver = Depends(get_current_driver),
    db: Session = Depends(get_db),
) -> PendingResult:
    """After signing in to the existing account the way he always did."""
    session = _signed_in_here(request, driver, db)
    lock_driver(db, driver.id)
    flow = identities.pending(db, cookie)
    account = identities.existing_account(db, flow)
    if account is None or account.id != driver.id:
        raise SignInRefused("other_account", "You are signed in to a different account than the one this belongs to.")
    identities.require_proof(db, driver, session)
    return _join(db, flow, driver, request, response, background, mailbox_proven=False, session=session)


def _send_code(db: Session, email: str, provider: str, code: str, account: Optional[Driver]) -> None:
    ways = ("", "")
    if account is not None:
        db.refresh(account)
        ways = identities.ways_in(db, account)
        db.expunge(account)
    db.rollback()                   # no transaction open while the mail server answers
    try:
        identities.send_code_mail(email, provider, code, account, ways)
    except Exception as exc:  # noqa: BLE001 — any problem of the mail server
        logger.error("Could not send a sign-in code: %s", type(exc).__name__)
        raise SignInRefused("mail_failed", "The email could not be sent. Please try again later.", status.HTTP_503_SERVICE_UNAVAILABLE) from None


def _done(response: Response, token: str) -> None:
    _set_session_cookie(response, token)
    _drop(response, PENDING_COOKIE)
    _no_store(response)


def _create(db: Session, flow, request: Request, response: Response) -> PendingResult:
    try:
        flow.display_name = _clean_name(flow.display_name, db)
    except HTTPException as exc:
        db.commit()                 # the confirmed address stays confirmed: only another name is needed
        raise SignInRefused("name_taken", str(exc.detail), exc.status_code) from None
    return_to = flow.return_to
    driver = identities.create_driver(db, flow)
    result = PendingResult(status="signed_in", created=True, driver_id=driver.id, display_name=driver.display_name, return_to=return_to)
    _done(response, identities.finish(db, flow, driver, request.headers.get("user-agent")))
    return result


def _join(db: Session, flow, account: Driver, request: Request, response: Response, background: BackgroundTasks, *, mailbox_proven: bool,
          session: Optional[str] = None) -> PendingResult:
    provider, return_to = flow.provider, flow.return_to
    try:
        driver = identities.join(db, flow, account, mailbox_proven=mailbox_proven,
                                 session_token=None if mailbox_proven else session)      # the code stands for itself
    except ServiceError as exc:
        db.rollback()
        raise _refused(exc) from None
    result = PendingResult(status="signed_in", linked=True, driver_id=driver.id, display_name=driver.display_name, return_to=return_to)
    background.add_task(identities.send_change_mail, driver.id, driver.email, *identities.linked_texts(provider, identities.ways_in(db, driver)))
    _done(response, identities.finish(db, flow, driver, request.headers.get("user-agent"), replaces=session))
    return result


# ---------------------------------------------------------------- the account page

class IdentityOut(BaseModel):
    provider: str
    name: str
    linked_at: Optional[str] = None
    last_used_at: Optional[str] = None
    available: bool                         # false: the operator switched the service off
    can_unlink: bool                        # false: it is the last way in


class IdentitiesOut(BaseModel):
    has_password: bool
    proven: bool                            # confirmed in this browser within the last ten minutes
    linked: List[IdentityOut]
    can_link: List[ProviderOut]


class ProofRequest(BaseModel):
    current_password: Optional[str] = Field(default=None, max_length=200)
    return_to: Optional[str] = Field(default=None, max_length=300)      # reauth: where to go on


class ServiceAddressOut(BaseModel):
    url: str


@router.get("/identities", response_model=IdentitiesOut)
def my_identities(response: Response, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db),
                  session_cookie: Optional[str] = Cookie(None, alias=SESSION_COOKIE_NAME)) -> IdentitiesOut:
    ready, mine = sign_in_services.enabled(), identities.linked(db, driver.id)
    _no_store(response)
    return IdentitiesOut(
        has_password=driver.password_hash is not None, proven=identities.recently_proven(db, driver, session_cookie),
        linked=[IdentityOut(provider=i.provider, name=NAMES[i.provider], linked_at=i.created_at.isoformat(),
                            last_used_at=i.last_used_at.isoformat() if i.last_used_at else None, available=i.provider in ready,
                            can_unlink=identities.ways_left(db, driver, i.provider) > 0) for i in mine],
        can_link=[ProviderOut(id=p, name=NAMES[p]) for p in ready if p not in {i.provider for i in mine}])


@router.post("/{provider}/link", response_model=ServiceAddressOut, dependencies=[Depends(_own_page), Depends(rate_limit("auth_start"))])
def link_provider(provider: str, body: ProofRequest, request: Request, response: Response,
                  driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> ServiceAddressOut:
    """Needs the current password or a recent sign-in. The page then sends the browser to `url`."""
    session = _signed_in_here(request, driver, db)
    if _provider(provider) in {i.provider for i in identities.linked(db, driver.id)}:
        raise _refused(ServiceError("provider_linked", ""))
    identities.require_proof(db, driver, session, body.current_password)
    return _send_off(db, response, provider, "link", driver.id, session, None)


@router.post("/{provider}/reauth", response_model=ServiceAddressOut, dependencies=[Depends(_own_page), Depends(rate_limit("auth_start"))])
def prove_with_provider(provider: str, body: ProofRequest, request: Request, response: Response,
                        driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> ServiceAddressOut:
    """Instead of the password: sign in again at a linked service. Counts for ten minutes in this browser."""
    session = _signed_in_here(request, driver, db)
    if _provider(provider) not in {i.provider for i in identities.linked(db, driver.id)}:
        raise SignInRefused("not_linked", "This service is not linked to your account.", status.HTTP_404_NOT_FOUND)
    return _send_off(db, response, provider, "reauth", driver.id, session, _return_to(body.return_to))


def _send_off(db: Session, response: Response, provider: str, purpose: str, driver_id: int, session: str, return_to: Optional[str]) -> ServiceAddressOut:
    url, browser = identities.start(db, provider, purpose, driver_id=driver_id, session_token=session, return_to=return_to)
    _cookie(response, START_COOKIE, browser, identities.START_LIFETIME.total_seconds())
    _no_store(response)
    return ServiceAddressOut(url=url)


@router.delete("/{provider}/link", response_model=StatusResponse, dependencies=[Depends(_own_page), Depends(rate_limit("auth_pending"))])
def unlink_provider(provider: str, request: Request, background: BackgroundTasks, body: Optional[ProofRequest] = None,
                    driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> StatusResponse:
    """Also for a service that was switched off. Every other browser is signed out."""
    if provider not in PROVIDERS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")
    session = _signed_in_here(request, driver, db)
    identities.require_proof(db, driver, session, body.current_password if body else None)
    driver = identities.unlink(db, driver.id, provider, session)
    background.add_task(identities.send_change_mail, driver.id, driver.email, *identities.unlinked_texts(provider))
    return StatusResponse(status="unlinked")


# ---------------------------------------------------------------- the desktop client

class ClientStartRequest(BaseModel):
    device_name: Optional[str] = Field(default=None, max_length=80)
    client_version: Optional[str] = Field(default=None, max_length=32)


class ClientStartOut(BaseModel):
    poll_token: str             # stays in the client, never shown
    code: str                   # shown in the client, typed on the website by the driver
    url: str                    # what the client opens in the browser
    expires_in: int
    interval: int               # seconds between two polls


class ClientPollRequest(BaseModel):
    poll_token: str = Field(min_length=16, max_length=200)


class ClientPollOut(BaseModel):
    """`status`: pending | denied | expired | connected. The other fields only with "connected", and only once; they are
    those of POST /accounts/desktop-login."""

    status: str
    driver_id: Optional[int] = None
    display_name: Optional[str] = None
    auth_token: Optional[str] = None
    client_secret: Optional[str] = None


class ClientLookupOut(BaseModel):
    code: str
    device_name: str
    client_version: Optional[str] = None
    expires_in: int
    hint: str                   # to be shown next to the button


def _client_sign_in_offered() -> None:
    if not sign_in_services.enabled():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found.")


@router.post("/client/start", response_model=ClientStartOut, dependencies=[Depends(_client_sign_in_offered), Depends(rate_limit("client_start"))])
def client_start(body: ClientStartRequest, response: Response, db: Session = Depends(get_db)) -> ClientStartOut:
    version = re.sub(r"[^0-9A-Za-z.+-]", "", body.client_version or "") or None
    poll_token, code = client_sign_in.start(db, clean_device_name(body.device_name), version)
    _no_store(response)
    # without the code: a link must not be enough to connect a PC (client_sign_in.py)
    return ClientStartOut(poll_token=poll_token, code=code, url=f"{settings.site_url()}/account#connect",
                          expires_in=int(client_sign_in.LIFETIME.total_seconds()), interval=client_sign_in.POLL_EVERY_S)


@router.post("/client/poll", response_model=ClientPollOut, dependencies=[Depends(_client_sign_in_offered), Depends(rate_limit("client_poll"))])
def client_poll(body: ClientPollRequest, response: Response, db: Session = Depends(get_db)) -> ClientPollOut:
    _no_store(response)
    state, driver = client_sign_in.poll(db, body.poll_token)
    if state != "approved":
        return ClientPollOut(status=state)
    device_name = client_sign_in.device_name(db, body.poll_token)
    if driver is None or driver.is_locked:
        db.commit()                 # used up all the same
        raise SignInRefused("locked", _TEXT["locked"], status.HTTP_403_FORBIDDEN)
    audit.append(db, "client.connected", actor="driver", driver_id=driver.id, detail={"way": "browser"})
    token = _issue_device_token(db, driver, device_name)         # commits
    return ClientPollOut(status="connected", driver_id=driver.id, display_name=driver.display_name, auth_token=token,
                         client_secret=decrypt_secret(driver.client_secret))


def _code_known(db: Session, driver: Driver, raw: str):
    """The waiting sign-in, or 404. Wrong codes are counted per driver: nobody tries out other people's codes."""
    _client_sign_in_offered()
    if key_blocked("client_code", f"driver:{driver.id}"):
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many wrong codes. Try again later.")
    row = client_sign_in.find(db, raw)
    if row is None:
        count_key("client_code", f"driver:{driver.id}")
        raise SignInRefused("unknown_code", "This code is unknown or has expired. Start again in the client.", status.HTTP_404_NOT_FOUND)
    return row


@router.post("/client/lookup", response_model=ClientLookupOut, dependencies=[Depends(_own_page)])
def client_lookup(body: CodeRequest, request: Request, response: Response, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> ClientLookupOut:
    _signed_in_here(request, driver, db)
    row = _code_known(db, driver, body.code)
    _no_store(response)
    return ClientLookupOut(code=client_sign_in.shown(body.code), device_name=row.device_name, client_version=row.client_version,
                           expires_in=int((row.expires_at - identities.utcnow()).total_seconds()), hint=CONFIRM_HINT)


@router.post("/client/approve", response_model=StatusResponse, dependencies=[Depends(_own_page)])
def client_approve(body: CodeRequest, request: Request, background: BackgroundTasks, driver: Driver = Depends(get_current_driver),
                   db: Session = Depends(get_db)) -> StatusResponse:
    """The conditions of POST /accounts/desktop-login: email confirmed, current terms accepted."""
    session = _signed_in_here(request, driver, db)
    name = _code_known(db, driver, body.code).device_name
    driver = lock_driver(db, driver.id)
    if driver is None or driver.is_locked or not identities.session_open(db, driver.id, session):
        raise SignInRefused("session_required", "Please sign in on the website for this.", status.HTTP_403_FORBIDDEN)
    if settings.require_email_verification and not driver.email_verified:
        raise SignInRefused("email_not_verified", "Please confirm your email address first — open the link we emailed you.")
    if terms_required(driver):
        raise SignInRefused("terms_required", "Please accept the current terms of use and the privacy policy first.")
    if not client_sign_in.decide(db, body.code, driver.id, approve=True):
        raise SignInRefused("unknown_code", "This code is unknown or has expired. Start again in the client.", status.HTTP_404_NOT_FOUND)
    db.commit()
    background.add_task(identities.send_new_pc_mail, driver.id, driver.email, name)
    return StatusResponse(status="approved")


@router.post("/client/deny", response_model=StatusResponse, dependencies=[Depends(_own_page)])
def client_deny(body: CodeRequest, request: Request, driver: Driver = Depends(get_current_driver), db: Session = Depends(get_db)) -> StatusResponse:
    _signed_in_here(request, driver, db)
    _code_known(db, driver, body.code)
    client_sign_in.decide(db, body.code, driver.id, approve=False)
    db.commit()
    return StatusResponse(status="denied")


# ---------------------------------------------------------------- to the service and back

@router.get("/{provider}/start", response_class=RedirectResponse, status_code=status.HTTP_303_SEE_OTHER)
def start(provider: str, request: Request, return_to: Optional[str] = None, db: Session = Depends(get_db)) -> Response:
    _provider(provider)
    try:
        enforce(request, "auth_start")
    except HTTPException:
        return _to_account(auth_error="too_many", provider=provider)
    url, browser = identities.start(db, provider, "login", return_to=_return_to(return_to))
    response = _redirect(url)
    _cookie(response, START_COOKIE, browser, identities.START_LIFETIME.total_seconds())
    return response


@router.get("/{provider}/callback", response_class=RedirectResponse, status_code=status.HTTP_303_SEE_OTHER)
def callback(provider: str, request: Request, background: BackgroundTasks, browser: Optional[str] = Cookie(None, alias=START_COOKIE),
             db: Session = Depends(get_db)) -> Response:
    _provider(provider)
    purpose = "login"
    try:
        try:
            enforce(request, "auth_callback")
        except HTTPException:
            raise ServiceError("too_many", "rate limit") from None
        params = request.query_params.multi_items()
        states = [value for key, value in params if key == "state"]
        if len(states) != 1 or not browser:
            raise ServiceError("state", "no state, or no cookie of this browser")
        flow = identities.take(db, provider, states[0], browser)
        purpose = flow.purpose
        person, nonce = sign_in_services.person_from_answer(provider, params, browser, states[0])
        if nonce is not None:
            identities.use_nonce(db, flow, nonce)
        response = _arrived(db, request, background, flow, person)
    except ServiceError as exc:
        db.rollback()
        if exc.code not in ("cancelled", "state"):
            logger.warning("Sign-in with %s failed: %s (%s)", provider, exc.code, exc)
        response = _to_account(auth_error=exc.code, provider=provider, **({} if purpose == "login" else {"purpose": purpose}))
    _drop(response, START_COOKIE)
    return response


def _arrived(db: Session, request: Request, background: BackgroundTasks, flow, person) -> Response:
    """The service has confirmed `person`. What that means depends on what the browser was sent there for."""
    if flow.purpose == "login":
        token = identities.sign_in(db, person, request.headers.get("user-agent"))
        if token is not None:
            response = _to_site(flow.return_to or AFTER_SIGN_IN)
            _set_session_cookie(response, token)
            return response
        response = _to_account(auth="pending", provider=person.provider)
        _cookie(response, PENDING_COOKIE, identities.remember(db, person, flow.return_to), identities.PENDING_LIFETIME.total_seconds())
        return response
    # linking and proving: only in the session that asked for it, still signed in
    session = request.cookies.get(SESSION_COOKIE_NAME)
    driver = get_driver_for_session_token(db, session) if session else None
    if driver is None or driver.id != flow.driver_id or hash_token(session) != flow.session_hash:
        raise ServiceError("session", "not the session that started this")
    if flow.purpose == "reauth":
        identities.prove(db, driver, session, person)
        return _to_site(flow.return_to) if flow.return_to else _to_account(auth="proven", provider=person.provider)
    driver = identities.link(db, driver.id, person.provider, person.subject, session_token=session)
    background.add_task(identities.send_change_mail, driver.id, driver.email, *identities.linked_texts(person.provider, identities.ways_in(db, driver)))
    db.commit()
    return _to_account(auth="linked", provider=person.provider)
