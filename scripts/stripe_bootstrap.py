#!/usr/bin/env python3
"""Stripe catalogue bootstrap for billing v2 (B5). TEST MODE ONLY.

  python scripts/stripe_bootstrap.py            # dry run: print what would be created / reused, call nothing
  python scripts/stripe_bootstrap.py --apply    # create or update the TEST catalogue, then publish the price-id map

Refuses to run unless OPERATOR_STRIPE_PLATFORM_SECRET_KEY starts with sk_test_ or rk_test_ (a live key is refused outright and
OPERATOR_CREDITS_STRIPE_LIVE is never read or set here). Idempotent, keyed by lookup_key (prices) and fixed ids (products, coupon):
  * Products  opai_plan_{starter,growth,scale,agency}, opai_pack_{1k,5k,20k,50k}, opai_addon_{seat,subaccount,pause}
  * Prices    opai_{plan}_{m|y}_{usd|gbp}, opai_{plan}_founding_{m|y}_{usd|gbp} (recurring monthly / yearly),
              opai_pack_{n}_{usd|gbp} (one-time), opai_addon_{x}_m_{usd|gbp} (recurring monthly)
  * Coupon    PLAN_MEMBER_15 (15% off packs for plan members, forever, both currencies); promotion codes are allowed at checkout
  * tax_behavior=exclusive on every Price (prices are shown before tax; Stripe Tax adds VAT/sales tax on top)
  * One Customer Portal configuration (metadata opai_portal=1): cancel at period end, switch between plans (prorated) and to
    annual, update the payment method, invoice history. No pause (pausing is the paid `pause` add-on).
A changed amount gets a NEW Price (Stripe prices are immutable) and the lookup_key moves to it (transfer_lookup_key).
Finally the lookup_key -> price id map is written into the price book's `plan_prices` through price_book.publish (a new version).
The key is never printed or logged.
"""
import argparse, hashlib, json, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path: sys.path.insert(0, str(ROOT))

API = "https://api.stripe.com/v1"
ADDON_IDS = {"seat_extra": "seat", "subaccount_extra": "subaccount", "pause": "pause"}
PORTAL_META = "opai_portal"


class Refused(SystemExit):
    pass


def test_key():
    from operator_ai import oauth_connect
    k = (oauth_connect.env("OPERATOR_STRIPE_PLATFORM_SECRET_KEY") or "").strip()
    if not k: raise Refused("refused: no Stripe key (OPERATOR_STRIPE_PLATFORM_SECRET_KEY). Set the TEST secret key in Render first.")
    if not k.startswith(("sk_test_", "rk_test_")):
        raise Refused("refused: this script only runs with a Stripe TEST key (sk_test_ / rk_test_). Nothing was called.")
    return k


def catalogue(book=None):
    """Everything to create, from the price book: products and prices (amounts in minor units)."""
    from operator_ai import price_book
    b = book or price_book.current(); products, prices = [], []
    for pid, p in (b.get("plans") or {}).items():
        if pid == "free" or not p.get("prices"): continue
        prod = f"opai_plan_{pid}"; products.append({"id": prod, "name": f"{p.get('label', pid)} plan", "kind": "plan", "ref": pid})
        for cur, tab in p["prices"].items():
            for key, interval in (("m", "month"), ("y", "year"), ("founding_m", "month"), ("founding_y", "year")):
                if tab.get(key) is None: continue
                lk = f"opai_{pid}_{'founding_' if key.startswith('founding') else ''}{key[-1]}_{cur}"
                prices.append({"lookup_key": lk, "product": prod, "currency": cur, "unit_amount": int(round(float(tab[key]) * 100)),
                               "interval": interval, "meta": {"opai_kind": "plan", "plan": pid, "interval": key[-1], "founding": str(key.startswith("founding")).lower()}})
    for pk, p in (b.get("packs") or {}).items():
        n = pk.replace("pack_", ""); prod = f"opai_pack_{n}"
        products.append({"id": prod, "name": f"{int(p['credits']):,} credits", "kind": "pack", "ref": pk})
        for cur, amt in (p.get("prices") or {}).items():
            prices.append({"lookup_key": f"opai_pack_{n}_{cur}", "product": prod, "currency": cur, "unit_amount": int(round(float(amt) * 100)),
                           "interval": None, "meta": {"opai_kind": "pack", "pack": pk, "credits": str(int(p["credits"]))}})
    for ak, a in (b.get("addons") or {}).items():
        x = ADDON_IDS.get(ak, ak); prod = f"opai_addon_{x}"
        products.append({"id": prod, "name": f"Add-on: {x}", "kind": "addon", "ref": ak})
        for cur, amt in (a.get("prices") or {}).items():
            prices.append({"lookup_key": f"opai_addon_{x}_m_{cur}", "product": prod, "currency": cur, "unit_amount": int(round(float(amt) * 100)),
                           "interval": "month", "meta": {"opai_kind": "addon", "addon": ak}})
    # launch-push (Junior 3 Dec 2026): the one public membership, USD, from price_book.MEMBERSHIP ($297 a month, $2,997 a year since 3 Dec 2026 evening; Whop sells it now,
    # 50,000 credits a month included, the same each month on yearly — Junior t890s5547).
    m = (b.get("membership") if isinstance(b.get("membership"), dict) else None) or price_book.MEMBERSHIP
    products.append({"id": "opai_membership", "name": m["label"], "kind": "membership", "ref": "membership"})
    for key, interval in (("monthly", "month"), ("yearly", "year")):
        prices.append({"lookup_key": f"opai_membership_{interval[0]}_{m['currency']}", "product": "opai_membership", "currency": m["currency"],
                       "unit_amount": int(round(float(m[key]) * 100)), "interval": interval,
                       "meta": {"opai_kind": "membership", "plan": "membership", "interval": interval[0], "founding": "false",
                                "credits": str(int(m.get("included_credits") or 0))}})
    return products, prices


class Client:
    def __init__(self, key, send=None):
        import requests
        self._key, self._send = key, send or requests.request

    def __call__(self, method, path, data=None, params=None):
        h = {"Authorization": "Bearer " + self._key, "Stripe-Version": "2024-06-20"}
        if method == "POST":
            h["Idempotency-Key"] = "opai-boot-" + hashlib.sha256(f"{path}|{json.dumps(data, sort_keys=True, default=str)}".encode()).hexdigest()[:40]
        r = self._send(method, API + path, data=data, params=params, headers=h, timeout=30)
        j = r.json() if getattr(r, "content", b"") else {}
        if r.status_code == 404: return None
        if r.status_code >= 400:
            raise RuntimeError(f"Stripe {method} {path} failed ({r.status_code}): {str((j.get('error') or {}).get('message', ''))[:160]}")
        return j


def _flat(prefix, d, out):
    for k, v in d.items(): out[f"{prefix}[{k}]"] = v
    return out


def ensure_product(st, p, log):
    cur = st("GET", f"/products/{p['id']}")
    body = _flat("metadata", {"opai_kind": p["kind"], "opai_ref": p["ref"]}, {"name": p["name"], "tax_code": "txcd_10103001"})
    if cur is None:
        st("POST", "/products", data={"id": p["id"], **body}); log(f"  product {p['id']}: created"); return "created"
    if cur.get("name") != p["name"] or not cur.get("active", True):
        st("POST", f"/products/{p['id']}", data={**body, "active": "true"}); log(f"  product {p['id']}: updated"); return "updated"
    log(f"  product {p['id']}: ok"); return "ok"


def ensure_price(st, p, log):
    found = (st("GET", "/prices", params=[("lookup_keys[]", p["lookup_key"]), ("active", "true"), ("limit", "1")]) or {}).get("data") or []
    cur = found[0] if found else None
    want_rec = (p["interval"] or None)
    if cur and cur.get("unit_amount") == p["unit_amount"] and cur.get("currency") == p["currency"] and cur.get("product") == p["product"] \
            and ((cur.get("recurring") or {}).get("interval") or None) == want_rec and cur.get("tax_behavior") == "exclusive":
        log(f"  price {p['lookup_key']}: ok"); return cur["id"], "ok"
    data = {"product": p["product"], "currency": p["currency"], "unit_amount": str(p["unit_amount"]), "lookup_key": p["lookup_key"],
            "transfer_lookup_key": "true", "tax_behavior": "exclusive"}
    if want_rec: data["recurring[interval]"] = want_rec
    _flat("metadata", p["meta"], data)
    new = st("POST", "/prices", data=data)
    if cur: st("POST", f"/prices/{cur['id']}", data={"active": "false"})
    log(f"  price {p['lookup_key']}: {'replaced' if cur else 'created'}"); return new["id"], "replaced" if cur else "created"


def ensure_coupon(st, book, log):
    d = book.get("pack_member_discount") or {}
    if d.get("method") != "coupon": return None
    cid = d.get("coupon") or "PLAN_MEMBER_15"
    cur = st("GET", f"/coupons/{cid}")
    if cur and float(cur.get("percent_off") or 0) == float(d["pct"]): log(f"  coupon {cid}: ok"); return cid
    if cur: raise RuntimeError(f"coupon {cid} exists with a different percent_off; coupons can't be edited, so delete it in the TEST dashboard first")
    st("POST", "/coupons", data={"id": cid, "percent_off": str(d["pct"]), "duration": "forever", "name": f"Plan member {d['pct']}% off packs",
                                 "metadata[opai_kind]": "pack_member_discount"})
    log(f"  coupon {cid}: created"); return cid


def ensure_portal(st, plan_price_ids, log):
    data = {"business_profile[headline]": "Manage your plan and billing", "features[invoice_history][enabled]": "true",
            "features[payment_method_update][enabled]": "true", "features[customer_update][enabled]": "true",
            "features[customer_update][allowed_updates][0]": "email", "features[customer_update][allowed_updates][1]": "address",
            "features[customer_update][allowed_updates][2]": "tax_id",
            "features[subscription_cancel][enabled]": "true", "features[subscription_cancel][mode]": "at_period_end",
            "features[subscription_update][enabled]": "true", "features[subscription_update][default_allowed_updates][0]": "price",
            "features[subscription_update][proration_behavior]": "create_prorations", f"metadata[{PORTAL_META}]": "1"}
    for i, (prod, ids) in enumerate(sorted(plan_price_ids.items())):
        data[f"features[subscription_update][products][{i}][product]"] = prod
        for j, pid in enumerate(ids): data[f"features[subscription_update][products][{i}][prices][{j}]"] = pid
    lst = (st("GET", "/billing_portal/configurations", params=[("limit", "100")]) or {}).get("data") or []
    mine = [c for c in lst if (c.get("metadata") or {}).get(PORTAL_META) == "1"]
    if mine:
        st("POST", f"/billing_portal/configurations/{mine[0]['id']}", data=data); log(f"  portal {mine[0]['id']}: updated"); return mine[0]["id"]
    c = st("POST", "/billing_portal/configurations", data=data); log(f"  portal {c['id']}: created"); return c["id"]


def run(apply=False, send=None, log=print, by="stripe_bootstrap"):
    """Dry run lists the catalogue; --apply creates/updates it in Stripe TEST and publishes the price map. Returns a report."""
    from operator_ai import price_book
    key = test_key()   # refuses before anything else (also on a dry run, so a live key is caught early)
    book = price_book.current(); products, prices = catalogue(book)
    rep = {"mode": "apply" if apply else "dry-run", "products": len(products), "prices": len(prices), "price_ids": {}, "published": None}
    if not apply:
        log(f"stripe bootstrap (dry run, TEST key): {len(products)} products, {len(prices)} prices, coupon, portal. Run with --apply.")
        for p in prices: log(f"  {p['lookup_key']}: {p['unit_amount'] / 100:.2f} {p['currency'].upper()} {p['interval'] or 'one-time'}")
        return rep
    st = Client(key, send)
    log("stripe bootstrap (TEST): products"); [ensure_product(st, p, log) for p in products]
    log("prices"); ids = {}
    for p in prices: ids[p["lookup_key"]], _ = ensure_price(st, p, log)
    log("coupon"); rep["coupon"] = ensure_coupon(st, book, log)
    plan_ids = {}
    for p in prices:
        if p["meta"].get("opai_kind") in ("plan", "membership") and p["meta"].get("founding") == "false": plan_ids.setdefault(p["product"], []).append(ids[p["lookup_key"]])
    log("portal"); rep["portal"] = ensure_portal(st, plan_ids, log)
    rep["price_ids"] = ids
    if (book.get("plan_prices") or {}) != ids or book.get("stripe_portal_configuration") != rep["portal"]:
        ver = f"{book['version'].split('-stripe-')[0]}-stripe-{hashlib.sha256(json.dumps([ids, rep['portal']], sort_keys=True).encode()).hexdigest()[:8]}"
        try: price_book.get(ver); ver = f"{ver}-{int(time.time())}"
        except KeyError: pass
        price_book.publish(price_book.draft_from_current(ver, plan_prices=ids, stripe_portal_configuration=rep["portal"]), by,
                           "Stripe TEST catalogue: lookup_key -> price id")
        rep["published"] = ver; log(f"price book {ver} published with {len(ids)} price ids")
    else:
        log("price book already has these price ids")
    return rep


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--apply", action="store_true", help="create/update the TEST catalogue (default: dry run)")
    a = ap.parse_args(argv)
    from operator_ai import db
    with db.use(db.DB): db.init(); run(apply=a.apply)
    return 0


if __name__ == "__main__":
    sys.exit(main())
