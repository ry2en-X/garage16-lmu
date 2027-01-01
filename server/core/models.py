from __future__ import annotations

from datetime import datetime, timezone


def _utcnow() -> datetime:
    """Timezone-aware UTC now — replaces the deprecated datetime.utcnow()
    (removed in Python 3.12+)."""
    return datetime.now(timezone.utc)

from sqlalchemy import (
    DDL,
    JSON,
    BigInteger,
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    event,
    false,
    func,
)
from sqlalchemy.orm import Session as OrmSession, relationship

from server.core.database import Base


class Driver(Base):
    __tablename__ = "drivers"

    id = Column(Integer, primary_key=True)
    display_name = Column(String, nullable=False)
    # The name in the form two names are compared (server/accounts/names.py: NFKC, case folded,
    # whitespace collapsed, invisible characters removed) — unique, so "Max Mustermann" and
    # "max  mustermann" cannot both exist. NULL only for names that were already taken twice
    # before V1.0.1 (migration 0019 keeps the oldest; the others keep their name, get no key,
    # and must pick a free one at their next rename).
    display_name_key = Column(String(120), nullable=True, unique=True, index=True)
    # The name as it appears in links (/driver/moritz-lachnit, server/core/slugs.py). Kept in
    # step with display_name by the events at the end of this file; NULL when the name has no letter
    # or digit (then the link uses the id). Not unique: two names from before V1.0.2 can share one —
    # the older driver gets the link, and server/accounts/names.py refuses new collisions.
    slug = Column(String(80), nullable=True, index=True)
    # Optional: a driver can exist token-only forever (the
    # desktop client never needs a password — see routers/accounts.py's
    # login()) or add email+password for web login and self-service
    # password reset. Normalized lowercase before storage (see
    # routers/accounts.py) — case-insensitive uniqueness relies on that,
    # not on a DB-level constraint, same tradeoff SQLite/Postgres both
    # already accept for token_hash below.
    email = Column(String, unique=True, nullable=True, index=True)
    # V0.8-NAS §2: does NOT gate login (see routers/accounts.py's login()
    # docstring) — a driver who set an email before this feature existed
    # isn't retroactively locked out. Purely informational/nudge for now:
    # Account Settings shows a "please verify" prompt when False.
    email_verified = Column(Boolean, nullable=False, default=False)
    email_verified_at = Column(DateTime, nullable=True)
    # Argon2id hash (server/core/security.py) — never the raw password.
    password_hash = Column(String, nullable=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    # Non-null once the token has been revoked (POST /accounts/revoke, or
    # superseded by a rotation) — get_current_driver() rejects any request
    # authenticated with a token whose driver has this set. This is what
    # makes "someone got hold of a token" recoverable rather than
    # permanent: revoke it, rotate to a new one, done.
    token_revoked_at = Column(DateTime, nullable=True)
    # Encrypted at rest (server/core/crypto.py) — not the raw HMAC key. Decrypt
    # on demand only where the signing key is actually needed (upload
    # verification, or handing it back once at registration/rotation
    # time), never store/log the decrypted value.
    # Moderation: distinct from token_revoked_at (self-service, "my token
    # leaked"). is_locked is an admin action — get_current_driver() checks
    # both, but they're separate levers with separate audit trails.
    is_locked = Column(Boolean, nullable=False, default=False)
    locked_reason = Column(String, nullable=True)
    client_secret = Column(String, nullable=False)
    discord_user_id = Column(String, unique=True, nullable=True, index=True)
    created_at = Column(DateTime, default=_utcnow)
    # Acceptance of the terms of use / privacy policy at sign-up (server/legal.py
    # TERMS_VERSION). Null for accounts created before V1.0 or through the admin-only /register.
    terms_accepted_at = Column(DateTime, nullable=True)
    terms_version = Column(String(32), nullable=True)
    # V1.0.4: may this driver use the LLM interface (server/llm/)? Only read while the admin's mode
    # (AppSetting "llm_access") is "selected"; "all" lets every driver in, "off" nobody.
    llm_access = Column(Boolean, nullable=False, default=False, server_default="0")
    # V1.2.1.1: may decide about laps and reports with his own account (server/api/v1/admin_accounts.py). Appointed by the
    # holder of GARAGE16_ADMIN_TOKEN, who alone may do everything else.
    is_admin = Column(Boolean, nullable=False, default=False, server_default=false())

    laps = relationship("Lap", back_populates="driver")


class Lap(Base):
    __tablename__ = "laps"
    __table_args__ = (
        # A retried upload of the same lap (same driver, same telemetry bytes)
        # should not create a second row — this is what makes upload_lap idempotent.
        UniqueConstraint("driver_id", "telemetry_hash", name="uq_driver_telemetry_hash"),
        # A lap's neighbours (the lap before/after it of the same driver) — see
        # server/laps/lap_check.py link_neighbours
        Index("ix_laps_driver_track_lapno", "driver_id", "track_name", "lap_number"),
        # The two leaderboards read the valid laps of one track and class
        # (or one car model) in lap-time order — with these the database reads exactly those rows
        # instead of every lap of the track, however many laps the server holds.
        Index("ix_laps_board_class", "track_name", "car_class", "is_valid", "lap_time"),
        Index("ix_laps_board_model", "track_name", "car_model", "is_valid", "lap_time"),
    )

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)

    track_name = Column(String, nullable=False, index=True)
    car_name = Column(String, nullable=False, index=True)
    # From VehicleScoringInfoV01.vehicle_class / .veh_filename (LMU shared
    # memory, ABI-verified offsets — see client/lmu/structs.py). Distinct
    # from car_name/vehicle_name, which includes team, livery and car
    # number — car_class/car_model don't. Nullable: laps uploaded by
    # clients older than V0.6.3 won't have these.
    #   - car_class: leaderboard grouping for the MAIN leaderboard
    #     (track + class, e.g. "Hypercar" / "LMGT3") — see
    #     routers/leaderboard.py's class_leaderboard().
    #   - car_model: leaderboard grouping for the SUB-leaderboard
    #     (track + exact car model, ignoring team/number/livery) — see
    #     routers/leaderboard.py's car_leaderboard().
    car_class = Column(String, nullable=True, index=True)
    # Car_class above holds the READABLE class name ("Hyper" ->
    # "Hypercar", see server/catalog/catalog.py); the string LMU actually sent is kept
    # here so a mapping mistake can always be corrected from the source.
    car_class_raw = Column(String, nullable=True)
    # Car_model is the car's MODEL identity (server/catalog/car_identity.py) — every
    # livery, team and car number of one model shares it. What LMU actually sent is
    # kept next to it, so the identity can always be re-derived:
    #   car_model_raw       VehicleScoringInfoV01.veh_filename (what car_model held up to 0.9.2)
    #   car_vehicle_model   TelemInfoV01.mVehicleModel, LMU's "brand & model" name (0.9.3+ clients)
    #   car_identity_source how car_model was decided: vehicle_model | alias | veh_file
    car_model = Column(String, nullable=True, index=True)
    car_model_raw = Column(String, nullable=True)
    car_vehicle_model = Column(String, nullable=True)
    car_identity_source = Column(String, nullable=True, index=True)
    session_type = Column(Integer, nullable=False)
    lap_number = Column(Integer, nullable=False)
    lap_time = Column(Float, nullable=False, index=True)
    sector_times = Column(JSON, nullable=False)
    # AUTHORITATIVE validity, used everywhere (records.py, leaderboard.py):
    # the server's own plausibility verdict (server/laps/validation.py), not a
    # value taken on faith from the client. See client_claimed_valid below.
    is_valid = Column(Boolean, nullable=False)
    # What the desktop client itself believed at upload time — kept purely
    # for audit/debugging (e.g. spotting a client-side bug, or a lap the
    # server disagrees with) and never consulted for leaderboard/record
    # decisions.
    client_claimed_valid = Column(Boolean, nullable=False, default=True)
    # Why is_valid is False (validator failure reasons, or a moderator's
    # note for an admin-invalidated lap). None when is_valid is True.
    invalid_reason = Column(JSON, nullable=True)
    started_at = Column(Float, nullable=False)
    recorded_at = Column(Integer, nullable=False)
    ambient_temp = Column(Float, nullable=True)
    track_temp = Column(Float, nullable=True)
    sample_count = Column(Integer, nullable=True)

    # The server's own track-limits verdict (server/laps/track_limits.py), with every
    # finding (what, where on the lap, from which signal). {"version", "status",
    # "findings": [...], "signals": [...]}. NULL for laps checked before V0.9.3.
    validation = Column(JSON, nullable=True)
    # Admin review of laps the check could not decide on its own:
    # NULL (nothing to review) | "pending" | "cleared" | "invalidated"
    # | "held" (REVIEW: stored, not official until an admin clears it)
    #         | "quarantined" (the file failed its integrity check — server/laps/integrity.py)
    #         | "not_scored" (V1.1: left the track and no best, so nobody has to look — server/laps/scoring.py)
    # "pending" keeps its V0.9.3 meaning (counts provisionally) for laps judged before V0.9.9.
    review_status = Column(String, nullable=True, index=True)
    # Compact per-lap figures computed once at upload (server/analysis/lap_insights.py):
    # fuel/energy/tyre use, input shares, peaks, and the time profile behind the
    # theoretical best lap. Lists and statistics read this instead of the lap files.
    lap_stats = Column(JSON, nullable=True)
    # Everything the verdict depends on that is NOT in the telemetry file: the
    # client's yes/no and reasons, its game summary, the tail samples, the late window after
    # the line, LMU's step/point ratios (server/laps/lap_check.py). Lets
    # scripts/ops/revalidate_laps.py judge a stored lap again with the current rules.
    check_inputs = Column(JSON, nullable=True)
    # The car and the session at the end of the lap (pit stops so far, tyre compound,
    # damage, tank size, position, time left; schemas.LapContext). For the Stint Analyzer
    # (server/analysis/stints.py). NULL for laps recorded by older clients.
    lap_context = Column(JSON, nullable=True)
    # V1.0.6: where on the lap a wheel locked under braking — [{"wheel": "fl", "at": m, "until": m, "peak": %}],
    # from the same measurement as the events view (server/analysis/lock_history.py). The brake-balance hint
    # needs the same spot in several laps. NULL = not computed yet (older laps until the figures refresh
    # has been through them, a file without wheel-slip channels); [] = computed, nothing locked.
    lock_spots = Column(JSON(none_as_null=True), nullable=True)
    # V1.1: "measured" = LMU gave no time, lap_time was measured from the recording by the client; such a lap is never
    # valid (server/laps/lap_check.py). NULL or "lmu" = LMU's own time.
    lap_time_source = Column(String(16), nullable=True)
    # V1.1: the number LMU reports as its version (SharedMemoryGeneric.gameVersion). NULL = unknown (older clients).
    game_version = Column(Integer, nullable=True)

    telemetry_hash = Column(String, nullable=False, index=True)
    telemetry_path = Column(String, nullable=False)
    client_version = Column(String, nullable=True)
    sent_at = Column(Float, nullable=True)
    uploaded_at = Column(DateTime, default=_utcnow)
    # The received original (server/laps/integrity.py): its size in bytes as received, the
    # request id of the upload that stored it, and the server's MAC over (lap id, driver, sha256,
    # size, upload time) with the integrity key. NULL for laps stored before V0.9.9 until
    # scripts/ops/integrity_check.py --backfill has verified the file and filled them in.
    telemetry_bytes = Column(BigInteger, nullable=True)
    upload_request_id = Column(String(64), nullable=True)
    integrity_mac = Column(String(120), nullable=True)

    driver = relationship("Driver", back_populates="laps")


class Team(Base):
    __tablename__ = "teams"

    id = Column(Integer, primary_key=True)
    # No unique=True/index=True here — uniqueness is enforced by the
    # case-insensitive functional index below instead (migration 0008),
    # so a plain-name index would just be redundant with it.
    name = Column(String, nullable=False)
    # /team/hypermotion-esports — see Driver.slug
    slug = Column(String(80), nullable=True, index=True)
    invite_code = Column(String, nullable=False, unique=True, index=True)
    description = Column(String, nullable=True)
    # Per-team opt-out for TEAM_BEST Discord announcements — owner/admin
    # editable via PATCH /teams/{id}. Defaults True; a team that
    # never touches this keeps the pre-existing announce-everything
    # behavior. See discord_bot/bot.py's _post_pending_events().
    discord_announcements_enabled = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utcnow)

    memberships = relationship("TeamMembership", back_populates="team")


# Case-insensitive uniqueness — "Garage16" and
# "garage16" must collide. Declared here (not as index=True on the column
# above) so dev/test's Base.metadata.create_all reproduces the exact same
# constraint the migration creates in production; both use lower(name)
# rather than either relying only on the ORM-level check in
# routers/teams.py's create_team()/rename logic, per the explicit "Nicht
# nur im Python-Code" requirement.
Index("ix_teams_name_lower", func.lower(Team.name), unique=True)


class TeamMembership(Base):
    __tablename__ = "team_memberships"
    __table_args__ = (UniqueConstraint("team_id", "driver_id", name="uq_team_driver"),)

    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    # "owner" | "admin" | "member" — see server/api/v1/teams.py's
    # permission helpers. Exactly one "owner" per team, enforced
    # in application logic (create_team sets it; transfer-ownership moves
    # it; nothing else can create a second one).
    role = Column(String, nullable=False, default="member")
    joined_at = Column(DateTime, default=_utcnow)

    team = relationship("Team", back_populates="memberships")
    driver = relationship("Driver")


class DiscordChannel(Base):
    __tablename__ = "discord_channels"

    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    guild_id = Column(String, nullable=False, index=True)
    channel_id = Column(String, nullable=False, unique=True, index=True)
    registered_by = Column(String, nullable=True)
    created_at = Column(DateTime, default=_utcnow)

    team = relationship("Team")


class LinkCode(Base):
    __tablename__ = "link_codes"

    id = Column(Integer, primary_key=True)
    code = Column(String, nullable=False, unique=True, index=True)
    kind = Column(String, nullable=False)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    # V1.1: the driver signs in with this Discord account; only it may use the code (one Discord id per driver)
    discord_user_id = Column(String, nullable=True)


class Session(Base):
    """A web-login session, created by POST /accounts/login and
    presented back as an HttpOnly cookie — see server/accounts/sessions.py. This is
    a completely separate credential domain from Driver.token_hash /
    client_secret (the desktop client's own credentials, see security.py's
    module docstring): logging into the web app must never be able to
    invalidate a driver's running LMU client, and vice versa. Only the
    hash is stored, same principle as Driver.token_hash and
    PasswordResetToken.token_hash."""

    __tablename__ = "sessions"

    id = Column(Integer, primary_key=True)
    session_token_hash = Column(String, unique=True, nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=_utcnow)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    # Best-effort, display-only (account "Sessions" list) — never used for
    # any security decision (trivially spoofable by the client).
    user_agent = Column(String, nullable=True)
    # V1.1.2: the hash of the PC's token that opened this session (POST /accounts/app-session). The session is valid
    # only as long as that token (server/accounts/sessions.py). NULL: opened by a sign-in in a browser.
    made_with = Column(String, nullable=True)
    # V1.1: when the driver last proved who he is in this browser (password or sign-in service). Asked for before
    # sign-in methods are changed (server/accounts/identities.py require_proof). NULL: a window of the desktop app.
    reauth_at = Column(DateTime, nullable=True)
    # V1.2.1.1: an admin proved who he is and may use the admin area in this browser until then. NULL: not opened.
    admin_until = Column(DateTime, nullable=True)

    driver = relationship("Driver")


class DriverIdentity(Base):
    """V1.1: an account at Google, Discord or Steam that signs a driver in (server/accounts/identities.py).
    `subject` is the service's fixed user id (Google `sub`, Discord id, SteamID), never an email. One account belongs
    to one driver, and a driver has one account per service. No token of a service is ever stored.
    drivers.discord_user_id (the bot's /link) is something else and signs nobody in."""

    __tablename__ = "driver_identities"
    __table_args__ = (
        UniqueConstraint("provider", "subject", name="uq_identity_subject"),
        UniqueConstraint("driver_id", "provider", name="uq_identity_driver_provider"),
    )

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    provider = Column(String(16), nullable=False)       # google | discord | steam
    subject = Column(String(255), nullable=False)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    last_used_at = Column(DateTime, nullable=True)


class SignInFlow(Base):
    """V1.1: a sign-in at a service that is under way, for minutes only (identities.sweep removes old rows).
    kind "start": the browser was sent to the service; token_hash is the hash of `state`, browser_hash that of the
    cookie that must come back with it. kind "pending": the service confirmed who it is, but there is no account yet
    (or one with the same email); token_hash is the hash of that browser's cookie. Every secret only as a hash."""

    __tablename__ = "sign_in_flows"

    id = Column(Integer, primary_key=True)
    kind = Column(String(8), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True)
    browser_hash = Column(String(64), nullable=True)
    provider = Column(String(16), nullable=False)
    purpose = Column(String(8), nullable=False)         # login | link | reauth
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    session_hash = Column(String(64), nullable=True)
    return_to = Column(String(300), nullable=True)
    subject = Column(String(255), nullable=True)
    email = Column(String(254), nullable=True)
    email_verified = Column(Boolean, nullable=False, default=False)     # by the service or by the emailed code
    display_name = Column(String(60), nullable=True)
    terms_version = Column(String(32), nullable=True)   # accepted in the form, kept until the code is entered
    # the emailed code, the address it went to and the account that had this address then (driver_id; none: a new one).
    # It counts only while both are still so.
    code_hash = Column(String(64), nullable=True)
    code_email = Column(String(254), nullable=True)
    attempts = Column(Integer, nullable=False, default=0)
    nonce_hash = Column(String(64), nullable=True, unique=True)         # Steam's response_nonce: once
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)
    used_at = Column(DateTime, nullable=True)


class ClientSignIn(Base):
    """V1.1: the desktop client's "sign in in the browser" (server/accounts/client_sign_in.py). The client keeps the
    poll token, the driver sees and confirms the short code. Both only as a hash, valid for minutes, used once."""

    __tablename__ = "client_sign_ins"

    id = Column(Integer, primary_key=True)
    code_hash = Column(String(64), nullable=False, unique=True)
    poll_hash = Column(String(64), nullable=False, unique=True)
    device_name = Column(String(80), nullable=False)
    client_version = Column(String(32), nullable=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=_utcnow)
    expires_at = Column(DateTime, nullable=False, index=True)
    approved_at = Column(DateTime, nullable=True)
    denied_at = Column(DateTime, nullable=True)
    used_at = Column(DateTime, nullable=True)


class DeviceToken(Base):
    """One connected PC of a driver. POST /accounts/desktop-login issues one per PC, so a
    driver can have the rig and a laptop connected at the same time (before, every sign-in replaced
    THE token and disconnected the other PC). The old per-driver token (Driver.token_hash) keeps
    working for clients connected before V1.0.1 and for the "advanced" token login.

    Only the hash is stored. `name` is what the client reports (the computer name) — display only."""

    __tablename__ = "device_tokens"

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    name = Column(String(80), nullable=False, default="PC")
    created_at = Column(DateTime, default=_utcnow)
    last_used_at = Column(DateTime, nullable=True)
    # V1.0.6: what this PC's client reported with its newest lap (NULL: no upload since V1.0.6)
    client_version = Column(String(32), nullable=True)
    last_upload_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)

    driver = relationship("Driver")


class ApiKey(Base):
    """V1.0.4: a personal key for the LLM interface (server/llm/) — Claude, ChatGPT or any other
    assistant reads the driver's own data with it, read-only. Only the hash is stored (like
    DeviceToken); `prefix` (the first characters) is shown in the list so a driver can tell keys apart.
    A key acts as its driver and nobody else: the same laps the driver may open on the website."""

    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    key_hash = Column(String, unique=True, nullable=False, index=True)
    prefix = Column(String(16), nullable=False)
    name = Column(String(60), nullable=False, default="LLM")
    created_at = Column(DateTime, default=_utcnow)
    last_used_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)

    driver = relationship("Driver")


class AppSetting(Base):
    """V1.0.4: a setting an admin changes in the admin area (no .env edit, no restart).
    Today only "llm_access" (off | selected | all, server/llm/access.py)."""

    __tablename__ = "app_settings"

    key = Column(String(64), primary_key=True)
    value = Column(String(400), nullable=False)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class TeamInvitation(Base):
    """A real, stateful team invitation — distinct from
    Team.invite_code (a link/code anyone who has it can redeem). This is
    the opposite direction: a team owner/admin names a SPECIFIC existing
    driver, who then explicitly accepts or declines.

    Addressed by invited_driver_id only — deliberately NOT an
    invited_email option, even though the spec's own data model
    mentions "invited_driver_id / invited_email" as an either/or. Reason:
    email is private (§3.11 — "Email darf niemals auf öffentlichen
    Profilen erscheinen"), so a driver_id-only design is the one that
    doesn't need to expose anyone's email to use. An email-based invite
    to someone who doesn't have an account yet would need its own
    token-and-registration-linking flow (real added complexity, similar
    in shape to PasswordResetToken) for a small-community platform where
    the existing Team.invite_code link already covers "invite someone
    without an account yet" perfectly well. If that changes, this is
    where a nullable invited_email column would get added later —
    additive, not a rework of what's here.

    status: pending -> accepted | declined | revoked, or pending ->
    expired (computed lazily against expires_at wherever a pending
    invitation is read — see routers/teams.py — not a background job;
    same pattern this project already uses for PasswordResetToken and
    Team.invite_code-adjacent LinkCode).
    """

    __tablename__ = "team_invitations"

    id = Column(Integer, primary_key=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=False, index=True)
    invited_driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    created_by_driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    status = Column(String, nullable=False, default="pending")
    created_at = Column(DateTime, default=_utcnow)
    expires_at = Column(DateTime, nullable=False)
    accepted_at = Column(DateTime, nullable=True)
    declined_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)

    team = relationship("Team")
    invited_driver = relationship("Driver", foreign_keys=[invited_driver_id])
    created_by = relationship("Driver", foreign_keys=[created_by_driver_id])


class EmailVerificationToken(Base):
    """V0.8-NAS §2. Same hashed-at-rest, single-use, expiring pattern as
    PasswordResetToken — deliberately not reusing that table, since a
    verification token and a password-reset token grant very different
    things (proving you can read an inbox vs. taking over the account)
    and mixing their lifecycles would be confusing to reason about.

    `email` is captured at request time, not read from Driver.email at
    confirm time: if the driver changes their email again before
    confirming an older token, that stale token must verify nothing —
    comparing against the row it was issued for (not whatever the row
    says now) is what makes that safe."""

    __tablename__ = "email_verification_tokens"

    id = Column(Integer, primary_key=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    email = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)

    driver = relationship("Driver")


class PasswordResetToken(Base):
    """Forgot-password flow. Deliberately a separate table from
    LinkCode: LinkCode's `code` is stored in PLAINTEXT because it's a
    short, human-typed, low-value code read out loud for a Discord slash
    command. A password reset token grants account takeover if leaked, so
    per the spec it must never sit in the DB in plaintext — this table
    stores only its hash (security.py's hash_token/generate_token, the
    same functions already used for auth tokens — no new crypto
    primitive introduced for this)."""

    __tablename__ = "password_reset_tokens"

    id = Column(Integer, primary_key=True)
    token_hash = Column(String, unique=True, nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=_utcnow)
    expires_at = Column(DateTime, nullable=False)
    # V1.1: the address the link went to; it ends when the account gets another one. NULL: made before V1.1
    email = Column(String, nullable=True)
    used_at = Column(DateTime, nullable=True)

    driver = relationship("Driver")


class RecordEvent(Base):
    __tablename__ = "record_events"

    id = Column(Integer, primary_key=True)
    lap_id = Column(Integer, ForeignKey("laps.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    record_type = Column(String, nullable=False)
    track_name = Column(String, nullable=False)
    car_name = Column(String, nullable=False)
    lap_time = Column(Float, nullable=False)
    previous_best = Column(Float, nullable=True)
    created_at = Column(DateTime, default=_utcnow, index=True)
    announced_at = Column(DateTime, nullable=True)

    lap = relationship("Lap")
    driver = relationship("Driver")
    team = relationship("Team")


class LapReport(Base):
    """A driver flagging another lap as suspicious. Purely advisory —
    doesn't change is_valid by itself; an admin reviews and acts via the
    /admin router (invalidate the lap, resolve the report either way)."""

    __tablename__ = "lap_reports"

    id = Column(Integer, primary_key=True)
    lap_id = Column(Integer, ForeignKey("laps.id"), nullable=False, index=True)
    reported_by_driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    reason = Column(String, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    resolved_at = Column(DateTime, nullable=True)
    resolution = Column(String, nullable=True)

    lap = relationship("Lap")
    reported_by = relationship("Driver")


class CarAlias(Base):
    """A veh_filename group (one model, one season; see
    server/catalog/car_identity.py fallback_identity) and the model LMU reports for it.

    Learned automatically from uploads: the lap's own car and every car the client saw
    in the session. `conflict` is set when the game reported two different models for
    the same key — such a key is then never used to group laps."""

    __tablename__ = "car_aliases"

    id = Column(Integer, primary_key=True)
    alias_key = Column(String, nullable=False, unique=True, index=True)
    canonical = Column(String, nullable=False)
    source = Column(String, nullable=False)          # "lap" | "grid"
    conflict = Column(Boolean, nullable=False, default=False)
    conflict_with = Column(String, nullable=True)
    seen_count = Column(Integer, nullable=False, default=1)
    rules_version = Column(Integer, nullable=False, default=1)
    first_seen = Column(DateTime, default=_utcnow)
    last_seen = Column(DateTime, default=_utcnow)


class RaceRuleSet(Base):
    """A race's rules for the Stint Analyzer's strategy calculator (minimum pit
    stops, maximum stint length, mandatory tyre change, refuelling, pit lane figures), kept by
    an admin. `rules` is validated by schemas.RaceRules; nothing is assumed beyond it."""

    __tablename__ = "race_rule_sets"

    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False, unique=True)
    description = Column(String, nullable=True)
    track_name = Column(String, nullable=True, index=True)
    car_class = Column(String, nullable=True)
    rules = Column(JSON, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class UploadEvent(Base):
    """One row per upload attempt: how it ended and why. The operations view
    (GET /admin/operations) reads error rates, reasons and slow uploads from it; the request id
    is the same one the response carries (X-Request-ID) and the server log line shows, so one
    failed upload can be followed from the client's log to the server's.

    No personal data beyond the driver id (deleted with the driver, server/accounts/driver_lifecycle.py);
    rows older than UPLOAD_EVENT_RETENTION_DAYS are removed on their own."""

    __tablename__ = "upload_events"

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=_utcnow, index=True)
    request_id = Column(String, nullable=True, index=True)
    driver_id = Column(Integer, nullable=True, index=True)
    lap_id = Column(Integer, nullable=True)
    outcome = Column(String, nullable=False)          # accepted | duplicate | rejected | error
    status_code = Column(Integer, nullable=False)
    reason = Column(String, nullable=True)            # short machine-readable reason / message
    client_version = Column(String, nullable=True)
    track_name = Column(String, nullable=True)
    file_bytes = Column(Integer, nullable=True)
    duration_ms = Column(Float, nullable=True)


class AuditEvent(Base):
    """Integrity, validation and admin events (server/ops/audit.py), chained: every row's
    `mac` is an HMAC (integrity key) over the previous row's mac and this row's content, so a row
    changed, removed or inserted afterwards breaks the chain (scripts/ops/integrity_check.py --audit).
    `driver_id` is deliberately NOT covered by the chain: it is personal data and is set to NULL
    when the driver is deleted (server/accounts/driver_lifecycle.py). A database trigger refuses any other
    UPDATE (migration 0017 and the DDL below). Limits: whoever holds the integrity key AND can write
    the database can rewrite the whole chain — docs/ARCHITECTURE.md."""

    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True)
    created_at = Column(DateTime, default=_utcnow, index=True)
    kind = Column(String(40), nullable=False, index=True)
    actor = Column(String(20), nullable=False)        # system | admin | script
    lap_id = Column(Integer, nullable=True, index=True)
    driver_id = Column(Integer, nullable=True, index=True)
    request_id = Column(String(64), nullable=True, index=True)
    detail = Column(JSON, nullable=True)
    prev_mac = Column(String(120), nullable=True)
    mac = Column(String(120), nullable=False)


# The same guard migration 0017 installs, for databases created from the models (tests, dev).
_AUDIT_TRIGGER_SQLITE = DDL(
    "CREATE TRIGGER IF NOT EXISTS audit_events_no_update BEFORE UPDATE ON audit_events "
    "WHEN NEW.id IS NOT OLD.id OR NEW.created_at IS NOT OLD.created_at OR NEW.kind IS NOT OLD.kind "
    "OR NEW.actor IS NOT OLD.actor OR NEW.lap_id IS NOT OLD.lap_id OR NEW.request_id IS NOT OLD.request_id "
    "OR NEW.detail IS NOT OLD.detail OR NEW.prev_mac IS NOT OLD.prev_mac OR NEW.mac IS NOT OLD.mac "
    "OR (NEW.driver_id IS NOT NULL AND NEW.driver_id IS NOT OLD.driver_id) "
    "BEGIN SELECT RAISE(ABORT, 'audit_events rows are append-only'); END"
)
_AUDIT_TRIGGER_PG_FN = DDL(
    "CREATE OR REPLACE FUNCTION audit_events_no_update() RETURNS trigger AS $$ BEGIN "
    "IF NEW.id IS DISTINCT FROM OLD.id OR NEW.created_at IS DISTINCT FROM OLD.created_at "
    "OR NEW.kind IS DISTINCT FROM OLD.kind OR NEW.actor IS DISTINCT FROM OLD.actor "
    "OR NEW.lap_id IS DISTINCT FROM OLD.lap_id OR NEW.request_id IS DISTINCT FROM OLD.request_id "
    "OR NEW.detail::text IS DISTINCT FROM OLD.detail::text OR NEW.prev_mac IS DISTINCT FROM OLD.prev_mac "
    "OR NEW.mac IS DISTINCT FROM OLD.mac "
    "OR (NEW.driver_id IS NOT NULL AND NEW.driver_id IS DISTINCT FROM OLD.driver_id) THEN "
    "RAISE EXCEPTION 'audit_events rows are append-only'; END IF; RETURN NEW; END; $$ LANGUAGE plpgsql"
)
_AUDIT_TRIGGER_PG = DDL(
    "CREATE TRIGGER audit_events_no_update BEFORE UPDATE ON audit_events "
    "FOR EACH ROW EXECUTE FUNCTION audit_events_no_update()"
)
event.listen(AuditEvent.__table__, "after_create", _AUDIT_TRIGGER_SQLITE.execute_if(dialect="sqlite"))
event.listen(AuditEvent.__table__, "after_create", _AUDIT_TRIGGER_PG_FN.execute_if(dialect="postgresql"))
event.listen(AuditEvent.__table__, "after_create", _AUDIT_TRIGGER_PG.execute_if(dialect="postgresql"))


# ---------------------------------------------------------------------------------------------
# Readable links: slugs of drivers and teams, and where an old one leads after a rename
# ---------------------------------------------------------------------------------------------

class SlugRedirect(Base):
    """An earlier slug of a renamed driver or team: /driver/old-name keeps working and leads to the
    new name. Removed again when someone else takes that name."""

    __tablename__ = "slug_redirects"
    __table_args__ = (UniqueConstraint("kind", "slug", name="uq_slug_redirect"),)

    id = Column(Integer, primary_key=True)
    kind = Column(String(10), nullable=False)          # "driver" | "team"
    slug = Column(String(80), nullable=False)
    target_id = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=_utcnow)


def _keep_slug(kind: str):
    def on_set(target, value, _oldvalue, _initiator):
        from server.core.slugs import slugify

        new_slug = slugify(value) or None
        old_slug = target.slug
        if new_slug == old_slug and target.slug is not None:
            return
        target.slug = new_slug
        pending = target.__dict__.setdefault("_garage16_slug_changes", [])
        pending.append((kind, old_slug if target.id is not None else None))
    return on_set


event.listen(Driver.display_name, "set", _keep_slug("driver"))
event.listen(Team.name, "set", _keep_slug("team"))


@event.listens_for(OrmSession, "before_flush")
def _record_slug_redirects(session, _flush_context, _instances):
    """A rename leaves its old slug behind as a redirect; a slug that is somebody's name again stops
    redirecting (the current owner wins). Only objects whose name changed are looked at."""
    with session.no_autoflush:
        for obj in list(session.dirty) + list(session.new):
            changes = obj.__dict__.pop("_garage16_slug_changes", None) if isinstance(obj, (Driver, Team)) else None
            if changes:
                _redirects_for(session, obj, changes)


def _redirects_for(session, obj, changes) -> None:
    kind = changes[0][0]
    if obj.slug:
        for stale in session.query(SlugRedirect).filter_by(kind=kind, slug=obj.slug).all():
            session.delete(stale)
    for _kind, old_slug in changes:
        if not old_slug or old_slug == obj.slug:
            continue
        existing = session.query(SlugRedirect).filter_by(kind=kind, slug=old_slug).one_or_none()
        if existing is None:
            session.add(SlugRedirect(kind=kind, slug=old_slug, target_id=obj.id))
        else:
            existing.target_id = obj.id


# ---------------------------------------------------------------------------------------------
# V1.0.5 WP-G: set-up diary (a note per session) and lap-time goals (per track and car model)
# ---------------------------------------------------------------------------------------------

class SessionNote(Base):
    """A driver's note on one driving session (set-up name + free text). A session is what
    server/analysis/lap_insights.group_sessions makes of the driver's laps; it has no row of its
    own, so the note keeps the session's identity: track, car model, session type and the time of
    the session's FIRST lap (`session_start`, recorded_at). Laps that are added later at the END
    of the session do not change that; a note is found again by "the session that contains
    session_start" (server/analysis/training_history.py match_notes)."""

    __tablename__ = "session_notes"
    __table_args__ = (
        UniqueConstraint("driver_id", "track_name", "car_model", "session_type", "session_start",
                         name="uq_session_note_session"),
        Index("ix_session_notes_driver_track", "driver_id", "track_name"),
    )

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False)
    track_name = Column(String, nullable=False)
    car_model = Column(String, nullable=False)
    session_type = Column(Integer, nullable=False)
    session_start = Column(Integer, nullable=False)
    setup_name = Column(String(80), nullable=True)
    text = Column(String(2000), nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class TrackGoal(Base):
    """A driver's lap-time goal for one track and car model (laps.car_model, else laps.car_name).
    `sector_times` (optional) holds the three sector goals; then target_time is their sum."""

    __tablename__ = "track_goals"
    __table_args__ = (UniqueConstraint("driver_id", "track_name", "car_model", name="uq_track_goal"),)

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    track_name = Column(String, nullable=False)
    car_model = Column(String, nullable=False)
    target_time = Column(Float, nullable=False)
    sector_times = Column(JSON, nullable=True)
    # the driver's best valid lap on this combination when the goal was set: the progress bar runs from here
    start_time = Column(Float, nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class ReferenceLap(Base):
    """V1.1: the lap a driver keeps as his reference for one track layout and car model (laps.car_model, else
    laps.car_name). The row stays when the lap is deleted (lap_id NULL), so the pages can say so. It holds
    nothing of another driver but that lap's id."""

    __tablename__ = "reference_laps"
    __table_args__ = (UniqueConstraint("driver_id", "track_name", "car_model", name="uq_reference_lap"),)

    id = Column(Integer, primary_key=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    track_name = Column(String, nullable=False)
    car_model = Column(String, nullable=False)
    lap_id = Column(Integer, ForeignKey("laps.id", ondelete="SET NULL"), nullable=True, index=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)


class TeamRace(Base):
    """V1.2.1.1: recorded sessions looked at as ONE race of ONE car (server/analysis/team_races.py). `team_id` NULL: the
    driver's own sessions only. What makes it this car and no other that looks the same comes from the lap it was made
    with: track, car model, kind of session, when the session's clock stood at zero (`zero_at`, unix time) and, from
    client 1.2.1.1 on, the game server and the car's slot there. Laps are never copied or changed."""

    __tablename__ = "team_races"

    id = Column(Integer, primary_key=True)
    owner_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    team_id = Column(Integer, ForeignKey("teams.id"), nullable=True, index=True)
    name = Column(String(80), nullable=False)
    track_name = Column(String, nullable=False)
    car_model = Column(String, nullable=False)
    car_name = Column(String, nullable=False)          # with team, livery and number, as LMU writes it
    session_type = Column(Integer, nullable=False)
    race_server = Column(String(16), nullable=True)
    slot = Column(Integer, nullable=True)
    zero_at = Column(Float, nullable=False)
    created_at = Column(DateTime, default=_utcnow)


class TeamRacePart(Base):
    """What one driver gave into a race: his session that was running at `anchor_at` (recorded_at of a lap; no reference to
    the lap, which he may delete). Only the driver himself can add it. `proven`: LMU itself says it is the same car.
    `confirmed` false: it waits for the owner of the race and is not part of it."""

    __tablename__ = "team_race_parts"
    __table_args__ = (UniqueConstraint("race_id", "driver_id", "anchor_at", name="uq_team_race_part"),)

    id = Column(Integer, primary_key=True)
    race_id = Column(Integer, ForeignKey("team_races.id"), nullable=False, index=True)
    driver_id = Column(Integer, ForeignKey("drivers.id"), nullable=False, index=True)
    anchor_at = Column(Integer, nullable=False)
    proven = Column(Boolean, nullable=False, default=False)
    confirmed = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_utcnow)


class ReferenceTime(Base):
    """V1.1: a reference lap time from outside (server/references/ohne_speed.py). Never a record and never part of
    a ranking. `track_key` is the fixed key of that module, `pace` the race pace for 100 to 107 % (8 times)."""

    __tablename__ = "reference_times"
    __table_args__ = (UniqueConstraint("source", "car_class", "track_key", name="uq_reference_time"),)

    id = Column(Integer, primary_key=True)
    source = Column(String(32), nullable=False)
    car_class = Column(String(64), nullable=False)
    track_key = Column(String(64), nullable=False)
    track_label = Column(String(80), nullable=False)
    patch = Column(String(16), nullable=True)
    hotlap = Column(Float, nullable=True)
    pace = Column(JSON, nullable=False)
    calculated = Column(Boolean, nullable=False, default=False)
    sheet_date = Column(Date, nullable=True)
    fetched_at = Column(DateTime, nullable=False)
