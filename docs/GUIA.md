# Guia: montando o painel no Superset

Roteiro do que foi feito dentro da ferramenta, na ordem. A interface está em inglês; os nomes dos menus são os do Superset 4.1.

## 0. Entrar

Abra a porta **8088** (aba *Ports* do Codespaces) e entre com `admin` / `admin`.
A conexão **IDEB (Postgres)** já vem cadastrada em *Settings > Database Connections*.

## 1. Explorar no SQL Lab

*SQL > SQL Lab*, banco **IDEB (Postgres)**, schema `public`. Conferências rápidas:

```sql
-- Quantas linhas por rede? "Pública" é a soma de Estadual + Municipal (+ Federal):
SELECT rede, COUNT(*) FROM fato_ideb GROUP BY rede ORDER BY 2 DESC;

-- Algum código do INEP sem município no IBGE?
SELECT COUNT(*) FROM fato_ideb f
LEFT JOIN dim_municipio m ON m.municipio_id = f.co_municipio
WHERE m.municipio_id IS NULL;
```

## 2. Dataset virtual (unindo as duas fontes)

No SQL Lab, rode a consulta abaixo e clique em **Save > Save dataset**, com o nome `ideb_municipios`:

```sql
SELECT
    f.ano,
    f.etapa,
    f.rede,
    m.regiao_nome,
    m.uf_sigla,
    m.uf_iso,
    m.uf_nome,
    m.regiao_intermediaria_nome,
    m.regiao_imediata_nome,
    m.municipio_nome,
    f.co_municipio,
    f.ideb,
    f.meta_ideb,
    f.nota_matematica,
    f.nota_portugues,
    f.nota_media_padronizada,
    f.taxa_aprovacao,
    f.indicador_rendimento
FROM fato_ideb f
JOIN dim_municipio m ON m.municipio_id = f.co_municipio
-- Granularidade: "Pública" já agrega as redes; manter só as redes de origem evita contar duas vezes.
WHERE f.rede IN ('Estadual', 'Municipal')
```

## 3. Métricas e colunas no dataset (camada semântica)

*Datasets > ideb_municipios > Edit dataset*.

**Metrics** (aba *Metrics > + Add item*):

| Metric | SQL expression | Label |
| --- | --- | --- |
| `ideb_medio` | `AVG(ideb)` | Ideb médio |
| `municipios` | `COUNT(DISTINCT co_municipio)` | Municípios |
| `pct_meta_atingida` | `AVG(CASE WHEN ideb >= meta_ideb THEN 1.0 WHEN meta_ideb IS NOT NULL AND ideb IS NOT NULL THEN 0.0 END)` | % que atingiu a meta |
| `nota_mat_media` | `AVG(nota_matematica)` | Nota média em Matemática (Saeb) |
| `aprovacao_media` | `AVG(taxa_aprovacao)` | Aprovação média (%) |

Em *d3 format*, use `.1f` no Ideb e `.0%` no percentual.

**Calculated column** (aba *Calculated columns*):

| Column | SQL expression |
| --- | --- |
| `faixa_ideb` | `CASE WHEN ideb < 4 THEN '1. abaixo de 4' WHEN ideb < 5 THEN '2. de 4 a 5' WHEN ideb < 6 THEN '3. de 5 a 6' ELSE '4. 6 ou mais' END` |

Marque `ano`, `etapa`, `rede`, `uf_sigla` e `regiao_nome` como *Is filterable* e *Is dimension*.
Em *Settings*, defina **Cache timeout** = `86400` (1 dia: o Ideb só muda a cada 2 anos).

Por que métricas no dataset: todos os gráficos usam a mesma regra. Se a definição mudar, muda num lugar só.

## 4. Gráficos

| Gráfico | Tipo | Configuração |
| --- | --- | --- |
| Ideb médio 2023 | Big Number with Trendline | Metric `ideb_medio`, temporal `ano` (ou Big Number com filtro `ano = 2023`) |
| Evolução por etapa | Line Chart | X `ano`, metric `ideb_medio`, dimensions `etapa` |
| Ideb por UF | Bar Chart | X `uf_sigla`, metric `ideb_medio`, ordenado desc, filtro `ano = 2023` |
| Mapa | Country Map | País Brazil, ISO `uf_iso`, metric `ideb_medio`, filtro `ano = 2023` |
| Meta atingida | Bar Chart | X `ano` (2007–2021), metric `pct_meta_atingida`, dimensions `rede` |
| Municípios | Table | `municipio_nome`, `uf_sigla`, `rede`, `ideb`, `nota_matematica`, ordenado por `ideb` |

Escolhas visuais: poucos números grandes no topo, cor só para destacar desvio (abaixo ou acima da meta), uma pergunta por gráfico.

## 5. Dashboard

*Dashboards > + Dashboard*, nome **Ideb por município**. Arraste os gráficos: os números no topo, a evolução e o mapa no meio, a tabela embaixo.

**Native filters** (ícone de filtro à esquerda): `ano`, `etapa`, `rede`, `regiao_nome`, `uf_sigla` (dependente da região), `municipio_nome`.
Ligue o **cross-filtering**: clicar numa UF no gráfico de barras filtra o resto.

## 6. Segurança: papel com Row Level Security

Cenário: um gestor da rede de São Paulo só pode ver SP.

1. *Settings > List Roles > +*: papel **Gestor SP** com as permissões:
   `datasource access on [IDEB (Postgres)].[ideb_municipios]`, `can read on Dashboard`, `can read on Chart`, `can dashboard on Superset`, `can explore json on Superset`, `can csv on Superset`.
   (Alternativa: dar ao usuário os papéis **Gamma** + **Gestor SP**, com o Gestor SP só com o `datasource access`.)
2. *Settings > Row Level Security > +*:
   - Filter type: **Regular**
   - Tables: `ideb_municipios`
   - Roles: **Gestor SP**
   - Clause: `uf_sigla = 'SP'`
3. *Settings > List Users > +*: usuário `gestor_sp` com o papel **Gestor SP**.
4. No dashboard, *Edit properties > Access*: inclua o papel **Gestor SP** (ou publique o dashboard).
5. Entre numa janela anônima como `gestor_sp`: o mesmo painel mostra só SP.

## 7. Mostrando o cache

1. Abra um gráfico e passe o mouse no ícone do canto: aparece **"Cached X minutes ago"** quando o resultado veio do Redis.
2. *Force refresh* (menu `...` do gráfico) ignora o cache e consulta o banco de novo.
3. No terminal do Codespaces, `docker compose exec redis redis-cli -n 1 DBSIZE` mostra quantos resultados estão guardados.

## 8. Prints para o README

Tire prints do dashboard (admin), do dashboard como `gestor_sp`, do dataset com as métricas e do RLS configurado. Salve em `docs/img/` com os nomes `dashboard.png`, `dashboard_gestor_sp.png`, `metricas.png`, `rls.png`.
