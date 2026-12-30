# Monitor de Toner

Painel web para monitoramento de nível de toner/tinta de impressoras de rede via SNMP, com histórico, previsão de esgotamento, notificações por e-mail/webhook e exportação de dados.

Feito para ambientes com múltiplas impressoras de fabricantes diferentes (Samsung, Brother, Ricoh, Epson e modelos genéricos compatíveis com Printer-MIB), incluindo suporte a impressoras de etiqueta (monitoradas apenas por conectividade TCP).

---

## Desempenho e varredura em segundo plano

- Uma thread (`modules/poller.py`) varre as impressoras a cada `POLL_INTERVAL` segundos (padrão 180); o painel só lê o último resultado, então abre instantâneo e o histórico/alertas funcionam mesmo sem ninguém com a página aberta.
- O SNMP agrupa vários OIDs por pacote (`snmp_get_many`) e uma impressora offline custa no máximo um timeout.
- O histórico grava uma leitura quando o nível/status muda ou a cada `HISTORICO_INTERVALO_MIN` minutos (padrão 60).
- O Gunicorn roda com **1 worker + 8 threads** (`gthread`). Não aumente `--workers`: o estado da varredura fica em memória do processo.

## Funcionalidades

- **Leitura de toner/tinta via SNMP puro** (sem dependências externas tipo `pysnmp`) — v1 e v2c, com detecção automática e cache da versão que funciona por IP.
- **Suporte multi-fabricante**: Samsung/genéricos (Printer-MIB padrão), Brother (OIDs proprietários + fallback por status), Ricoh SP, Epson (múltiplas cores de tinta).
- **Impressoras de etiqueta**: monitoradas só por conectividade (TCP nas portas comuns de impressão, com fallback ICMP/SNMP), já que normalmente não expõem nível de suprimento.
- **Histórico e previsão**: guarda leituras no SQLite e estima em quantos dias o toner deve acabar, por regressão linear simples sobre as últimas leituras.
- **Notificações**: e-mail (SMTP/TLS) e webhook (Microsoft Teams, Slack ou genérico), com controle de nível de alerta e intervalo mínimo entre avisos (evita spam).
- **Filtros** no botão **Filtrar** (status, empresa, departamento, **modelo** com a quantidade de cada um e tipo) e busca na barra. Os **cartões do resumo** (Total, Online, Crítico/Baixo, Offline) também filtram ao clicar, e o título "Monitor de Toner" recarrega a página. Os filtros ficam na URL (`?empresa=Acme&departamento=TI&modelo=...&q=...`): dá para mandar um link já filtrado ou abrir a TV numa empresa. Com filtro ligado aparecem "Mostrando 12 de 41" e o botão **Limpar filtros**.
- **Exportação CSV** do status atual; com filtros ligados, o botão Exportar leva só as impressoras que estão na tela (`/api/exportar/csv?ids=1,2,3`).
- **Formulários protegidos**: clicar fora das janelas de cadastro, usuários e alertas não as fecha, e fechar com campos alterados e não salvos pergunta antes de descartar.
- **"Despertar" impressoras** — tenta reativar equipamentos em modo de economia de energia.
- **Usuários e permissões** (bcrypt): visualizador (só vê), editor (cadastra/edita/exclui impressoras) e admin (alertas, webhooks e usuários). O painel exige login.
- **Custos de impressão** (botão **Custos**, editor ou admin): o painel lê o contador de páginas das impressoras por SNMP (`prtMarkerLifeCount`, `1.3.6.1.2.1.43.10.2.1.4.1.1`), guarda o último valor de cada dia e calcula páginas e custo por **empresa, departamento, modelo ou impressora**, com filtros e período (mês, mês passado, 30 dias, ano ou datas livres) e exportação CSV. O **preço por página** é configurado no próprio painel (admin), por modelo ou como padrão, cada um com uma **data de início**: ao mudar o valor, cadastre o novo com a data da mudança — os períodos anteriores continuam com o preço antigo. A contagem começa na primeira leitura do contador depois da atualização (não há dado retroativo; no primeiro dia vale a diferença entre a primeira e a última leitura do dia); a tabela mostra **Impressão, Cópias, Relatórios e Total** e o **contador total** de cada grupo (períodos prontos "Hoje" e "Ontem"; agrupando por impressora com De = Até você vê um dia de uma impressora). A separação Impressão/Cópias vem dos MIBs próprios (Ricoh `…367.3.2.1.2.19.2.0`/`.4.0`; Brother `…2435.2.3.9.4.2.1.5.5.52.21.1.3.1`/`.2`; Samsung/HP M4070FR e M432 `…236.11.5.11.53.11.2.1.7.1.{3,4,7,8}` impressão e `.{11,12,15,16}` cópias (a página soma pares de colunas, simples + duplex); Epson L6490 impressão = total P&B + cor menos as cópias — OIDs confirmados em impressoras reais, tabela `CONTADORES_DETALHE` em `config.py`) e Relatórios é o que sobra do total (o detalhe só vale em dias completos, isto é, quando o dia anterior também tem detalhe; o primeiro dia entra só no Total); modelos sem esses OIDs só informam o total, e as impressoras ainda **sem leitura** ficam marcadas. Impressoras de etiqueta não entram; modelos que não informam o contador por SNMP aparecem como "sem leitura". O custo usa a empresa/departamento atuais de cada impressora.
- **Auditoria** (botão de documento, só admin): registra quem fez o quê (login e tentativas falhas, impressoras, cadastros, usuários, preços, alertas), com filtros e busca. Senhas, communities e a URL do webhook nunca são gravadas; os registros ficam por 1 ano.
- **Tema claro/escuro**, com preferência salva no navegador.
- Interface totalmente responsiva, sem frameworks de frontend (HTML + CSS + JS puro).

---

## Stack

| Camada         | Tecnologia                                   |
|----------------|-----------------------------------------------|
| Backend        | Python 3.11 + Flask                          |
| SNMP           | Implementação própria via UDP puro (`snmp_raw.py`) — sem `pysnmp`/`net-snmp` |
| Banco de dados | SQLite (modo WAL)                            |
| Sessão         | Flask-Session (filesystem)                    |
| Senhas/segredos| bcrypt (senha admin) + Fernet/`cryptography` (senha SMTP) |
| Servidor WSGI  | Gunicorn                                      |
| Deploy         | Docker + Docker Compose, atrás de Traefik    |
| Frontend       | HTML/CSS/JS puro, módulos ES nativos (sem build step)   |

---

## Estrutura do projeto

```
Monitor-Toner/
├── app.py                    # Ponto de entrada Flask
├── config.py                 # Configurações, OIDs SNMP, constantes
├── database/                  # Acesso ao SQLite (`import database` segue funcionando igual)
│   ├── __init__.py            # conexão (get_conn) e re-exporta tudo abaixo
│   ├── schema.py  impressoras.py  usuarios.py  historico.py  notificacao.py
├── impressoras.exemplo.json     # Modelo para importar impressoras de uma vez (copie para impressoras.json)
├── snmp_raw.py                 # Cliente SNMP v1/v2c via UDP puro
├── modules/
│   ├── toner.py               # Leitura de toner/tinta por fabricante
│   ├── scanner.py              # Varredura: consulta cada impressora e orquestra a descoberta
│   ├── descoberta.py            # Escolha de modelo/MAC/série (o modelo não é gravado) a partir das respostas SNMP (funções puras)
│   ├── sonda_tcp.py              # Teste de portas TCP para saber se a impressora está viva
│   ├── historico.py            # Histórico e previsão de esgotamento
│   ├── notificacao.py          # E-mail e webhook
│   └── wake.py                  # "Despertar" impressoras
├── routes/
│   ├── usuarios.py             # Usuários e permissões (só admin)
│   ├── api.py                   # Leitura do resultado da varredura, exportação, despertar
│   ├── crud.py                   # Cadastro/edição/exclusão de impressoras
│   ├── auth.py                    # Login/logout/status de sessão
│   ├── historico.py                # Histórico detalhado por impressora
│   └── notificacao.py               # Configuração de notificações
├── static/
│   ├── css/                        # Um arquivo por assunto; o prefixo numérico é a ordem da cascata
│   │   ├── 00-temas.css  05-base.css          # variáveis (claro/escuro), reset
│   │   ├── 10-cabecalho.css  15-botoes.css  20-resumo.css  30-barra-ferramentas.css
│   │   ├── 40-grade-e-cards.css  42-barra-toner-e-tinta.css  44-meta-e-rodape.css
│   │   ├── 50-estados.css                      # carregando, vazio, atualização automática, aviso do "Despertar"
│   │   ├── 60..74-modal-*.css  70-sparkline-previsao.css   # janelas (gerenciar, senha, histórico, notificações)
│   │   └── 80-acessibilidade.css  85-responsivo.css  90-utilitarios.css  95-modo-tv.css
│   └── js/                         # Módulos ES: main.js é o único <script>; ele importa os demais.
│                                    # O que muda durante o uso mora em `estado` (state.js)
├── templates/
│   ├── index.html                  # Esqueleto da página: só os {% include %} dos parciais
│   └── partials/                   # cabecalho, resumo, barra-ferramentas, grade, scripts...
│       └── modais/                 # cadastrar (lista + formulário + listas de empresas/departamentos/modelos), confirmar, senha, historico, notificacoes (geral/e-mail/webhook)
├── scripts/auto-update.sh          # Deploy no servidor (chamado pelo GitHub Actions)
└── docker-compose.yml
```

---

## Como rodar

### Com Docker (recomendado)

1. Gere o hash bcrypt da senha do primeiro administrador (usuário `admin`):
   ```bash
   python3 -c "import bcrypt; print(bcrypt.hashpw(b'SUA_SENHA_AQUI', bcrypt.gensalt(rounds=12)).decode())"
   ```
2. Crie um arquivo `.env` na raiz do projeto:
   ```env
   ADMIN_PASSWORD_HASH=<hash gerado no passo anterior>
   ```
3. Suba o container:
   ```bash
   docker compose up -d --build
   ```

O `docker-compose.yml` já vem configurado para rodar atrás de um Traefik externo (rede `traefik`, roteamento por `Host`). Se for expor a porta diretamente, descomente o bloco `ports` no compose.

> **Rede**: o SNMP precisa alcançar as impressoras na rede local. Em Linux, isso geralmente exige `network_mode: host` (comentado no compose) — no Windows/Mac com Docker Desktop isso não funciona; nesse caso, use uma rede bridge com rota para a VLAN das impressoras.

### Localmente, sem Docker

```bash
pip install -r requirements.txt
export ADMIN_PASSWORD_HASH=$(python3 -c "import bcrypt; print(bcrypt.hashpw(b'SUA_SENHA', bcrypt.gensalt(rounds=12)).decode())")
python3 app.py
```

Acesse em `http://localhost:5000`.

---

## Configuração

### Cadastrando impressoras

Pelo botão **Cadastrar** no painel (requer o papel **Editor** ou **Administrador**). Abas: **Impressoras** (lista), **Nova impressora**, **Empresas**, **Departamentos** e **Modelos**.

Empresa, departamento e modelo da impressora são **escolhidos em listas** (dropdown), não digitados: assim "OPERACIONAL", "Operacional" e "Operacao" são o mesmo item e os filtros ficam limpos. Cada lista permite adicionar, **renomear** (as impressoras acompanham o novo nome) e **excluir** (se há impressoras usando, pede confirmação e elas ficam sem o valor). O modelo **não** é gravado a partir do SNMP: modelos novos só entram pela tela Cadastrar (assim a lista não enche de variações). Os outros campos da impressora: nome, IP, tipo (`toner` ou `etiqueta`), número de série, MAC e community SNMP (padrão `public`).

> O antigo campo **setor** virou **departamento**. Ao atualizar, os valores antigos de setor são descartados (a lista de departamentos começa vazia) e as empresas/modelos já cadastrados são importados para as listas, juntando grafias repetidas.

O fabricante é detectado automaticamente a partir do texto digitado em "Modelo" (procura por `brother`, `ricoh` ou `epson`; qualquer outro texto cai no modo padrão/Samsung via Printer-MIB).

### Notificações

Pelo botão **Alertas** (só **Administrador**), configure:
- **E-mail**: servidor SMTP, porta, usuário, senha (criptografada em disco com Fernet — nunca fica em texto puro), lista de destinatários, uso de TLS.
- **Webhook**: URL e tipo (Microsoft Teams, Slack ou payload JSON genérico). O servidor recusa destinos que apontam para ele mesmo (localhost) ou para o serviço de metadados da nuvem (169.254.x.x) e não segue redirecionamentos. Redes privadas (192.168.x, 10.x) continuam liberadas; para bloquear também, defina `WEBHOOK_BLOQUEAR_REDE_PRIVADA=true`.
- **Nível de alerta**: a partir de qual status (médio, baixo ou crítico) começar a notificar.
- **Intervalo mínimo**: horas entre alertas repetidos da mesma impressora, para não gerar spam.

### Variáveis de ambiente

| Variável              | Obrigatória | Descrição                                            |
|------------------------|:-----------:|-------------------------------------------------------|
| `ADMIN_PASSWORD_HASH`  | ✅ na 1ª subida | Hash bcrypt do administrador inicial. Só é usado quando o banco ainda não tem nenhum usuário; depois disso os usuários são gerenciados pela tela **Usuários** |
| `ADMIN_USER`           | –           | Nome do administrador inicial (padrão `admin`)        |
| `SESSION_LIFETIME_MINUTES` | –       | Duração da sessão de login (padrão 120; use 1440 para a TV) |
| `WEBHOOK_BLOQUEAR_REDE_PRIVADA` | – | `true` impede webhooks para IPs de rede privada       |
| `SECRET_KEY`           | –           | Chave de sessão Flask. Se omitida, é gerada e persistida em `data/.secret_key` |

---

## API

Tudo exige login (`POST /auth/login` com `usuario` e `senha`); só a página, os arquivos estáticos, `/healthz` e `/auth/*` são abertos. Cada rota exige um papel mínimo, e uma rota nova esquecida sem papel definido nasce protegida (exige login):

| Papel          | Pode                                                                                  |
|----------------|----------------------------------------------------------------------------------------|
| `visualizador` | ver o painel, o histórico e exportar o CSV                                              |
| `editor`       | + cadastrar, editar e excluir impressoras (e ver a community SNMP), "Despertar" e ver os custos |
| `admin`        | + alertas e webhook, usuários e papéis, preços por página e auditoria                    |

O papel e o bloqueio são conferidos a cada pedido: bloquear, excluir ou rebaixar um usuário vale na hora, mesmo com a sessão aberta. Trocar ou redefinir a senha encerra as outras sessões do usuário. Ninguém consegue bloquear, excluir ou rebaixar a si mesmo, e o banco recusa deixar o sistema sem administrador ativo.

| Método | Rota                          | Descrição                                      |
|--------|-------------------------------|--------------------------------------------------|
| GET    | `/api/impressoras`            | Último resultado da varredura em segundo plano (status + resumo). `?forcar=1` refaz a varredura (exceto se tiver menos de 10 s) |
| GET    | `/api/impressoras/<ip>/status`| Consulta uma impressora específica              |
| POST   | `/api/despertar`               | Tenta "acordar" todas as impressoras            |
| GET    | `/api/exportar/csv`             | Exporta status atual em CSV                     |
| GET    | `/api/debug`                     | Diagnóstico (somente acesso local)              |
| GET    | `/gerenciar/impressoras`         | Lista impressoras (inclui inativas)             |
| GET    | `/gerenciar/impressoras/<id>`    | Busca uma impressora                            |
| POST   | `/gerenciar/impressoras` 🔒      | Cadastra impressora                             |
| PUT    | `/gerenciar/impressoras/<id>` 🔒 | Atualiza impressora                             |
| DELETE | `/gerenciar/impressoras/<id>` 🔒 | Remove impressora                               |
| GET    | `/gerenciar/cadastros/<tipo>` 🔒 | Itens da lista (`empresas`, `departamentos` ou `modelos`), com quantas impressoras usam cada um |
| POST   | `/gerenciar/cadastros/<tipo>` 🔒 | Adiciona item (`{"nome": ...}`); nome repetido (mesmo com outra caixa/acento) dá 409 |
| PUT    | `/gerenciar/cadastros/<tipo>/<id>` 🔒 | Renomeia; as impressoras acompanham         |
| DELETE | `/gerenciar/cadastros/<tipo>/<id>` 🔒 | Exclui; em uso dá 409 e exige `?forcar=1`   |
| GET    | `/custos/relatorio` 🔒          | Páginas e custo (`de`, `ate`, `agrupar`=empresa/departamento/modelo/impressora, `empresa`, `departamento`, `modelo`); `/custos/relatorio.csv` exporta |
| GET/POST | `/custos/precos` 🔒           | Lista / define o preço por página (`modelo` vazio = padrão, `valor`, `desde`); POST só admin |
| DELETE | `/custos/precos/<id>` 🔒        | Remove um preço (admin)                         |
| GET    | `/auditoria` 🔒                 | Registro de auditoria paginado (admin; `usuario`, `acao`, `de`, `ate`, `q`, `pagina`) |
| GET    | `/historico/impressoras/<id>`   | Histórico detalhado + previsão de esgotamento   |
| GET    | `/notificacao/config` 🔒        | Retorna configuração de notificações            |
| GET    | `/metrics` 🔒                   | Métricas Prometheus (sessão admin ou `METRICS_TOKEN`) |
| POST   | `/notificacao/config` 🔒        | Salva configuração de notificações              |
| POST   | `/notificacao/testar/email` 🔒  | Envia e-mail de teste                           |
| POST   | `/notificacao/testar/webhook` 🔒| Envia webhook de teste                          |
| POST   | `/auth/login`                   | Autentica (rate limit: 5 tentativas / 5 min por IP) |
| POST   | `/auth/logout`                  | Encerra sessão                                  |
| GET    | `/auth/status`                  | Verifica se a sessão está autenticada           |

🔒 = requer autenticação

---

## Segurança

- Senha de administrador armazenada apenas como hash bcrypt (nunca em texto puro).
- Senha de SMTP criptografada em disco com Fernet (chave própria em `data/.vault_key`, permissão `600`).
- Rate limiting de login (5 tentativas / 5 minutos por IP) com delay progressivo em falhas.
- Headers de segurança HTTP (CSP, `X-Frame-Options`, `X-Content-Type-Options`, HSTS) aplicados em todas as respostas.
- Validação de IP e de *community string* SNMP no cadastro de impressoras (evita valores que poderiam ser usados para injeção).
- Aplicação espera rodar atrás de um proxy reverso (Traefik) — o app já usa `ProxyFix` para reconhecer o IP real do cliente a partir do cabeçalho `X-Forwarded-For`.

---

---

## Cadastro simplificado: só nome, IP e tipo

Ao cadastrar, basta informar **nome, IP e tipo** (A4 ou etiqueta). O **número de série** e o **MAC** são descobertos por SNMP na varredura e gravados no cadastro (só nos campos que estiverem vazios — o que você digitar nunca é sobrescrito). O **modelo** você escolhe na lista (Cadastrar → Modelos); o SNMP só ajuda, sem gravar, a escolher como ler o toner quando o modelo está em branco.

- **A4 (toner/tinta):** lê `hrDeviceDescr`, `prtGeneralPrinterName` e `sysDescr` para o modelo; com o modelo descoberto, o painel já escolhe o leitor certo (Epson, Brother, Ricoh ou padrão).
- **Etiqueta (térmica):** o mesmo, em *melhor esforço*: depende da impressora responder SNMP (e da community correta). Se não responder, os campos ficam em branco e a nova tentativa só ocorre a cada 1 hora, sem atrasar a varredura.

## Operação

- **Backup:** uma cópia compactada do banco por dia em `data/backups/` (7 dias; `BACKUP_ATIVO`, `BACKUP_RETENCAO_DIAS`). Restaurar: `gunzip -c data/backups/impressoras-AAAAMMDD-HHMMSS.db.gz > data/impressoras.db` com o container parado. **As chaves `data/.vault_key` e `data/.secret_key` não entram no backup** — guarde uma cópia à parte.
- **/metrics:** formato Prometheus (impressoras por situação, nível por impressora, duração e idade da última varredura). Defina `METRICS_TOKEN` no `.env` e use `Authorization: Bearer <token>` (Grafana, Zabbix, Uptime Kuma).
- **Logs em JSON:** `LOG_FORMAT=json`.
- **Container sem root:** o entrypoint acerta o dono de `data/` e passa a rodar o Gunicorn como usuário comum (UID 1000).
- **Sem CDN:** Chart.js e as fontes são servidos pelo próprio painel (funciona sem internet); os arquivos estáticos têm cache de longo prazo, com versão automática.
- **Descobrir onde uma impressora guarda os contadores** (impressão/cópia/relatório): `docker exec -i monitor-toner python3 diagnostico_contadores.py IP public 7516,1664,9187` — caminha pelos ramos de contador (padrão, Ricoh, Brother, HP, Samsung) e marca com `<==` os OIDs cujo valor é igual aos números que a página web da impressora mostra. Para toner e identificação use `diagnostico_snmp.py`.
- **Modo TV:** botão no cabeçalho ou `/?tv=1` — tela cheia só com o que precisa de atenção. `Esc` sai.

### Deploy automático (GitHub Actions + runner no servidor)

Merge na `main` → o job `testes` roda no GitHub → se passar, o job `deploy` roda **no próprio servidor**
(runner self-hosted, que busca o trabalho no GitHub: não precisa abrir porta nem SSH) e executa
`scripts/auto-update.sh`, que sobe exatamente o commit aprovado, espera o container ficar `healthy` e,
se o build falhar ou o container não ficar saudável, **volta para o commit anterior** e marca o job como falho.

Instalação única do runner (usuário `infra`, que já usa o Docker):

1. GitHub → repositório → **Settings → Actions → Runners → New self-hosted runner** (Linux, x64) e siga os
   comandos mostrados (download + `./config.sh`). Em *labels* informe `monitor-toner`.
2. Instalar como serviço: `sudo ./svc.sh install infra && sudo ./svc.sh start`.
3. Remover o cron antigo (`crontab -e` como `infra`, apagar a linha do `auto-update.sh`).

Disparo manual (refaz o deploy mesmo sem commit novo): aba **Actions → Deploy Monitor Toner → Run workflow**.

### Mexendo na interface

- **HTML:** cada pedaço da tela é um arquivo em `templates/partials/` (as janelas, em `partials/modais/`). O `index.html` só lista os parciais, na ordem em que aparecem.
- **CSS:** edite o arquivo do assunto (ex.: `10-cabecalho.css`). **Arquivo CSS novo:** use um número entre os existentes (a ordem importa: o que vem depois vence) e acrescente a linha `<link>` em `templates/partials/head.html`.
- **O que protege você:** `tests/test_templates.py` falha se um parcial ficar sem uso, se um CSS não tiver `<link>`, se uma tag ficar aberta ou se o JS usar um `id` que não existe mais no HTML.
