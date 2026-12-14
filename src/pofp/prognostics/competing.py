"""Competing risks (PROJECT_PLAN.md 5.4, eq 13): background hazard + lognormal wear-out."""
import autograd.numpy as anp
from autograd.scipy.stats import norm
from lifelines.fitters import ParametricUnivariateFitter


class BackgroundPlusLogNormal(ParametricUnivariateFitter):
    """Constant background hazard + lognormal wear-out (eq 13 with two mechanisms).

    H(t) = lambda * t  -  ln[1 - Phi((ln t - mu) / sigma)]

    lambda_ is the random-failure rate per year; exp(mu_) is the median wear-out life
    and sigma_ its log-spread. Fit with initial_point=[0.05, log(3), 0.5] (years).
    """
    _fitted_parameter_names = ["lambda_", "mu_", "sigma_"]
    _bounds = [(1e-6, None), (None, None), (1e-3, None)]

    def _cumulative_hazard(self, params, times):
        lam, mu, sigma = params
        z = (anp.log(times) - mu) / sigma
        return lam * times - norm.logcdf(-z)
