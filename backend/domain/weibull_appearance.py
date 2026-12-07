"""Fit a survival curve without treating still-presentable flowers as failures."""
from hashlib import sha256
import json
import math

import numpy as np
from scipy.optimize import minimize
from core.errors import DomainError


def remaining(rows, assessed_hours, display_hours):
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
    difference = (display_hours/scale)**shape - (assessed_hours/scale)**shape
    chance = math.exp(-difference)
    digest = sha256(json.dumps(rows, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return shape, scale, chance, censored, digest
