import json
import socket
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler
from socketserver import TCPServer

from profsuivi import __main__ as lanceur
from profsuivi.config import racine_du_code


def _port_libre() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@contextmanager
def _serveur_qui_repond(corps: dict):
    donnees = json.dumps(corps).encode()

    class Gestionnaire(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(donnees)

        def log_message(self, *args):
            pass

    # TCPServer plutôt que HTTPServer : ce dernier fait une recherche DNS inverse
    # (socket.getfqdn) qui peut prendre plusieurs secondes.
    serveur = TCPServer(("127.0.0.1", 0), Gestionnaire)
    fil = threading.Thread(target=serveur.serve_forever, daemon=True)
    fil.start()
    try:
        yield serveur.server_address[1]
    finally:
        serveur.shutdown()
        serveur.server_close()


def test_port_libre():
    assert lanceur.etat_du_port(_port_libre()) == "libre"


def test_port_pris_par_profsuivi():
    with _serveur_qui_repond({"application": "ProfSuivi", "version": "0.1.0"}) as port:
        assert lanceur.etat_du_port(port) == "profsuivi"


def test_port_pris_par_un_autre_programme():
    with _serveur_qui_repond({"autre": "programme"}) as port:
        assert lanceur.etat_du_port(port) == "occupe"


def test_deja_ouvert_ouvre_seulement_le_navigateur(monkeypatch):
    ouverts = []
    monkeypatch.setattr(lanceur, "etat_du_port", lambda port: "profsuivi")
    monkeypatch.setattr(lanceur.webbrowser, "open", ouverts.append)
    assert lanceur.main([]) == 0
    assert ouverts == ["http://localhost:8000"]


def test_port_occupe_message_clair(monkeypatch, capsys):
    monkeypatch.setattr(lanceur, "etat_du_port", lambda port: "occupe")
    assert lanceur.main(["--port", "8000"]) == 1
    assert "--port 8001" in capsys.readouterr().err


def test_dossier_de_donnees_refuse_message_clair(monkeypatch, capsys):
    monkeypatch.setattr(lanceur, "etat_du_port", lambda port: "libre")
    dans_le_code = racine_du_code() / "donnees"
    assert lanceur.main(["--donnees", str(dans_le_code), "--sans-navigateur"]) == 1
    assert "ne peut pas démarrer" in capsys.readouterr().err
