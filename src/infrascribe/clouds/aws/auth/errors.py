from infrascribe.errors import AuthError, ScopeMismatchError

__all__ = [
    "AccountMismatchError",
    "AuthError",
    "ProfileNotFoundError",
    "SsoLoginRequiredError",
    "UnsupportedProfileError",
]


class ProfileNotFoundError(AuthError):
    pass


class UnsupportedProfileError(AuthError):
    """Perfil com assume role (``role_arn``), não suportado (decisão A-04)."""


class SsoLoginRequiredError(AuthError):
    """Token SSO ausente ou expirado. O operador precisa rodar ``aws sso login``."""

    def __init__(self, profile: str):
        self.profile = profile
        super().__init__(
            f"Sessão SSO do perfil '{profile}' ausente ou expirada. Rode: aws sso login --profile {profile}"
        )


class AccountMismatchError(ScopeMismatchError):
    """Conta do perfil diferente de ``--expected-account-id``. Código de saída 4."""
