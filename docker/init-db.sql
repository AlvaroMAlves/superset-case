-- Banco separado para os dados analíticos (o banco "superset" guarda só a configuração da ferramenta).
CREATE USER dados WITH PASSWORD 'dados';
CREATE DATABASE dados OWNER dados;
