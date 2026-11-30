# Relatório de execução — integração ONS MCP e CCEE CKAN

Executado em: **2026-11-27T14:28:39.248669+00:00**

## 1. Estado das fontes (medido)

| fonte | estado    | disponivel | verificado_em       | dados_ate           | schema_hash   |
|-------|-----------|------------|---------------------|---------------------|---------------|
| CCEE  | AVAILABLE | True       | 2026-11-27 14:24:12 | 2026-11-28 02:00:00 | 06071e87e409… |
| ONS   | AVAILABLE | True       | 2026-11-27 14:24:26 | —                   | 94e9c9594d5f… |

## 2. Histórico de verificações

| fonte | estado    | http | duracao_ms | executado_em        |
|-------|-----------|------|------------|---------------------|
| ONS   | AVAILABLE | 200  | 13452      | 2026-11-27 14:24:26 |
| CCEE  | AVAILABLE | 200  | 671        | 2026-11-27 14:24:12 |

## 3. Recursos descobertos

### CCEE — 32 recursos

| dataset                | nome                            | resource_id  | formato | datastore |
|------------------------|---------------------------------|--------------|---------|-----------|
| pld_horario            | pld_historico_semanal_2001_2020 | 7c90a379-5e9 | CSV     | True      |
| pld_horario            | pld_horario_2021                | 51922462-16b | CSV     | True      |
| pld_horario            | pld_horario_2022                | 723cf7e6-6c2 | CSV     | True      |
| pld_horario            | pld_horario_2023                | 5fc317af-719 | CSV     | True      |
| pld_horario            | pld_horario_2024                | 1b5b6946-803 | CSV     | True      |
| pld_horario            | pld_horario_2025                | 2a180a6b-f09 | CSV     | True      |
| pld_horario            | pld_horario_2026                | 3f279d6b-106 | CSV     | True      |
| pld_horario_submercado | pld_horario_submercado_2023     | 3bb08fc6-e7c | CSV     | True      |
| pld_horario_submercado | pld_horario_submercado_2024     | f95004bf-fc0 | CSV     | True      |
| pld_horario_submercado | pld_horario_submercado_2025     | 7267ead9-603 | CSV     | True      |
| pld_horario_submercado | pld_horario_submercado_2026     | 554cc6f2-9f1 | CSV     | True      |
| pld_media_diaria       | pld_media_diaria_2021           | 9e152b60-f75 | CSV     | True      |
| pld_media_diaria       | pld_media_diaria_2022           | 6ccbf348-66c | CSV     | False     |
| pld_media_diaria       | pld_media_diaria_2023           | f28d0cb3-1af | CSV     | True      |
| pld_media_diaria       | pld_media_diaria_2024           | ed66d3dd-198 | CSV     | True      |
| pld_media_diaria       | pld_media_diaria_2025           | 8b81daa1-815 | CSV     | True      |
| pld_media_diaria       | pld_media_diaria_2026           | 3ca83769-de8 | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2001_2020      | a6ac9621-6c2 | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2021           | cca2e61a-162 | CSV     | False     |
| pld_media_mensal       | pld_media_mensal_2022           | 12cd1ea2-e99 | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2023           | bafe8615-e5f | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2024           | 65b8a3e4-f5e | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2025           | 9b9a4ae6-3db | CSV     | True      |
| pld_media_mensal       | pld_media_mensal_2026           | e3a256cd-358 | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2001_2020     | 9e5dc4aa-9a7 | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2021          | b6961e51-22d | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2022          | 37cb2711-f7f | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2023          | a135b355-1d3 | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2024          | cddc565c-6c0 | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2025          | b1a35c4b-a3a | CSV     | True      |
| pld_media_semanal      | pld_media_semanal_2026          | e34f98e8-68d | CSV     | True      |
| pldx_valor_anual       | pldx_valor_anual                | 50fe17ed-5e2 | CSV     | True      |

### ONS — 5 recursos

| dataset                       | nome                          | resource_id | formato | datastore |
|-------------------------------|-------------------------------|-------------|---------|-----------|
| cmo-semanal                   | cmo-semanal                   | —           | parquet | False     |
| cmo-semi-horario              | cmo-semi-horario              | —           | parquet | False     |
| coff_eolica_usi_intrasemihora | coff_eolica_usi_intrasemihora | —           | parquet | False     |
| restricao_coff_eolica_detail  | restricao_coff_eolica_detail  | —           | parquet | False     |
| restricao_coff_eolica_usi     | restricao_coff_eolica_usi     | —           | parquet | False     |

## 4. Ingestão PLD persistida

| submercado | observacoes | inicio     | fim        | preco_min    | preco_max      | negativos |
|------------|-------------|------------|------------|--------------|----------------|-----------|
| N          | 7.944       | 2026-01-01 | 2026-11-28 | R$ 57.310000 | R$ 1611.040000 | 0         |
| NE         | 7.944       | 2026-01-01 | 2026-11-28 | R$ 57.310000 | R$ 1611.040000 | 0         |
| S          | 7.944       | 2026-01-01 | 2026-11-28 | R$ 57.310000 | R$ 1611.040000 | 0         |
| SE         | 7.944       | 2026-01-01 | 2026-11-28 | R$ 57.310000 | R$ 1611.040000 | 0         |

**Total PLD:** 31.776 observações

## 5. Coexistência CMO / PLD

| fonte | tipo | origem | unidade | observacoes |
|-------|------|--------|---------|-------------|
| CCEE  | PLD  | REAL   | BRL/MWh | 31.776      |
| ONS   | CMO  | REAL   | BRL/MWh | 69.888      |

CMO e PLD permanecem distintos: a chave natural inclui fonte e tipo.

## 6. Freshness (medido pelo MAX do dado)

- **CCEE PLD**: último dado em `2026-11-28 02:00:00+00:00` (31.776 obs.)
- **ONS CMO**: último dado em `2025-12-31 23:30:00+00:00` (69.888 obs.)

## 7. Artefatos preservados

| arquivo                           | bytes      | sha256            | content_type        | coletado_em         |
|-----------------------------------|------------|-------------------|---------------------|---------------------|
| pld_horario_2026.json             | 4.546.258  | 774b6f3e8a2149b7… | application/json    | 2026-11-27 14:23:38 |
| RESTRICAO_COFF_EOLICA_2025_09.csv | 49.348.964 | 2e4faf78d0808a9b… | binary/octet-stream | 2026-11-27 14:18:04 |
| CMO_SEMIHORARIO_2025.csv          | 2.483.299  | 82262cb89a969424… | binary/octet-stream | 2026-11-27 14:12:29 |

## 8. Qualidade dos dados

- Nulos em preço/subsistema: **0**
- Chaves duplicadas (inicio + submercado): **0**

## 9. Diagnósticos de validação

_(vazio)_


---

Relatório gerado a partir de consulta ao banco e chamadas reais às fontes.
Nenhum valor estimado.
