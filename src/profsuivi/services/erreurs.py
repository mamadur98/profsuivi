"""Erreurs de saisie, avec un message en français destiné à l'utilisateur."""


class ErreurSaisie(ValueError):
    def __init__(self, message: str, champ: str | None = None) -> None:
        super().__init__(message)
        self.champ = champ


class ErreursSaisie(ValueError):
    """Plusieurs champs d'un même formulaire sont incorrects : {champ: message}."""

    def __init__(self, erreurs: dict[str, str]) -> None:
        super().__init__(" ".join(erreurs.values()))
        self.erreurs = erreurs
