#!/usr/bin/env bash
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input

if [[ -n "${DJANGO_SUPERUSER_USERNAME:-}" && -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]]; then
    DJANGO_SUPERUSER_EMAIL="${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" \
        python manage.py createsuperuser --noinput 2>/dev/null || true
fi

if [[ "${SEED_DEMO:-}" == "1" ]]; then
    if [[ "${SEED_RESET_SENHAS:-}" == "1" ]]; then
        python manage.py seed_demo --reset-senhas
    else
        python manage.py seed_demo
    fi
fi
