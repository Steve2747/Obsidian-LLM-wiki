from __future__ import annotations

import importlib
import importlib.util
import json
import mimetypes
import re
import secrets
import sys
import threading
import webbrowser
from contextlib import contextmanager
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from socketserver import TCPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlparse

from .locations import resolve_locations
from .apply import (
    StageValidationError,
    apply_changes_with_checkpoint,
    apply_logged_operation,
    human_log_changes,
)
from .adoption import (
    AdoptionError,
    ROOT_MOLECULAR,
    adoption_setup_snapshot,
    register_adoption,
)
from .contracts import load_json
from .creation_handoff import (
    CreationHandoffError,
    prepare_creation_handoff,
)
from .decisions import DecisionError, StaleDecision, decide_case, load_case
from .git_backend import GitCheckpointError, GitStateUnsafe
from .learning import (
    LearningError,
    apply_learning_changes,
    learning_snapshot,
    plan_learning_lifecycle,
    prepare_learning_activation,
)
from .logs import index_receipt
from .molecular import prepare_molecular_surfaces
from .knowledge_index import (
    KnowledgeIndexError,
    project_knowledge_opportunities,
)
from .knowledge_practice import project_molecular_focus_map
from .knowledge_systems import explain_note_access
from .journeys import JourneyStateError, update_journey_state
from .librarian_component import (
    LibrarianComponentOperationError,
    LibrarianComponentService,
)
from .obsidian_surface import (
    STATUS_END,
    STATUS_START,
    prepare_home_status_update,
)
from .paths import rail_auth_path, review_case_path
from .product_update import ProductUpdateError, ProductUpdateService
from .rail import case_detail, rail_snapshot, source_evidence_context
from .runs import RunRecorder, load_receipts
from .review import decision_confirmation
from .revisions import (
    RevisionLedgerError,
    confirm_revision_attribution,
)
from .review_projection import (
    ReviewProjectionError,
    prepare_review_repair,
    apply_review_repair,
    consume_review_input,
    prepare_markdown_revision,
    rebuild_review_projection,
)
from .settings import (
    SettingsValidationError,
    StaleSettingsError,
    load_effective_policy,
    prepare_settings_update,
    settings_document,
)
from .sources import source_metadata
from .storage import UnsafePathError, atomic_write_json, read_json, resolve_relative
from .transactions import (
    BaseRevisionChanged,
    file_sha256,
    finalize_transaction,
)
from .undo import UndoError, undo_receipt
from .upgrade import UpgradeError
from .upgrade_resolution import (
    acknowledge_consolidation,
    acknowledge_migration,
    rollback_migration,
)


MAX_ACTION_BYTES = 64 * 1024
MAX_LOCAL_PACKAGE_BYTES = 512 * 1024 * 1024
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def persistent_rail_token(root: Path) -> str:
    """Return one untracked local credential that survives Rail restarts."""

    path = rail_auth_path(root)
    if path.is_file():
        payload = read_json(path)
        token = payload.get("token")
        if isinstance(token, str) and len(token) >= 32:
            return token
    token = secrets.token_urlsafe(32)
    atomic_write_json(path, {"schema_version": "1.0.0", "token": token})
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return token
CASE_ID_PATTERN = re.compile(r"^case_[a-f0-9]{20}$")
RECEIPT_ID_PATTERN = re.compile(r"^receipt_[a-f0-9]{32}$")
RAIL_INSTANCE_HEADER = "X-LLM-Wiki-Rail-Instance"
RESTART_PACKAGE_PREFIX = "_llm_wiki_rail_restart_"
DECISION_ID_PATTERN = re.compile(r"^decision_[a-f0-9]{24}$")
MAX_ARTIFACT_BYTES = 1024 * 1024
KNOWLEDGE_SYSTEMS_WITH_REFERENCE_RESOLUTION = {"wiki"}


class RailSecurityError(RuntimeError):
    pass


class _UnavailableExpansionService:
    """Read-only placeholder until the target-native adapter can be loaded."""

    def __init__(self, reason: str = "component service could not be loaded") -> None:
        self.reason = reason

    def status(self) -> Dict[str, Any]:
        return {
            "schema_version": "1.0.0",
            "summary": "Librarian profile setup is unavailable in this runtime.",
            "components": [],
            "message": f"Check the bundled Librarian configuration, then refresh: {self.reason}",
        }

    def _unavailable(self, *_args, **_kwargs):
        raise RuntimeError("Librarian profile setup is unavailable in this runtime")

    preview = _unavailable
    apply = _unavailable
    preview_rollback = _unavailable
    rollback = _unavailable


def _reference_values(record: Dict[str, Any], key: str) -> list[str]:
    value = record.get(key, [])
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [item for item in value if isinstance(item, str)]
    return []


def _existing_wiki_note(root: Path, relative: str) -> bool:
    if not relative.startswith("Wiki/") or not relative.endswith(".md"):
        return False
    try:
        target = resolve_relative(root, relative)
    except UnsafePathError:
        return False
    return target.is_file()


def _wiki_reference_candidates(root: Path, reference: str) -> list[str]:
    """Resolve one legacy Wiki reference without fuzzy or filesystem-wide search.

    The catalog remains the bounded navigation authority. Exact filename matches
    take precedence over exact title/alias matches, mirroring the useful part of
    Obsidian's link behavior while failing closed on collisions.
    """

    normalized = reference.strip().split("|", 1)[0].split("#", 1)[0].strip()
    if normalized.startswith("[[") and normalized.endswith("]]"):
        normalized = normalized[2:-2].strip()
    if not normalized:
        return []
    canonical = normalized if normalized.endswith(".md") else f"{normalized}.md"
    if canonical.startswith("Wiki/"):
        return [canonical] if _existing_wiki_note(root, canonical) else []

    catalog_path = root / "Wiki" / "catalog.jsonl"
    if not catalog_path.is_file() or catalog_path.is_symlink():
        return []
    records: list[Dict[str, Any]] = []
    try:
        for line in catalog_path.read_text(encoding="utf-8").splitlines():
            record = json.loads(line)
            path = record.get("path") if isinstance(record, dict) else None
            if (
                isinstance(path, str)
                and _existing_wiki_note(root, path)
            ):
                records.append(record)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []

    key = normalized.casefold()
    filename_matches = {
        record["path"]
        for record in records
        if key in {
            Path(record["path"]).name.casefold(),
            Path(record["path"]).stem.casefold(),
            record["path"][len("Wiki/") :].casefold(),
            record["path"][len("Wiki/") : -3].casefold()
            if record["path"].endswith(".md")
            else record["path"][len("Wiki/") :].casefold(),
        }
    }
    if filename_matches:
        return sorted(filename_matches)
    identity_matches = {
        record["path"]
        for record in records
        if key
        in {
            str(record.get("title") or "").strip().casefold(),
            *{
                value.strip().casefold()
                for value in _reference_values(record, "aliases")
                if value.strip()
            },
        }
    }
    return sorted(identity_matches)


def _finalize_with_log(
    root: Path,
    recorder: RunRecorder,
    verdict: str,
    reason_codes: list,
    summary: str,
    *,
    case_id: Optional[str] = None,
    terminal_state: Optional[str] = None,
    operation: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    try:
        receipt, _ = apply_logged_operation(
            root,
            recorder,
            verdict,
            reason_codes,
            summary,
            case_id=case_id,
            terminal_state=terminal_state,
            operation=operation,
        )
        return receipt
    except GitCheckpointError:
        return recorder.finalize(
            verdict,
            reason_codes,
            case_id=case_id,
            terminal_state=terminal_state,
            operation=operation,
        )


class LocalThreadingHTTPServer(ThreadingHTTPServer):
    def server_bind(self) -> None:
        # HTTPServer performs a reverse-DNS lookup here, which can add tens of
        # seconds in containers or offline networks. The rail never needs it.
        TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = host
        self.server_port = port


def _find_idempotent_decision(
    root: Path,
    case_id: str,
    idempotency_key: str,
) -> Optional[Dict[str, Any]]:
    decisions = review_case_path(root, case_id, "decisions")
    if not decisions.exists():
        return None
    for path in sorted(decisions.glob("decision_*.json")):
        decision = read_json(path)
        if decision.get("client_idempotency_key") == idempotency_key:
            return decision
    return None


def _find_idempotent_settings(
    root: Path,
    idempotency_key: str,
) -> Optional[Dict[str, Any]]:
    for receipt in load_receipts(root).values():
        operation = receipt.get("operation") or {}
        if (
            operation.get("type") == "settings_update"
            and operation.get("client_idempotency_key")
            == idempotency_key
        ):
            return receipt
    return None


class RailLocationGate:
    """Drain active requests before organization can change their paths."""

    def __init__(self) -> None:
        self.condition = threading.Condition()
        self.active_requests = 0
        self.waiting_organization = 0
        self.organizing = False

    @contextmanager
    def access(self, *, organization: bool = False):
        with self.condition:
            if organization:
                self.waiting_organization += 1
                try:
                    self.condition.wait_for(lambda: not self.active_requests and not self.organizing)
                    self.organizing = True
                finally:
                    self.waiting_organization -= 1
            else:
                self.condition.wait_for(lambda: not self.organizing and not self.waiting_organization)
                self.active_requests += 1
        try:
            yield
        finally:
            with self.condition:
                if organization:
                    self.organizing = False
                else:
                    self.active_requests -= 1
                self.condition.notify_all()


class RailApplication:
    def __init__(
        self,
        root: Path,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        token: Optional[str] = None,
        allow_remote: bool = False,
        allowed_origins: Optional[list] = None,
        update_service: Optional[ProductUpdateService] = None,
        expansion_service: Optional[Any] = None,
        restart_on_move: bool = False,
        _listener: Optional[LocalThreadingHTTPServer] = None,
    ):
        self.locations = resolve_locations(root)
        self.vault_root = self.locations.vault_root
        self.root = self.locations.library_root
        if host not in LOOPBACK_HOSTS and not allow_remote:
            raise RailSecurityError(
                "remote rail binding requires an explicit --allow-remote"
            )
        self.host = host
        self.token = token or persistent_rail_token(self.root)
        policy = load_effective_policy(self.root)
        self.allowed_origins = set(allowed_origins or policy["rail"].get("allowed_origins", []))
        self.explicit_origins = allowed_origins
        self.assets = Path(__file__).resolve().parents[2] / "rail"
        if _listener is not None:
            self.assets = self.root / "rail"
        self.update_service = update_service or ProductUpdateService(self.root)
        if expansion_service is not None:
            self.expansion_service = expansion_service
        else:
            try:
                self.expansion_service = LibrarianComponentService(self.root)
            except (OSError, RuntimeError, ValueError) as exc:
                reason = str(exc).replace(str(self.root), "<library>")
                self.expansion_service = _UnavailableExpansionService(reason)
        self.organization_plans = {}
        self.restart_notice = None
        self.restart_on_move = restart_on_move
        self.instance = secrets.token_hex(16)
        self.previous_handoff = None
        self.location_gate = RailLocationGate()
        self.server = _listener or LocalThreadingHTTPServer((host, port), self._handler_type())
        bound_host, bound_port = self.server.server_address[:2]
        display_host = "127.0.0.1" if bound_host in {"0.0.0.0", "::"} else bound_host
        self.origin = f"http://{display_host}:{bound_port}"
        self.allowed_origins.add(self.origin)
        self.url = f"{self.origin}/?token={self.token}&surface=browser"
        self.obsidian_url = (
            f"{self.origin}/?token={self.token}&surface=obsidian"
        )
        self.thread: Optional[threading.Thread] = None

    def require_location_restart(self, result: Dict[str, Any]) -> Dict[str, Any]:
        plan = result["plan"]
        phase = result.get("phase")
        expected = plan["location_effects"]["after" if phase == "finalized" else "before"]
        anchor = self.vault_root
        if plan["operation"] == "vault_rename" and not anchor.exists():
            anchor = Path(expected["vault"])
        try:
            current = resolve_locations(anchor)
            verified = resolve_locations(current.library_root) == current
        except (OSError, ValueError):
            current, verified = None, False
        if verified and (current.library_root / "Schema/librarian-policy.json").is_file() and (
            current.vault_root, current.library_root, current.library_id
        ) == (
            self.vault_root, self.root, self.locations.library_id
        ):
            return {"restart_required": False, "current_library_root": str(current.library_root)}
        if not verified or (str(current.vault_root), str(current.library_root), current.library_id) != (
            expected["vault"], expected["root"], expected["library_id"]
        ):
            self.restart_notice = {
                "restart_required": True, "phase": "recovery_required",
                "error": "The recorded operation returned, but the current Library location could not be verified. Use the trusted launcher to check the current location.",
            }
            return self.restart_notice
        destination = current.library_root
        notice = {
            "restart_required": True,
            "phase": phase,
            "operation": plan["operation"],
            "destination": str(destination),
            "vault": str(current.vault_root),
            "library_id": current.library_id,
            "receipt_id": result.get("rollback_receipt_id" if phase == "rolled_back" else "receipt_id"),
            "restart_status": "starting" if self.restart_on_move else "manual",
        }
        # Static assets may have moved with the installation. Keep data APIs
        # pinned to the retired process, including its update/profile services.
        try:
            relative_assets = self.assets.relative_to(self.root)
        except ValueError:
            pass
        else:
            self.assets = destination / relative_assets
        self.organization_plans.clear()
        self.restart_notice = {
            **notice,
            "error": "Decision Studio is reconnecting from the new Library folder." if self.restart_on_move
            else "Close this Studio server and reopen from the displayed Library folder.",
        }
        return notice

    def finish_location_restart(self) -> None:
        notice = self.restart_notice
        if not notice or notice.get("restart_status") != "starting":
            return
        package = RESTART_PACKAGE_PREFIX + self.instance
        try:
            destination = Path(notice["destination"])
            current = resolve_locations(Path(notice["vault"]))
            if current.library_root != destination or current.library_id != notice["library_id"]:
                raise RailSecurityError("Current Library identity changed during startup")
            module = self._load_restart_package(package, destination)
            replacement = module.RailApplication(
                destination, host=self.host,
                token=self.token, allow_remote=self.host not in LOOPBACK_HOSTS,
                allowed_origins=self.explicit_origins, restart_on_move=True,
                _listener=self.server,
            )
            if (replacement.vault_root != Path(notice["vault"])
                    or replacement.root != Path(notice["destination"])
                    or replacement.locations.library_id != notice["library_id"]):
                raise RailSecurityError("Current Library location changed during startup")
            for name in ("index.html", "rail.js", "rail.css"):
                if not (replacement.assets / name).is_file():
                    raise RailSecurityError("Decision Studio files are missing")
            module.rail_snapshot(replacement.root)
            module.settings_document(replacement.root)
            if resolve_locations(replacement.vault_root) != current:
                raise RailSecurityError("Current Library identity changed during startup")
        except Exception:
            # Keep the retired listener available for the authenticated fallback.
            # Startup errors can contain paths or credentials, so do not log them.
            self._discard_restart_package(package)
            self.restart_notice = {
                **notice, "restart_status": "failed",
                "error": "The move finished. Decision Studio could not reconnect automatically.",
            }
            return
        replacement.previous_handoff = (self.instance, notice)
        self.server.RequestHandlerClass = replacement._handler_type()
        if __package__.startswith(RESTART_PACKAGE_PREFIX):
            self._discard_restart_package(__package__)

    @staticmethod
    def _load_restart_package(package: str, destination: Path):
        # The code itself moved. A fresh namespace keeps lazy imports and
        # runtime-relative schemas/tools on the same verified Library root.
        from .locations import contained
        package_dir = contained(destination, "scripts/librarian")
        spec = importlib.util.spec_from_file_location(
            package, package_dir / "__init__.py", submodule_search_locations=[str(package_dir)],
        )
        if spec is None or spec.loader is None:
            raise RailSecurityError("Decision Studio runtime package is missing")
        runtime = importlib.util.module_from_spec(spec)
        sys.modules[package] = runtime
        spec.loader.exec_module(runtime)
        return importlib.import_module(package + ".rail_server")

    @staticmethod
    def _discard_restart_package(package: str) -> None:
        for name in tuple(sys.modules):
            if name == package or name.startswith(package + "."):
                sys.modules.pop(name, None)

    def _handler_type(self):
        application = self

        class Handler(BaseHTTPRequestHandler):
            server_version = "LLMWikiRail/2"

            def log_message(self, format: str, *args) -> None:
                return

            def _headers(self, status: int, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("X-Frame-Options", "DENY")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header(
                    "Content-Security-Policy",
                    "default-src 'self'; script-src 'self'; style-src 'self'; "
                    "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'",
                )

            def _json(self, status: int, payload: Dict[str, Any]) -> None:
                body = json.dumps(
                    payload,
                    ensure_ascii=False,
                    sort_keys=True,
                    separators=(",", ":"),
                ).encode("utf-8")
                self._headers(status, "application/json; charset=utf-8")
                if 200 <= status < 300:
                    self.send_header(RAIL_INSTANCE_HEADER, application.instance)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def _authorized(self) -> bool:
                parsed = urlparse(self.path)
                query_token = parse_qs(parsed.query).get("token", [None])[0]
                authorization = self.headers.get("Authorization", "")
                bearer = authorization[7:] if authorization.startswith("Bearer ") else None
                candidate = bearer or query_token
                return bool(
                    candidate
                    and secrets.compare_digest(candidate, application.token)
                )

            def _origin_allowed(self, required: bool = False) -> bool:
                origin = self.headers.get("Origin")
                if not origin:
                    return not required
                return origin in application.allowed_origins

            def _location_paused(self, *, require_current_for_write: bool = False) -> bool:
                notice = application.restart_notice
                previous = application.previous_handoff
                supplied = self.headers.get_all(RAIL_INSTANCE_HEADER) or []
                instance = supplied[0] if len(supplied) == 1 else None
                # The bearer survives a handoff. Every write to the replacement
                # must identify the current Rail, even from older clients.
                requires_instance = require_current_for_write and previous is not None
                if not notice and (supplied or requires_instance) and instance != application.instance:
                    notice = previous[1] if previous and previous[0] == instance else {
                        "error": "Read the current Studio session before sending changes. Reload this tab to continue."
                    }
                if notice:
                    self._json(HTTPStatus.CONFLICT, notice)
                return bool(notice)

            def _asset(self, rel: str) -> None:
                target = (application.assets / rel).resolve()
                try:
                    target.relative_to(application.assets.resolve())
                except ValueError:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                    return
                if not target.is_file():
                    self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                    return
                body = target.read_bytes()
                media = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
                self._headers(HTTPStatus.OK, f"{media}; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                parsed = urlparse(self.path)
                if parsed.path in {"/rail.css", "/rail.js"}:
                    with application.location_gate.access():
                        self._asset(parsed.path.lstrip("/"))
                    return
                # The shell is static and contains no vault data. Serving it
                # without a bearer token lets a previously authorized Obsidian
                # Web Viewer refresh the clean URL; every data API below stays
                # token- and origin-protected.
                if parsed.path == "/":
                    with application.location_gate.access():
                        self._asset("index.html")
                    return
                if not self._authorized():
                    self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid rail token"})
                    return
                if not self._origin_allowed(required=False):
                    self._json(HTTPStatus.FORBIDDEN, {"error": "origin rejected"})
                    return
                with application.location_gate.access():
                    if not self._location_paused():
                        self._get_data(parsed)

            def _get_data(self, parsed) -> None:
                if parsed.path == "/api/health":
                    current = resolve_locations(application.root)
                    if application.previous_handoff and (
                        (current.vault_root, current.library_root, current.library_id) != (
                            application.vault_root, application.root, application.locations.library_id
                        ) or not (application.root / "Schema/librarian-policy.json").is_file()
                    ):
                        self._json(HTTPStatus.CONFLICT, {"error": "The current Library location changed. Reopen Decision Studio."})
                        return
                    self._json(
                        HTTPStatus.OK,
                        {
                            "status": "ok",
                            "service": "agentic-librarian-rail",
                            "vault": current.vault_root.name,
                            **({
                                "handoff_receipt": application.previous_handoff[1]["receipt_id"],
                                "library_root": str(application.root),
                            } if application.previous_handoff else {}),
                        },
                    )
                elif parsed.path == "/api/state":
                    self._json(HTTPStatus.OK, rail_snapshot(application.root))
                elif parsed.path == "/api/update":
                    try:
                        payload = application.update_service.status()
                    except ProductUpdateError as exc:
                        self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
                    else:
                        self._json(HTTPStatus.OK, payload)
                elif parsed.path == "/api/expansions":
                    try:
                        payload = application.expansion_service.status()
                    except (OSError, RuntimeError, ValueError) as exc:
                        self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
                    else:
                        self._json(HTTPStatus.OK, payload)
                elif parsed.path == "/api/settings":
                    self._json(
                        HTTPStatus.OK,
                        settings_document(application.root),
                    )
                elif parsed.path == "/api/adoptions":
                    try:
                        payload = adoption_setup_snapshot(application.root)
                    except AdoptionError as exc:
                        self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    else:
                        self._json(HTTPStatus.OK, payload)
                elif parsed.path == "/api/explore":
                    query = parse_qs(parsed.query)
                    collection_id = query.get("collection", [None])[0]
                    knowledge_system = query.get("system", [None])[0]
                    try:
                        limit = int(query.get("limit", ["12"])[0])
                        offset = int(query.get("offset", ["0"])[0])
                        policy = load_effective_policy(application.root)
                        payload = project_knowledge_opportunities(
                            application.root,
                            policy["knowledge_systems"],
                            collection_id=collection_id,
                            knowledge_system=knowledge_system,
                            limit=limit,
                            offset=offset,
                        )
                    except (KnowledgeIndexError, TypeError, ValueError) as exc:
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": str(exc)},
                        )
                    else:
                        self._json(HTTPStatus.OK, payload)
                elif parsed.path == "/api/molecular-map":
                    try:
                        policy = load_effective_policy(application.root)
                        payload = project_molecular_focus_map(
                            application.root,
                            policy["knowledge_systems"],
                        )
                    except (KnowledgeIndexError, TypeError, ValueError) as exc:
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": str(exc)},
                        )
                    else:
                        self._json(HTTPStatus.OK, payload)
                elif parsed.path == "/api/access":
                    rel = parse_qs(parsed.query).get("path", [None])[0]
                    if not isinstance(rel, str) or not rel.strip():
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "one vault-relative note path is required"},
                        )
                        return
                    policy = load_effective_policy(application.root)
                    self._json(
                        HTTPStatus.OK,
                        explain_note_access(
                            application.root,
                            policy["knowledge_systems"],
                            rel,
                            external_model_processing=policy.get(
                                "privacy", {}
                            ).get("external_model_processing", "allow"),
                        ),
                    )
                elif parsed.path == "/api/knowledge/resolve":
                    query = parse_qs(parsed.query)
                    knowledge_system = query.get("system", ["wiki"])[0]
                    reference = query.get("ref", [None])[0]
                    if knowledge_system not in KNOWLEDGE_SYSTEMS_WITH_REFERENCE_RESOLUTION:
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "unsupported knowledge system"},
                        )
                        return
                    if not isinstance(reference, str) or not reference.strip():
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "one knowledge reference is required"},
                        )
                        return
                    candidates = _wiki_reference_candidates(
                        application.root,
                        reference,
                    )
                    if not candidates:
                        self._json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "knowledge reference unavailable"},
                        )
                        return
                    if len(candidates) > 1:
                        self._json(
                            HTTPStatus.CONFLICT,
                            {"error": "knowledge reference is ambiguous"},
                        )
                        return
                    self._json(
                        HTTPStatus.OK,
                        {
                            "knowledge_system": knowledge_system,
                            "path": candidates[0],
                            "resolution": "exact",
                        },
                    )
                elif parsed.path == "/api/artifact":
                    query = parse_qs(parsed.query)
                    rel = query.get("path", [None])[0]
                    case_id = query.get("case", [None])[0]
                    if case_id is not None and not CASE_ID_PATTERN.fullmatch(case_id):
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "invalid case ID"},
                        )
                        return
                    guide_path = (
                        isinstance(rel, str)
                        and (
                            rel == "Start Here.md"
                            or rel.startswith("docs/v2/")
                        )
                    )
                    if not isinstance(rel, str) or not (
                        rel.startswith(("Raw/", "Review/", "Wiki/"))
                        or guide_path
                    ):
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "invalid artifact path"},
                        )
                        return
                    policy = load_effective_policy(application.root)
                    restricted = [
                        str(item).rstrip("/")
                        for item in (
                            policy.get("privacy", {}).get(
                                "restricted_paths",
                                [],
                            )
                        )
                        if isinstance(item, str)
                    ]
                    if any(
                        rel == prefix
                        or rel.startswith(prefix + "/")
                        for prefix in restricted
                    ):
                        self._json(
                            HTTPStatus.FORBIDDEN,
                            {"error": "artifact is policy-restricted"},
                        )
                        return
                    try:
                        target = resolve_relative(application.root, rel)
                    except UnsafePathError:
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "invalid artifact path"},
                        )
                        return
                    if (
                        not target.is_file()
                        or target.stat().st_size > MAX_ARTIFACT_BYTES
                    ):
                        self._json(
                            HTTPStatus.NOT_FOUND,
                            {"error": "artifact unavailable"},
                        )
                        return
                    try:
                        content = target.read_text(encoding="utf-8")
                    except UnicodeDecodeError:
                        self._json(
                            HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                            {"error": "artifact is not UTF-8 text"},
                        )
                        return
                    payload: Dict[str, Any] = {"path": rel, "content": content}
                    if rel.startswith("Raw/"):
                        metadata = source_metadata(application.root, target)
                        payload["source"] = {
                            "title": metadata["title"],
                            "source_type": metadata["source_type"],
                            "locator": metadata["locator"],
                            "creator": metadata["creator"],
                        }
                        if case_id is not None:
                            try:
                                detail = case_detail(application.root, case_id)
                            except FileNotFoundError:
                                self._json(
                                    HTTPStatus.NOT_FOUND,
                                    {"error": "case not found"},
                                )
                                return
                            payload["evidence_context"] = source_evidence_context(
                                detail,
                                rel,
                                content,
                            )
                    self._json(HTTPStatus.OK, payload)
                elif parsed.path.startswith("/api/cases/"):
                    case_id = parsed.path[len("/api/cases/") :]
                    if not CASE_ID_PATTERN.fullmatch(case_id):
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid case ID"})
                        return
                    try:
                        payload = case_detail(application.root, case_id)
                    except FileNotFoundError:
                        self._json(HTTPStatus.NOT_FOUND, {"error": "case not found"})
                    else:
                        self._json(HTTPStatus.OK, payload)
                else:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})

            def do_POST(self) -> None:
                parsed = urlparse(self.path)
                if not self._authorized():
                    self._json(HTTPStatus.UNAUTHORIZED, {"error": "invalid rail token"})
                    return
                if not self._origin_allowed(required=True):
                    self._json(HTTPStatus.FORBIDDEN, {"error": "origin rejected"})
                    return
                with application.location_gate.access(organization=parsed.path == "/api/organization"):
                    if not self._location_paused(require_current_for_write=True):
                        self._post_data(parsed)

            def _post_data(self, parsed) -> None:
                is_decision = (
                    parsed.path.startswith("/api/cases/")
                    and parsed.path.endswith("/decide")
                )
                is_markdown_sync = (
                    parsed.path.startswith("/api/cases/")
                    and parsed.path.endswith("/sync-markdown")
                )
                is_markdown_repair = parsed.path.startswith("/api/cases/") and parsed.path.endswith("/repair-markdown")
                is_activation = (
                    parsed.path.startswith("/api/cases/")
                    and parsed.path.endswith("/activate")
                )
                is_undo = (
                    parsed.path.startswith("/api/receipts/")
                    and parsed.path.endswith("/undo")
                )
                is_guidance = (
                    parsed.path.startswith("/api/guidance/")
                    and parsed.path.endswith("/manage")
                )
                is_consolidation_choice = parsed.path == "/api/migration/consolidation-choice"
                is_organization = parsed.path == "/api/organization"
                is_isolation = parsed.path == "/api/isolation"
                is_settings = parsed.path == "/api/settings"
                is_handoff = parsed.path == "/api/handoff"
                is_adoption = parsed.path == "/api/adoptions/register"
                is_migration_ack = (
                    parsed.path == "/api/migration/acknowledge"
                )
                is_migration_rollback = (
                    parsed.path == "/api/migration/rollback"
                )
                is_journey = parsed.path == "/api/journeys"
                is_revision_attribution = (
                    parsed.path == "/api/revisions/attribute"
                )
                is_local_update_upload = (
                    parsed.path == "/api/update/stage-local"
                )
                is_expansion = parsed.path in {
                    "/api/expansions/preview",
                    "/api/expansions/apply",
                    "/api/expansions/rollback-preview",
                    "/api/expansions/rollback",
                    "/api/expansions/recovery-preview",
                    "/api/expansions/recover",
                }
                is_update = parsed.path in {
                    "/api/update/check",
                    "/api/update/authorize",
                    "/api/update/stage",
                    "/api/update/cancel",
                    "/api/update/preview",
                    "/api/update/install",
                    "/api/update/rollback",
                    "/api/update/restore",
                    "/api/update/resume",
                }
                if not (
                    is_decision
                    or is_markdown_sync
                    or is_markdown_repair
                    or is_activation
                    or is_undo
                    or is_guidance
                    or is_settings
                    or is_isolation
                    or is_organization
                    or is_consolidation_choice
                    or is_handoff
                    or is_adoption
                    or is_migration_ack
                    or is_migration_rollback
                    or is_journey
                    or is_revision_attribution
                    or is_local_update_upload
                    or is_update
                    or is_expansion
                ):
                    self._json(HTTPStatus.NOT_FOUND, {"error": "not found"})
                    return
                if is_local_update_upload:
                    self._handle_local_update_upload()
                    return
                if not self.headers.get("Content-Type", "").startswith("application/json"):
                    self._json(HTTPStatus.UNSUPPORTED_MEDIA_TYPE, {"error": "JSON required"})
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if length <= 0 or length > MAX_ACTION_BYTES:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid action size"})
                    return
                try:
                    action = json.loads(self.rfile.read(length))
                except (json.JSONDecodeError, UnicodeDecodeError):
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid JSON"})
                    return
                if not isinstance(action, dict):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "JSON action must be an object"},
                    )
                    return
                from .organization import pending_organization
                if not is_organization and pending_organization(application.root):
                    self._json(HTTPStatus.CONFLICT,{'error':'Recover interrupted organization before other actions'})
                    return
                if is_undo:
                    receipt_id = parsed.path.split("/")[3]
                    self._handle_undo(receipt_id, action)
                    return
                if is_update:
                    self._handle_product_update(
                        parsed.path.rsplit("/", 1)[-1], action
                    )
                    return
                if is_expansion:
                    self._handle_expansion(
                        parsed.path.rsplit("/", 1)[-1], action
                    )
                    return
                if is_consolidation_choice:
                    try:
                        if set(action) != {"upgrade_id", "choice"}:
                            raise ValueError("An upgrade and one consolidation choice are required.")
                        result = acknowledge_consolidation(application.root, action["upgrade_id"], action["choice"])
                    except (ValueError, OSError) as exc:
                        self._json(HTTPStatus.CONFLICT, {"error": str(exc)})
                    else:
                        self._json(HTTPStatus.OK, result)
                    return
                if is_organization:
                    from .organization import OrganizationService
                    from .transactions import TransactionError
                    if set(action)-{'action','operation','destination','source_vault','source_roots','remap_references','quiesced','plan_id','component','choice','home'} or action.get('action') not in {'preview','apply','recover','rollback','check','repair-preview','setup-preview','cleanup-preview'}:
                        self._json(HTTPStatus.BAD_REQUEST,{'error':'Choose preview, exact-plan apply, recover or rollback'})
                        return
                    try:
                        service=OrganizationService(application.vault_root,profile_context=getattr(application.expansion_service,'relocation_context',None))
                        if action['action']=='cleanup-preview':
                            result=service.preview_cleanup(action.get('plan_id'),quiesced=action.get('quiesced') is True)
                            if len(application.organization_plans)>=16:application.organization_plans.clear()
                            application.organization_plans[result['plan_id']]=result
                        elif action['action']=='setup-preview':
                            result=service.preview_component(action.get('component'),action.get('choice'),destination=action.get('destination') or None,home=action.get('home') or None,quiesced=action.get('quiesced') is True)
                            if len(application.organization_plans)>=16:application.organization_plans.clear()
                            application.organization_plans[result['plan_id']]=result
                        elif action['action'] in {'check','repair-preview'}:
                            roots=action.get('source_roots',[])
                            if not isinstance(roots,list) or any(not isinstance(v,str) for v in roots):raise ValueError('Select explicit reference paths')
                            result=service.connection_check(selected_paths=roots,plan_id=action.get('plan_id'))[0] if action['action']=='check' else service.preview_connection_repair(selected_paths=roots,plan_id=action.get('plan_id'),quiesced=action.get('quiesced') is True)[0]
                            if action['action']=='repair-preview':application.organization_plans[result['plan_id']]=result
                        elif action['action']=='preview':
                            roots=action.get('source_roots',[])
                            if not isinstance(roots,list) or any(not isinstance(v,str) for v in roots):raise ValueError('Source roots must be a list of paths')
                            if not isinstance(action.get('remap_references',False),bool):raise ValueError('Reference remapping must be explicitly true or false')
                            result=service.preview(action.get('operation','notes_copy'),destination=action.get('destination','Human/Notes'),source_vault=action.get('source_vault') or None,source_roots=roots,remap=action.get('remap_references',False),quiesced=action.get('quiesced') is True)
                            if len(application.organization_plans)>=16:application.organization_plans.clear()
                            application.organization_plans[result['plan_id']]=result
                        elif action['action']=='apply':
                            plan=application.organization_plans.get(action.get('plan_id'))
                            if not plan:raise ValueError('Preview this exact plan in the current session first')
                            result=service.apply(plan)
                        else:
                            result=service.recover(action.get('plan_id')) if action['action']=='recover' else service.rollback(action.get('plan_id'),quiesced=action.get('quiesced') is True)
                        if action["action"] in {"apply", "recover", "rollback"} and result.get("plan", {}).get("operation") in {
                            "vault_rename", "library_consolidation", "library_relocation", "library_reconnect"
                        }:
                            result = {**result, **application.require_location_restart(result)}
                        try:
                            self._json(HTTPStatus.OK,result)
                        finally:
                            application.finish_location_restart()
                    except ImportError:
                        self._json(HTTPStatus.CONFLICT,{'status':'blocked','error':'Setup files are missing or incomplete. Restore the complete packaged Library kit and restart the local server.'})
                    except (ValueError,OSError,TransactionError,TypeError) as exc:
                        if not (application.root / "Schema/librarian-policy.json").is_file():
                            application.restart_notice = {
                                "restart_required": True, "phase": "recovery_required",
                                "error": "The Library move was interrupted. Close this server and use organization recovery from the trusted launcher.",
                            }
                        failure = {"error": str(exc)}
                        if application.restart_notice:
                            failure = {**application.restart_notice, "detail": str(exc)}
                        self._json(HTTPStatus.CONFLICT, {"status": "blocked", **failure})
                    return
                if is_isolation:
                    from .isolation import preview_runtime, launch_runtime
                    if set(action) - {"action", "plan_id"} or action.get("action") not in {"preview", "apply"}:
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "Choose preview or exact-plan apply"})
                        return
                    if action["action"] == "apply" and not re.fullmatch(r"[a-f0-9]{64}", str(action.get("plan_id", ""))):
                        self._json(HTTPStatus.BAD_REQUEST, {"error": "Exact runtime plan required"})
                        return
                    try:
                        output = preview_runtime(application.root) if action["action"] == "preview" else launch_runtime(application.root, action["plan_id"])
                        self._json(HTTPStatus.OK, output)
                    except (ValueError, OSError) as exc:
                        self._json(HTTPStatus.CONFLICT, {"status": "setup_required", "runtime_protection_verified": False, "error": str(exc)})
                    return
                if is_settings:
                    self._handle_settings(action)
                    return
                if is_handoff:
                    self._handle_creation_handoff(action)
                    return
                if is_adoption:
                    self._handle_adoption(action)
                    return
                if is_migration_ack:
                    self._handle_migration_acknowledgement(action)
                    return
                if is_migration_rollback:
                    self._handle_migration_rollback(action)
                    return
                if is_journey:
                    self._handle_journey(action)
                    return
                if is_revision_attribution:
                    self._handle_revision_attribution(action)
                    return
                if is_guidance:
                    guidance_id = parsed.path.split("/")[3]
                    self._handle_guidance(
                        guidance_id,
                        action,
                    )
                    return
                case_id = parsed.path.split("/")[3]
                if not CASE_ID_PATTERN.fullmatch(case_id):
                    self._json(HTTPStatus.BAD_REQUEST, {"error": "invalid case ID"})
                    return
                if is_activation:
                    self._handle_learning_activation(case_id, action)
                elif is_markdown_repair:
                    self._handle_markdown_repair(case_id, action)
                elif is_markdown_sync:
                    self._handle_markdown_revision(case_id, action)
                else:
                    self._handle_decision(case_id, action)

            def _handle_local_update_upload(self) -> None:
                if not self.headers.get("Content-Type", "").startswith(
                    "application/zip"
                ):
                    self._json(
                        HTTPStatus.UNSUPPORTED_MEDIA_TYPE,
                        {"error": "signed ZIP required"},
                    )
                    return
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError:
                    length = 0
                if length <= 0 or length > MAX_LOCAL_PACKAGE_BYTES:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid package size"},
                    )
                    return
                import_root = resolve_relative(
                    application.root,
                    f".wanderloots-llm-wiki/runtime/product-update/local-imports",
                )
                import_root.mkdir(parents=True, exist_ok=True)
                selected = import_root / ("selected-" + secrets.token_hex(16) + ".zip")
                remaining = length
                try:
                    with selected.open("xb") as handle:
                        while remaining:
                            chunk = self.rfile.read(min(1024 * 1024, remaining))
                            if not chunk:
                                raise ProductUpdateError(
                                    "selected package ended before its declared size"
                                )
                            handle.write(chunk)
                            remaining -= len(chunk)
                    output = application.update_service.stage_local_package(selected)
                except (OSError, ProductUpdateError) as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "update": application.update_service.status(),
                        },
                    )
                    return
                finally:
                    selected.unlink(missing_ok=True)
                self._json(
                    HTTPStatus.OK,
                    {"result": output, "update": application.update_service.status()},
                )

            def _handle_expansion(
                self, action: str, request: Dict[str, Any]
            ) -> None:
                expected = (
                    {"component_id", "plan_id", "action"}
                    if action == "apply"
                    else {"component_id", "plan_id"}
                    if action in {"rollback", "recover"}
                    else {"component_id", "action"}
                    if action == "preview"
                    else {"component_id", "action"}
                )
                connection_fields = {"connection"} if action in {"preview", "apply"} and "connection" in request else set()
                if set(request) != expected | connection_fields:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"{action} requires exactly {sorted(expected)}"},
                    )
                    return
                if any(
                    not isinstance(request.get(field), str)
                    or not request[field].strip()
                    for field in expected
                ):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "expansion action fields must be non-empty strings"},
                    )
                    return
                component_id = request["component_id"]
                service = application.expansion_service
                try:
                    if action == "preview":
                        output = service.preview(component_id, request["action"], **({"connection": request["connection"]} if "connection" in request else {}))
                    elif action == "rollback-preview":
                        if request["action"] != "rollback":
                            raise ValueError("rollback preview action must be rollback")
                        output = service.preview_rollback(component_id)
                    elif action == 'recovery-preview':
                        if request['action'] != 'recover':
                            raise ValueError('recovery preview action must be recover')
                        output = service.preview_recovery(component_id)
                    elif action == 'recover':
                        output = service.recover(component_id, request['plan_id'])
                    elif action == "apply":
                        output = service.apply(
                            component_id,
                            request["plan_id"],
                            requested_action=request["action"],
                            **({"connection": request["connection"]} if "connection" in request else {}),
                        )
                    else:
                        output = service.rollback(component_id, request["plan_id"])
                    status = service.status()
                except LibrarianComponentOperationError as exc:
                    payload = exc.to_dict()
                    payload["expansions"] = service.status()
                    self._json(HTTPStatus.CONFLICT, payload)
                    return
                except (OSError, RuntimeError, ValueError) as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": str(exc), "expansions": service.status()},
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {"result": output, "plan": output, "expansions": status},
                )

            def _handle_product_update(
                self, action: str, request: Dict[str, Any]
            ) -> None:
                service = application.update_service
                if action == "install":
                    if set(request) - {"create_vault_snapshot"} or not isinstance(
                        request.get("create_vault_snapshot", True), bool
                    ):
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {
                                "error": (
                                    "install accepts one boolean "
                                    "create_vault_snapshot field"
                                )
                            },
                        )
                        return
                elif action == "restore":
                    if (
                        set(request) != {"snapshot_id"}
                        or not isinstance(request.get("snapshot_id"), str)
                        or not request["snapshot_id"]
                    ):
                        self._json(
                            HTTPStatus.BAD_REQUEST,
                            {"error": "restore requires exactly one snapshot_id"},
                        )
                        return
                elif request:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "this update action accepts no fields"},
                    )
                    return
                try:
                    if action == "check":
                        output = service.check()
                    elif action == "authorize":
                        output = service.begin_authorization()
                    elif action == "stage":
                        output = service.finish_authorization_and_stage()
                    elif action == "cancel":
                        output = service.cancel_authorization()
                    elif action == "preview":
                        output = service.preview()
                    elif action == "install":
                        output = service.install(
                            create_snapshot=request.get(
                                "create_vault_snapshot", True
                            )
                        )
                    elif action == "rollback":
                        output = service.rollback()
                    elif action == "restore":
                        output = service.restore_snapshot(
                            snapshot_id=request["snapshot_id"]
                        )
                    else:
                        output = service.resume()
                except (OSError, ProductUpdateError, RuntimeError, ValueError) as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": str(exc), "update": service.status()},
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {"result": output, "update": service.status()},
                )

            def _handle_journey(self, action: Dict[str, Any]) -> None:
                if set(action) != {"journey", "action"}:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "guide update requires exactly journey and action"},
                    )
                    return
                try:
                    update_journey_state(
                        application.root,
                        journey=action["journey"],
                        action=action["action"],
                    )
                    payload = rail_snapshot(application.root)["journeys"]
                except (JourneyStateError, KeyError, OSError, TypeError, ValueError) as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._json(HTTPStatus.OK, payload)

            def _handle_revision_attribution(
                self, action: Dict[str, Any]
            ) -> None:
                if set(action) != {
                    "observation_id",
                    "actor",
                    "idempotency_key",
                }:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "revision attribution requires exactly "
                                "observation_id, actor, and idempotency_key"
                            )
                        },
                    )
                    return
                try:
                    confirm_revision_attribution(
                        application.root,
                        observation_id=action["observation_id"],
                        actor=action["actor"],
                        client_idempotency_key=action["idempotency_key"],
                    )
                    payload = rail_snapshot(application.root)[
                        "revision_attribution"
                    ]
                except (RevisionLedgerError, KeyError, OSError, TypeError, ValueError) as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._json(HTTPStatus.OK, payload)

            def _handle_creation_handoff(
                self, action: Dict[str, Any]
            ) -> None:
                required = {
                    "destination_collection_id",
                    "destination_shape",
                    "title",
                    "idempotency_key",
                    "subjects",
                }
                optional = {"opportunity", "guiding_question"}
                if not required.issubset(action) or set(action) - required - optional:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "creation handoff requires exactly its destination, "
                                "title, idempotency key, and selected subjects"
                            )
                        },
                    )
                    return
                try:
                    effective = load_effective_policy(application.root)
                    result = prepare_creation_handoff(
                        application.root,
                        effective["knowledge_systems"],
                        subjects=action["subjects"],
                        destination_collection_id=action[
                            "destination_collection_id"
                        ],
                        destination_shape=action["destination_shape"],
                        title=action["title"],
                        client_idempotency_key=action["idempotency_key"],
                        opportunity=action.get("opportunity"),
                        guiding_question=action.get("guiding_question"),
                    )
                except (CreationHandoffError, KeyError, TypeError) as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._json(HTTPStatus.OK, result)

            def _handle_adoption(self, action: Dict[str, Any]) -> None:
                if set(action) != {
                    "source_root",
                    "enable_creation",
                    "idempotency_key",
                }:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "adoption requires root, creation choice, and idempotency key"},
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "idempotency key must be at least 12 characters"},
                    )
                    return
                if not isinstance(action.get("enable_creation"), bool):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "enable_creation must be true or false"},
                    )
                    return
                try:
                    result = register_adoption(
                        application.root,
                        ROOT_MOLECULAR,
                        action["source_root"],
                        enable_creation=action["enable_creation"],
                    )
                except (AdoptionError, KeyError, TypeError) as exc:
                    self._json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
                    return
                self._json(HTTPStatus.OK, result)

            def _handle_markdown_repair(self, case_id: str, action: Dict[str, Any]) -> None:
                if set(action) != {'operation'} and set(action) != {'operation', 'plan_sha256'}:
                    self._json(HTTPStatus.BAD_REQUEST, {'error': 'repair requires preview or an exact confirmed plan'})
                    return
                if action.get('operation') not in {'preview', 'apply'}:
                    self._json(HTTPStatus.BAD_REQUEST, {'error': 'choose preview or apply'})
                    return
                recorder = None
                try:
                    plan = prepare_review_repair(application.root, case_id)
                    if action['operation'] == 'preview':
                        self._json(HTTPStatus.OK, plan)
                        return
                    if action.get('plan_sha256') != plan['plan_sha256']:
                        raise ReviewProjectionError('Review repair preview changed; inspect the current plan again')
                    recorder = RunRecorder.start(application.root, goal=f'repair Review projection {case_id}',
                        mode='review-first', trigger='rail', backend='filesystem',
                        invoker={'integration': 'browser-rail-repair', 'agent': 'human-review', 'model': 'none'})
                    output = apply_review_repair(application.root, recorder, case_id, plan['plan_sha256'])
                    self._json(HTTPStatus.OK, output)
                except (OSError, ValueError, GitStateUnsafe) as exc:
                    receipt = recorder.finalize('held', ['REVIEW_INPUT_STALE'], case_id=case_id,
                        operation={'type': 'review_projection_repair', 'status': 'held'}) if recorder else None
                    self._json(HTTPStatus.CONFLICT, {'error': str(exc), 'receipt': receipt})

            def _handle_markdown_revision(
                self,
                case_id: str,
                action: Dict[str, Any],
            ) -> None:
                required = {
                    "expected_revision",
                    "etag",
                    "proposal_revision",
                    "idempotency_key",
                    "actor",
                }
                if set(action) != required:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "Markdown revision requires exactly: "
                                + ", ".join(sorted(required))
                            )
                        },
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "idempotency_key must be at least 12 characters"},
                    )
                    return
                replay = _find_idempotent_decision(
                    application.root,
                    case_id,
                    key,
                )
                if replay:
                    self._json(
                        HTTPStatus.OK,
                        {
                            "idempotent_replay": True,
                            "decision": replay,
                            "case": case_detail(
                                application.root,
                                case_id,
                            )["case"],
                        },
                    )
                    return
                try:
                    current = case_detail(
                        application.root,
                        case_id,
                    )["case"]
                except FileNotFoundError:
                    self._json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "case not found"},
                    )
                    return
                guard = current.get("interaction_guard") or {}
                if guard.get("state") != "markdown_pending":
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": (
                                "no complete Obsidian proposal edit is waiting "
                                "for revision preparation"
                            ),
                            "case": current,
                        },
                    )
                    return
                if action["proposal_revision"] != current["proposal_revision"]:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "proposal revision changed",
                            "stale": True,
                            "case": current,
                        },
                    )
                    return
                try:
                    raw_revision = action['expected_revision']
                    if type(raw_revision) is not int and not (isinstance(raw_revision, str) and re.fullmatch(r'[0-9]+', raw_revision)):
                        raise ValueError('expected revision is not an integer')
                    expected_revision = int(raw_revision)
                except (TypeError, ValueError):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "expected_revision must be an integer"},
                    )
                    return
                if (
                    expected_revision != current["case_revision"]
                    or action.get("etag") != current.get("etag")
                ):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "case revision changed",
                            "stale": True,
                            "case": current,
                        },
                    )
                    return
                policy = load_effective_policy(application.root)
                recorder = RunRecorder.start(
                    application.root,
                    goal=(
                        f"prepare Obsidian-edited Review revision for {case_id}"
                    ),
                    mode=policy["mode"],
                    trigger="rail",
                    backend="filesystem",
                    invoker={
                        "integration": "obsidian-rail-revision",
                        "agent": "human-review",
                        "model": "none",
                    },
                )
                try:
                    durable_case = load_case(
                        application.root,
                        case_id,
                    )
                    pending = prepare_markdown_revision(
                        application.root,
                        durable_case,
                    )
                    output = decide_case(
                        application.root,
                        recorder,
                        case_id,
                        expected_revision,
                        action.get("etag"),
                        "modify",
                        str(action.get("actor") or "human"),
                        feedback=pending["feedback"],
                        rationale=pending["rationale"],
                        scope=pending["scope"],
                        replacement_proposal=pending[
                            "replacement_proposal"
                        ],
                        client_idempotency_key=key,
                        memory_preference=pending[
                            "memory_preference"
                        ],
                        human_edit=pending["human_edit"],
                        expected_input_hashes=pending.get("input_hashes"),
                    )
                    consume_review_input(application.root, pending)
                    projection = rebuild_review_projection(
                        application.root
                    )
                except (
                    ReviewProjectionError,
                    DecisionError,
                    StageValidationError,
                    StaleDecision,
                    GitStateUnsafe,
                    GitCheckpointError,
                ) as exc:
                    _finalize_with_log(
                        application.root,
                        recorder,
                        "held",
                        ["OBSIDIAN_REVISION_HELD"],
                        (
                            "Explicit Obsidian revision preparation was held "
                            f"for {case_id}"
                        ),
                        case_id=case_id,
                        terminal_state="held",
                    )
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "case": case_detail(
                                application.root,
                                case_id,
                            )["case"],
                        },
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {
                        "idempotent_replay": False,
                        "case": case_detail(
                            application.root,
                            case_id,
                        )["case"],
                        "decision": output.get("decision"),
                        "confirmation": output.get("confirmation"),
                        "receipt": output.get("receipt"),
                        "projection": projection,
                    },
                )

            def _handle_settings(
                self,
                action: Dict[str, Any],
            ) -> None:
                required = {
                    "values",
                    "expected_sha256",
                    "idempotency_key",
                    "actor",
                }
                allowed = required | {"unset"}
                if not required <= set(action) or not set(action) <= allowed:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "settings update requires: "
                                + ", ".join(sorted(required))
                                + "; optional: unset"
                            )
                        },
                    )
                    return
                key = action.get("idempotency_key")
                if (
                    not isinstance(key, str)
                    or len(key) < 12
                    or len(key) > 160
                ):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid idempotency key"},
                    )
                    return
                replay = _find_idempotent_settings(
                    application.root,
                    key,
                )
                if replay:
                    self._json(
                        HTTPStatus.OK,
                        {
                            "changed": True,
                            "idempotent_replay": True,
                            "receipt": replay,
                            "settings": settings_document(
                                application.root
                            ),
                        },
                    )
                    return
                try:
                    prepared = prepare_settings_update(
                        application.root,
                        action["values"],
                        action["expected_sha256"],
                        action.get("unset", []),
                    )
                except StaleSettingsError as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "stale": True,
                            "settings": settings_document(
                                application.root
                            ),
                        },
                    )
                    return
                except SettingsValidationError as exc:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": str(exc)},
                    )
                    return
                if not prepared["changed"]:
                    self._json(
                        HTTPStatus.OK,
                        {
                            "changed": False,
                            "idempotent_replay": False,
                            "receipt": None,
                            "settings": settings_document(
                                application.root
                            ),
                        },
                    )
                    return

                recorder = RunRecorder.start(
                    application.root,
                    goal="update validated LLM Wiki settings",
                    trigger="rail",
                    invoker={
                        "integration": "browser-rail",
                        "agent": action["actor"],
                        "model": "none",
                    },
                )
                settings_rel = "LLM Wiki Settings.md"
                changes = [
                    {
                        "operation": "replace",
                        "path": settings_rel,
                        "content": prepared["content"],
                        "base_sha256": prepared["base_sha256"],
                    }
                ]
                home = prepare_home_status_update(
                    application.root,
                    settings_override=prepared["report"],
                    policy_override=prepared["effective_policy"],
                    settings_sha256_override=prepared["sha256"],
                )
                if home.get("updated"):
                    changes.append(
                        {
                            "operation": "replace",
                            "path": "LLM Wiki Home.md",
                            "content": home["content"],
                            "base_sha256": file_sha256(
                                application.root / "LLM Wiki Home.md"
                            ),
                        }
                    )
                molecular_surfaces = prepare_molecular_surfaces(
                    application.root,
                    prepared["effective_policy"],
                )
                changes.extend(molecular_surfaces["changes"])
                changes.extend(
                    human_log_changes(
                        application.root,
                        recorder.run["started_at"],
                        "Updated validated LLM Wiki settings",
                        "pass",
                        ["SETTINGS_UPDATED"],
                        recorder.run["receipt_id"],
                    )
                )
                try:
                    checkpoint, git_result = (
                        apply_changes_with_checkpoint(
                            application.root,
                            recorder,
                            changes,
                            "pass",
                            allowed_paths={
                                change["path"]
                                for change in changes
                            },
                            managed_git_regions={
                                "LLM Wiki Home.md": (
                                    STATUS_START,
                                    STATUS_END,
                                )
                            },
                        )
                    )
                except (
                    BaseRevisionChanged,
                    GitStateUnsafe,
                ) as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": str(exc)},
                    )
                    return
                receipt_transaction = dict(checkpoint)
                receipt_transaction["phase"] = "finalized"
                affected = [change["path"] for change in changes]
                receipt = recorder.finalize(
                    "pass",
                    ["SETTINGS_UPDATED"],
                    affected_paths=affected,
                    transaction=receipt_transaction,
                    git=git_result,
                    operation={
                        "type": "settings_update",
                        "client_idempotency_key": key,
                        "actor": str(action["actor"])[:128],
                        "changed_keys": sorted(
                            set(action["values"])
                            | set(action.get("unset", []))
                        ),
                        "before_sha256": prepared[
                            "base_sha256"
                        ],
                        "after_sha256": prepared["sha256"],
                    },
                )
                index_receipt(application.root, receipt)
                finalize_transaction(
                    application.root,
                    recorder.run_id,
                )
                self._json(
                    HTTPStatus.OK,
                    {
                        "changed": True,
                        "idempotent_replay": False,
                        "receipt": receipt,
                        "home": {
                            key: value
                            for key, value in home.items()
                            if key != "content"
                        },
                        "settings": settings_document(
                            application.root
                        ),
                        "molecular_surfaces": {
                            key: value
                            for key, value in molecular_surfaces.items()
                            if key != "changes"
                        },
                    },
                )

            def _handle_learning_activation(
                self,
                case_id: str,
                action: Dict[str, Any],
            ) -> None:
                required = {
                    "action",
                    "expected_revision",
                    "etag",
                    "proposal_revision",
                    "idempotency_key",
                }
                missing = sorted(required - set(action))
                if missing:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "missing action fields: "
                                + ", ".join(missing)
                            )
                        },
                    )
                    return
                if action.get("action") != "approve":
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "activation requires approve"},
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "idempotency_key must be at least "
                                "12 characters"
                            )
                        },
                    )
                    return
                replay = _find_idempotent_decision(
                    application.root,
                    case_id,
                    key,
                )
                if replay:
                    self._json(
                        HTTPStatus.OK,
                        {
                            "idempotent_replay": True,
                            "decision": replay,
                            "case": case_detail(
                                application.root,
                                case_id,
                            )["case"],
                        },
                    )
                    return
                try:
                    current = case_detail(
                        application.root,
                        case_id,
                    )["case"]
                except FileNotFoundError:
                    self._json(
                        HTTPStatus.NOT_FOUND,
                        {"error": "case not found"},
                    )
                    return
                guard = current.get("interaction_guard") or {}
                if guard.get("locked"):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": guard.get("message")
                            or "Obsidian Review input is pending",
                            "markdown_pending": True,
                            "case": current,
                        },
                    )
                    return
                if (
                    current.get("case_type") != "learning_proposal"
                    or action["proposal_revision"]
                    != current["proposal_revision"]
                ):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": "learning proposal changed",
                            "stale": True,
                            "case": current,
                        },
                    )
                    return
                try:
                    raw_revision = action['expected_revision']
                    if type(raw_revision) is not int and not (isinstance(raw_revision, str) and re.fullmatch(r'[0-9]+', raw_revision)):
                        raise ValueError('expected revision is not an integer')
                    expected_revision = int(raw_revision)
                except (TypeError, ValueError):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "expected_revision must be an integer"},
                    )
                    return
                policy = load_effective_policy(application.root)
                recorder = RunRecorder.start(
                    application.root,
                    goal=(
                        f"activate Review learning case {case_id} "
                        "from browser rail"
                    ),
                    mode=policy["mode"],
                    trigger="rail",
                    backend="filesystem",
                    invoker={
                        "integration": "browser-rail",
                        "agent": "human-review",
                        "model": "none",
                    },
                )
                try:
                    plan = prepare_learning_activation(
                        application.root,
                        case_id,
                        expected_revision,
                        action.get("etag"),
                        str(action.get("actor") or "human"),
                        key,
                    )
                    operation = {
                        "type": "learning_activation",
                        "change_id": plan["candidate"]["change_id"],
                        "candidate_version": plan["candidate"][
                            "candidate_version"
                        ],
                        "target": plan["candidate"]["target"],
                        "decision_id": plan["decision"]["decision_id"],
                        "proof_id": plan["proof"]["proof_id"],
                        "checks": plan["proof"]["checks"],
                    }
                    receipt, _ = apply_learning_changes(
                        application.root,
                        recorder,
                        plan,
                        verdict="pass",
                        reason_codes=["LEARNING_CHANGE_ACTIVATED"],
                        summary=(
                            "Activated explicitly approved librarian "
                            f"learning candidate "
                            f"{plan['candidate']['change_id']}"
                        ),
                        case_id=case_id,
                        terminal_state="applied",
                        operation=operation,
                        allowed_paths=[plan["candidate"]["target"]],
                    )
                except (LearningError, BaseRevisionChanged) as exc:
                    _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["LEARNING_FIXTURE_FAILED"],
                        (
                            "Browser rail learning activation failed "
                            f"for {case_id}"
                        ),
                        case_id=case_id,
                    )
                    stale = "changed" in str(exc)
                    self._json(
                        (
                            HTTPStatus.CONFLICT
                            if stale
                            else HTTPStatus.UNPROCESSABLE_ENTITY
                        ),
                        {
                            "error": str(exc),
                            "stale": stale,
                            "case": case_detail(
                                application.root,
                                case_id,
                            )["case"],
                        },
                    )
                    return
                except GitStateUnsafe as exc:
                    _finalize_with_log(
                        application.root,
                        recorder,
                        "held",
                        ["GIT_STATE_UNSAFE"],
                        (
                            "Browser rail learning activation was "
                            f"held for {case_id}"
                        ),
                        case_id=case_id,
                        terminal_state="held",
                    )
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "stale": False,
                            "case": case_detail(
                                application.root,
                                case_id,
                            )["case"],
                        },
                    )
                    return
                except GitCheckpointError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["GIT_CHECKPOINT_FAILED"],
                        (
                            "Browser rail learning activation could not "
                            f"checkpoint {case_id}"
                        ),
                        case_id=case_id,
                        operation={
                            "type": "git_checkpoint_failure",
                            "command": "learning_activation",
                            "recovery_action": "content_compensated",
                        },
                    )
                    self._json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {
                            "error": str(exc),
                            "stale": False,
                            "receipt": failed,
                        },
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {
                        "idempotent_replay": False,
                        "stale": False,
                        "case": case_detail(
                            application.root,
                            case_id,
                        )["case"],
                        "decision": plan["decision"],
                        "receipt": {
                            key: receipt.get(key)
                            for key in [
                                "receipt_id",
                                "run_id",
                                "verdict",
                                "reason_codes",
                                "case_id",
                                "git",
                            ]
                        },
                    },
                )

            def _handle_guidance(
                self,
                guidance_id: str,
                action: Dict[str, Any],
            ) -> None:
                if not DECISION_ID_PATTERN.fullmatch(guidance_id):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid guidance ID"},
                    )
                    return
                lifecycle_action = action.get("action")
                if lifecycle_action not in {
                    "expire",
                    "forget",
                    "supersede",
                }:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid guidance action"},
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "idempotency_key must be at least "
                                "12 characters"
                            )
                        },
                    )
                    return
                for receipt in load_receipts(application.root).values():
                    operation = receipt.get("operation") or {}
                    if (
                        operation.get("type")
                        == "learning_lifecycle"
                        and operation.get(
                            "client_idempotency_key"
                        )
                        == key
                    ):
                        self._json(
                            HTTPStatus.OK,
                            {
                                "idempotent_replay": True,
                                "receipt": receipt,
                                "guidance": learning_snapshot(
                                    application.root
                                ),
                            },
                        )
                        return
                policy = load_effective_policy(application.root)
                if not policy.get("memory", {}).get("enabled"):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": "optional memory learning is off"},
                    )
                    return
                recorder = RunRecorder.start(
                    application.root,
                    goal=(
                        f"{lifecycle_action} reusable librarian "
                        f"guidance {guidance_id} from browser rail"
                    ),
                    mode=policy["mode"],
                    trigger="rail",
                    backend="filesystem",
                    invoker={
                        "integration": "browser-rail",
                        "agent": "human-review",
                        "model": "none",
                    },
                    host_context={
                        "client_idempotency_key": key,
                    },
                )
                try:
                    operation = plan_learning_lifecycle(
                        application.root,
                        guidance_id,
                        lifecycle_action,
                        str(action.get("actor") or "human"),
                        action.get("rationale"),
                        action.get("replacement_guidance_id"),
                    )
                    operation["client_idempotency_key"] = key
                except LearningError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["VALIDATION_FAILED"],
                        (
                            "Browser rail guidance action failed "
                            f"for {guidance_id}"
                        ),
                        operation={
                            "type": "learning_lifecycle_attempt",
                            "guidance_id": guidance_id,
                            "action": lifecycle_action,
                            "client_idempotency_key": key,
                        },
                    )
                    self._json(
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        {
                            "error": str(exc),
                            "receipt": failed,
                        },
                    )
                    return
                reason_code = {
                    "expire": "LEARNING_EXPIRED",
                    "forget": "LEARNING_FORGOTTEN",
                    "supersede": "LEARNING_SUPERSEDED",
                }[lifecycle_action]
                try:
                    receipt, checkpoint = apply_logged_operation(
                        application.root,
                        recorder,
                        "pass",
                        [reason_code],
                        (
                            f"{lifecycle_action.title()} reusable "
                            f"librarian guidance {guidance_id}"
                        ),
                        operation=operation,
                    )
                except GitStateUnsafe as exc:
                    held = recorder.finalize(
                        "held",
                        ["GIT_STATE_UNSAFE"],
                        terminal_state="held",
                        operation={
                            **operation,
                            "status": "held",
                        },
                    )
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "receipt": held,
                        },
                    )
                    return
                except GitCheckpointError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["GIT_CHECKPOINT_FAILED"],
                        (
                            "Browser rail guidance action could not "
                            f"checkpoint {guidance_id}"
                        ),
                        operation={
                            **operation,
                            "status": "failed",
                            "recovery_action": "content_compensated",
                        },
                    )
                    self._json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {
                            "error": str(exc),
                            "receipt": failed,
                        },
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {
                        "idempotent_replay": False,
                        "receipt": receipt,
                        "checkpoint": checkpoint,
                        "guidance": learning_snapshot(
                            application.root
                        ),
                    },
                )

            def _handle_decision(self, case_id: str, action: Dict[str, Any]) -> None:
                required = {
                    "action",
                    "expected_revision",
                    "etag",
                    "proposal_revision",
                    "idempotency_key",
                }
                missing = sorted(required - set(action))
                if missing:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": f"missing action fields: {', '.join(missing)}"},
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "idempotency_key must be at least 12 characters"},
                    )
                    return
                replay = _find_idempotent_decision(application.root, case_id, key)
                if replay:
                    replay_case = case_detail(application.root, case_id)["case"]
                    self._json(
                        HTTPStatus.OK,
                        {
                            "idempotent_replay": True,
                            "decision": replay,
                            "case": replay_case,
                            "confirmation": decision_confirmation(replay_case),
                        },
                    )
                    return
                try:
                    current = case_detail(application.root, case_id)["case"]
                except FileNotFoundError:
                    self._json(HTTPStatus.NOT_FOUND, {"error": "case not found"})
                    return
                guard = current.get("interaction_guard") or {}
                preserving = action.get('preserve_draft') is True
                if preserving and (action.get('action') != 'reject' or not isinstance(action.get('input_hashes'), dict)):
                    self._json(HTTPStatus.BAD_REQUEST, {'error': 'preserving rejection requires the exact local input hashes'})
                    return
                if guard.get("locked") and not (preserving and guard.get('state') == 'markdown_pending'):
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": guard.get("message")
                            or "Obsidian Review input is pending",
                            "markdown_pending": True,
                            "case": current,
                        },
                    )
                    return
                if action["proposal_revision"] != current["proposal_revision"]:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": "proposal revision changed", "stale": True, "case": current},
                    )
                    return
                try:
                    raw_revision = action['expected_revision']
                    if type(raw_revision) is not int and not (isinstance(raw_revision, str) and re.fullmatch(r'[0-9]+', raw_revision)):
                        raise ValueError('expected revision is not an integer')
                    expected_revision = int(raw_revision)
                except (TypeError, ValueError):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "expected_revision must be an integer"},
                    )
                    return
                policy = load_effective_policy(application.root)
                recorder = RunRecorder.start(
                    application.root,
                    goal=f"{action['action']} Review case {case_id} from browser rail",
                    mode=policy["mode"],
                    trigger="rail",
                    backend="filesystem",
                    invoker={
                        "integration": "browser-rail",
                        "agent": "human-review",
                        "model": "none",
                    },
                )
                try:
                    output = decide_case(
                        application.root,
                        recorder,
                        case_id,
                        expected_revision,
                        action.get("etag"),
                        action["action"],
                        str(action.get("actor") or "human"),
                        feedback=action.get("feedback"),
                        rationale=action.get("rationale"),
                        scope=action.get("scope", "current"),
                        expires_at=action.get("expires_at"),
                        replacement_proposal=action.get("replacement_proposal"),
                        client_idempotency_key=key,
                        contradiction_resolution=action.get(
                            "contradiction_resolution"
                        ),
                        memory_preference=action.get(
                            "memory_preference",
                            "default",
                        ),
                        preserve_draft=preserving,
                        expected_input_hashes=action.get("input_hashes") if preserving else None,
                        upgrade_merge_content=action.get(
                            "merge_content"
                        ),
                    )
                except (StaleDecision, GitStateUnsafe) as exc:
                    _finalize_with_log(
                        application.root,
                        recorder,
                        "held",
                        ["TARGET_REVISION_CHANGED"]
                        if isinstance(exc, StaleDecision)
                        else ["GIT_STATE_UNSAFE"],
                        (
                            "Browser rail Review action was held "
                            f"for {case_id}"
                        ),
                        case_id=case_id,
                        terminal_state="held",
                    )
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "stale": isinstance(exc, StaleDecision),
                            "case": case_detail(application.root, case_id)["case"],
                        },
                    )
                    return
                except GitCheckpointError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["GIT_CHECKPOINT_FAILED"],
                        (
                            "Browser rail Review action could not "
                            f"checkpoint {case_id}"
                        ),
                        case_id=case_id,
                        operation={
                            "type": "git_checkpoint_failure",
                            "command": "decide",
                            "recovery_action": "content_compensated",
                        },
                    )
                    self._json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {
                            "error": str(exc),
                            "stale": False,
                            "receipt": failed,
                        },
                    )
                    return
                except (DecisionError, StageValidationError) as exc:
                    _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["VALIDATION_FAILED"],
                        (
                            "Browser rail Review action failed "
                            f"for {case_id}"
                        ),
                        case_id=case_id,
                    )
                    self._json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": str(exc)})
                    return
                response = {
                    "idempotent_replay": False,
                    "stale": bool(output.get("stale")),
                    "case": case_detail(application.root, case_id)["case"],
                    "decision": output.get("decision"),
                    "confirmation": output.get("confirmation"),
                    "receipt": {
                        key: output["receipt"].get(key)
                        for key in [
                            "receipt_id",
                            "run_id",
                            "verdict",
                            "reason_codes",
                            "case_id",
                            "proposal_id",
                            "git",
                            "memory_eligibility",
                        ]
                    },
                }
                self._json(
                    HTTPStatus.CONFLICT if output.get("stale") else HTTPStatus.OK,
                    response,
                )

            def _handle_migration_acknowledgement(
                self,
                action: Dict[str, Any],
            ) -> None:
                upgrade_id = action.get("upgrade_id")
                choice = action.get("choice")
                if not isinstance(upgrade_id, str) or not upgrade_id.startswith(
                    "upgrade_"
                ):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid upgrade_id"},
                    )
                    return
                try:
                    migration = acknowledge_migration(
                        application.root,
                        upgrade_id,
                        str(choice),
                    )
                except ValueError as exc:
                    self._json(
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        {"error": str(exc)},
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {"migration": migration},
                )

            def _handle_migration_rollback(
                self,
                action: Dict[str, Any],
            ) -> None:
                upgrade_id = action.get("upgrade_id")
                if not isinstance(upgrade_id, str) or not upgrade_id.startswith(
                    "upgrade_"
                ):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid upgrade_id"},
                    )
                    return
                try:
                    output = rollback_migration(
                        application.root,
                        upgrade_id,
                    )
                except (UpgradeError, GitStateUnsafe) as exc:
                    self._json(
                        HTTPStatus.CONFLICT,
                        {"error": str(exc)},
                    )
                    return
                self._json(HTTPStatus.OK, output)

            def _handle_undo(
                self,
                receipt_id: str,
                action: Dict[str, Any],
            ) -> None:
                if not RECEIPT_ID_PATTERN.fullmatch(receipt_id):
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {"error": "invalid receipt ID"},
                    )
                    return
                key = action.get("idempotency_key")
                if not isinstance(key, str) or len(key) < 12:
                    self._json(
                        HTTPStatus.BAD_REQUEST,
                        {
                            "error": (
                                "idempotency_key must be at least "
                                "12 characters"
                            )
                        },
                    )
                    return
                for receipt in load_receipts(application.root).values():
                    operation = receipt.get("operation") or {}
                    if (
                        operation.get("type") == "undo"
                        and operation.get("of_receipt") == receipt_id
                    ):
                        self._json(
                            HTTPStatus.OK,
                            {
                                "idempotent_replay": True,
                                "receipt": receipt,
                            },
                        )
                        return
                policy = load_effective_policy(application.root)
                recorder = RunRecorder.start(
                    application.root,
                    goal=(
                        f"undo automatic receipt {receipt_id} "
                        "from browser rail"
                    ),
                    mode=policy["mode"],
                    trigger="rail",
                    backend="filesystem",
                    invoker={
                        "integration": "browser-rail",
                        "agent": "human-review",
                        "model": "none",
                    },
                    host_context={
                        "client_idempotency_key": key,
                    },
                )
                try:
                    receipt, checkpoint = undo_receipt(
                        application.root,
                        recorder,
                        receipt_id,
                    )
                except BaseRevisionChanged as exc:
                    held = _finalize_with_log(
                        application.root,
                        recorder,
                        "held",
                        ["TARGET_REVISION_CHANGED"],
                        (
                            "Browser rail undo was held because "
                            f"content changed after {receipt_id}"
                        ),
                        terminal_state="held",
                        operation={
                            "type": "undo_attempt",
                            "of_receipt": receipt_id,
                            "client_idempotency_key": key,
                        },
                    )
                    self._json(
                        HTTPStatus.CONFLICT,
                        {
                            "error": str(exc),
                            "stale": True,
                            "receipt": held,
                        },
                    )
                    return
                except UndoError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["VALIDATION_FAILED"],
                        (
                            "Browser rail undo failed for "
                            f"{receipt_id}"
                        ),
                        operation={
                            "type": "undo_attempt",
                            "of_receipt": receipt_id,
                            "client_idempotency_key": key,
                        },
                    )
                    self._json(
                        HTTPStatus.UNPROCESSABLE_ENTITY,
                        {
                            "error": str(exc),
                            "stale": False,
                            "receipt": failed,
                        },
                    )
                    return
                except GitCheckpointError as exc:
                    failed = _finalize_with_log(
                        application.root,
                        recorder,
                        "failed",
                        ["GIT_CHECKPOINT_FAILED"],
                        (
                            "Browser rail undo could not checkpoint "
                            f"{receipt_id}"
                        ),
                        operation={
                            "type": "git_checkpoint_failure",
                            "command": "undo",
                            "of_receipt": receipt_id,
                            "client_idempotency_key": key,
                            "recovery_action": "content_compensated",
                        },
                    )
                    self._json(
                        HTTPStatus.INTERNAL_SERVER_ERROR,
                        {
                            "error": str(exc),
                            "stale": False,
                            "receipt": failed,
                        },
                    )
                    return
                self._json(
                    HTTPStatus.OK,
                    {
                        "idempotent_replay": False,
                        "receipt": receipt,
                        "checkpoint": checkpoint,
                    },
                )

        return Handler

    def start(self, *, open_browser: bool = False) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.thread = threading.Thread(
            target=self.server.serve_forever,
            name="llm-wiki-rail",
            daemon=True,
        )
        self.thread.start()
        if open_browser:
            webbrowser.open(self.url)

    def serve_forever(self, *, open_browser: bool = False) -> None:
        if open_browser:
            webbrowser.open(self.url)
        self.server.serve_forever()

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        if self.thread:
            self.thread.join(timeout=5)
