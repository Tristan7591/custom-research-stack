"""Optional CLI shortcuts for creating plans. Never infer a contract from its symbol."""

# quantity, multiplier, tick, ticks per side, fee per unit per side, bps per side, shorts
PROFILES = {
    "generic": (1, 1, 0.01, 1, 0, 1, False),
    "equity": (100, 1, 0.01, 1, 0.005, 0, False),
    "crypto": (0.01, 1, 0.01, 1, 0, 10, False),
    "fx": (10000, 1, 0.00001, 5, 0, 0, True),
    "future": (1, 1, 0.01, 1, 2, 0, True),
    "nq": (1, 20, 0.25, 2, 2, 0, True),  # legacy shortcut
}
