"""Lanceur de l'API :  .venv/Scripts/python -m api   (http://127.0.0.1:8000)

Sous Windows, uvicorn utilise la boucle asyncio « Proactor », qui peut cesser d'accepter
les connexions quand un client coupe brutalement la sienne (WinError 64). On lance donc
le serveur sur la boucle « Selector », stable pour ce cas d'usage."""
import asyncio
import os

import uvicorn


def main() -> None:
    port = int(os.environ.get("PFE_API_PORT", "8000"))
    config = uvicorn.Config("api.main:app", host="127.0.0.1", port=port, loop="none")
    server = uvicorn.Server(config)
    asyncio.run(server.serve(), loop_factory=asyncio.SelectorEventLoop)


if __name__ == "__main__":
    main()
