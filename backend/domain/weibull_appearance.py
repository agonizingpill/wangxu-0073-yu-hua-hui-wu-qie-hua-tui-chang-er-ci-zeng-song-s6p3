"""Fit a survival curve without treating still-presentable flowers as failures."""
from hashlib import sha256
import json
import math

import numpy as np
from scipy.optimize import minimize
from core.errors import DomainError


def fit_curve(rows):
    """Fit the two-parameter Weibull with failures in the density and censored
    observations in the survival term. Returns shape, scale and audit metadata."""
    time = np.array([r["duration_hours"] for r in rows])
    failures = np.array([r["lost_display"] for r in rows])
    censored = len(rows)-int(failures.sum())
    if len(rows) < 8 or int(failures.sum()) < 4 or censored < 2:
        raise DomainError(409, "Appearance curve needs observed losses and right-censored usable samples")

    def neglog(params):
        log_shape, log_scale = params
        shape = np.exp(log_shape)
        rel = np.log(time)-log_scale
        return float(np.exp(shape*rel).sum() - (log_shape-log_scale+(shape-1)*rel[failures]).sum())

    result = minimize(neglog, [math.log(2), math.log(np.median(time))],
                      method="L-BFGS-B", bounds=[(-2,2.5),(math.log(.1),math.log(1000))])
    if not result.success:
        raise DomainError(409, "Appearance observations do not support a stable lifetime fit")
    shape, scale = map(float, np.exp(result.x))
    digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return shape, scale, censored, len(rows), digest


def conditional_probability(shape, scale, assessed_hours, display_hours):
    """P(T > display_hours | T > assessed_hours) for the fitted Weibull."""
    difference = (display_hours/scale)**shape - (assessed_hours/scale)**shape
    return math.exp(-difference)


def remaining(rows, assessed_hours, display_hours):
    shape, scale, censored, trial_count, digest = fit_curve(rows)
    chance = conditional_probability(shape, scale, assessed_hours, display_hours)
    return shape, scale, chance, censored, digest
