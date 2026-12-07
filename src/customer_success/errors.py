"""Typed errors for ai-customer-success-agent."""


class CustomerSuccessError(Exception):
    """Base error for the customer-success agent."""


class ConfigError(CustomerSuccessError):
    """Invalid configuration."""


class NotFoundError(CustomerSuccessError):
    """A referenced account, play, or alert does not exist."""


class ValidationError(CustomerSuccessError):
    """Input data failed validation."""


class NotApprovedError(CustomerSuccessError):
    """An action was attempted without the required human approval."""


class InsufficientDataError(CustomerSuccessError):
    """Too few signals to produce a trustworthy score or prediction."""
