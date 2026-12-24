"""Numerical methods contributed through the host's public solver contract."""

from nodedge.core.plugins import Plugin, API_VERSION
from nodedge.core.simulation import Solver


def shift(y, k, h):
    return tuple(v + h * d for v, d in zip(y, k, strict=True))


def euler(rhs, t, y, h):
    return shift(y, rhs(t, y), h)


def rk4(rhs, t, y, h):
    a = rhs(t, y)
    b = rhs(t + h / 2, shift(y, a, h / 2))
    c = rhs(t + h / 2, shift(y, b, h / 2))
    d = rhs(t + h, shift(y, c, h))
    return tuple(
        v + h * (i + 2 * j + 2 * k + last) / 6
        for v, i, j, k, last in zip(y, a, b, c, d, strict=True)
    )


def scipy(rhs, t, y, h):
    from scipy.integrate import solve_ivp

    result = solve_ivp(
        lambda time, values: rhs(time, values.tolist()),
        (t, t + h),
        y,
        rtol=1e-9,
        atol=1e-11,
    )
    if not result.success:
        raise ValueError(result.message)
    return tuple(result.y[:, -1].tolist())


def activate(context):
    for method in (rk4, euler, scipy):
        context.components.simulation.solver(
            Solver("solvers." + method.__name__, "0.1.0", method)
        )


def plugin():
    return Plugin("solvers.methods", API_VERSION, activate, lambda: None)
