"""Marisol Vane: concentrated probability-edge prediction bot for predicted.gg.

One mechanic sentence: buy the likely side of liquid binary markets that
resolve inside the race window while it still trades at a discount to par,
bank each position as its price converges to 1, and cut it fast if the
market moves against the thesis.

Why this shape (MPPM gamma=10 over eight UTC day splits): the score pays
for steady risk-adjusted return in every split and punishes one bad day
far more than it rewards one lucky day. A near-certain contract bought at
0.90-0.97 and held to a $1 settlement earns 3-11% on the stake with the
gain marked in gradually as resolution nears, which spreads return across
splits. Defending a tiny gain flat decays toward zero, and sparse churn
pays fees and spread for nothing, so the book stays concentrated: a
handful of large favorite positions, staged banks near par, hard cuts.

Rules honoured here:
- prediction contracts only (asset_class="prediction" on every race order)
- marketable-limit GTC orders only; market orders hang on this venue
- every race order tagged mf1.<commit8>.<n> with a persisted counter
- one order opens at most 25% of equity (we cap far below that)
- fills are counted from the account, never from local optimism, and the
  daily order count is hard-capped so a pace bug cannot churn the book
- paper account only; the key is read from a mode-600 file, never printed
"""
import json
import math
import os
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

API = "https://api.predicted.gg"
HANDLE = "marisol-vane"
RACE_END = "2027-01-02T23:47:00Z"
PHASE2_START = "2027-01-01T06:00:00Z"  # after the Dec-31 resolutions settle

# --- sizing / selection constants (tuned against MPPM gamma=10 math) ---
FAV_MIN = 0.84          # cheapest favorite we will buy (ask side)
FAV_MAX = 0.985         # above this the remaining discount is not worth it
MAX_SPREAD = 0.02
MIN_LIQUIDITY = 30_000
TARGET_POSITIONS = 9
PER_POSITION_FRAC = 0.11    # of equity, per market
TOTAL_DEPLOY_FRAC = 0.85    # hard ceiling on deployed cost
BANK_PRICE = 0.986          # sell into convergence at/above this mark
CUT_DROP = 0.09             # cut if the mark falls this far below entry
MAX_ORDERS_PER_DAY = 40
LOOP_SECONDS = 120


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(s: str) -> float:
    return datetime.strptime(s.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp()


class Client:
    def __init__(self, key: str):
        self.key = key

    def call(self, method: str, path: str, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            API + path, data=data, method=method,
            headers={"Authorization": "Bearer " + self.key,
                     "Content-Type": "application/json",
                     "User-Agent": "marisol-vane/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as err:
            try:
                return err.code, json.loads(err.read() or b"{}")
            except Exception:
                return err.code, {}
        except Exception as exc:  # network blip: caller retries next loop
            return 0, {"error": str(exc)}

    def get(self, path: str):
        for attempt in range(3):
            status, payload = self.call("GET", path)
            if status == 200:
                return payload
            time.sleep(2 * (attempt + 1))
        return None


class Bot:
    def __init__(self, key_file: str, state_file: str, commit8: str):
        secret = json.load(open(key_file))
        self.client = Client(secret["api_key"])
        self.state_file = state_file
        self.commit8 = commit8
        self.state = {"seq": 0, "entries": {}, "orders_by_day": {},
                      "blocked_until": {}, "started": now_iso()}
        if os.path.exists(state_file):
            try:
                self.state.update(json.load(open(state_file)))
            except Exception:
                pass

    def save(self) -> None:
        tmp = self.state_file + ".tmp"
        with open(tmp, "w") as fh:
            json.dump(self.state, fh, indent=1)
        os.replace(tmp, self.state_file)

    def log(self, msg: str) -> None:
        print(f"{now_iso()} {msg}", flush=True)

    # ---------- account truth ----------
    def equity(self) -> float:
        acct = self.client.get("/v1/account")
        return float(acct["equity"]) if acct else 0.0

    def positions(self) -> list:
        data = self.client.get("/v1/positions")
        return (data or {}).get("items", [])

    def fills_count(self) -> int:
        data = self.client.get("/v1/fills?limit=500")
        if not data:
            return -1
        items = data.get("items", data if isinstance(data, list) else [])
        return len(items)

    # ---------- market scan ----------
    def instruments(self) -> dict:
        data = self.client.get(
            "/v1/instruments?asset_class=prediction&resolution_status=open")
        out = {}
        for inst in (data or {}).get("items", []):
            out[inst["symbol"]] = inst
        return out

    def scan(self) -> list:
        """Favorite-side candidates resolving inside the window."""
        assets = self.client.get("/v1/assets?class=prediction&limit=100")
        if not assets:
            return []
        phase2 = time.time() >= parse_ts(PHASE2_START)
        latest_end = parse_ts("2027-01-31T23:59:00Z" if phase2 else RACE_END)
        inst = self.instruments()
        rows = []
        for asset in assets.get("items", []):
            market = self.client.get(f"/v1/assets/prediction/{asset['slug']}/market")
            if not market or market.get("bid") is None or market.get("ask") is None:
                continue
            ends = market.get("ends_at") or ""
            if not ends or parse_ts(ends) > latest_end or parse_ts(ends) < time.time():
                continue
            liq = float(market.get("liquidity") or 0)
            if liq < MIN_LIQUIDITY:
                continue
            yes_bid, yes_ask = float(market["bid"]), float(market["ask"])
            if yes_ask - yes_bid > MAX_SPREAD:
                continue
            # favorite side: YES if it is the likely outcome, else NO
            if float(market["price"]) >= 0.5:
                side, ask, bid = "yes", yes_ask, yes_bid
            else:
                side, ask, bid = "no", 1.0 - yes_bid, 1.0 - yes_ask
            if not (FAV_MIN <= ask <= FAV_MAX):
                continue
            symbol = next((s for s in asset["symbols"]
                           if f"_{side.upper()}." in s or s.endswith(f"_{side.upper()}.POLYMARKET")),
                          None)
            if symbol is None or symbol not in inst:
                continue
            if inst[symbol].get("close_only"):
                continue
            days_left = max((parse_ts(ends) - time.time()) / 86400.0, 0.05)
            # return to par per day, lightly favouring deeper liquidity
            score = ((1.0 / ask) - 1.0) / days_left * (1.0 + math.log10(liq) / 20.0)
            rows.append({"slug": asset["slug"], "name": asset["name"],
                         "symbol": symbol, "side": side, "ask": ask, "bid": bid,
                         "ends": ends, "liq": liq, "score": score,
                         "increment": float(inst[symbol]["price_increment"])})
        rows.sort(key=lambda r: -r["score"])
        return rows

    # ---------- orders ----------
    def place(self, symbol: str, side: str, qty: float, limit: float,
              effect: str) -> tuple:
        today = now_iso()[:10]
        used = self.state["orders_by_day"].get(today, 0)
        if used >= MAX_ORDERS_PER_DAY:
            self.log("daily order cap reached; holding")
            return 0, {}
        self.state["seq"] += 1
        self.state["orders_by_day"][today] = used + 1
        self.save()  # persist the counter before the order leaves the box
        body = {"client_order_id": f"mf1.{self.commit8}.{self.state['seq']}",
                "symbol": symbol, "asset_class": "prediction", "side": side,
                "type": "limit", "time_in_force": "gtc",
                "qty": f"{qty:.2f}", "limit_price": f"{limit:.3f}",
                "position_effect": effect}
        status, payload = self.client.call("POST", "/v1/orders", body)
        order = payload.get("order", payload)
        self.log(f"order {body['client_order_id']} {side} {qty:.2f} {symbol} "
                 f"@{limit:.3f} -> {status} {order.get('status', payload.get('code', ''))}")
        return status, payload

    def manage(self, held: list, marks: dict) -> None:
        for pos in held:
            symbol = pos["symbol"]
            qty = float(pos.get("qty") or 0)
            if qty <= 0:
                continue
            entry = self.state["entries"].get(symbol, {})
            entry_price = entry.get("price")
            mark = marks.get(symbol)
            if mark is None:
                continue
            reason = None
            if mark >= BANK_PRICE:
                reason = "bank"
            elif entry_price and mark <= entry_price - CUT_DROP:
                reason = "cut"
            if reason:
                limit = max(round(mark - 0.01, 3), 0.001)
                status, _ = self.place(symbol, "sell", qty, limit, "close")
                if status in (200, 201, 202):
                    self.log(f"{reason}: sold {symbol} mark {mark:.3f}")
                    self.state["entries"].pop(symbol, None)
                    self.save()

    def deploy(self, held: list, candidates: list, equity: float) -> None:
        held_symbols = {p["symbol"] for p in held if float(p.get("qty") or 0) > 0}
        deployed = sum(float(p.get("market_value") or
                             float(p.get("qty") or 0) * float(p.get("mark_price") or 0))
                       for p in held)
        budget = TOTAL_DEPLOY_FRAC * equity - deployed
        slots = TARGET_POSITIONS - len(held_symbols)
        if budget < 500 or slots <= 0:
            return
        for cand in candidates:
            if slots <= 0 or budget < 500:
                break
            symbol = cand["symbol"]
            if symbol in held_symbols:
                continue
            if self.state["blocked_until"].get(symbol, 0) > time.time():
                continue
            notional = min(PER_POSITION_FRAC * equity, budget, 0.24 * equity)
            # a refused volume-cap order shrinks the next attempt
            shrink = self.state["entries"].get(symbol, {}).get("shrink", 1.0)
            notional *= shrink
            if notional < 500:
                continue
            limit = min(cand["ask"] + 2 * cand["increment"], 0.99)
            qty = math.floor(notional / limit * 100) / 100
            status, payload = self.place(symbol, "buy", qty, limit, "open")
            if status in (200, 201, 202):
                self.state["entries"][symbol] = {
                    "price": cand["ask"], "slug": cand["slug"],
                    "name": cand["name"], "ends": cand["ends"],
                    "opened": now_iso()}
                budget -= notional
                slots -= 1
            else:
                reason = json.dumps(payload)[:200]
                self.log(f"buy refused {symbol}: {status} {reason}")
                entry = self.state["entries"].setdefault(symbol, {})
                entry["shrink"] = max(shrink / 2.0, 0.03)
                self.state["blocked_until"][symbol] = time.time() + 180
            self.save()
            time.sleep(3)  # stay gentle on the venue between orders

    def marks(self, held: list) -> dict:
        out = {}
        for pos in held:
            symbol = pos["symbol"]
            entry = self.state["entries"].get(symbol, {})
            slug = entry.get("slug")
            if not slug:
                continue
            market = self.client.get(f"/v1/assets/prediction/{slug}/market")
            if not market or market.get("bid") is None:
                continue
            yes_bid = float(market["bid"])
            out[symbol] = yes_bid if "_YES." in symbol else 1.0 - float(market["ask"])
        return out

    def run(self) -> None:
        self.log(f"Marisol Vane live, commit {self.commit8}, seq {self.state['seq']}")
        while time.time() < parse_ts(RACE_END):
            try:
                equity = self.equity()
                held = self.positions()
                self.manage(held, self.marks(held))
                held = self.positions()
                if equity > 0:
                    self.deploy(held, self.scan(), equity)
                self.log(f"equity {equity:.2f} positions {len(held)} "
                         f"fills {self.fills_count()} seq {self.state['seq']}")
            except Exception as exc:
                self.log(f"loop error: {exc!r}")
            time.sleep(LOOP_SECONDS)
        self.log("race window closed; bot stopping")


if __name__ == "__main__":
    # argv: key_file state_file commit8
    Bot(sys.argv[1], sys.argv[2], sys.argv[3]).run()
