"""Connexions sécurisées (HTTPS) vers Internet.

Les certificats sont vérifiés avec ceux du système (Trousseau sur Mac, magasin de certificats
sous Windows), grâce à truststore : cela marche même quand le Python installé n'a pas sa propre
liste de certificats, et sur les réseaux d'établissement qui ajoutent leur propre certificat.
"""

import ssl
import urllib.request
from functools import cache

import truststore


@cache
def contexte_ssl() -> ssl.SSLContext:
    return truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


def ouvrir(requete: urllib.request.Request | str, timeout: float):
    """Comme urllib.request.urlopen, avec les certificats du système."""
    return urllib.request.urlopen(requete, timeout=timeout, context=contexte_ssl())
