# IPTV Scraper

Lee listas M3U, quita repetidos y canales para adultos, comprueba cuáles
emiten y guarda el resultado en `output/channels.m3u` y `output/channels.json`.

Por defecto usa TDTChannels y Free-TV (canales en abierto). No rastrea
páginas ni servidores ajenos. Usa solo listas que tengas permiso para usar.

## Instalar

    pip install .

## Usar

    iptv-scraper                               # listas por defecto
    iptv-scraper --country es --country ma     # España y Marruecos (iptv-org)
    iptv-scraper --search "24h"                # por nombre
    iptv-scraper --source mi_lista.m3u         # tu propia lista
    iptv-scraper --no-check                    # sin comprobar

Sin instalar: `python -m iptv_scraper.cli --help`

## Automático en GitHub

Sube la carpeta `IPTV-SCRAPPER-main/` y `.github/workflows/run_bot.yml` a la
raíz de un repositorio. Se ejecuta cada 6 horas y también a mano desde
**Actions → Compile IPTV Channels → Run workflow**.

La comprobación se hace desde los servidores de GitHub: un canal que solo
abre en su país puede salir como caído.
