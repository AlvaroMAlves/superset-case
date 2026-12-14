# Ideb por município no Apache Superset

Painel de BI com dados públicos de educação, montado em **Apache Superset** com **camada semântica** (dataset virtual, métricas e colunas calculadas), **Row Level Security** e **cache em Redis**. Tudo sobe com um clique no GitHub Codespaces.

[![Abrir no GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/AlvaroMAlves/superset-case)

![Demonstração: o admin vê o Brasil inteiro e filtra o Nordeste; o gestor do Sudeste, no mesmo painel, só vê os seus estados](docs/img/demo.gif)

**Visão nacional (admin):** Ideb médio de 4.77 nos anos finais em 2023.

![Dashboard visto pelo admin](docs/img/dashboard_admin.png)

**O mesmo painel visto por um gestor regional:** a regra de RLS restringe aos estados do Sudeste, inclusive as opções dos filtros, sem nenhum filtro aplicado.

![Dashboard visto pelo gestor do Sudeste](docs/img/dashboard_gestor_sudeste.png)

**Uma regra de RLS para todos os gestores**, lendo o usuário logado e a tabela de acesso:

![Regra de Row Level Security](docs/img/rls.png)

## O problema

Unir **duas fontes públicas com formatos diferentes** num painel confiável:

| Fonte | Formato | Desafios |
| --- | --- | --- |
| **INEP**: Ideb, Saeb e aprovação por município (2005 a 2023), anos iniciais e finais | Planilha larga: um bloco de colunas por ano, cabeçalho em várias linhas, notas de rodapé, `-` para ausente | Transformar colunas de ano em linhas; não tratar ausente como zero; **granularidade**: a linha "Pública" já é a soma das redes Estadual e Municipal |
| **IBGE**: API de localidades | JSON com a hierarquia geográfica | Ligar pelo código de 7 dígitos e conferir os códigos sem par antes de gravar |

## Arquitetura

```text
INEP (.zip/.xlsx) ─┐
                   ├─> carga (Python, pandas) ─> Postgres "dados" ─> Superset ─> dashboard
IBGE (API JSON) ───┘        dim_municipio + fato_ideb        │
                                                             ├─ Redis (cache de resultados)
                                                             └─ Postgres "superset" (metadados)
```

- **`carga/carregar_dados.py`**: baixa, limpa, faz o *unpivot* (formato longo: município x rede x etapa x ano), confere as chaves e grava `dim_municipio` e `fato_ideb` com índices.
- **`docker/superset_config.py`**: metadados no Postgres, cache de resultados no Redis, Jinja e cross-filter ligados.
- **`docker/superset-init.sh`**: cria o admin e já cadastra a conexão com o banco.
- **`docs/GUIA.md`**: o passo a passo do que foi construído dentro do Superset (SQL do dataset, métricas, gráficos, RLS e cache).

## Decisões

- **Dataset virtual com as redes de origem** (`Estadual`, `Municipal`): incluir "Pública" junto dobraria a contagem.
- **Métricas no dataset**, não em cada gráfico: uma regra só para "Ideb médio" ou "% que atingiu a meta".
- **RLS** por UF: o mesmo dashboard serve à gestão nacional e a um gestor estadual, sem duplicar painel.
- **Planilhas do INEP versionadas** em `dados/inep/`: o servidor do INEP recusa conexões de fora do Brasil, e o Codespaces roda nos EUA. A carga lê o arquivo local e só baixa se ele não existir.
- **Imagem do Superset estendida** (`docker/Dockerfile.superset`): a imagem oficial não traz o driver do Postgres.
- **Cache de 1 dia** no dataset: o Ideb é bienal, então quase toda consulta pode vir do Redis.
- **RLS com regra única** (`uf_sigla IN (SELECT uf FROM acesso_uf WHERE usuario = '{{ current_username() }}')`): dar acesso a um gestor novo é uma linha na tabela `acesso_uf`, não uma regra e um papel novos. O papel tem só acesso ao dataset (privilégio mínimo), para a regra não ser contornada pelo SQL Lab. O cache respeita o RLS: cada usuário tem a sua chave de cache. Mas a chave não enxerga o conteúdo de `acesso_uf`: mudança de acesso exige limpar o cache (ou esperar o timeout), senão o gestor vê o resultado antigo.
- **Tratamento de nulos no ranking**: municípios sem Ideb (participação insuficiente no Saeb) apareciam no topo, porque o banco ordena nulo primeiro em ordem decrescente; o ranking filtra `ideb IS NOT NULL` e usa `RANK()`, que dá a mesma posição a empates.
- **Ressalva honesta**: o "Ideb médio" aqui é a média simples entre municípios e redes, sem ponderar por matrículas. Serve para comparar, não substitui o Ideb oficial da UF.

## Como rodar

**Codespaces (recomendado):** clique no botão acima. O ambiente sobe o Docker e os serviços sozinho. A primeira carga leva alguns minutos (download do INEP). Depois, abra a porta **8088** na aba *Ports* e entre com `admin` / `admin`.

> **Deu erro 401 ao abrir a porta?** O ambiente subiu, mas o GitHub não reconheceu o login do navegador na porta privada. Na aba *Ports*, clique com o botão direito na **8088** > *Port Visibility* > **Public** e abra de novo. Depois do uso, volte para *Private* ou pare o Codespace, porque as senhas são de demonstração.
>
> Não quer rodar nada? Os prints no começo desta página mostram o painel visto pelo admin, o mesmo painel visto por um gestor regional e a regra de RLS.

**Local (com Docker):**

```bash
docker compose up -d
docker compose logs -f carga   # acompanha a carga
# http://localhost:8088  (admin / admin)
```

Para refazer a carga: `FORCAR_CARGA=1 docker compose run --rm carga`.

**O ambiente sobe pronto:** na primeira subida, `docker/provisionar.py` importa o painel exportado em `superset_export/` (dataset com as métricas certificadas, os 5 gráficos e o dashboard) e cria o papel **Gestor estadual**, a regra de RLS e os usuários de teste `gestor_sp` e `gestor_sudeste` (senha `gestor123`). Entre como um deles para ver o RLS funcionando. O passo a passo manual está em `docs/GUIA.md`.

> Limitação conhecida: logo depois de trocar de usuário no mesmo navegador, um gráfico pode mostrar "Unexpected error" na primeira carga; recarregar resolve. Os dados chegam corretos pela API (testado): é estado guardado no navegador pela sessão anterior.

> Ambiente de demonstração: senhas simples e chave secreta padrão. Em produção, use variáveis de ambiente e um cofre de segredos.

## Fontes

- INEP, [Ideb: resultados por município](https://www.gov.br/inep/pt-br/areas-de-atuacao/pesquisas-estatisticas-e-indicadores/ideb/resultados) (arquivos `divulgacao_anos_iniciais_municipios_2023` e `divulgacao_anos_finais_municipios_2023`).
- IBGE, [API de localidades](https://servicodados.ibge.gov.br/api/docs/localidades).

---

**Como foi feito:** o dataset, as métricas, os gráficos, o dashboard, os filtros e as regras de acesso foram montados por mim, à mão, na interface do Superset. Depois exportei o painel (`superset_export/`) para que ele possa ser reproduzido: ao subir o ambiente, um script importa essa exportação e recria o papel, a regra de RLS e os usuários de teste que configurei. A infraestrutura (Docker, configuração do Superset), a carga de dados e esse script de reprodução foram desenvolvidos com apoio de IA (Claude Code), com revisão e decisões minhas.

Feito por **Alvaro Martins Alves**, analista de dados, ex-professor de Matemática. A carga de dados, a escolha da granularidade e as métricas seguem o mesmo raciocínio que usei em projetos de BI de custos em indústria: duas fontes, uma chave, e a conferência dos totais antes do painel.
