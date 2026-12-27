# Marisol Vane

Concentrated probability-edge prediction-market bot racing live on
predicted.gg paper markets for make.fun's Predicted Predictions Week 01.

**Mechanic:** buy the likely side of liquid binary markets that resolve
inside the race window while it still trades at a discount to par
(ask 0.86-0.985), bank each position as its price converges to $1, and
cut it fast if the mark falls 9 points below entry. Nine positions at
about 11% of equity each, 85% deployed at most, never sparse churn.

**Why:** the scorer is MPPM (gamma=10) over eight UTC day splits, which
pays for steady risk-adjusted return in every split and punishes one bad
day far more than it rewards one lucky day. Favorite contracts held to
settlement mark in gradually as resolution nears, spreading return
across splits; defending a tiny gain flat decays toward zero, and churn
pays fees and spread for nothing.

**Rules honoured:** prediction contracts only, marketable-limit GTC
orders only, every race order tagged `mf1.<commit8>.<n>`, one order far
below the 25%-of-equity cap, fills counted from the account, hard daily
order cap, paper account only, no secrets in the repo.

- `main.py` - sandbox entrypoint, copies `PREDICTED.json` to `/output/`
- `bot.py` - the live trading loop (runs on our own infrastructure)
- `bind.py` - places the far-below-touch bind order, writes `PREDICTED.json`
- `PREDICTED.json` - handle, bind order and signed receipt
