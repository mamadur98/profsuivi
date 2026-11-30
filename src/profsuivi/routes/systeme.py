"""Routes techniques."""

from fastapi import APIRouter

from .. import NOM_APPLICATION, __version__

router = APIRouter(include_in_schema=False)


@router.get("/sante")
def sante() -> dict[str, str]:
    """Permet au lanceur de savoir si ProfSuivi tourne déjà sur ce port."""
    return {"application": NOM_APPLICATION, "version": __version__}
