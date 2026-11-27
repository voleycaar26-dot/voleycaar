#!/usr/bin/env bash
# Script de build para Render
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate

# El plan gratis de Render no da consola, así que la carga inicial (temporada,
# categorías, usuario admin) corre acá. Es idempotente: en los deploys
# siguientes no vuelve a crear nada.
python manage.py arrancar

# Los certificados médicos subidos antes de que fueran privados se pasan a
# privados. Con los que ya lo son no hace nada.
python manage.py privatizar_archivos
