#!/bin/sh
# Entrypoint: arruma a dona da pasta de dados e só então troca para o usuário
# comum "app" (UID 1000). O Gunicorn NÃO roda como root.
#
# Por que começar como root? Quem já usava o painel tem data/ criada pelo root
# (volume ./data). Em vez de pedir um chown manual, o próprio container acerta
# na primeira subida e depois abre mão dos privilégios.
set -eu

DATA_DIR="${DATA_DIR:-/app/data}"
APP_UID="${APP_UID:-1000}"
APP_GID="${APP_GID:-1000}"

if [ "$(id -u)" = "0" ]; then
    mkdir -p "$DATA_DIR"
    # só percorre tudo se a pasta raiz ou algum arquivo estiver com outro dono
    if [ "$(stat -c %u "$DATA_DIR")" != "$APP_UID" ] || \
       [ -n "$(find "$DATA_DIR" ! -user "$APP_UID" -print -quit 2>/dev/null)" ]; then
        echo "entrypoint: ajustando dono de $DATA_DIR para $APP_UID:$APP_GID"
        chown -R "$APP_UID:$APP_GID" "$DATA_DIR"
    fi
    # o usuário "app" não tem pasta pessoal: sem isto o Gunicorn tenta criar /root/.gunicorn
    export HOME="$DATA_DIR"
    exec setpriv --reuid="$APP_UID" --regid="$APP_GID" --clear-groups "$@"
fi

# Já iniciou sem root (ex.: `user:` no compose): segue direto
[ -w "${HOME:-/nonexistent}" ] || export HOME="$DATA_DIR"
exec "$@"
