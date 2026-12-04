from __future__ import annotations

import base64
import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"
DATA_ROOT = ROOT / "data"
UPLOAD_ROOT = DATA_ROOT / "uploads"
DATABASE = DATA_ROOT / "supplier_trust.db"
MAX_BODY = 8 * 1024 * 1024
MAX_UPLOAD = 5 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
PASSWORD_HASH_ITERATIONS = 310_000
SESSION_DURATION = timedelta(days=14)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect_db():
    db = sqlite3.connect(DATABASE)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        yield db
    finally:
        db.close()


def initialize_db() -> None:
    DATA_ROOT.mkdir(exist_ok=True)
    UPLOAD_ROOT.mkdir(exist_ok=True)
    with connect_db() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS suppliers (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                category TEXT NOT NULL,
                location TEXT NOT NULL,
                website TEXT NOT NULL DEFAULT '',
                domain_age INTEGER NOT NULL DEFAULT 0,
                registration_number TEXT NOT NULL DEFAULT '',
                business_email TEXT NOT NULL DEFAULT '',
                director TEXT NOT NULL DEFAULT '',
                registered_address TEXT NOT NULL DEFAULT '',
                bank_fingerprint TEXT NOT NULL DEFAULT '',
                sanctions_status TEXT NOT NULL DEFAULT 'clear',
                buyer_count INTEGER NOT NULL DEFAULT 0,
                orders INTEGER NOT NULL DEFAULT 0,
                on_time_rate REAL NOT NULL DEFAULT 0,
                avg_delivery_days REAL NOT NULL DEFAULT 0,
                dispute_rate REAL NOT NULL DEFAULT 0,
                quality_reject_rate REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS documents (
                id TEXT PRIMARY KEY,
                supplier_id TEXT NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
                document_type TEXT NOT NULL,
                issuer TEXT NOT NULL DEFAULT '',
                reference_number TEXT NOT NULL DEFAULT '',
                expiry_date TEXT NOT NULL DEFAULT '',
                filename TEXT NOT NULL DEFAULT '',
                stored_name TEXT NOT NULL DEFAULT '',
                sha256 TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS transactions (
                id TEXT PRIMARY KEY,
                supplier_id TEXT NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
                purchase_order TEXT NOT NULL,
                material TEXT NOT NULL,
                ordered_at TEXT NOT NULL,
                due_at TEXT NOT NULL,
                delivered_at TEXT NOT NULL DEFAULT '',
                quality TEXT NOT NULL,
                amount REAL NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS assessments (
                id TEXT PRIMARY KEY,
                supplier_id TEXT NOT NULL REFERENCES suppliers(id) ON DELETE CASCADE,
                trust_score INTEGER NOT NULL,
                quality_score INTEGER NOT NULL,
                flight_risk INTEGER NOT NULL,
                explanation TEXT NOT NULL,
                assessed_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS activity (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                message TEXT NOT NULL,
                supplier_id TEXT REFERENCES suppliers(id) ON DELETE SET NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS accounts (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                role TEXT NOT NULL CHECK (role IN ('buyer', 'supplier')),
                password_salt TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                expires_at TEXT NOT NULL
            );
            """
        )
        if db.execute("SELECT COUNT(*) FROM suppliers").fetchone()[0] == 0:
            with db:
                seed_database(db)


def seed_database(db: sqlite3.Connection) -> None:
    now = utc_now()
    suppliers = [
        ("SUP-1042", "Apex Alloy Works", "Steel & alloys", "Pune, India", "apexalloy.example", 9, "CIN-U27100MH2015PTC", "procurement@apexalloy.example", "Meera Kulkarni", "Plot 14, Chakan MIDC, Pune", "acct-71c9", "clear", 18, 146, 96, 7.2, 1.4, 0.8),
        ("SUP-1038", "Northstar Polymers", "Industrial polymers", "Ahmedabad, India", "northstarpoly.example", 6, "CIN-U25209GJ2018PTC", "sales@northstarpoly.example", "Arjun Desai", "Unit 8, Vatva GIDC, Ahmedabad", "acct-20aa", "clear", 11, 72, 91, 9.1, 3.2, 2.5),
        ("SUP-1031", "Meridian Copper Co.", "Copper & conductors", "Coimbatore, India", "meridiancopper.example", 14, "CIN-U27201TN2009PTC", "orders@meridiancopper.example", "S. Raghavan", "12 SIDCO Industrial Estate, Coimbatore", "acct-9bd1", "clear", 26, 231, 98, 6.4, 0.9, 0.6),
        ("SUP-1027", "BluePeak Chemicals", "Specialty chemicals", "Vadodara, India", "bluepeakchem.example", 3, "CIN-U24100GJ2021PTC", "hello@bluepeakchem.example", "Nikhil Shah", "GIDC Estate, Makarpura, Vadodara", "acct-882e", "review", 4, 19, 74, 13.8, 8.4, 6.1),
        ("SUP-1019", "Harbor Textile Inputs", "Textile raw materials", "Surat, India", "harborinputs.example", 11, "CIN-U17110GJ2013PTC", "trade@harborinputs.example", "Farah Merchant", "Ring Road Industrial Zone, Surat", "acct-41f0", "clear", 14, 108, 93, 8.5, 2.1, 1.7),
        ("SUP-1012", "Crestline Ceramics", "Ceramic powders", "Morbi, India", "crestlineceramics.example", 8, "CIN-U26933GJ2016PTC", "info@crestlineceramics.example", "Dev Patel", "Ceramic Park, Morbi", "acct-b815", "clear", 9, 53, 87, 10.4, 4.7, 3.9),
        ("SUP-1006", "Frontier Agro Extracts", "Agro-based inputs", "Indore, India", "frontierextracts.example", 2, "CIN-U15140MP2022PTC", "contact@frontierextracts.example", "Kavita Rao", "Dewas Road Industrial Area, Indore", "acct-20aa", "clear", 3, 12, 68, 15.2, 11.6, 9.2),
        ("SUP-0998", "Keystone Industrial Supply", "Fasteners & components", "Ludhiana, India", "keystoneindustrial.example", 5, "CIN-U28900PB2019PTC", "sales@keystoneindustrial.example", "Harpreet Singh", "Focal Point, Phase 5, Ludhiana", "acct-5e4d", "clear", 6, 34, 82, 11.7, 5.9, 4.8),
    ]
    for row in suppliers:
        db.execute(
            """INSERT INTO suppliers (
                id,name,category,location,website,domain_age,registration_number,
                business_email,director,registered_address,bank_fingerprint,
                sanctions_status,buyer_count,orders,on_time_rate,avg_delivery_days,
                dispute_rate,quality_reject_rate,created_at,updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (*row, now, now),
        )

    documents = [
        ("SUP-1042", "ISO 9001 certificate", "Bureau Veritas", "BV-ISO-88421", "2027-06-30"),
        ("SUP-1042", "Business registration", "Ministry of Corporate Affairs", "CIN-U27100MH2015PTC", "2028-01-15"),
        ("SUP-1038", "ISO 9001 certificate", "TUV India", "TUV-ISO-24110", "2027-02-28"),
        ("SUP-1031", "ISO 9001 certificate", "Bureau Veritas", "BV-ISO-39114", "2028-11-30"),
        ("SUP-1031", "Business registration", "Ministry of Corporate Affairs", "CIN-U27201TN2009PTC", "2029-03-31"),
        ("SUP-1027", "Chemical handling permit", "State Pollution Control Board", "GJPCB-29185", "2026-09-01"),
        ("SUP-1019", "Business registration", "Ministry of Corporate Affairs", "CIN-U17110GJ2013PTC", "2027-12-31"),
        ("SUP-1012", "ISO 9001 certificate", "QMS Certification Services", "", "2026-12-01"),
        ("SUP-1006", "Business registration", "", "CIN-U15140MP2022PTC", ""),
        ("SUP-0998", "Quality management certificate", "QMS Certification Services", "QMS-18220", "2025-08-15"),
    ]
    for index, item in enumerate(documents, 1):
        supplier_id, kind, issuer, ref, expiry = item
        db.execute(
            """INSERT INTO documents
            (id,supplier_id,document_type,issuer,reference_number,expiry_date,status,created_at)
            VALUES (?,?,?,?,?,?,?,?)""",
            (f"DOC-{index:04d}", supplier_id, kind, issuer, ref, expiry, document_status(issuer, ref, expiry), now),
        )

    examples = [
        ("SUP-1042", "PO-24018", "Stainless steel 304", "2026-10-10", "2026-10-20", "2026-10-19", "accepted", 18400, "Delivered one day early; inspection passed."),
        ("SUP-1038", "PO-24011", "HDPE resin", "2026-10-08", "2026-10-19", "2026-10-21", "accepted", 12750, "Two days late, specification met."),
        ("SUP-1031", "PO-23984", "Copper wire rod", "2026-09-25", "2026-10-08", "2026-10-07", "accepted", 32100, "Repeat order; quality inspection passed."),
        ("SUP-1027", "PO-23971", "Industrial solvent", "2026-09-18", "2026-10-01", "2026-10-09", "rejected", 8900, "Batch purity below purchase specification."),
        ("SUP-1019", "PO-23952", "Cotton processing aid", "2026-09-14", "2026-09-28", "2026-09-28", "accepted", 11200, "On time and within tolerance."),
        ("SUP-1012", "PO-23931", "Ceramic glaze powder", "2026-09-10", "2026-09-25", "2026-09-26", "accepted", 7600, "Minor one-day delay; inspection passed."),
        ("SUP-1006", "PO-23908", "Turmeric oleoresin", "2026-09-01", "2026-09-15", "2026-09-24", "disputed", 6400, "Quantity discrepancy under review."),
        ("SUP-0998", "PO-23892", "Hex bolts M12", "2026-08-28", "2026-09-12", "2026-09-19", "rejected", 5100, "Plating thickness did not meet spec."),
    ]
    for index, item in enumerate(examples, 1):
        supplier_id, po, material, ordered, due, delivered, quality, amount, notes = item
        db.execute(
            """INSERT INTO transactions
            (id,supplier_id,purchase_order,material,ordered_at,due_at,delivered_at,quality,amount,notes,created_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (f"TX-{index:04d}", supplier_id, po, material, ordered, due, delivered, quality, amount, notes, now),
        )
    db.execute(
        "INSERT INTO activity (id,kind,message,supplier_id,created_at) VALUES (?,?,?,?,?)",
        ("ACT-WELCOME", "system", "Supplier Trust Registry is ready. Seeded records are clearly marked as demo data.", None, now),
    )


def document_status(issuer: str, reference: str, expiry: str) -> str:
    if expiry:
        try:
            if date.fromisoformat(expiry) < date.today():
                return "expired"
        except ValueError:
            return "needs_review"
    if not issuer.strip() or not reference.strip() or not expiry:
        return "needs_review"
    return "recorded"


def rows_as_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(row) for row in rows]


def supplier_links(db: sqlite3.Connection) -> dict[str, list[dict]]:
    suppliers = rows_as_dicts(db.execute("SELECT * FROM suppliers ORDER BY name").fetchall())
    link_map: dict[str, list[dict]] = {item["id"]: [] for item in suppliers}
    signals = {
        "registered address": "registered_address",
        "director": "director",
        "bank fingerprint": "bank_fingerprint",
    }
    for signal, field in signals.items():
        groups: dict[str, list[dict]] = {}
        for supplier in suppliers:
            value = supplier[field].strip().casefold()
            if value and value not in {"unknown", "n/a"}:
                groups.setdefault(value, []).append(supplier)
        for value, group in groups.items():
            if len(group) < 2:
                continue
            for supplier in group:
                for other in group:
                    if supplier["id"] != other["id"]:
                        link_map[supplier["id"]].append({
                            "supplier_id": other["id"],
                            "supplier_name": other["name"],
                            "signal": signal,
                            "value": value,
                        })
    return link_map


def supplier_documents(db: sqlite3.Connection, supplier_id: str) -> list[dict]:
    docs = rows_as_dicts(
        db.execute("SELECT * FROM documents WHERE supplier_id=? ORDER BY created_at DESC", (supplier_id,)).fetchall()
    )
    for doc in docs:
        doc["has_file"] = bool(doc["stored_name"])
        doc.pop("stored_name", None)
    return docs


def logistic_score(features: dict[str, float]) -> float:
    """Small, transparent logistic-regression model for the demo ensemble."""
    z = (
        -2.05
        + 2.35 * features["on_time"]
        + 1.85 * features["quality"]
        + 1.15 * features["disputes"]
        + 0.95 * features["credentials"]
        + 0.75 * features["experience"]
        + 0.55 * features["buyer_count"]
        + 0.45 * features["domain_age"]
        - 1.20 * features["sanctions"]
        - 0.55 * features["identity_links"]
    )
    probability = 1 / (1 + math.exp(-max(-30, min(30, z))))
    return probability * 100


def gaussian_naive_bayes_score(features: dict[str, float]) -> float:
    """Gaussian Naive Bayes using three interpretable supplier-risk prototypes."""
    prototypes = {
        "strong": [0.95, 0.95, 0.95, 0.90, 0.75, 0.70, 0.75, 0.10, 0.05],
        "watch": [0.78, 0.72, 0.72, 0.65, 0.50, 0.45, 0.45, 0.30, 0.35],
        "high": [0.45, 0.35, 0.30, 0.35, 0.25, 0.20, 0.20, 0.75, 0.75],
    }
    keys = ["on_time", "quality", "disputes", "credentials", "experience", "buyer_count", "domain_age", "sanctions", "identity_links"]
    scores = {}
    variance = 0.055
    for band, means in prototypes.items():
        log_probability = math.log(1 / 3)
        for value, mean in zip((features[key] for key in keys), means):
            log_probability += -0.5 * (((value - mean) ** 2) / variance + math.log(2 * math.pi * variance))
        scores[band] = log_probability
    maximum = max(scores.values())
    weights = {band: math.exp(score - maximum) for band, score in scores.items()}
    total = sum(weights.values())
    band_scores = {"high": 35, "watch": 70, "strong": 92}
    return sum(band_scores[band] * weights[band] for band in weights) / total


def knn_trust_score(features: dict[str, float], neighbors: list[dict] | None) -> float:
    """K-nearest-neighbors estimate using the suppliers in the local registry."""
    if not neighbors:
        return gaussian_naive_bayes_score(features)
    keys = ["on_time", "quality", "disputes", "credentials", "experience", "buyer_count", "domain_age", "sanctions", "identity_links"]
    ranked = []
    for neighbor in neighbors:
        neighbor_documents = neighbor.get("_documents", [])
        neighbor_links = neighbor.get("_links", [])
        neighbor_features = {
            "on_time": neighbor["on_time_rate"] / 100,
            "quality": max(0, 1 - neighbor["quality_reject_rate"] / 25),
            "disputes": max(0, 1 - neighbor["dispute_rate"] / 25),
            "credentials": min(1, 0.45 + sum(doc["status"] == "recorded" for doc in neighbor_documents) * 0.18),
            "experience": min(1, neighbor["orders"] / 25),
            "buyer_count": min(1, neighbor["buyer_count"] / 20),
            "domain_age": min(1, neighbor["domain_age"] / 15),
            "sanctions": 1 if neighbor["sanctions_status"] == "match" else 0.25 if neighbor["sanctions_status"] == "review" else 0,
            "identity_links": min(1, len(neighbor_links) / 3),
        }
        distance = math.sqrt(sum((features[key] - neighbor_features[key]) ** 2 for key in keys))
        estimated = neighbor.get("_rule_score")
        if estimated is None:
            estimated = min(100, max(0,
                50 + 28 * neighbor_features["on_time"] + 12 * neighbor_features["quality"]
                + 8 * neighbor_features["disputes"] - 25 * neighbor_features["sanctions"]
                - 8 * neighbor_features["identity_links"]
            ))
        ranked.append((distance, estimated))
    ranked.sort(key=lambda item: item[0])
    closest = ranked[: min(5, len(ranked))]
    weighted_total = sum(score / (distance + 0.05) for distance, score in closest)
    weights = sum(1 / (distance + 0.05) for distance, _ in closest)
    return weighted_total / weights if weights else 50


def score_supplier(supplier: dict, documents: list[dict], links: list[dict], neighbors: list[dict] | None = None) -> dict:
    orders = supplier["orders"]
    experience = min(100, 25 + orders * 3)
    performance = max(0, min(100, supplier["on_time_rate"]))
    quality = max(0, min(100, 100 - supplier["quality_reject_rate"] * 4))
    disputes = max(0, min(100, 100 - supplier["dispute_rate"] * 5))
    current_docs = sum(doc["status"] == "recorded" for doc in documents)
    expired_docs = sum(doc["status"] == "expired" for doc in documents)
    credentials = max(20, min(100, 45 + current_docs * 18 - expired_docs * 15))

    rule_score = round(
        experience * 0.12
        + performance * 0.24
        + quality * 0.24
        + disputes * 0.14
        + credentials * 0.16
        + min(100, supplier["buyer_count"] * 5) * 0.10
    )
    risk_flags = []
    if supplier["sanctions_status"] == "match":
        sanctions_value = 1.0
        rule_score -= 38
        risk_flags.append("Sanctions match recorded; verify against the authoritative list.")
    elif supplier["sanctions_status"] == "review":
        sanctions_value = 0.25
        rule_score -= 12
        risk_flags.append("Sanctions screening requires manual review.")
    else:
        sanctions_value = 0.0
    if supplier["domain_age"] < 2:
        rule_score -= 10
        risk_flags.append("Limited domain history.")
    if expired_docs:
        risk_flags.append(f"{expired_docs} expired credential(s).")
    if len(links) > 0:
        rule_score -= min(18, len(links) * 6)
        risk_flags.append(f"{len(links)} shared-identity signal(s) need review.")
    if orders < 5:
        risk_flags.append("Limited verified transaction history.")
    rule_score = max(0, min(100, rule_score))

    features = {
        "on_time": performance / 100,
        "quality": quality / 100,
        "disputes": disputes / 100,
        "credentials": credentials / 100,
        "experience": min(1, experience / 100),
        "buyer_count": min(1, supplier["buyer_count"] / 20),
        "domain_age": min(1, supplier["domain_age"] / 15),
        "sanctions": sanctions_value,
        "identity_links": min(1, len(links) / 3),
    }
    model_scores = {
        "logistic_regression": round(logistic_score(features)),
        "gaussian_naive_bayes": round(gaussian_naive_bayes_score(features)),
        "k_nearest_neighbors": round(knn_trust_score(features, neighbors)),
    }
    score = round(
        model_scores["logistic_regression"] * 0.45
        + model_scores["gaussian_naive_bayes"] * 0.35
        + model_scores["k_nearest_neighbors"] * 0.20
    )
    score -= 38 if supplier["sanctions_status"] == "match" else 12 if supplier["sanctions_status"] == "review" else 0
    if supplier["domain_age"] < 2:
        score -= 10
    if expired_docs:
        score -= min(15, expired_docs * 8)
    if len(links) > 0:
        score -= min(18, len(links) * 6)
    score = max(0, min(100, score))

    quality_score = round(max(0, min(100, supplier["on_time_rate"] * 0.35 + quality * 0.65)))
    flight_risk = max(0, min(100, round(100 - (score * 0.7 + performance * 0.2 + disputes * 0.1))))
    band = "strong" if score >= 80 else "watch" if score >= 60 else "high"
    model_spread = max(model_scores.values()) - min(model_scores.values())
    response = (
        "Strong trust profile; continue normal due diligence."
        if band == "strong" else
        "Mixed trust signals; manual review is recommended."
        if band == "watch" else
        "High-risk indicators are present; avoid approval until evidence is verified."
    )
    return {
        "trust_score": score,
        "quality_score": quality_score,
        "flight_risk": flight_risk,
        "risk_band": band,
        "model_scores": model_scores,
        "model_consensus": "high" if model_spread <= 12 else "medium" if model_spread <= 25 else "low",
        "response": response,
        "components": {
            "transaction history": round(experience),
            "on-time delivery": round(performance),
            "quality record": round(quality),
            "dispute history": round(disputes),
            "credentials": round(credentials),
        },
        "risk_flags": risk_flags,
        "links": links,
        "disclaimer": "Three-model demo ensemble estimate; not a credit decision or an independently verified finding.",
    }


def supplier_summary(db: sqlite3.Connection, supplier: dict, links: dict[str, list[dict]]) -> dict:
    docs = supplier_documents(db, supplier["id"])
    result = dict(supplier)
    result["documents"] = docs
    neighbors = []
    for neighbor_row in db.execute("SELECT * FROM suppliers").fetchall():
        neighbor = dict(neighbor_row)
        neighbor["_documents"] = supplier_documents(db, neighbor["id"])
        neighbor["_links"] = links.get(neighbor["id"], [])
        neighbors.append(neighbor)
    result["assessment"] = score_supplier(
        supplier,
        docs,
        links.get(supplier["id"], []),
        neighbors,
    )
    result["document_count"] = len(docs)
    result["last_assessed"] = db.execute(
        "SELECT assessed_at FROM assessments WHERE supplier_id=? ORDER BY assessed_at DESC LIMIT 1",
        (supplier["id"],),
    ).fetchone()
    result["last_assessed"] = result["last_assessed"][0] if result["last_assessed"] else ""
    return result


class RequestError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


class AppHandler(BaseHTTPRequestHandler):
    server_version = "SupplierTrust/1.0"

    def log_message(self, fmt: str, *args) -> None:
        print(f"{self.address_string()} - {fmt % args}")

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "same-origin")
        self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'")
        super().end_headers()

    def send_json(self, status: int, data: dict | list, headers: dict[str, str] | None = None) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise RequestError(400, "Invalid Content-Length.") from exc
        if length <= 0 or length > MAX_BODY:
            raise RequestError(413 if length > MAX_BODY else 400, "Request body is empty or too large.")
        try:
            payload = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise RequestError(400, "Request body must be valid JSON.") from exc
        if not isinstance(payload, dict):
            raise RequestError(400, "Request body must be a JSON object.")
        return payload

    @staticmethod
    def required_text(payload: dict, key: str, label: str, maximum: int = 160) -> str:
        value = payload.get(key)
        if not isinstance(value, str) or not value.strip() or len(value.strip()) > maximum:
            raise RequestError(400, f"{label} is required and must be at most {maximum} characters.")
        return value.strip()

    @staticmethod
    def bounded_number(payload: dict, key: str, label: str, minimum: float, maximum: float, integer: bool = False) -> int | float:
        try:
            value = float(payload.get(key, 0))
        except (TypeError, ValueError) as exc:
            raise RequestError(400, f"{label} must be a number.") from exc
        if not minimum <= value <= maximum:
            raise RequestError(400, f"{label} must be between {minimum:g} and {maximum:g}.")
        return int(value) if integer else value

    def session_token(self) -> str:
        cookie = SimpleCookie()
        try:
            cookie.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        morsel = cookie.get("vendorly_session")
        if morsel and re.fullmatch(r"[A-Za-z0-9_-]{1,128}", morsel.value):
            return morsel.value
        return ""

    def current_user(self, db: sqlite3.Connection) -> dict | None:
        token = self.session_token()
        if not token:
            return None
        row = db.execute(
            """SELECT a.id,a.name,a.email,a.role FROM sessions s
            JOIN accounts a ON a.id=s.account_id
            WHERE s.token_hash=? AND s.expires_at>?""",
            (hashlib.sha256(token.encode("ascii")).hexdigest(), utc_now()),
        ).fetchone()
        return dict(row) if row else None

    def require_user(self, db: sqlite3.Connection) -> dict:
        user = self.current_user(db)
        if user is None:
            raise RequestError(401, "Please log in to access this workspace.")
        return user

    def create_session(self, db: sqlite3.Connection, account_id: str) -> tuple[str, str]:
        token = secrets.token_urlsafe(32)
        expires_at = (datetime.now(timezone.utc) + SESSION_DURATION).isoformat(timespec="seconds")
        with db:
            db.execute("DELETE FROM sessions WHERE expires_at<=?", (utc_now(),))
            db.execute(
                "INSERT INTO sessions (token_hash,account_id,expires_at) VALUES (?,?,?)",
                (hashlib.sha256(token.encode("ascii")).hexdigest(), account_id, expires_at),
            )
        return token, expires_at

    @staticmethod
    def public_user(db: sqlite3.Connection, account_id: str) -> dict:
        row = db.execute(
            "SELECT id,name,email,role FROM accounts WHERE id=?",
            (account_id,),
        ).fetchone()
        return dict(row)

    def register_account(self, db: sqlite3.Connection, payload: dict) -> None:
        name = self.required_text(payload, "name", "Name", 100)
        email = self.required_text(payload, "email", "Email", 254).casefold()
        if not re.fullmatch(r"[^@\s]{1,128}@[^@\s]{1,253}\.[^@\s]{2,63}", email):
            raise RequestError(400, "Enter a valid email address.")
        password = payload.get("password")
        if not isinstance(password, str) or not 8 <= len(password) <= 128:
            raise RequestError(400, "Password must be between 8 and 128 characters.")
        role = payload.get("role")
        if not isinstance(role, str) or role not in {"buyer", "supplier"}:
            raise RequestError(400, "Choose whether this account is for a buyer or supplier.")
        account_id = f"USR-{uuid.uuid4().hex[:12].upper()}"
        salt = secrets.token_bytes(16)
        password_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), salt, PASSWORD_HASH_ITERATIONS
        )
        try:
            with db:
                db.execute(
                    """INSERT INTO accounts
                    (id,name,email,role,password_salt,password_hash,created_at)
                    VALUES (?,?,?,?,?,?,?)""",
                    (account_id, name, email, role, salt.hex(), password_hash.hex(), utc_now()),
                )
        except sqlite3.IntegrityError as exc:
            raise RequestError(409, "An account with this email already exists.") from exc
        token, _ = self.create_session(db, account_id)
        self.send_json(
            201,
            {"user": self.public_user(db, account_id)},
            {"Set-Cookie": f"vendorly_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={int(SESSION_DURATION.total_seconds())}"},
        )

    def login_account(self, db: sqlite3.Connection, payload: dict) -> None:
        email = self.required_text(payload, "email", "Email", 254).casefold()
        password = payload.get("password")
        if not isinstance(password, str) or not 1 <= len(password) <= 128:
            raise RequestError(400, "Email and password are required.")
        row = db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
        if row is None:
            raise RequestError(401, "Email or password is incorrect.")
        actual_hash = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(row["password_salt"]), PASSWORD_HASH_ITERATIONS
        )
        if not secrets.compare_digest(actual_hash.hex(), row["password_hash"]):
            raise RequestError(401, "Email or password is incorrect.")
        token, _ = self.create_session(db, row["id"])
        self.send_json(
            200,
            {"user": self.public_user(db, row["id"])},
            {"Set-Cookie": f"vendorly_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={int(SESSION_DURATION.total_seconds())}"},
        )

    def logout_account(self, db: sqlite3.Connection) -> None:
        token = self.session_token()
        if token:
            with db:
                db.execute(
                    "DELETE FROM sessions WHERE token_hash=?",
                    (hashlib.sha256(token.encode("ascii")).hexdigest(),),
                )
        self.send_json(
            200,
            {"status": "ok"},
            {"Set-Cookie": "vendorly_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0"},
        )

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        try:
            with connect_db() as db:
                if parsed.path == "/api/health":
                    self.send_json(200, {"status": "ok"})
                elif parsed.path == "/api/auth/session":
                    user = self.current_user(db)
                    if user is None:
                        raise RequestError(401, "Please log in.")
                    self.send_json(200, {"user": user})
                elif parsed.path == "/" or parsed.path.startswith("/assets/"):
                    self.serve_static(parsed.path)
                elif parsed.path == "/api/dashboard":
                    self.require_user(db)
                    self.dashboard(db)
                elif parsed.path == "/api/suppliers":
                    self.require_user(db)
                    self.list_suppliers(db, parse_qs(parsed.query))
                elif parsed.path == "/api/transactions":
                    self.require_user(db)
                    self.list_transactions(db)
                elif parsed.path == "/api/relationships":
                    self.require_user(db)
                    self.send_json(200, {"suppliers": rows_as_dicts(db.execute("SELECT id,name FROM suppliers ORDER BY name").fetchall()), "links": supplier_links(db)})
                elif parsed.path.startswith("/api/suppliers/"):
                    self.require_user(db)
                    self.get_supplier(db, unquote(parsed.path.removeprefix("/api/suppliers/")))
                elif parsed.path.startswith("/api/documents/") and parsed.path.endswith("/download"):
                    self.require_user(db)
                    self.download_document(db, parsed.path.split("/")[3])
                else:
                    raise RequestError(404, "Route not found.")
        except RequestError as exc:
            self.send_json(exc.status, {"error": str(exc)})
        except sqlite3.Error:
            self.send_json(500, {"error": "A database operation failed. Check the local application logs."})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        try:
            payload = self.read_json()
            with connect_db() as db:
                if parsed.path == "/api/auth/register":
                    self.register_account(db, payload)
                elif parsed.path == "/api/auth/login":
                    self.login_account(db, payload)
                elif parsed.path == "/api/auth/logout":
                    self.logout_account(db)
                elif parsed.path == "/api/suppliers":
                    self.require_user(db)
                    self.create_supplier(db, payload)
                elif parsed.path == "/api/transactions":
                    self.require_user(db)
                    self.create_transaction(db, payload)
                elif parsed.path.startswith("/api/suppliers/") and parsed.path.endswith("/documents"):
                    self.require_user(db)
                    self.create_document(db, unquote(parsed.path.split("/")[3]), payload)
                elif parsed.path.startswith("/api/suppliers/") and parsed.path.endswith("/assess"):
                    self.require_user(db)
                    self.assess_supplier(db, unquote(parsed.path.split("/")[3]))
                else:
                    raise RequestError(404, "Route not found.")
        except RequestError as exc:
            self.send_json(exc.status, {"error": str(exc)})
        except sqlite3.Error:
            self.send_json(500, {"error": "A database operation failed. Check the local application logs."})

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        try:
            if not parsed.path.startswith("/api/suppliers/"):
                raise RequestError(404, "Route not found.")
            supplier_id = unquote(parsed.path.removeprefix("/api/suppliers/"))
            payload = self.read_json()
            with connect_db() as db:
                self.require_user(db)
                current = db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
                if current is None:
                    raise RequestError(404, "Supplier not found.")
                allowed = {"name", "category", "location", "website", "domain_age", "registration_number", "business_email", "director", "registered_address", "bank_fingerprint", "sanctions_status"}
                changes = {key: value for key, value in payload.items() if key in allowed}
                if not changes:
                    raise RequestError(400, "No editable supplier fields provided.")
                for key in ("name", "category", "location"):
                    if key in changes and (not isinstance(changes[key], str) or not changes[key].strip() or len(changes[key]) > 160):
                        raise RequestError(400, f"{key.replace('_', ' ').title()} must be a non-empty string of at most 160 characters.")
                if "sanctions_status" in changes and changes["sanctions_status"] not in {"clear", "review", "match"}:
                    raise RequestError(400, "Sanctions status must be clear, review, or match.")
                if "domain_age" in changes:
                    changes["domain_age"] = self.bounded_number(payload, "domain_age", "Domain age", 0, 100, True)
                for key, value in changes.items():
                    if isinstance(value, str):
                        changes[key] = value.strip()
                changes["updated_at"] = utc_now()
                assignments = ",".join(f"{key}=?" for key in changes)
                db.execute(f"UPDATE suppliers SET {assignments} WHERE id=?", (*changes.values(), supplier_id))
                self.log_activity(db, "supplier", f"Supplier profile updated: {changes.get('name', current['name'])}", supplier_id)
                self.send_json(200, supplier_summary(db, dict(db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()), supplier_links(db)))

        except RequestError as exc:
            self.send_json(exc.status, {"error": str(exc)})
        except sqlite3.Error:
            self.send_json(500, {"error": "A database operation failed. Check the local application logs."})

    def dashboard(self, db: sqlite3.Connection) -> None:
        links = supplier_links(db)
        suppliers = [supplier_summary(db, dict(row), links) for row in db.execute("SELECT * FROM suppliers ORDER BY name")]
        assessments = [item["assessment"] for item in suppliers]
        activity = rows_as_dicts(db.execute(
            """SELECT a.*,s.name AS supplier_name FROM activity a
            LEFT JOIN suppliers s ON s.id=a.supplier_id ORDER BY a.created_at DESC LIMIT 8"""
        ).fetchall())
        transactions = self.transaction_rows(db, 6)
        docs = rows_as_dicts(db.execute("SELECT status FROM documents").fetchall())
        self.send_json(200, {
            "metrics": {
                "suppliers": len(suppliers),
                "strong": sum(score["trust_score"] >= 80 for score in assessments),
                "watch": sum(60 <= score["trust_score"] < 80 for score in assessments),
                "high_risk": sum(score["trust_score"] < 60 for score in assessments),
                "transactions": db.execute("SELECT COUNT(*) FROM transactions").fetchone()[0],
                "documents": len(docs),
                "expired_documents": sum(doc["status"] == "expired" for doc in docs),
                "shared_identity_signals": sum(len(values) for values in links.values()) // 2,
            },
            "suppliers": sorted(suppliers, key=lambda item: item["assessment"]["trust_score"]),
            "activity": activity,
            "transactions": transactions,
        })

    def list_suppliers(self, db: sqlite3.Connection, query: dict) -> None:
        search = query.get("q", [""])[0].strip().casefold()
        links = supplier_links(db)
        suppliers = [supplier_summary(db, dict(row), links) for row in db.execute("SELECT * FROM suppliers ORDER BY name")]
        if search:
            suppliers = [
                item for item in suppliers
                if search in " ".join(str(item.get(key, "")) for key in ("id", "name", "category", "location", "director")).casefold()
            ]
        band = query.get("band", [""])[0]
        if band in {"strong", "watch", "high"}:
            suppliers = [item for item in suppliers if item["assessment"]["risk_band"] == band]
        self.send_json(200, {"suppliers": suppliers})

    def get_supplier(self, db: sqlite3.Connection, supplier_id: str) -> None:
        row = db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
        if row is None:
            raise RequestError(404, "Supplier not found.")
        result = supplier_summary(db, dict(row), supplier_links(db))
        result["transactions"] = self.transaction_rows(db, None, supplier_id)
        result["assessments"] = rows_as_dicts(db.execute(
            "SELECT trust_score,quality_score,flight_risk,explanation,assessed_at FROM assessments WHERE supplier_id=? ORDER BY assessed_at DESC LIMIT 10",
            (supplier_id,),
        ).fetchall())
        self.send_json(200, result)

    def create_supplier(self, db: sqlite3.Connection, payload: dict) -> None:
        name = self.required_text(payload, "name", "Supplier name")
        category = self.required_text(payload, "category", "Category")
        location = self.required_text(payload, "location", "Location")
        now = utc_now()
        supplier_id = f"SUP-{uuid.uuid4().hex[:6].upper()}"
        website = str(payload.get("website", "")).strip()[:200]
        if website and not re.fullmatch(r"[A-Za-z0-9.-]+\.[A-Za-z]{2,}", website):
            raise RequestError(400, "Website must be a domain name without a URL scheme.")
        domain_age = self.bounded_number(payload, "domain_age", "Domain age", 0, 100, True)
        with db:
            db.execute(
                """INSERT INTO suppliers
                (id,name,category,location,website,domain_age,registration_number,business_email,
                 director,registered_address,bank_fingerprint,sanctions_status,buyer_count,orders,
                 on_time_rate,avg_delivery_days,dispute_rate,quality_reject_rate,created_at,updated_at)
                 VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (supplier_id, name, category, location, website, domain_age,
                 str(payload.get("registration_number", "")).strip()[:100],
                 str(payload.get("business_email", "")).strip()[:160],
                 str(payload.get("director", "")).strip()[:160],
                 str(payload.get("registered_address", "")).strip()[:240],
                 str(payload.get("bank_fingerprint", "")).strip()[:100],
                 "clear", 0, 0, 0, 0, 0, 0, now, now),
            )
            self.log_activity(db, "supplier", f"Supplier added: {name}", supplier_id)
        self.send_json(201, supplier_summary(db, dict(db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()), supplier_links(db)))

    def assess_supplier(self, db: sqlite3.Connection, supplier_id: str) -> None:
        row = db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
        if row is None:
            raise RequestError(404, "Supplier not found.")
        details = supplier_summary(db, dict(row), supplier_links(db))
        assessment = details["assessment"]
        now = utc_now()
        explanation = json.dumps({
            "components": assessment["components"],
            "risk_flags": assessment["risk_flags"],
            "model_scores": assessment["model_scores"],
            "model_consensus": assessment["model_consensus"],
            "response": assessment["response"],
        })
        with db:
            db.execute(
                "INSERT INTO assessments (id,supplier_id,trust_score,quality_score,flight_risk,explanation,assessed_at) VALUES (?,?,?,?,?,?,?)",
                (f"ASM-{uuid.uuid4().hex[:8].upper()}", supplier_id, assessment["trust_score"], assessment["quality_score"], assessment["flight_risk"], explanation, now),
            )
            self.log_activity(db, "assessment", f"Trust assessment refreshed: {row['name']} scored {assessment['trust_score']}/100", supplier_id)
        self.send_json(200, {"assessment": assessment, "assessed_at": now})

    def create_document(self, db: sqlite3.Connection, supplier_id: str, payload: dict) -> None:
        supplier = db.execute("SELECT id,name FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
        if supplier is None:
            raise RequestError(404, "Supplier not found.")
        doc_type = self.required_text(payload, "document_type", "Document type")
        issuer = str(payload.get("issuer", "")).strip()[:160]
        reference = str(payload.get("reference_number", "")).strip()[:120]
        expiry = str(payload.get("expiry_date", "")).strip()
        if expiry:
            try:
                date.fromisoformat(expiry)
            except ValueError as exc:
                raise RequestError(400, "Expiry date must use YYYY-MM-DD format.") from exc

        filename = ""
        stored_name = ""
        digest = ""
        encoded = payload.get("file_base64", "")
        if encoded:
            if not isinstance(encoded, str) or len(encoded) > MAX_UPLOAD * 4 // 3 + 16:
                raise RequestError(413, "Document file must be 5 MB or smaller.")
            filename = str(payload.get("filename", "document")).replace("\\", "/").split("/")[-1][:160]
            extension = Path(filename).suffix.lower()
            if extension not in ALLOWED_EXTENSIONS:
                raise RequestError(400, "Only PDF, PNG, JPG, and JPEG documents are accepted.")
            try:
                content = base64.b64decode(encoded, validate=True)
            except (ValueError, base64.binascii.Error) as exc:
                raise RequestError(400, "Document upload is not valid base64 data.") from exc
            if not content or len(content) > MAX_UPLOAD:
                raise RequestError(413, "Document file must be non-empty and 5 MB or smaller.")
            signatures = {
                ".pdf": content.startswith(b"%PDF-"),
                ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
                ".jpg": content.startswith(b"\xff\xd8\xff"),
                ".jpeg": content.startswith(b"\xff\xd8\xff"),
            }
            if not signatures[extension]:
                raise RequestError(400, "The file content does not match its PDF, PNG, or JPEG extension.")
            stored_name = f"{uuid.uuid4().hex}{extension}"
            digest = hashlib.sha256(content).hexdigest()
            (UPLOAD_ROOT / stored_name).write_bytes(content)

        status = document_status(issuer, reference, expiry)
        doc_id = f"DOC-{uuid.uuid4().hex[:8].upper()}"
        now = utc_now()
        try:
            with db:
                db.execute(
                    """INSERT INTO documents
                    (id,supplier_id,document_type,issuer,reference_number,expiry_date,filename,stored_name,sha256,status,created_at)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (doc_id, supplier_id, doc_type, issuer, reference, expiry, filename, stored_name, digest, status, now),
                )
                self.log_activity(db, "document", f"Credential recorded for {supplier['name']}: {doc_type} ({status.replace('_', ' ')})", supplier_id)
        except Exception:
            if stored_name:
                (UPLOAD_ROOT / stored_name).unlink(missing_ok=True)
            raise
        self.send_json(201, {"document": next(doc for doc in supplier_documents(db, supplier_id) if doc["id"] == doc_id)})

    def create_transaction(self, db: sqlite3.Connection, payload: dict) -> None:
        supplier_id = self.required_text(payload, "supplier_id", "Supplier")
        supplier = db.execute("SELECT * FROM suppliers WHERE id=?", (supplier_id,)).fetchone()
        if supplier is None:
            raise RequestError(404, "Supplier not found.")
        po = self.required_text(payload, "purchase_order", "Purchase order", 60)
        material = self.required_text(payload, "material", "Material", 160)
        ordered_at = self.required_text(payload, "ordered_at", "Order date", 10)
        due_at = self.required_text(payload, "due_at", "Due date", 10)
        delivered_at = str(payload.get("delivered_at", "")).strip()
        for label, value in (("Order date", ordered_at), ("Due date", due_at), ("Delivery date", delivered_at)):
            if value:
                try:
                    date.fromisoformat(value)
                except ValueError as exc:
                    raise RequestError(400, f"{label} must use YYYY-MM-DD format.") from exc
        quality_status = payload.get("quality", "pending")
        if quality_status not in {"accepted", "rejected", "disputed", "pending"}:
            raise RequestError(400, "Quality status must be accepted, rejected, disputed, or pending.")
        amount = self.bounded_number(payload, "amount", "Order amount", 0, 1_000_000_000)
        notes = str(payload.get("notes", "")).strip()[:500]
        now = utc_now()
        transaction_id = f"TX-{uuid.uuid4().hex[:8].upper()}"
        with db:
            db.execute(
                """INSERT INTO transactions
                (id,supplier_id,purchase_order,material,ordered_at,due_at,delivered_at,quality,amount,notes,created_at)
                VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (transaction_id, supplier_id, po, material, ordered_at, due_at, delivered_at, quality_status, amount, notes, now),
            )
            old_orders = supplier["orders"]
            new_orders = old_orders + 1
            on_time_rate = supplier["on_time_rate"] * old_orders / new_orders if old_orders else 0
            avg_delivery = supplier["avg_delivery_days"] * old_orders / new_orders if old_orders else 0
            dispute_rate = supplier["dispute_rate"] * old_orders / new_orders if old_orders else 0
            reject_rate = supplier["quality_reject_rate"] * old_orders / new_orders if old_orders else 0
            if delivered_at:
                is_on_time = delivered_at <= due_at
                on_time_rate = (supplier["on_time_rate"] * old_orders + (100 if is_on_time else 0)) / new_orders
                days = (date.fromisoformat(delivered_at) - date.fromisoformat(ordered_at)).days
                avg_delivery = (supplier["avg_delivery_days"] * old_orders + max(0, days)) / new_orders
            if quality_status in {"disputed", "rejected"}:
                dispute_rate = (supplier["dispute_rate"] * old_orders + 100) / new_orders
            if quality_status == "rejected":
                reject_rate = (supplier["quality_reject_rate"] * old_orders + 100) / new_orders
            db.execute(
                """UPDATE suppliers SET orders=?,on_time_rate=?,avg_delivery_days=?,dispute_rate=?,
                quality_reject_rate=?,updated_at=? WHERE id=?""",
                (new_orders, on_time_rate, avg_delivery, dispute_rate, reject_rate, now, supplier_id),
            )
            self.log_activity(db, "transaction", f"Transaction recorded for {supplier['name']}: {po} ({quality_status})", supplier_id)
        self.send_json(201, {"transaction": self.transaction_rows(db, 1, supplier_id)[0]})

    @staticmethod
    def log_activity(db: sqlite3.Connection, kind: str, message: str, supplier_id: str | None) -> None:
        db.execute(
            "INSERT INTO activity (id,kind,message,supplier_id,created_at) VALUES (?,?,?,?,?)",
            (f"ACT-{uuid.uuid4().hex[:8].upper()}", kind, message, supplier_id, utc_now()),
        )

    @staticmethod
    def transaction_rows(db: sqlite3.Connection, limit: int | None, supplier_id: str | None = None) -> list[dict]:
        sql = """SELECT t.*,s.name AS supplier_name FROM transactions t
                 JOIN suppliers s ON s.id=t.supplier_id"""
        args: list = []
        if supplier_id:
            sql += " WHERE t.supplier_id=?"
            args.append(supplier_id)
        sql += " ORDER BY t.ordered_at DESC"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(limit)
        return rows_as_dicts(db.execute(sql, args).fetchall())

    def list_transactions(self, db: sqlite3.Connection) -> None:
        self.send_json(200, {"transactions": self.transaction_rows(db, None)})

    def download_document(self, db: sqlite3.Connection, doc_id: str) -> None:
        row = db.execute("SELECT filename,stored_name FROM documents WHERE id=?", (doc_id,)).fetchone()
        if row is None or not row["stored_name"]:
            raise RequestError(404, "Document file not found.")
        path = (UPLOAD_ROOT / row["stored_name"]).resolve()
        if path.parent != UPLOAD_ROOT.resolve() or not path.is_file():
            raise RequestError(404, "Document file not found.")
        body = path.read_bytes()
        content_type = mimetypes.guess_type(row["filename"])[0] or "application/octet-stream"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        safe_name = re.sub(r"[^A-Za-z0-9._-]", "_", row["filename"])
        self.send_header("Content-Disposition", f'attachment; filename="{safe_name}"')
        self.end_headers()
        self.wfile.write(body)

    def serve_static(self, route: str) -> None:
        if route == "/":
            path = WEB_ROOT / "index.html"
        else:
            relative = unquote(route.removeprefix("/assets/"))
            if "/" in relative or "\\" in relative or relative.startswith("."):
                raise RequestError(404, "File not found.")
            path = WEB_ROOT / relative
        if not path.is_file():
            raise RequestError(404, "File not found.")
        body = path.read_bytes()
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {"application/javascript"}:
            content_type += "; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    initialize_db()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "8000"))
    server = ThreadingHTTPServer((host, port), AppHandler)
    print(f"Supplier Trust Registry running at http://{host}:{port}")
    print("Demo data is local and synthetic; no external registries or AI services are contacted.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()


