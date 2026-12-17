#!/usr/bin/env python3
"""
Bot de Telegram (versión para GitHub Actions): hace UNA revisión y termina.
GitHub lo ejecuta cada 10 minutos.

- Guarda las noticias nuevas en una cola.
- Cada HORAS_ENTRE_NOTICIAS publica la más reciente y la fija en el grupo.

Variables de entorno (se configuran como "Secrets" en GitHub):
    TELEGRAM_TOKEN
    TELEGRAM_CHAT_ID
"""
import calendar
import json
import os
import time
from pathlib import Path

import feedparser
import requests

TOKEN = os.environ["TELEGRAM_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

# ---------------- AJUSTES ----------------
HORAS_ENTRE_NOTICIAS = 2     # cada cuántas horas se publica una noticia
FIJAR_MENSAJE = True         # True = fija cada noticia en el grupo
MAX_EDAD_HORAS = 12          # noticias más viejas que esto se descartan
EXCLUIR = ["Edición impresa"]
# -----------------------------------------

ARCHIVO_VISTOS = Path("vistos.json")
ARCHIVO_ESTADO = Path("estado.json")

FEEDS = {
    "Diario Libre": "https://www.diariolibre.com/feed",
    "El Día": "https://eldia.com.do/feed",
    "Hoy": "https://hoy.com.do/rss",
    "El Nacional": "https://elnacional.com.do/feed",
    "N Digital": "https://n.com.do/feed",
    "CDN": "https://cdn.com.do/feed",
    "El Dinero": "https://eldinero.com.do/feed",
}


def api(metodo, datos):
    r = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/{metodo}", data=datos, timeout=20
    )
    if r.status_code == 429:
        espera = r.json().get("parameters", {}).get("retry_after", 5)
        time.sleep(espera)
        return api(metodo, datos)
    r.raise_for_status()
    return r.json()


def publicar(item):
    resp = api(
        "sendMessage",
        {
            "chat_id": CHAT_ID,
            "text": f"📰 {item['medio']}\n{item['titulo']}\n{item['enlace']}",
        },
    )
    if FIJAR_MENSAJE:
        try:
            api(
                "pinChatMessage",
                {
                    "chat_id": CHAT_ID,
                    "message_id": resp["result"]["message_id"],
                    "disable_notification": True,
                },
            )
        except Exception as e:
            print(f"No se pudo fijar el mensaje: {e}")


def fecha_entrada(entrada):
    t = entrada.get("published_parsed") or entrada.get("updated_parsed")
    return calendar.timegm(t) if t else time.time()


def main():
    primera_vez = not ARCHIVO_VISTOS.exists()
    vistos = set(json.loads(ARCHIVO_VISTOS.read_text())) if not primera_vez else set()
    if ARCHIVO_ESTADO.exists():
        estado = json.loads(ARCHIVO_ESTADO.read_text(encoding="utf-8"))
    else:
        estado = {"ultimo_envio": 0, "cola": []}

    # 1) Buscar noticias nuevas y ponerlas en la cola
    for nombre, url in FEEDS.items():
        try:
            feed = feedparser.parse(url)
        except Exception as e:
            print(f"[{nombre}] error leyendo feed: {e}")
            continue
        for entrada in feed.entries:
            enlace = entrada.get("link")
            if not enlace or enlace in vistos:
                continue
            vistos.add(enlace)
            if primera_vez:
                continue
            titulo = entrada.get("title", "Sin título")
            if any(p.lower() in titulo.lower() for p in EXCLUIR):
                continue
            estado["cola"].append(
                {
                    "medio": nombre,
                    "titulo": titulo,
                    "enlace": enlace,
                    "fecha": fecha_entrada(entrada),
                }
            )

    # 2) Publicar una si ya toca
    ahora = time.time()
    estado["cola"] = [
        n for n in estado["cola"] if n["fecha"] >= ahora - MAX_EDAD_HORAS * 3600
    ]
    enviada = False
    if estado["cola"] and ahora - estado["ultimo_envio"] >= HORAS_ENTRE_NOTICIAS * 3600:
        item = max(estado["cola"], key=lambda n: n["fecha"])
        try:
            publicar(item)
            estado["cola"].remove(item)
            estado["ultimo_envio"] = ahora
            enviada = True
        except Exception as e:
            print(f"Error enviando: {e}")

    ARCHIVO_VISTOS.write_text(json.dumps(list(vistos)[-5000:]))
    ARCHIVO_ESTADO.write_text(json.dumps(estado, ensure_ascii=False), encoding="utf-8")
    print(
        f"Listo. En cola: {len(estado['cola'])}. "
        f"{'Se publicó 1 noticia.' if enviada else 'Nada que publicar ahora.'}"
    )


if __name__ == "__main__":
    main()
