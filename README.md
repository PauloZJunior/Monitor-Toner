# Monitor de Toner

Painel web para acompanhar o nível de toner/tinta de impressoras de rede via SNMP, com histórico, previsão de esgotamento, alertas por e-mail/webhook, contador de páginas e relatório de custos.

Feito para ambientes com impressoras de vários fabricantes (Samsung, HP, Brother, Ricoh, Epson e modelos compatíveis com a Printer-MIB), incluindo impressoras de etiqueta (monitoradas só por conectividade).

## Funcionalidades

- **Leitura de toner/tinta por SNMP** (v1 e v2c), com cliente próprio em UDP puro e varredura em segundo plano.
- **Histórico e previsão** de quando o toner deve acabar.
- **Alertas** por e-mail e webhook (Teams, Slack ou JSON genérico), sem repetição.
- **Contador de páginas e custos** por empresa, departamento, modelo ou impressora, com impressão, cópias e relatórios separados quando a impressora informa, preço por página com data de início e exportação CSV.
- **Cadastros** de empresas, departamentos e modelos; filtros, busca, exportação CSV e modo TV.
- **Usuários e permissões** (visualizador, editor, administrador) e registro de auditoria.
- Tema claro/escuro e interface responsiva, sem frameworks de frontend.

## Stack

Python 3.11 + Flask, SQLite, Gunicorn, HTML/CSS/JS puro (módulos ES, sem build), Docker.

## Como rodar

Com Docker:

1. Copie `.env.example` para `.env` e preencha `ADMIN_PASSWORD_HASH` (as instruções para gerar o hash estão no próprio arquivo).
2. Suba o container:
   ```bash
   docker compose up -d --build
   ```

Sem Docker:

```bash
pip install -r requirements.txt
cp .env.example .env    # preencha ADMIN_PASSWORD_HASH e exporte as variáveis
python3 app.py
```

O servidor precisa alcançar as impressoras por SNMP (UDP 161). Todas as opções de configuração estão comentadas em `.env.example`.

## Uso

- Impressoras, empresas, departamentos e modelos são cadastrados em **Cadastrar**; usuários, alertas e preços por página ficam nas telas de administração.
- Para descobrir onde um modelo novo guarda os contadores de página: `python3 diagnostico_contadores.py IP community [valores da página]`. Para diagnosticar a leitura de toner: `python3 diagnostico_snmp.py IP community`.

## Testes

```bash
pip install -r requirements-dev.txt
python3 -m pytest -q
```
