"""Object storage: S3 in AWS, a local folder for development and tests (STORAGE_MODE=local, LOCAL_ROOT=...).

Bucket layout (one data bucket):
  rbn/incoming/<upload id>.zip            presigned uploads land here; deleted after ingest
  rbn/raw/<YYYY-MM-DD>/<YYYYMMDD>.zip     the original RBN file, kept indefinitely (Intelligent-Tiering)
  rbn/parquet/<YYYY-MM-DD>/spots.parquet  CW and RTTY spots, sorted by spotted call (Intelligent-Tiering)
  rbn/parquet/<YYYY-MM-DD>/floor_hist.parquet, conditions.parquet, skimmers.csv, geomag.json, meta.json
  calendar/contests.json                  the editable contest calendar
  users/<user>/cabrillo/<id>.log          private Cabrillo uploads (expire with the job outputs)
  jobs/<user>/<job id>/...                private job outputs (expire after RESULT_RETENTION_DAYS)
"""
import json
import os
import pathlib
import shutil

MODE = os.environ.get("STORAGE_MODE", "s3")
BUCKET = os.environ.get("DATA_BUCKET", "")
LOCAL_ROOT = pathlib.Path(os.environ.get("LOCAL_ROOT", "/tmp/rbncompare-local"))
TIERED = "INTELLIGENT_TIERING"

_s3 = None


def s3():
    global _s3
    if _s3 is None:
        import boto3
        from botocore.config import Config
        region = os.environ.get("AWS_REGION", "us-east-2")
        # Regional virtual-hosted URLs (https://<bucket>.s3.<region>.amazonaws.com), which the site's CSP allows.
        _s3 = boto3.client("s3", region_name=region, endpoint_url=f"https://s3.{region}.amazonaws.com",
                           config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}))
    return _s3


def _p(key):
    p = LOCAL_ROOT / key
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def exists(key):
    if MODE == "local":
        return (LOCAL_ROOT / key).exists()
    try:
        s3().head_object(Bucket=BUCKET, Key=key)
        return True
    except s3().exceptions.ClientError as e:
        if e.response["Error"]["Code"] in ("404", "NoSuchKey", "NotFound"):
            return False
        raise


def size(key):
    if MODE == "local":
        return (LOCAL_ROOT / key).stat().st_size
    return s3().head_object(Bucket=BUCKET, Key=key)["ContentLength"]


def get_bytes(key):
    if MODE == "local":
        return (LOCAL_ROOT / key).read_bytes()
    return s3().get_object(Bucket=BUCKET, Key=key)["Body"].read()


def get_json(key, default=None):
    try:
        return json.loads(get_bytes(key))
    except Exception:
        if default is not None:
            return default
        raise


def put_bytes(key, data, content_type="application/octet-stream", tiered=False):
    if MODE == "local":
        _p(key).write_bytes(data)
        return
    extra = {"StorageClass": TIERED} if tiered else {}
    s3().put_object(Bucket=BUCKET, Key=key, Body=data, ContentType=content_type, **extra)


def put_json(key, obj, tiered=False):
    put_bytes(key, json.dumps(obj, indent=1, default=str).encode(), "application/json", tiered)


def download(key, path):
    if MODE == "local":
        shutil.copy(LOCAL_ROOT / key, path)
        return
    s3().download_file(BUCKET, key, str(path))


def upload(path, key, content_type="application/octet-stream", tiered=False):
    if MODE == "local":
        shutil.copy(path, _p(key))
        return
    extra = {"ContentType": content_type}
    if tiered:
        extra["StorageClass"] = TIERED
    s3().upload_file(str(path), BUCKET, key, ExtraArgs=extra)


def copy(src, dst, tiered=False):
    if MODE == "local":
        shutil.copy(LOCAL_ROOT / src, _p(dst))
        return
    extra = {"StorageClass": TIERED} if tiered else {}
    s3().copy({"Bucket": BUCKET, "Key": src}, BUCKET, dst, ExtraArgs=extra)


def delete(key):
    if MODE == "local":
        (LOCAL_ROOT / key).unlink(missing_ok=True)
        return
    s3().delete_object(Bucket=BUCKET, Key=key)


def list_prefixes(prefix):
    """Immediate 'folders' under prefix (names only)."""
    if MODE == "local":
        d = LOCAL_ROOT / prefix
        return sorted(p.name for p in d.iterdir() if p.is_dir()) if d.exists() else []
    out, token = [], None
    while True:
        kw = dict(Bucket=BUCKET, Prefix=prefix, Delimiter="/")
        if token:
            kw["ContinuationToken"] = token
        r = s3().list_objects_v2(**kw)
        out += [c["Prefix"][len(prefix):].rstrip("/") for c in r.get("CommonPrefixes", [])]
        if not r.get("IsTruncated"):
            return sorted(out)
        token = r["NextContinuationToken"]


def local_path(key):
    """Path of a stored object usable by pyarrow: the file itself (local) or an s3:// URI."""
    if MODE == "local":
        return str(LOCAL_ROOT / key)
    return f"{BUCKET}/{key}"


def presign_get(key, filename, ttl=3600):
    if MODE == "local":
        return f"file://{LOCAL_ROOT / key}"
    return s3().generate_presigned_url(
        "get_object", ExpiresIn=ttl,
        Params={"Bucket": BUCKET, "Key": key, "ResponseContentDisposition": f'attachment; filename="{filename}"'})


def presign_post(key, max_bytes, content_type, tiered=False, ttl=900):
    """Browser upload form (POST) limited to max_bytes."""
    fields = {"Content-Type": content_type}
    conditions = [["content-length-range", 1, max_bytes], {"Content-Type": content_type}]
    if tiered:
        fields["x-amz-storage-class"] = TIERED
        conditions.append({"x-amz-storage-class": TIERED})
    if MODE == "local":
        return {"url": "local", "fields": dict(fields, key=key)}
    return s3().generate_presigned_post(BUCKET, key, Fields=fields, Conditions=conditions, ExpiresIn=ttl)
