"""G5: an encrypted off-site copy of the daily backup in an S3-compatible bucket (AWS S3, Cloudflare R2, Backblaze B2). OFF until set.

Nothing is installed: requests are signed with AWS Signature V4 using the standard library, and the archive is encrypted with
AES-256-GCM from `cryptography` (already in requirements.lock) BEFORE it leaves the box. The bucket only ever holds ciphertext.

Settings (Render env vars; names only are ever printed):
  OPERATOR_OFFSITE_S3_ENDPOINT     https://s3.<region>.amazonaws.com | https://<account>.r2.cloudflarestorage.com | https://s3.<region>.backblazeb2.com
  OPERATOR_OFFSITE_S3_BUCKET       bucket name (path-style requests)
  OPERATOR_OFFSITE_S3_REGION       e.g. eu-west-2; "auto" for R2 (default auto)
  OPERATOR_OFFSITE_S3_ACCESS_KEY_ID / OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY   a key limited to this bucket (put, get, list, delete)
  OPERATOR_OFFSITE_BACKUP_KEY      32 random bytes, base64 (python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())")
                                   Keep a copy OFF Render (password manager): without it the off-site copies can't be read.
  OPERATOR_OFFSITE_S3_PREFIX       object prefix (default "backups/")
  OPERATOR_OFFSITE_KEEP            how many copies to keep in the bucket (default 14; older ones are deleted after each upload)

upkeep runs upload() after each daily backup and drill() weekly: the drill downloads the newest off-site copy, decrypts it, unpacks it
into an isolated temp directory, runs PRAGMA integrity_check on every database in it and reports RTO (seconds) and RPO (age of the copy).
"""
import base64, datetime as _dt, hashlib, hmac, json, os, shutil, sqlite3, struct, tarfile, tempfile, time
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit
from xml.etree import ElementTree as ET

ENV = ("OPERATOR_OFFSITE_S3_ENDPOINT", "OPERATOR_OFFSITE_S3_BUCKET", "OPERATOR_OFFSITE_S3_ACCESS_KEY_ID", "OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY",
       "OPERATOR_OFFSITE_BACKUP_KEY")
MAGIC, CHUNK = b"MBOB1", 4 * 1024 * 1024
STALE_H = 26.0


def _env(k, d=""): return (os.environ.get(k) or d).strip()

def missing():
    return [k for k in ENV if not _env(k)]

def configured(): return not missing() and _key() is not None and _endpoint_ok()

def _endpoint_ok():
    u = urlsplit(_env("OPERATOR_OFFSITE_S3_ENDPOINT"))
    return u.scheme == "https" and bool(u.hostname) and u.path in ("", "/")

def _key():
    raw = _env("OPERATOR_OFFSITE_BACKUP_KEY")
    if not raw: return None
    for dec in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            k = dec(raw + "=" * (-len(raw) % 4))
            if len(k) == 32: return k
        except Exception: continue
    return None

def keep():
    try: return max(1, int(_env("OPERATOR_OFFSITE_KEEP", "14")))
    except ValueError: return 14

def prefix():
    p = _env("OPERATOR_OFFSITE_S3_PREFIX", "backups/").lstrip("/")
    return p if not p or p.endswith("/") else p + "/"


# ---------------------------------------------------------------- encryption (chunked AES-256-GCM)
def encrypt_file(src, dst, key):
    """MAGIC | 8-byte nonce prefix | records of (u32 ciphertext length | u8 last | ciphertext+tag). Nonce = prefix + u32 counter;
    the counter and the last flag are authenticated, so reordering, dropping or truncating chunks fails to decrypt."""
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    g, pre = AESGCM(key), os.urandom(8)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        fo.write(MAGIC + pre); i = 0; buf = fi.read(CHUNK)
        while True:
            nxt = fi.read(CHUNK); last = 1 if not nxt else 0
            ad = struct.pack(">IB", i, last)
            ct = g.encrypt(pre + struct.pack(">I", i), buf, ad)
            fo.write(struct.pack(">IB", len(ct), last) + ct)
            if last: break
            buf, i = nxt, i + 1

def decrypt_file(src, dst, key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    g = AESGCM(key)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        if fi.read(len(MAGIC)) != MAGIC: raise ValueError("not an off-site backup file")
        pre = fi.read(8); i = 0
        while True:
            h = fi.read(5)
            if len(h) < 5: raise ValueError("off-site backup is truncated")
            n, last = struct.unpack(">IB", h); ct = fi.read(n)
            if len(ct) != n: raise ValueError("off-site backup is truncated")
            fo.write(g.decrypt(pre + struct.pack(">I", i), ct, struct.pack(">IB", i, last)))
            if last:
                if fi.read(1): raise ValueError("unexpected data after the last chunk")
                return
            i += 1


# ---------------------------------------------------------------- AWS Signature V4 (stdlib)
def _h(b): return hashlib.sha256(b).hexdigest()
def _hm(k, m): return hmac.new(k, m.encode(), hashlib.sha256).digest()

def sign(method, url, headers, payload_hash, region, access_key, secret_key, amz_date, service="s3"):
    """Returns the Authorization header value. `headers` (lower-case names) must include host and x-amz-date; every given header
    is signed. Pure function (tested against AWS's published example)."""
    u = urlsplit(url)
    path = quote(unquote(u.path or "/"), safe="/-_.~")
    q = sorted((quote(unquote(k), safe="-_.~"), quote(unquote(v), safe="-_.~")) for k, v in (p.split("=", 1) if "=" in p else (p, "") for p in u.query.split("&") if p))
    cq = "&".join(f"{k}={v}" for k, v in q)
    hs = {k.lower(): " ".join(str(v).strip().split()) for k, v in headers.items()}
    names = sorted(hs)
    creq = "\n".join([method, path, cq, "".join(f"{n}:{hs[n]}\n" for n in names), ";".join(names), payload_hash])
    day = amz_date[:8]; scope = f"{day}/{region}/{service}/aws4_request"
    sts = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, _h(creq.encode())])
    k = _hm(_hm(_hm(_hm(("AWS4" + secret_key).encode(), day), region), service), "aws4_request")
    sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
    return f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={';'.join(names)}, Signature={sig}"


def _request(method, url, headers, body=None, out=None, timeout=300):
    """The only network call in this module (tests replace it). body: bytes or a binary file object; out: a file to stream into.
    Returns (status, headers dict, bytes)."""
    import http.client
    u = urlsplit(url)
    c = http.client.HTTPSConnection(u.hostname, u.port or 443, timeout=timeout)
    try:
        c.request(method, (u.path or "/") + ("?" + u.query if u.query else ""), body=body, headers=headers)
        r = c.getresponse(); hd = {k.lower(): v for k, v in r.getheaders()}
        if out is not None and r.status == 200:
            shutil.copyfileobj(r, out, 1024 * 1024); return r.status, hd, b""
        return r.status, hd, r.read()
    finally: c.close()


class Bucket:
    def __init__(self):
        self.ep = _env("OPERATOR_OFFSITE_S3_ENDPOINT").rstrip("/"); self.bucket = _env("OPERATOR_OFFSITE_S3_BUCKET")
        self.region = _env("OPERATOR_OFFSITE_S3_REGION", "auto"); self.ak = _env("OPERATOR_OFFSITE_S3_ACCESS_KEY_ID")
        self.sk = _env("OPERATOR_OFFSITE_S3_SECRET_ACCESS_KEY")

    def _call(self, method, key="", query="", body=None, size=None, out=None):
        url = f"{self.ep}/{quote(self.bucket, safe='')}" + (f"/{quote(key, safe='/-_.~')}" if key else "") + (f"?{query}" if query else "")
        amz = _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        ph = "UNSIGNED-PAYLOAD" if body is not None and not isinstance(body, (bytes, bytearray)) else _h(bytes(body or b""))
        hs = {"host": urlsplit(url).netloc, "x-amz-date": amz, "x-amz-content-sha256": ph}
        hs["authorization"] = sign(method, url, {k: v for k, v in hs.items()}, ph, self.region, self.ak, self.sk, amz)
        if size is not None: hs["content-length"] = str(size)
        st, rh, data = _request(method, url, hs, body=body, out=out)
        if st >= 300: raise RuntimeError(f"bucket answered HTTP {st} to {method}")
        return rh, data

    def put(self, key, path):
        size = os.path.getsize(path)
        with open(path, "rb") as f: return self._call("PUT", key, body=f, size=size)

    def get(self, key, path):
        with open(path, "wb") as f: self._call("GET", key, out=f)

    def delete(self, key): self._call("DELETE", key)

    def list(self, pre):
        out, token = [], None
        while True:
            q = "list-type=2&prefix=" + quote(pre, safe="") + (f"&continuation-token={quote(token, safe='')}" if token else "")
            _, data = self._call("GET", query=q)
            root = ET.fromstring(data); ns = root.tag.split("}")[0] + "}" if root.tag.startswith("{") else ""
            for c in root.findall(f"{ns}Contents"):
                out.append({"key": c.findtext(f"{ns}Key"), "size": int(c.findtext(f"{ns}Size") or 0), "modified": c.findtext(f"{ns}LastModified")})
            if (root.findtext(f"{ns}IsTruncated") or "").lower() != "true": return out
            token = root.findtext(f"{ns}NextContinuationToken")
            if not token: return out


def _ts(s):
    try: return _dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception: return None


# ---------------------------------------------------------------- upkeep steps
def upload(archive=None, bucket=None):
    """Encrypt the newest local archive and put it in the bucket, then keep only the newest OPERATOR_OFFSITE_KEEP copies.
    Returns (ok, message)."""
    if not configured(): return False, "not configured: " + (", ".join(missing()) or "OPERATOR_OFFSITE_BACKUP_KEY must be 32 bytes, base64; endpoint must be https")
    from . import upkeep
    arcs = upkeep.archives()
    src = Path(archive or (arcs[-1] if arcs else ""))
    if not str(src) or not src.is_file(): return False, "no local backup archive to copy yet"
    need = int(os.path.getsize(src) * 1.1) + 1
    if shutil.disk_usage(src.parent).free < need: return False, f"skipped: not enough free disk to encrypt a copy ({need // 2**20} MB needed)"
    b = bucket or Bucket(); key = prefix() + src.name + ".enc"
    fd, tmp = tempfile.mkstemp(prefix=".offsite-", suffix=".enc", dir=str(src.parent)); os.close(fd)
    try:
        t0 = time.time(); encrypt_file(src, tmp, _key()); b.put(key, tmp)
        gone = prune(b)
        return True, f"uploaded {src.name} ({os.path.getsize(tmp) // 2**20} MB encrypted) in {round(time.time() - t0, 1)} s; {gone} old copies removed"
    except Exception as e:
        return False, f"upload failed: {type(e).__name__}: {str(e)[:160]}"
    finally:
        try: os.remove(tmp)
        except OSError: pass

def prune(bucket=None):
    b = bucket or Bucket()
    objs = sorted((o for o in b.list(prefix()) if (o["key"] or "").endswith(".enc")), key=lambda o: o["key"])
    old = objs[:-keep()] if len(objs) > keep() else []
    for o in old: b.delete(o["key"])
    return len(old)

def newest(bucket=None):
    objs = [o for o in (bucket or Bucket()).list(prefix()) if (o["key"] or "").endswith(".enc")]
    return max(objs, key=lambda o: o["key"]) if objs else None

def drill(bucket=None, now=None):
    """Restore the newest off-site copy into an isolated temp dir (never the live data dir) and check it. Returns a report dict."""
    now = now or time.time()
    if not configured(): return {"ok": False, "problems": ["not configured"]}
    b = bucket or Bucket(); t0 = time.time(); rep = {"ok": False, "source": "offsite", "problems": []}
    o = newest(b)
    if not o: rep["problems"].append("no off-site copy in the bucket yet"); return rep
    mod = _ts(o.get("modified")); rep.update(object=o["key"].rsplit("/", 1)[-1], rpo_h=round((now - mod) / 3600, 2) if mod else None)
    d = tempfile.mkdtemp(prefix="offsite-drill-")
    try:
        enc, arc, out = Path(d) / "copy.enc", Path(d) / "copy.tgz", Path(d) / "restored"
        b.get(o["key"], enc); decrypt_file(enc, arc, _key()); enc.unlink()
        out.mkdir()
        with tarfile.open(arc) as t:
            for m in t.getmembers():
                if m.name.startswith(("/", "\\")) or ".." in Path(m.name).parts or m.issym() or m.islnk(): rep["problems"].append(f"unsafe path in archive: {m.name[:80]}"); continue
                t.extract(m, out)
        dbs = [p for p in out.rglob("*") if p.is_file() and p.suffix in (".db", ".sqlite", ".sqlite3")]
        for p in dbs:
            c = sqlite3.connect(str(p))
            try: r = c.execute("PRAGMA integrity_check").fetchone()[0]
            finally: c.close()
            if r != "ok": rep["problems"].append(f"{p.name}: integrity_check {str(r)[:80]}")
        files = sum(1 for p in out.rglob("*") if p.is_file())
        if not files: rep["problems"].append("the restored copy is empty")
        rep.update(files=files, databases=len(dbs), rto_s=round(time.time() - t0, 2), ok=not rep["problems"])
        return rep
    except Exception as e:
        rep["problems"].append(f"{type(e).__name__}: {str(e)[:160]}"); return rep
    finally:
        shutil.rmtree(d, ignore_errors=True)


def _state():
    try:
        from . import upkeep
        return upkeep.state()
    except Exception: return {}

def age_h(now=None):
    """Hours since the last successful upload (upkeep state), or None."""
    st = _state().get("offsite") or {}
    ok_at = st.get("ok_at") or (st.get("at") if st.get("ok") else None)
    return round(((now or time.time()) - ok_at) / 3600, 1) if ok_at else None

def age_alert(now=None):
    """Alert text when configured and the newest off-site copy is older than 26 h (or there is none)."""
    if not configured(): return None
    a = age_h(now)
    if a is None: return "No off-site backup copy has been made yet."
    return f"Off-site backup copy is {a} hours old." if a > STALE_H else None

def status(now=None):
    if not any(_env(k) for k in ENV):
        return {"configured": False, "fresh": None, "state": "not configured: backups stay on the Render disk only (set the OPERATOR_OFFSITE_* settings)"}
    if not configured():
        why = missing() or (["OPERATOR_OFFSITE_BACKUP_KEY (must be 32 bytes, base64)"] if _key() is None else ["OPERATOR_OFFSITE_S3_ENDPOINT (must be https://host)"])
        return {"configured": False, "fresh": None, "state": "incomplete: missing or invalid " + ", ".join(why)}
    a = age_h(now); dr = _state().get("offsite_drill") or {}
    return {"configured": True, "age_h": a, "fresh": a is not None and a <= STALE_H,
            "last_drill": {"at": dr.get("at"), "ok": dr.get("ok"), "msg": dr.get("msg")} if dr else None,
            "state": ("no off-site copy yet" if a is None else f"newest off-site copy {a} h old") + ("" if not dr else f"; last drill {'passed' if dr.get('ok') else 'FAILED'}")}
