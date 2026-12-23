#!/usr/bin/env bash
# Atualiza o Monitor Toner no servidor para um commit que JÁ PASSOU nos testes.
#
# Quem chama é o job "deploy" do GitHub Actions (runner instalado neste servidor), só depois
# do job "testes" ficar verde. O commit é passado em DEPLOY_SHA, então nunca sobe algo mais
# novo (e ainda não testado) do que o que o CI aprovou.
#
# Fluxo: baixa o commit → reconstrói o container → espera ficar "healthy".
# Se não ficar saudável (ou o build falhar), VOLTA para o commit anterior e sai com erro.
#
# Variáveis (todas opcionais):
#   DEPLOY_DIR   pasta do projeto no servidor   (padrão /home/infra/infra/monitor-toner)
#   DEPLOY_SHA   commit a publicar              (padrão origin/main)
#   FORCAR=1     refaz o deploy mesmo sem commit novo
#   ESPERA_TENTATIVAS / ESPERA_INTERVALO   quanto esperar o container ficar saudável (40 x 3 s)
set -euo pipefail

DIR="${DEPLOY_DIR:-/home/infra/infra/monitor-toner}"
CONTAINER="${DEPLOY_CONTAINER:-monitor-toner}"
TENTATIVAS="${ESPERA_TENTATIVAS:-40}"
INTERVALO="${ESPERA_INTERVALO:-3}"

log() { echo "[$(date '+%F %T')] $*"; }

# Nunca dois deploys ao mesmo tempo (o runner e um teste manual, por exemplo).
exec 9>"${TMPDIR:-/tmp}/monitor-toner-deploy.lock"
flock -n 9 || { log "Outro deploy está em andamento; saindo."; exit 1; }

cd "$DIR"

esperar_saudavel() {
  local i estado
  for ((i = 1; i <= TENTATIVAS; i++)); do
    estado=$(docker inspect -f '{{.State.Health.Status}}' "$CONTAINER" 2>/dev/null || echo none)
    [ "$estado" = "healthy" ] && return 0
    sleep "$INTERVALO"
  done
  return 1
}

reverter() {
  log "Voltando para ${ANTERIOR:0:7}..."
  git reset --hard "$ANTERIOR"
  docker compose up -d --build || true
  esperar_saudavel || log "ATENÇÃO: mesmo a versão anterior não ficou saudável; verifique o servidor."
}

ANTERIOR=$(git rev-parse HEAD)
git fetch origin --quiet
NOVO=$(git rev-parse "${DEPLOY_SHA:-origin/main}^{commit}")

if [ "$ANTERIOR" = "$NOVO" ] && [ "${FORCAR:-0}" != "1" ]; then
  log "Já está em ${NOVO:0:7}; nada a fazer."
  exit 0
fi

log "Atualizando ${ANTERIOR:0:7} → ${NOVO:0:7}"
git reset --hard "$NOVO"

if ! docker compose up -d --build; then
  log "ERRO: o build/subida falhou."
  reverter
  exit 1
fi

if ! esperar_saudavel; then
  log "ERRO: o container não ficou saudável. Últimas linhas do log:"
  docker compose logs --tail 50 "$CONTAINER" || true
  reverter
  exit 1
fi

docker image prune -f >/dev/null 2>&1 || true
log "Deploy concluído em ${NOVO:0:7}."
