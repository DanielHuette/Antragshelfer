class HelperError(Exception):
    pass


class ConfigError(HelperError):
    pass


class ProviderError(HelperError):
    pass


class TransientProviderError(ProviderError):
    pass


class ResponseFormatError(ProviderError):
    pass


class BudgetExceededError(HelperError):
    pass
