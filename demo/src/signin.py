"""A tiny sign-in module: the (made-up) code the demo's requirements and test plan are about."""

MAX_FAILURES = 3


def check_password(user, password, store, failures):
    """Return 'ok', 'refused' or 'locked'. `store` maps users to passwords; `failures` counts misses."""
    if failures.get(user, 0) >= MAX_FAILURES:
        return "locked"
    if store.get(user) == password:
        failures[user] = 0
        return "ok"
    failures[user] = failures.get(user, 0) + 1
    return "refused"
