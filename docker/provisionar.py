"""Deixa o Superset pronto na primeira subida: painel importado, papel, regra de RLS e usuários de teste.

Roda dentro do container do Superset (chamado por superset-init.sh). É idempotente:
se o painel já existe, não importa de novo (para não sobrescrever o que foi editado na interface).
"""
from __future__ import annotations

import os

from superset.app import create_app

EXPORT_DIR = "/app/superset_export"
DATASET = "ideb_municipios"
PAPEL = "Gestor estadual"
CLAUSULA = "uf_sigla IN (SELECT uf FROM acesso_uf WHERE usuario = '{{ current_username() }}')"
USUARIOS = [
    ("gestor_sp", "Gestor", "SP", "gestor.sp@exemplo.com"),
    ("gestor_sudeste", "Gestor", "Sudeste", "gestor.sudeste@exemplo.com"),
]
SENHA_GESTORES = os.environ.get("GESTOR_PASSWORD", "gestor123")

app = create_app()


def ler_exportacao() -> dict[str, str]:
    """Arquivos YAML da exportação, no formato que o importador espera: {caminho relativo: conteúdo}."""
    conteudos = {}
    for raiz, _, arquivos in os.walk(EXPORT_DIR):
        for nome in arquivos:
            if nome.endswith(".yaml"):
                caminho = os.path.join(raiz, nome)
                with open(caminho, encoding="utf-8") as f:
                    conteudos[os.path.relpath(caminho, EXPORT_DIR).replace(os.sep, "/")] = f.read()
    return conteudos


with app.app_context():
    from superset.commands.dashboard.importers.dispatcher import ImportDashboardsCommand
    from superset.connectors.sqla.models import RowLevelSecurityFilter, SqlaTable
    from superset.extensions import db, security_manager as sm
    from superset.models.dashboard import Dashboard
    from superset.utils.core import RowLevelSecurityFilterType, override_user

    # 1. Painel, gráficos, dataset (com métricas) e conexão, a partir da exportação versionada.
    #    O importador registra o usuário atual como dono: aqui, o admin.
    if db.session.query(Dashboard).count() == 0:
        with override_user(sm.find_user(username="admin")):
            ImportDashboardsCommand(ler_exportacao(), overwrite=True).run()
        print("Painel importado.")
    else:
        print("Painel já existe: importação pulada.")

    tabela = db.session.query(SqlaTable).filter_by(table_name=DATASET).one()

    # 2. Papel com privilégio mínimo: acesso só ao dataset, não ao banco.
    papel = sm.find_role(PAPEL) or sm.add_role(PAPEL)
    perm = sm.find_permission_view_menu("datasource_access", tabela.perm) or sm.add_permission_view_menu(
        "datasource_access", tabela.perm
    )
    sm.add_permission_role(papel, perm)

    # 3. Uma regra de RLS para todos os gestores (lê o usuário logado e a tabela acesso_uf).
    regra = db.session.query(RowLevelSecurityFilter).filter_by(name="Gestor vê suas UFs").one_or_none()
    if regra is None:
        regra = RowLevelSecurityFilter(
            name="Gestor vê suas UFs",
            description="Cada gestor vê só as UFs listadas para ele na tabela acesso_uf",
            filter_type=RowLevelSecurityFilterType.REGULAR,
            clause=CLAUSULA,
        )
        regra.tables = [tabela]
        regra.roles = [papel]
        db.session.add(regra)
        db.session.commit()
        print("Regra de RLS criada.")

    # 4. Usuários de teste: Gamma (ver painéis) + Gestor estadual (dataset com a regra).
    gamma = sm.find_role("Gamma")
    for usuario, nome, sobrenome, email in USUARIOS:
        if sm.find_user(username=usuario) is None:
            sm.add_user(usuario, nome, sobrenome, email, [gamma, papel], password=SENHA_GESTORES)
            print(f"Usuário {usuario} criado.")

print("Provisionamento concluído.")
