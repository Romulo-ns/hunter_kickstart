# HUNTER — Reddit Pain-Point Hunter (KICKSTART)

> **Para o agente:** Este documento é a especificação completa do projeto. Lê do início ao fim antes de começar. Executa commit a commit, na ordem. Não inventes scope. Não acrescentes dependências fora das listadas. **Nunca uses `git worktree` nem branches paralelas — tudo na `main`.**

---

## 1. Contexto e objetivo

Ferramenta CLI local em Python que vasculha o Reddit por dores reais ("pain points") sobre um tema, calcula um score de oportunidade para cada post, e exporta o top-N para alimentar o próximo passo do pipeline (geração de plano microSaaS).

**Não é** um SaaS, não tem web UI, não tem auth, não tem deploy. Roda na máquina do utilizador, escreve num SQLite local.

**Utilizador-alvo:** dev solopreneur a fazer descoberta de oportunidades de microSaaS.

---

## 2. Requisitos absolutos

- Python 3.11+
- Stack mínima: `requests`, `typer`, `rich`, `sqlite3` (stdlib). **Mais nenhuma dependência sem aprovação explícita.**
- Sem APIs pagas. Sem PRAW. Sem chaves de API. Fonte única: endpoints JSON públicos do Reddit.
- Comportamento educado obrigatório (ver §6). Nunca disparar tráfego que possa levar a ban.
- Tudo em inglês no código (variáveis, funções, comentários, commits). Output do CLI também em inglês.
- Idempotência: rodar duas vezes a mesma busca não duplica registos (UPSERT por `reddit_id`).

---

## 3. Estrutura do projeto

```
hunter/
├── pyproject.toml
├── README.md
├── DECISIONS.md
├── .gitignore
├── data/
│   ├── topic_map.json
│   ├── pain_words.txt
│   └── solvability_words.txt
├── hunter/
│   ├── __init__.py
│   ├── cli.py
│   ├── db.py
│   ├── polite_client.py
│   ├── reddit.py
│   ├── scoring.py
│   ├── pipeline.py
│   └── export.py
└── tests/
    ├── __init__.py
    ├── test_scoring.py
    └── fixtures/
        └── sample_post.json
```

`hunter.db` (SQLite) é criado em runtime na cwd do utilizador, **não** versionado.

---

## 4. Schema da base de dados

```sql
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    topic TEXT NOT NULL,
    queries_json TEXT NOT NULL,
    subreddits_json TEXT NOT NULL,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    search_id INTEGER NOT NULL REFERENCES searches(id),
    reddit_id TEXT UNIQUE NOT NULL,
    subreddit TEXT NOT NULL,
    title TEXT NOT NULL,
    body TEXT,
    permalink TEXT NOT NULL,
    upvotes INTEGER NOT NULL,
    num_comments INTEGER NOT NULL,
    created_utc INTEGER NOT NULL,
    pain REAL,
    engagement REAL,
    recency REAL,
    solvability REAL,
    opportunity_score REAL,
    dominant_pain_word TEXT,
    fetched_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS comments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    post_id INTEGER NOT NULL REFERENCES posts(id),
    reddit_id TEXT UNIQUE NOT NULL,
    body TEXT NOT NULL,
    upvotes INTEGER NOT NULL,
    created_utc INTEGER NOT NULL,
    pain REAL
);

CREATE TABLE IF NOT EXISTS request_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    status_code INTEGER,
    requested_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE INDEX IF NOT EXISTS idx_posts_search ON posts(search_id);
CREATE INDEX IF NOT EXISTS idx_posts_score ON posts(opportunity_score DESC);
CREATE INDEX IF NOT EXISTS idx_comments_post ON comments(post_id);
CREATE INDEX IF NOT EXISTS idx_request_recent ON request_log(requested_at);
```

`init_db()` é idempotente (todos os `CREATE` com `IF NOT EXISTS`) e chamado no startup de qualquer comando.

---

## 5. `topic_map.json` (seed inicial)

Coloca exatamente este conteúdo em `data/topic_map.json`:

```json
{
  "church": {
    "queries": ["small church", "church admin", "pastor tools", "worship leader", "church management"],
    "subs": ["Christianity", "Reformed", "Pastors", "churchplanting", "worshipleaders"]
  },
  "freelancer": {
    "queries": ["client management", "invoice", "scope creep", "track time", "freelance tools"],
    "subs": ["freelance", "freelanceWriters", "graphic_design", "webdev"]
  },
  "homeschool": {
    "queries": ["track progress", "lesson plan", "curriculum", "homeschool admin"],
    "subs": ["homeschool", "homeschoolrecovery"]
  },
  "smallbusiness": {
    "queries": ["spreadsheet", "manually track", "no good tool", "wish there was"],
    "subs": ["smallbusiness", "Entrepreneur", "kickstarter"]
  },
  "indiedev": {
    "queries": ["analytics", "user feedback", "track usage", "marketing tools"],
    "subs": ["indiehackers", "SaaS", "startups", "EntrepreneurRideAlong"]
  }
}
```

Aliases PT→EN são tratados no comando de busca (ver §9): `igreja`→`church`, `freelancer`→`freelancer`, `escola em casa`→`homeschool`, etc. Mapping vive em constante no `cli.py`.

---

## 6. `polite_client.py` — comportamento humano

**Este módulo é o coração da segurança da ferramenta. Implementa exatamente como descrito.**

### Constantes
```python
USER_AGENT = "nichr-hunter/0.1 (research tool, contact: igor@example.com)"
MIN_DELAY_SECONDS = 2.5
MAX_DELAY_SECONDS = 5.0
INTER_SUBREDDIT_MIN = 8.0
INTER_SUBREDDIT_MAX = 15.0
MAX_REQUESTS_PER_MINUTE = 30
MAX_RETRIES = 3
CONSECUTIVE_429_THRESHOLD = 3
COOLDOWN_HOURS_AFTER_BLOCK = 1
CACHE_TTL_DAYS = 7
```

### Comportamentos obrigatórios

1. **`requests.Session()` único** instanciado uma vez por run, reutilizado em todos os calls.
2. **Header obrigatório** em toda request: `User-Agent: USER_AGENT`. Nada de fingir ser browser.
3. **Jittered delay** entre requests: `time.sleep(random.uniform(MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))`.
4. **Token bucket** que rejeita request se já foram feitas `MAX_REQUESTS_PER_MINUTE` nos últimos 60s (consulta `request_log`). Espera o tempo necessário.
5. **Pausa longa entre subreddits**: o pipeline chama `polite_client.sleep_between_subreddits()` que faz `time.sleep(random.uniform(8, 15))`.
6. **Retry com backoff exponencial** apenas em `429` e `503`: `sleep(2 ** retry_num + random.uniform(0, 1))`. Máximo 3 tentativas.
7. **Circuit breaker**: se 3 respostas `429` seguidas em qualquer endpoint, aborta a run inteira com `RuntimeError("Cooldown triggered, retry in 1h")` e grava ficheiro `.hunter_cooldown` com timestamp. Próxima run lê o ficheiro e recusa-se a correr antes de passar 1h.
8. **Cache via `request_log`**: antes de cada GET, verifica se já existe registo do mesmo URL com `status_code=200` há menos de `CACHE_TTL_DAYS` dias E se o conteúdo correspondente já está em `posts`/`comments`. Se sim, salta o request.
9. **Toda request é logada** em `request_log` (URL + status + timestamp), independentemente do resultado.
10. **Sem concorrência**. Tudo sequencial. Sem `threading`, sem `asyncio`, sem `multiprocessing`.

### Interface pública
```python
def get_json(url: str) -> dict | None:
    """Faz GET respeitando todas as regras acima. Retorna dict ou None se falhou definitivamente."""

def sleep_between_subreddits() -> None:
    """Pausa longa entre mudanças de subreddit."""

def check_cooldown_or_die() -> None:
    """Lê .hunter_cooldown e levanta RuntimeError se ainda não passou 1h."""
```

---

## 7. `reddit.py`

Wrapper fino sobre `polite_client`. Duas funções públicas:

```python
def search_posts(subreddit: str, query: str) -> list[dict]:
    """
    GET https://www.reddit.com/r/{subreddit}/search.json
        ?q={query}&restrict_sr=1&t=year&limit=100&sort=relevance&raw_json=1
    Filtra posts com created_utc < (agora - 365 dias).
    Retorna lista de dicts normalizados: reddit_id, title, body, permalink, upvotes, num_comments, created_utc.
    """

def fetch_top_comments(permalink: str, limit: int = 30) -> list[dict]:
    """
    GET https://www.reddit.com{permalink}.json?limit={limit}&sort=top&raw_json=1
    Retorna lista de comentários top-level: reddit_id, body, upvotes, created_utc.
    Ignora comentários com body == '[deleted]' ou '[removed]'.
    """
```

URL base: `https://www.reddit.com` (não `old.reddit.com`, não `oauth.reddit.com`).

---

## 8. `scoring.py`

Quatro funções puras, todas devolvem float em [0.0, 1.0]. Sem dependências externas.

```python
def pain_score(text: str, pain_words: list[str]) -> tuple[float, str | None]:
    """
    Conta ocorrências de cada pain word em text (case-insensitive, word boundary).
    score = min(1.0, total_hits / 5.0)
    Retorna (score, palavra_mais_frequente_ou_None).
    """

def solvability_score(text: str, solv_words: list[str]) -> float:
    """
    Conta âncoras únicas presentes (não total).
    0 âncoras → 0.0
    1 âncora → 0.5
    2+ âncoras → 1.0
    """

def engagement_score(upvotes: int, num_comments: int) -> float:
    """
    raw = log10(1 + upvotes + num_comments)
    return min(1.0, raw / log10(1000))
    """

def recency_score(created_utc: int, now_utc: int) -> float:
    """
    age_days = (now_utc - created_utc) / 86400
    return max(0.0, 1.0 - age_days / 365)
    """

def opportunity_score(pain: float, solv: float, eng: float, rec: float) -> float:
    return 0.40 * pain + 0.25 * solv + 0.20 * eng + 0.15 * rec
```

### `data/pain_words.txt` (um por linha)
```
hate
hated
hating
frustrating
frustrated
annoying
wish there was
wish there were
why isn't there
why isnt there
there's no
theres no
there is no
manually
spreadsheet
i end up
struggling
struggle
can't find
cant find
keep forgetting
forgot to
we use excel
nightmare
painful
tedious
waste of time
no good tool
nothing works
gave up
fed up
```

### `data/solvability_words.txt`
```
track
tracking
reminder
reminders
schedule
scheduling
template
templates
export
exports
sync
share
sharing
form
forms
notify
notification
checklist
report
dashboard
```

---

## 9. `cli.py` (typer)

Comandos:

### `hunter init`
Cria `hunter.db` e mostra path. Idempotente.

### `hunter search TOPIC [--max-posts-per-query 50]`
1. Resolve alias PT→EN.
2. Carrega `topic_map.json`. Se topic não existe, lista os disponíveis e sai com código 1.
3. `polite_client.check_cooldown_or_die()`.
4. Cria registo em `searches`.
5. Para cada subreddit do topic:
   - Para cada query: `search_posts()`, salta posts já em DB com `fetched_at` < 7 dias, persiste novos.
   - Para cada post novo com `upvotes >= 5`: `fetch_top_comments()`.
   - Calcula scores e atualiza linha do post.
   - `sleep_between_subreddits()` antes do próximo subreddit.
6. Imprime tabela rich resumida no fim: search_id, total posts, top 5.

### `hunter report SEARCH_ID [--min 0.55] [--limit 20] [--sub SUBREDDIT]`
Tabela rich ordenada por `opportunity_score DESC` com colunas: rank, sub, score, pain, solv, palavra dominante, título truncado a 60 chars, link.

### `hunter export SEARCH_ID [--top 20] [--out data/]`
Gera `data/export_{topic}_{YYYYMMDD}.json` com:
```json
{
  "topic": "church",
  "search_id": 3,
  "generated_at": "2026-04-22T...",
  "opportunities": [
    {
      "rank": 1,
      "subreddit": "Pastors",
      "title": "...",
      "body": "...",
      "permalink": "https://reddit.com/...",
      "scores": {"opportunity": 0.71, "pain": 0.8, "solvability": 1.0, "engagement": 0.5, "recency": 0.9},
      "dominant_pain_word": "spreadsheet",
      "top_comments": [
        {"body": "...", "upvotes": 42, "pain": 0.6}
      ]
    }
  ]
}
```

### `hunter topics`
Lista temas disponíveis em `topic_map.json`.

---

## 10. Roadmap de commits (executar nesta ordem, na `main`)

Cada commit é atómico. Antes de passar ao próximo, correr o teste manual indicado.

| # | Mensagem | Teste manual antes de commitar |
|---|---|---|
| 1 | `chore: scaffold project structure` | `tree` mostra estrutura do §3 |
| 2 | `feat: sqlite schema and init_db` | `python -m hunter.cli init` cria `hunter.db` sem erro, rodar 2x não falha |
| 3 | `feat: polite reddit client with rate limiting` | Script ad-hoc faz 5 GETs, vê `request_log` populado, delays observáveis |
| 4 | `feat: reddit search and comment fetchers` | `python -c "from hunter.reddit import search_posts; print(len(search_posts('Pastors', 'small church')))"` retorna >0 |
| 5 | `feat: scoring engine with pure functions` | `pytest tests/test_scoring.py` passa |
| 6 | `feat: end-to-end search pipeline` | `python -m hunter.cli search church --max-posts-per-query 10` completa em <5min, DB tem linhas |
| 7 | `feat: rich report command` | `python -m hunter.cli report 1` mostra tabela legível |
| 8 | `feat: json export for downstream planning` | `python -m hunter.cli export 1 --top 10` gera ficheiro válido |
| 9 | `docs: readme and decisions playbook` | `README.md` tem instalação + 3 exemplos, `DECISIONS.md` explica como ler scores |

---

## 11. Testes obrigatórios (commit 5)

`tests/test_scoring.py` cobre:
- `pain_score` com texto vazio → 0.0
- `pain_score` com 5+ hits → 1.0
- `pain_score` com 2 hits diferentes → retorna palavra mais frequente
- `solvability_score` com 0/1/2/3 âncoras
- `engagement_score(0, 0)` → 0.0, `engagement_score(500, 500)` → 1.0
- `recency_score` para post de hoje → 1.0, post de há 365 dias → 0.0
- `opportunity_score` com pesos exatos: `(1, 1, 1, 1)` → 1.0, `(0, 0, 0, 0)` → 0.0

Não testar `polite_client` nem `reddit.py` (envolvem rede). Testar manualmente no commit 4/6.

---

## 12. `pyproject.toml`

```toml
[project]
name = "hunter"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "requests>=2.31",
    "typer>=0.12",
    "rich>=13.7",
]

[project.scripts]
hunter = "hunter.cli:app"

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
include = ["hunter*"]
```

Instalação: `pip install -e .`

---

## 13. `.gitignore`

```
__pycache__/
*.pyc
.venv/
venv/
.env
*.db
*.db-journal
data/export_*.json
.hunter_cooldown
.pytest_cache/
.idea/
.vscode/
*.egg-info/
build/
dist/
```

---

## 14. `README.md` (conteúdo mínimo)

Secções: **What it does**, **Install** (`pip install -e .`), **Quick start** (3 comandos), **How scoring works** (fórmula + tabela de pesos), **Politeness** (resumo do §6 — tranquiliza o utilizador que não vai ser banido), **Adding new topics** (editar `topic_map.json`).

---

## 15. `DECISIONS.md` (conteúdo mínimo)

Documento curto que explica ao utilizador **como agir sobre o output**:

- Threshold de ação: `opportunity >= 0.55` E `solvability >= 0.5`. Abaixo disto, ignorar.
- Ler sempre 3+ comentários top antes de decidir. O título mente, os comentários não.
- Procurar padrão: a mesma dor a aparecer em 3+ posts diferentes vale mais que 1 post com score 0.9.
- Cuidado com viés: se gostas do tema, sobes mentalmente o score. Confia no número.
- Quando exportares para o próximo passo (gerar plano microSaaS), escolhe **uma** oportunidade. Não tentes resolver 5 ao mesmo tempo.

---

## 16. Critérios de aceitação final

A run completa abaixo deve funcionar do zero numa máquina Python 3.11+ limpa:

```bash
git clone <repo>
cd hunter
python -m venv .venv && source .venv/bin/activate
pip install -e .
hunter init
hunter search church --max-posts-per-query 20
hunter report 1 --min 0.55
hunter export 1 --top 15
```

Resultado esperado:
- DB com 30+ posts e respetivos comentários
- Tabela com pelo menos 3 oportunidades acima de 0.55
- Ficheiro `data/export_church_YYYYMMDD.json` válido e legível
- Zero erros de rate limit (429)
- `request_log` mostra delays >= 2.5s entre requests

---

## 17. O que NÃO fazer

- Não usar PRAW, não usar Reddit OAuth, não criar app no Reddit.
- Não usar Selenium, Playwright, BeautifulSoup. JSON only.
- Não paralelizar requests.
- Não fingir ser browser no User-Agent.
- Não chamar Claude API, OpenAI, ou qualquer LLM. Scoring é puramente lexical.
- Não criar branches ou worktrees. Tudo na `main`.
- Não adicionar Docker, CI/CD, GitHub Actions.
- Não construir UI web nem TUI complexa. Só CLI com rich tables.

---

## 18. Próximo passo (fora do scope deste projeto)

Quando este projeto estiver completo e gerar exports utilizáveis, o utilizador irá criar uma ferramenta separada (`planner`) que lê o JSON de export e usa a skill `saas-project-kickstart` para gerar um documento de microSaaS pronto para Claude Code / Antigravity. Não implementar agora.

---

**Fim da especificação. Começa pelo commit 1.**
