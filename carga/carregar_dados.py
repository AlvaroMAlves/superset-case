"""Carga dos dados do case: Ideb por município (INEP) + cadastro de municípios (IBGE).

Duas fontes com formatos diferentes:
- INEP: planilha larga (um bloco de colunas por ano), com cabeçalho de várias linhas,
  notas de rodapé no fim e "-" para valor ausente. Uma linha por município e rede.
- IBGE: API JSON com a hierarquia geográfica (região, UF, mesorregião, região imediata).

Resultado no Postgres (banco "dados"):
- dim_municipio: uma linha por município (chave: municipio_id, código IBGE de 7 dígitos).
- fato_ideb: uma linha por município x rede x etapa x ano (formato longo).
"""
from __future__ import annotations

import io
import os
import re
import sys
import zipfile

import pandas as pd
import requests
from sqlalchemy import create_engine, inspect, text

DB_URL = os.environ.get("DADOS_DB_URL", "postgresql+psycopg2://dados:dados@db:5432/dados")
FORCAR = os.environ.get("FORCAR_CARGA", "0") == "1"

BASE_INEP = "https://download.inep.gov.br/ideb/resultados"
PASTA_LOCAL = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "dados", "inep")

# O servidor do INEP recusa conexões de fora do Brasil (o Codespaces roda nos EUA).
# Por isso as planilhas oficiais estão versionadas em dados/inep/; o download fica como alternativa.
FONTES_IDEB = {
    "Anos iniciais (1º ao 5º)": "divulgacao_anos_iniciais_municipios_2023",
    "Anos finais (6º ao 9º)": "divulgacao_anos_finais_municipios_2023",
}
URL_IBGE = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?view=nivelado"

LINHA_CABECALHO = 9  # na planilha do INEP, os nomes técnicos das colunas estão na 10ª linha


def numero(df: pd.DataFrame, coluna: str | None) -> pd.Series:
    """Converte para número; '-', 'ND' e afins viram vazio (NaN), nunca zero."""
    if coluna is None or coluna not in df.columns:
        return pd.Series(float("nan"), index=df.index)
    return pd.to_numeric(df[coluna].astype(str).str.replace(",", ".", regex=False), errors="coerce")


def abrir_planilha(nome: str):
    local = os.path.join(PASTA_LOCAL, f"{nome}.xlsx")
    if os.path.exists(local):
        print(f"  lendo arquivo local {os.path.normpath(local)}")
        return local
    url = f"{BASE_INEP}/{nome}.zip"
    print(f"  baixando {url}")
    resposta = requests.get(url, timeout=600)
    resposta.raise_for_status()
    pacote = zipfile.ZipFile(io.BytesIO(resposta.content))
    return pacote.open(next(n for n in pacote.namelist() if n.endswith(".xlsx")))


def ler_ideb(etapa: str, nome: str) -> pd.DataFrame:
    print(f"Ideb {etapa}")
    bruto = pd.read_excel(abrir_planilha(nome), header=LINHA_CABECALHO, dtype=str)

    # Mantém só as linhas de município (código IBGE de 7 dígitos); descarta notas de rodapé.
    bruto["CO_MUNICIPIO"] = bruto["CO_MUNICIPIO"].astype(str).str.replace(r"\.0$", "", regex=True)
    bruto = bruto[bruto["CO_MUNICIPIO"].str.fullmatch(r"\d{7}", na=False)].copy()

    anos = sorted({int(m.group(1)) for c in bruto.columns if (m := re.fullmatch(r"VL_OBSERVADO_(\d{4})", c))})
    partes = []
    for ano in anos:
        # Taxa de aprovação da etapa inteira (a coluna "_SI_" é o total; as outras são por série).
        aprovacao = next((c for c in bruto.columns if re.match(rf"VL_APROVACAO_{ano}_SI", c)), None)
        partes.append(pd.DataFrame({
            "co_municipio": bruto["CO_MUNICIPIO"].astype(int),
            "rede": bruto["REDE"].str.strip(),
            "etapa": etapa,
            "ano": ano,
            "taxa_aprovacao": numero(bruto, aprovacao),
            "indicador_rendimento": numero(bruto, f"VL_INDICADOR_REND_{ano}"),
            "nota_matematica": numero(bruto, f"VL_NOTA_MATEMATICA_{ano}"),
            "nota_portugues": numero(bruto, f"VL_NOTA_PORTUGUES_{ano}"),
            "nota_media_padronizada": numero(bruto, f"VL_NOTA_MEDIA_{ano}"),
            "ideb": numero(bruto, f"VL_OBSERVADO_{ano}"),
            "meta_ideb": numero(bruto, f"VL_PROJECAO_{ano}"),  # metas do 1º ciclo só vão até 2021
        }))
    longo = pd.concat(partes, ignore_index=True)
    metricas = [c for c in longo.columns if c not in ("co_municipio", "rede", "etapa", "ano")]
    longo = longo.dropna(subset=metricas, how="all")
    print(f"  {bruto.shape[0]} linhas de município x rede -> {longo.shape[0]} linhas no formato longo; anos {anos[0]}-{anos[-1]}")
    return longo


def ler_municipios() -> pd.DataFrame:
    print(f"Baixando municípios do IBGE: {URL_IBGE}")
    resposta = requests.get(URL_IBGE, timeout=120)
    resposta.raise_for_status()
    bruto = pd.DataFrame(resposta.json())
    nomes = {
        "municipio-id": "municipio_id",
        "municipio-nome": "municipio_nome",
        "UF-sigla": "uf_sigla",
        "UF-nome": "uf_nome",
        "regiao-nome": "regiao_nome",
        "mesorregiao-nome": "mesorregiao_nome",
        "microrregiao-nome": "microrregiao_nome",
        "regiao-imediata-nome": "regiao_imediata_nome",
        "regiao-intermediaria-nome": "regiao_intermediaria_nome",
    }
    faltando = {"municipio-id", "UF-sigla"} - set(bruto.columns)
    if faltando:
        sys.exit(f"Formato inesperado da API do IBGE; faltam {faltando}")
    mun = bruto[[c for c in nomes if c in bruto.columns]].rename(columns=nomes)
    mun["municipio_id"] = mun["municipio_id"].astype(int)
    mun["uf_iso"] = "BR-" + mun["uf_sigla"]  # código ISO 3166-2, usado pelo mapa do Superset
    print(f"  {len(mun)} municípios")
    return mun


def ja_carregado(engine) -> bool:
    if not inspect(engine).has_table("fato_ideb"):
        return False
    with engine.connect() as con:
        return con.execute(text("SELECT COUNT(*) FROM fato_ideb")).scalar() > 0


def criar_acesso_uf(engine) -> None:
    """Tabela usuário -> UF usada pela regra única de RLS (ver docs/GUIA.md, passo 6)."""
    with engine.begin() as con:
        con.execute(text(
            "CREATE TABLE IF NOT EXISTS acesso_uf ("
            " usuario text NOT NULL, uf text NOT NULL, PRIMARY KEY (usuario, uf))"
        ))
        con.execute(text(
            "INSERT INTO acesso_uf VALUES ('gestor_sp','SP'),"
            " ('gestor_sudeste','SP'), ('gestor_sudeste','MG'), ('gestor_sudeste','ES'), ('gestor_sudeste','RJ')"
            " ON CONFLICT DO NOTHING"
        ))


def main() -> None:
    engine = create_engine(DB_URL)
    criar_acesso_uf(engine)
    if ja_carregado(engine) and not FORCAR:
        print("Dados já carregados. Para refazer: FORCAR_CARGA=1 docker compose run --rm carga")
        return

    municipios = ler_municipios()
    fato = pd.concat([ler_ideb(etapa, nome) for etapa, nome in FONTES_IDEB.items()], ignore_index=True)

    # Conferência das chaves entre as duas fontes antes de gravar.
    sem_par = sorted(set(fato["co_municipio"]) - set(municipios["municipio_id"]))
    print(f"Conferência de chaves: {len(sem_par)} códigos do INEP sem município no IBGE {sem_par[:10]}")
    print("Redes encontradas:", fato.groupby("rede").size().to_dict())

    municipios.to_sql("dim_municipio", engine, if_exists="replace", index=False)
    fato.to_sql("fato_ideb", engine, if_exists="replace", index=False, chunksize=10_000, method="multi")
    with engine.begin() as con:
        con.execute(text("ALTER TABLE dim_municipio ADD PRIMARY KEY (municipio_id)"))
        con.execute(text("CREATE INDEX ix_fato_ideb_mun ON fato_ideb (co_municipio)"))
        con.execute(text("CREATE INDEX ix_fato_ideb_filtros ON fato_ideb (ano, etapa, rede)"))
    print(f"Carga concluída: dim_municipio={len(municipios)}, fato_ideb={len(fato)}")


if __name__ == "__main__":
    main()
