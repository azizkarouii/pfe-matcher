"""Lanceur de la tâche planifiée (exécuté par pythonw.exe : aucune fenêtre de console,
donc rien que l'on puisse fermer par erreur). Toute la sortie va dans
data/notifications/watch.log.

Pendant la collecte, Windows est empêché de passer en veille (SetThreadExecutionState) :
le 16/11, une mise en veille automatique avait interrompu la collecte en cours."""
import ctypes
import sys
import time
import traceback
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOG = ROOT / "data" / "notifications" / "watch.log"
LOG.parent.mkdir(parents=True, exist_ok=True)

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001


def wait_for_network(max_wait_s: int = 300) -> bool:
    """Au démarrage du PC, le Wi-Fi peut ne pas être encore connecté : sans cette attente,
    chaque requête irait jusqu'à son délai maximal. On réessaie toutes les 20 s."""
    import socket
    deadline = time.time() + max_wait_s
    while True:
        try:
            socket.create_connection(("www.thetunisianengineers.com", 443), timeout=5).close()
            return True
        except OSError:
            if time.time() > deadline:
                return False
            time.sleep(20)


def keep_awake(on: bool) -> None:
    """Empêche (ou ré-autorise) la mise en veille tant que ce processus tourne."""
    if sys.platform == "win32":
        flags = ES_CONTINUOUS | ES_SYSTEM_REQUIRED if on else ES_CONTINUOUS
        ctypes.windll.kernel32.SetThreadExecutionState(flags)


with open(LOG, "a", encoding="utf-8", buffering=1) as log:
    sys.stdout = sys.stderr = log
    t0 = time.time()
    print(f"\n===== {datetime.now():%Y-%m-%d %H:%M:%S} : watch =====")
    keep_awake(True)
    try:
        if not wait_for_network():
            print("Pas de connexion Internet après 5 min : nouvelle tentative dans 30 min.")
            sys.exit(1)  # code d'échec -> le planificateur relance la tâche (RestartCount)
        from pfe_matcher.__main__ import main
        main(["watch", "--once"])
        print(f"===== terminé en {time.time() - t0:.0f} s =====")
    except Exception:
        traceback.print_exc()
        sys.exit(1)
    finally:
        keep_awake(False)
