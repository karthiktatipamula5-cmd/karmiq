#!/usr/bin/env bash
# Build script for Render Free deployment of KARMIQ.
set -o errexit

pip install --upgrade pip
pip install -r requirements.txt

python manage.py collectstatic --noinput
python manage.py migrate --noinput
python manage.py ensure_superuser
