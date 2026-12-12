"""eBay Browse API client (official API, application keys only).

Get free keys at https://developer.ebay.com (Application Keys -> Production):
you need the "App ID (Client ID)" and "Cert ID (Client Secret)".
"""
import base64
import json
import time
import urllib.error
import urllib.parse
import urllib.request

TOKEN_URL = "https://api.ebay.com/identity/v1/oauth2/token"
SEARCH_URL = "https://api.ebay.com/buy/browse/v1/item_summary/search"
SCOPE = "https://api.ebay.com/oauth/api_scope"


class EbayError(RuntimeError):
    pass


def _request(req: urllib.request.Request, timeout: int = 20, tries: int = 3) -> dict:
    last = None
    for attempt in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")[:300]
            if e.code in (500, 502, 503, 504, 429) and attempt < tries - 1:
                time.sleep(2 ** attempt * 2)
                last = EbayError(f"eBay returned {e.code}")
                continue
            if e.code == 401:
                raise EbayError("eBay rejected the keys (401). Re-run Setup and check the "
                                "App ID and Cert ID are the Production keys.")
            if e.code == 429:
                raise EbayError("eBay rate limit hit. Increase interval_minutes.")
            raise EbayError(f"eBay error {e.code}: {body}")
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = EbayError(f"Couldn't reach eBay: {e}")
            if attempt < tries - 1:
                time.sleep(2 ** attempt)
                continue
    raise last or EbayError("eBay request failed")


class EbayClient:
    def __init__(self, app_id: str, cert_id: str, marketplace: str = "EBAY_US"):
        self.app_id, self.cert_id, self.marketplace = app_id, cert_id, marketplace
        self._token, self._expires = "", 0.0

    def token(self) -> str:
        if self._token and time.time() < self._expires - 60:
            return self._token
        basic = base64.b64encode(f"{self.app_id}:{self.cert_id}".encode()).decode()
        data = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": SCOPE}).encode()
        req = urllib.request.Request(TOKEN_URL, data=data, headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Authorization": f"Basic {basic}"})
        res = _request(req)
        self._token = res["access_token"]
        self._expires = time.time() + int(res.get("expires_in", 7200))
        return self._token

    def search(self, query: str, max_price: float, country: str = "US", limit: int = 50) -> list:
        filt = f"price:[1..{int(max_price)}],priceCurrency:USD"
        if country:
            filt += f",itemLocationCountry:{country}"
        qs = urllib.parse.urlencode({"q": query, "limit": limit, "sort": "newlyListed",
                                     "filter": filt}, safe=":[],.")
        req = urllib.request.Request(f"{SEARCH_URL}?{qs}", headers={
            "Authorization": f"Bearer {self.token()}",
            "X-EBAY-C-MARKETPLACE-ID": self.marketplace})
        return _request(req).get("itemSummaries", []) or []


class DemoClient:
    """Offline sample data so you can see the app work before adding keys."""

    def search(self, query: str, max_price: float, country: str = "US", limit: int = 50) -> list:
        from .demo_data import ITEMS
        words = [w for w in query.lower().split() if len(w) > 2]
        return [i for i in ITEMS if any(w in i["title"].lower() for w in words)]
