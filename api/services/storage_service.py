"""Pluggable Object Storage adapter: local filesystem (default), Cloudflare R2 Edge Worker, or R2/S3 via AWS SigV4."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import shutil
from typing import Any
import urllib.parse
import urllib.request

from api.config import Settings
from api.services.pos_adapters import sanitize_filename
from src.config import to_long_path

logger = logging.getLogger("retailpilot.storage")
EDGE_USER_AGENT = "RetailPilot-API/1.0"


def _sigv4_sign(key: bytes, msg: str) -> bytes:
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _sigv4_signing_key(secret_key: str, date_stamp: str, region: str, service: str = "s3") -> bytes:
    k_date = _sigv4_sign(("AWS4" + secret_key).encode("utf-8"), date_stamp)
    k_region = _sigv4_sign(k_date, region)
    k_service = _sigv4_sign(k_region, service)
    return _sigv4_sign(k_service, "aws4_request")


def _s3_signed_request(
    *,
    settings: Settings,
    object_key: str,
    method: str,
    content: bytes = b"",
    content_type: str = "",
) -> urllib.request.Request:
    """Build an AWS SigV4 signed request against the configured S3/R2 endpoint."""
    endpoint = settings.s3_endpoint_url.rstrip("/")
    bucket = settings.s3_bucket.strip("/")
    region = (settings.s3_region or "auto").strip()
    clean_key = "/".join(
        urllib.parse.quote(part, safe="-_.~")
        for part in object_key.strip("/").split("/")
        if part
    )
    url = f"{endpoint}/{bucket}/{clean_key}"
    parsed = urllib.parse.urlparse(url)
    host = parsed.netloc
    canonical_uri = parsed.path or "/"

    now = datetime.now(timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    date_stamp = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(content).hexdigest()

    headers_map: dict[str, str] = {
        "host": host,
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
    }
    if content_type:
        headers_map["content-type"] = content_type

    sorted_header_names = sorted(headers_map.keys())
    canonical_headers = "".join(f"{k}:{headers_map[k]}\n" for k in sorted_header_names)
    signed_headers = ";".join(sorted_header_names)
    canonical_request = "\n".join(
        [
            method,
            canonical_uri,
            "",
            canonical_headers,
            signed_headers,
            payload_hash,
        ]
    )
    credential_scope = f"{date_stamp}/{region}/s3/aws4_request"
    string_to_sign = "\n".join(
        [
            "AWS4-HMAC-SHA256",
            amz_date,
            credential_scope,
            hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
        ]
    )
    signing_key = _sigv4_signing_key(settings.s3_secret_access_key, date_stamp, region)
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    auth_header = (
        f"AWS4-HMAC-SHA256 Credential={settings.s3_access_key_id}/{credential_scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )

    req_headers = {
        "x-amz-content-sha256": payload_hash,
        "x-amz-date": amz_date,
        "Authorization": auth_header,
    }
    if content_type:
        req_headers["Content-Type"] = content_type

    return urllib.request.Request(
        url,
        data=content if method == "PUT" else None,
        headers=req_headers,
        method=method,
    )


def put_object_s3_compatible(
    *,
    settings: Settings,
    object_key: str,
    content: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload bytes to Cloudflare R2 or S3 using pure-stdlib AWS Signature Version 4."""
    req = _s3_signed_request(
        settings=settings,
        object_key=object_key,
        method="PUT",
        content=content,
        content_type=content_type,
    )
    bucket = settings.s3_bucket.strip("/")
    with urllib.request.urlopen(req, timeout=20.0) as resp:
        resp.read()
    return f"s3://{bucket}/{object_key.strip('/')}"


def get_object_s3_compatible(
    *,
    settings: Settings,
    object_key: str,
    timeout_s: float = 20.0,
) -> bytes | None:
    """Download object bytes from S3-compatible/R2 storage using AWS SigV4."""
    if not settings.is_r2_s3_configured:
        return None
    req = _s3_signed_request(
        settings=settings,
        object_key=object_key,
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.read()
    except Exception as exc:
        logger.warning("S3/R2 read failed for %s: %s", object_key, exc)
        return None


def delete_object_s3_compatible(
    *,
    settings: Settings,
    object_key: str,
    timeout_s: float = 10.0,
) -> bool:
    """Delete an object from S3-compatible/R2 storage (best-effort)."""
    if not settings.is_r2_s3_configured:
        return False
    req = _s3_signed_request(
        settings=settings,
        object_key=object_key,
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            resp.read()
        return True
    except Exception as exc:
        logger.warning("S3/R2 delete failed for %s: %s", object_key, exc)
        return False


def put_object_cloudflare_edge(
    *,
    settings: Settings,
    object_key: str,
    content: bytes,
    content_type: str = "application/octet-stream",
) -> str:
    """Upload bytes to Cloudflare R2 via the authenticated retailpilot-edge Worker."""
    edge_url = settings.cloudflare_edge_url.rstrip("/")
    clean_key = "/".join(
        urllib.parse.quote(part, safe="-_.~")
        for part in object_key.strip("/").split("/")
        if part
    )
    url = f"{edge_url}/r2/{clean_key}"
    req = urllib.request.Request(
        url,
        data=content,
        headers={
            "Authorization": f"Bearer {settings.cloudflare_edge_secret}",
            "Content-Type": content_type,
            "User-Agent": EDGE_USER_AGENT,
        },
        method="PUT",
    )
    with urllib.request.urlopen(req, timeout=20.0) as resp:
        resp.read()
    bucket = (settings.cloudflare_r2_bucket or settings.s3_bucket or "retailpilot-uploads").strip("/")
    return f"r2://{bucket}/{object_key.strip('/')}"


def get_object_cloudflare_edge(
    *,
    settings: Settings,
    object_key: str,
    timeout_s: float = 20.0,
) -> bytes | None:
    """Download object bytes from Cloudflare R2 via the retailpilot-edge Worker."""
    if not settings.is_cloudflare_edge_configured:
        return None
    edge_url = settings.cloudflare_edge_url.rstrip("/")
    clean_key = "/".join(
        urllib.parse.quote(part, safe="-_.~")
        for part in object_key.strip("/").split("/")
        if part
    )
    url = f"{edge_url}/r2/{clean_key}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {settings.cloudflare_edge_secret}",
            "User-Agent": EDGE_USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            return resp.read()
    except Exception as exc:
        logger.warning("Cloudflare Edge R2 read failed for %s: %s", object_key, exc)
        return None


def delete_object_cloudflare_edge(
    *,
    settings: Settings,
    object_key: str,
    timeout_s: float = 10.0,
) -> bool:
    """Delete an object from Cloudflare R2 via the retailpilot-edge Worker (best-effort)."""
    if not settings.is_cloudflare_edge_configured:
        return False
    clean_key = "/".join(
        urllib.parse.quote(part, safe="-_.~")
        for part in (object_key or "").strip("/").split("/")
        if part
    )
    if not clean_key:
        return False
    edge_url = settings.cloudflare_edge_url.rstrip("/")
    url = f"{edge_url}/r2/{clean_key}"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {settings.cloudflare_edge_secret}",
            "User-Agent": EDGE_USER_AGENT,
        },
        method="DELETE",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            resp.read()
        return True
    except Exception as exc:
        logger.warning("Cloudflare Edge R2 delete failed for %s: %s", object_key, exc)
        return False


def fetch_cloudflare_edge_health(settings: Settings, timeout_s: float = 4.0) -> dict[str, Any] | None:
    """Fetch live binding health from the retailpilot-edge Cloudflare Worker (best-effort)."""
    if not settings.is_cloudflare_edge_configured:
        return None
    url = f"{settings.cloudflare_edge_url.rstrip('/')}/health"
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {settings.cloudflare_edge_secret}",
            "User-Agent": EDGE_USER_AGENT,
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
        parsed = json.loads(raw)
        return parsed if isinstance(parsed, dict) else None
    except Exception as exc:
        logger.warning("Cloudflare Edge health probe failed: %s", exc)
        return None


def _persist_bundle_at(
    *,
    settings: Settings,
    base_key: str,
    local_dir: Path,
    files: dict[str, tuple[str, bytes]],
    kind_label: str,
) -> str:
    """Persist sanitized files to R2 Edge / R2-S3 when configured, else to local_dir."""
    if settings.is_r2_edge_configured:
        try:
            for kind, (orig_name, content) in files.items():
                safe_name = sanitize_filename(orig_name)
                ctype = (
                    "text/csv"
                    if safe_name.lower().endswith(".csv")
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                put_object_cloudflare_edge(
                    settings=settings,
                    object_key=f"{base_key}/{kind}_{safe_name}",
                    content=content,
                    content_type=ctype,
                )
            bucket = (settings.cloudflare_r2_bucket or settings.s3_bucket or "retailpilot-uploads").strip("/")
            return f"r2://{bucket}/{base_key}"
        except Exception as exc:
            logger.warning("Cloudflare Edge R2 %s failed, falling back to local storage: %s", kind_label, exc)

    if settings.is_r2_s3_configured:
        try:
            for kind, (orig_name, content) in files.items():
                safe_name = sanitize_filename(orig_name)
                ctype = (
                    "text/csv"
                    if safe_name.lower().endswith(".csv")
                    else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
                put_object_s3_compatible(
                    settings=settings,
                    object_key=f"{base_key}/{kind}_{safe_name}",
                    content=content,
                    content_type=ctype,
                )
            return f"s3://{settings.s3_bucket.strip('/')}/{base_key}"
        except Exception as exc:
            logger.warning("R2/S3 %s failed, falling back to local storage: %s", kind_label, exc)

    os.makedirs(to_long_path(local_dir), exist_ok=True)
    for kind, (orig_name, content) in files.items():
        safe_name = sanitize_filename(orig_name)
        dest_path = local_dir / f"{kind}_{safe_name}"
        with open(to_long_path(dest_path), "wb") as handle:
            handle.write(content)
    return str(local_dir)


def persist_upload_bundle(
    *,
    settings: Settings,
    store_id: int,
    upload_id: int,
    files: dict[str, tuple[str, bytes]],
) -> str:
    """Persist uploaded POS files to Cloudflare R2 (Edge Worker or S3 SigV4) when configured, else local disk."""
    prefix = (settings.s3_key_prefix or "retailpilot").strip("/")
    base_key = f"{prefix}/uploads/{store_id}/{upload_id}"
    local_dir = Path(settings.storage_dir) / str(store_id) / str(upload_id)
    return _persist_bundle_at(
        settings=settings,
        base_key=base_key,
        local_dir=local_dir,
        files=files,
        kind_label="upload",
    )


def persist_preview_bundle(
    *,
    settings: Settings,
    store_id: int,
    preview_id: str,
    files: dict[str, tuple[str, bytes]],
) -> str:
    """Stage normalized preview files cleanly away from active store upload directories."""
    prefix = (settings.s3_key_prefix or "retailpilot").strip("/")
    safe_preview_id = sanitize_filename(preview_id)
    base_key = f"{prefix}/previews/{store_id}/{safe_preview_id}"
    local_dir = Path(settings.storage_dir) / "_previews" / str(int(store_id)) / safe_preview_id
    return _persist_bundle_at(
        settings=settings,
        base_key=base_key,
        local_dir=local_dir,
        files=files,
        kind_label="preview stage",
    )


def read_preview_bundle_file(
    *,
    settings: Settings,
    storage_dir: str,
    orig_name: str,
    kind: str = "sales",
) -> bytes | None:
    """Read back a staged preview file from R2/S3 or local preview storage."""
    return read_persisted_upload_file(
        settings=settings,
        storage_dir=storage_dir,
        orig_name=orig_name,
        kind=kind,
    )


def read_persisted_upload_file(
    *,
    settings: Settings,
    storage_dir: str,
    orig_name: str,
    kind: str = "sales",
) -> bytes | None:
    """Read back a previously persisted upload file from Cloudflare R2 Edge or local disk."""
    loc = (storage_dir or "").strip()
    if not loc or not orig_name:
        return None
    safe_name = sanitize_filename(orig_name)
    file_part = f"{kind}_{safe_name}"

    if loc.startswith("r2://"):
        # Format: r2://<bucket>/<prefix>/uploads/<store_id>/<upload_id>
        without_scheme = loc[len("r2://") :]
        if "/" not in without_scheme:
            return None
        _, base_key = without_scheme.split("/", 1)
        return get_object_cloudflare_edge(
            settings=settings,
            object_key=f"{base_key.strip('/')}/{file_part}",
        )

    if loc.startswith("s3://"):
        without_scheme = loc[len("s3://") :]
        if "/" not in without_scheme:
            return None
        _, base_key = without_scheme.split("/", 1)
        return get_object_s3_compatible(
            settings=settings,
            object_key=f"{base_key.strip('/')}/{file_part}",
        )

    candidate = Path(loc) / file_part
    try:
        with open(to_long_path(candidate), "rb") as handle:
            return handle.read()
    except OSError:
        return None


def _count_files_in_dir(target_dir: Path) -> int:
    count = 0
    for _root, _dirs, files in os.walk(to_long_path(target_dir)):
        count += len(files)
    return count


def _delete_bundle_location(
    *,
    settings: Settings,
    storage_dir: str,
    filenames_map: dict[str, Any] | None = None,
) -> int:
    """Safely remove a single local directory or R2/S3 prefix for an upload or staged preview."""
    loc = (storage_dir or "").strip()
    if not loc:
        return 0
    purged_count = 0

    if loc.startswith("r2://") or loc.startswith("s3://"):
        is_r2 = loc.startswith("r2://")
        without_scheme = loc[5:]
        if "/" not in without_scheme or not isinstance(filenames_map, dict):
            return 0
        _, base_key = without_scheme.split("/", 1)
        base_key = base_key.strip("/")
        if not base_key:
            return 0
        for kind, orig_name in filenames_map.items():
            kind_str = str(kind or "").strip()
            orig_str = str(orig_name or "").strip()
            if not kind_str or not orig_str:
                continue
            object_key = f"{base_key}/{kind_str}_{sanitize_filename(orig_str)}"
            ok = (
                delete_object_cloudflare_edge(settings=settings, object_key=object_key)
                if is_r2
                else delete_object_s3_compatible(settings=settings, object_key=object_key)
            )
            if ok:
                purged_count += 1
        return purged_count

    try:
        storage_root = Path(settings.storage_dir).resolve()
        candidate = Path(loc).resolve()
        if candidate == storage_root or not candidate.is_relative_to(storage_root):
            return 0
        cand_long = to_long_path(candidate)
        if os.path.isdir(cand_long):
            purged_count += _count_files_in_dir(candidate)
            shutil.rmtree(cand_long, ignore_errors=True)
    except Exception as exc:
        logger.warning("Single bundle cleanup skipped (%s): %s", loc, exc)
    return purged_count


def delete_preview_bundle(
    *,
    settings: Settings,
    storage_dir: str,
    filenames_map: dict[str, Any] | None = None,
) -> int:
    """Delete staged preview files (local preview subdir or R2/S3 preview objects)."""
    return _delete_bundle_location(
        settings=settings,
        storage_dir=storage_dir,
        filenames_map=filenames_map,
    )


def delete_upload_storage_dir(
    *,
    settings: Settings,
    storage_dir: str,
    filenames_map: dict[str, Any] | None = None,
) -> int:
    """Delete a single pruned upload directory or R2/S3 prefix without touching sibling versions."""
    return _delete_bundle_location(
        settings=settings,
        storage_dir=storage_dir,
        filenames_map=filenames_map,
    )


def delete_store_storage(
    *,
    settings: Settings,
    store_id: int,
    upload_locations: list[str] | None = None,
    filenames_by_location: list[tuple[str, dict[str, Any]]] | None = None,
) -> int:
    """Purge all uploaded local and Cloudflare R2 files for a store (best-effort, never raises)."""
    purged_count = 0

    try:
        storage_root = Path(settings.storage_dir).resolve()
        target_dir = Path(settings.storage_dir) / str(int(store_id))
        target_long = to_long_path(target_dir)
        if os.path.isdir(target_long):
            purged_count += _count_files_in_dir(target_dir)
            shutil.rmtree(target_long, ignore_errors=True)

        # Clean up any additional local upload directories still residing under settings.storage_dir
        for raw_loc in upload_locations or []:
            loc = (raw_loc or "").strip()
            if not loc or loc.startswith(("r2://", "s3://")):
                continue
            try:
                candidate = Path(loc).resolve()
                if candidate == storage_root or not candidate.is_relative_to(storage_root):
                    continue
                cand_long = to_long_path(candidate)
                if os.path.isdir(cand_long):
                    purged_count += _count_files_in_dir(candidate)
                    shutil.rmtree(cand_long, ignore_errors=True)
            except Exception as loc_exc:
                logger.warning("Local upload cleanup skipped for store %s (%s): %s", store_id, loc, loc_exc)
    except Exception as exc:
        logger.warning("Local storage purge failed for store %s: %s", store_id, exc)

    if settings.is_cloudflare_edge_configured and filenames_by_location:
        seen_keys: set[str] = set()
        for raw_loc, filenames_map in filenames_by_location:
            try:
                loc = (raw_loc or "").strip()
                if not loc.startswith("r2://") or not isinstance(filenames_map, dict):
                    continue
                without_scheme = loc[len("r2://") :]
                if "/" not in without_scheme:
                    continue
                _, base_key = without_scheme.split("/", 1)
                base_key = base_key.strip("/")
                if not base_key:
                    continue
                for kind, orig_name in filenames_map.items():
                    kind_str = str(kind or "").strip()
                    orig_str = str(orig_name or "").strip()
                    if not kind_str or not orig_str:
                        continue
                    safe_name = sanitize_filename(orig_str)
                    object_key = f"{base_key}/{kind_str}_{safe_name}"
                    if object_key in seen_keys:
                        continue
                    seen_keys.add(object_key)
                    if delete_object_cloudflare_edge(settings=settings, object_key=object_key):
                        purged_count += 1
            except Exception as r2_exc:
                logger.warning("R2 storage purge entry failed for store %s: %s", store_id, r2_exc)

    return purged_count
