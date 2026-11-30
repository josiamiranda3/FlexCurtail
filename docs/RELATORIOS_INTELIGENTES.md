# Relatórios Inteligentes — implementação

**Data:** 28/11/2026 · **Chamadas reais ao Gemini:** **0** · **Resultado:** `CONCLUÍDO COM RESTRIÇÕES`

---

## 1. Escopo identificado

`docs/GEMINI_ANALYST_V1.md` definia:

> | **Relatórios** | memória de cálculo e indicadores já determinísticos | template de relatório + geração |

**Implementado:** template de relatório + geração, nos quatro tipos previstos
pelo pedido (executivo, período, subsistema, anomalias), com interpretação por
IA opcional e exportação em PDF.

---

## 2. Funcionalidades implementadas

| # | Funcionalidade | Estado |
|---|---|---|
| 1 | **Quatro tipos de relatório** | Executivo · Período · Subsistema · Anomalias |
| 2 | **Consolidação determinística** | SQL puro; reutiliza `IntelligenceGemini.apurar` |
| 3 | **Interpretação por IA** | Opcional; falha não derruba o relatório |
| 4 | **Exportação PDF** | ReportLab, 4 tipos validados, 0 transbordo |
| 5 | **Persistência congelada** | Tabela `report`; conteúdo imutável após geração |
| 6 | **Consulta e histórico** | Listagem paginada, isolada por usuário |
| 7 | **Rastreabilidade** | Fontes, notas metodológicas, assinatura SHA-256 |
| 8 | **Frontend completo** | Formulário, documento, gráficos, histórico, exportação |

---

## 3. Arquitetura

```
Frontend (Angular)
  relatorios.component ──► RelatoriosService ──► ApiService
                                    │
                                    ▼
Backend (FastAPI)
  routers/relatorios.py ─────────────────────────┐
        │                                        │
        ▼                                        ▼
  relatorios_servico.py  (IA + persistência)  relatorios_pdf.py
        │                                        (ReportLab)
        ▼
  relatorios_consolidacao.py  (SQL determinístico)
        │
        ▼
  intelligence_gemini.py :: apurar()   ← REUTILIZADO, não duplicado
```

### Separação em seis responsabilidades (conforme pedido)

| Responsabilidade | Onde |
|---|---|
| Coleta e consolidação | `relatorios_consolidacao.py` |
| Cálculos determinísticos | `IntelligenceGemini.apurar` (reutilizado) |
| Interpretação por IA | `relatorios_servico.py::_interpretar` |
| Estruturação | `relatorios_consolidacao.py` (seções) |
| Persistência e consulta | `relatorios_servico.py` + tabela `report` |
| Renderização e exportação | `relatorios_pdf.py` |

---

## 4. Integrações realizadas

| Componente | Como foi reutilizado |
|---|---|
| `IntelligenceGemini.apurar` | **Agregação determinística** — mesma consulta validada |
| `LIMIAR_DESVIO_PERCENTUAL` | Limiar de anomalia idêntico ao Intelligence |
| `MINIMO_PARA_ANALISE` | Amostra mínima idêntica |
| `GeminiCliente` | Mesmo transporte, breaker, retry, tratamento de erro |
| `_strip_code_fence`, `_diagnosticar_resposta` | Mesmo parsing defensivo |
| `get_settings` | Mesmas variáveis `FLEXCURTAIL_GEMINI_*` |
| `NaoEncontrado`, `NaoProcessavel` | Mesmos erros da aplicação |
| `fc-badge`, `fc-button`, `fc-skeleton`, `fc-alert` | Design system |
| Tokens `--fc-*` | Identidade visual |

**Zero duplicação de cliente Gemini.** Nenhuma segunda implementação de
contagem — evita duas fontes de verdade que divergem com o tempo.

---

## 5. Endpoints

| Método | Rota | Função |
|---|---|---|
| `POST` | `/api/v1/reports` | Gera e persiste |
| `GET` | `/api/v1/reports` | Lista (paginado, filtro por tipo) |
| `GET` | `/api/v1/reports/{id}` | Recupera congelado |
| `GET` | `/api/v1/reports/{id}/export` | PDF |

Schemas publicados no OpenAPI: `EstadoRelatorio`, `ListaRelatoriosOut`,
`RelatorioIn`, `RelatorioOut`, `RelatorioResumo`, `SecaoRelatorio`.

### `POST /reports`

```json
{
  "tipo": "EXECUTIVO",
  "de": "2025-09-01T00:00:00Z",
  "ate": "2025-10-01T00:00:00Z",
  "subsistema": null,
  "incluir_ia": true
}
```

`de`/`ate` sem fuso → **422**. `de >= ate` → **422**.

---

## 6. Estrutura do relatório

### Três camadas de conteúdo

| Camada | Campos | Origem |
|---|---|---|
| **Determinística** | `secoes[].kpis`, `linhas`, `series`, `fontes` | SQL |
| **Interpretativa** | `interpretacao` (**anulável**) | IA |
| **Metadados** | `periodo_*`, `gerado_em`, `versao_template`, `assinatura` | backend |

### Seções por tipo

| Tipo | Seções |
|---|---|
| `EXECUTIVO` | Panorama · Distribuição · Subsistemas · Financeiro · Destaques |
| `PERIODO` | Panorama · Distribuição · Evolução · Subsistemas |
| `SUBSISTEMA` | Panorama · Distribuição · Subsistemas |
| `ANOMALIAS` | Panorama · Anomalias · Evidências em falha |

Cada seção carrega `natureza`: `DETERMINISTICA` ou `INTERPRETATIVA`.

### Notas metodológicas (5, sempre presentes)

Unidade e precisão · Fonte dos indicadores · **Natureza dos valores** ·
Período de referência · Detecção de anomalia.

---

## 7. Formatos de exportação

**PDF** — ReportLab 5.1.2 (instalado com Pillow; 3 pacotes, escolhido por ser
puro Python e não exigir GTK como `weasyprint`).

Conteúdo do documento:

| Elemento | Presente |
|---|---|
| Capa com título e período | ✅ |
| Faixa de estado (com/sem IA) | ✅ |
| KPIs em cartões | ✅ |
| Tabelas com cabeçalho repetido | ✅ |
| Gráficos de barra | ✅ |
| Fontes de dados | ✅ |
| Limitações | ✅ |
| Notas metodológicas | ✅ |
| Bloco de identificação e assinatura | ✅ |
| Rodapé por página (id, período, geração, página) | ✅ |

### Validação estrutural dos 4 tipos

| Tipo | Páginas | Bytes | Blocos fora da margem |
|---|---|---|---|
| EXECUTIVO | 3 | 9.207 | **0** |
| PERIODO | 2 | 6.743 | **0** |
| SUBSISTEMA | 2 | 6.342 | **0** |
| ANOMALIAS | 2 | 5.600 | **0** |

Medido com PyMuPDF: geometria de todos os blocos de texto conferida contra as
margens. Acentuação e caracteres especiais renderizam corretamente (`Período`,
`Reconciliação`).

> **Nota honesta:** não consigo ler imagens. A validação visual foi feita por
> **geometria e extração de texto**, não por inspeção da página renderizada.
> Não afirmo que "está bonito" — afirmo que não transborda, que a hierarquia
> está na ordem correta e que o texto extraído é o esperado.

---

## 8. Frontend

| Arquivo | Papel |
|---|---|
| `data-access/relatorios.model.ts` | Contratos espelhando o backend |
| `data-access/relatorios.service.ts` | Chamadas HTTP + download |
| `data-access/api.service.ts` | **+`baixarArquivo`** (binário) |
| `features/relatorios/relatorios.component.ts` | Componente standalone |
| `features/relatorios/relatorios.component.html` | Template |
| `features/relatorios/relatorios.component.scss` | Estilos com `--fc-*` |
| `app.routes.ts` | Rota `relatorios` (lazy) |

### Decisões de interface

**Honestidade sobre a IA.** Relatório sem interpretação exibe alerta `info`
explicando que os indicadores são completos e a ausência está registrada — não
um bloco vazio.

**Seção de IA destacada.** Borda ciano, selo `IA`, e aviso de que não contém
números novos.

**Fonte visível em cada KPI.** `kpi__fonte` mostra a tabela de origem
(`reconciliation`, `calculation.valor_referencia`).

**Gráficos em CSS, não em canvas.** As barras acompanham tema, escala e
`prefers-reduced-motion` sem dependência nova.

**Exportação server-side.** O PDF vem do backend para que o documento baixado
seja idêntico ao exibido — gerar no navegador criaria divergência.

### Build

```
Initial total: 288.96 kB (81.67 kB gzip)
```

Componente **lazy**. Um aviso `NG8113` permanece, mas é **pré-existente**
(`shared/numero-animado.component.ts`), não deste trabalho.

---

## 9. Arquivos

### Criados — backend

| Arquivo | Conteúdo |
|---|---|
| `app/api/schemas_relatorios.py` | Contratos Pydantic |
| `app/application/relatorios_consolidacao.py` | Consolidação determinística |
| `app/application/relatorios_servico.py` | IA + persistência |
| `app/application/relatorios_pdf.py` | Renderização PDF |
| `app/api/routers/relatorios.py` | Endpoints |
| `migrations/versions/0017_reports.py` | Tabela `report` |
| `tests/test_relatorios.py` | **46 testes** |

### Criados — frontend

`relatorios.model.ts`, `relatorios.service.ts`, `relatorios.component.{ts,html,scss}`

### Modificados

| Arquivo | Mudança |
|---|---|
| `app/persistence/schema.py` | +`Report` |
| `app/main.py` | +registro do router |
| `app.routes.ts` | +rota `relatorios` |
| `data-access/api.service.ts` | +`baixarArquivo` |
| `pyproject.toml` / env | +`reportlab`, `types-reportlab` |

**Não alterado:** `gemini.py`, `analise_gemini.py`, `intelligence_gemini.py`,
`copilot_*.py`, motor determinístico, cálculo, evidências, auditoria.

**Analyst, Intelligence e Copilot permanecem intactos.**

---

## 10. Testes

### 46 testes — distribuição

| Grupo | Testes | Cobre |
|---|---|---|
| Contratos | 4 | validade Pydantic, `extra="forbid"` |
| Consolidação | 6 | títulos, rótulos, notas |
| Schema da IA | 4 | **não tem campo numérico** |
| Normalização | 6 | lista/string/tipo inesperado |
| Sem IA | 3 | chave ausente, `incluir_ia=False`, escopo vazio |
| Com IA | 3 | interpretação gerada e persistida |
| Falha da IA | 3 | texto, truncamento, rede |
| PDF | 3 | `%PDF`, `%%EOF`, nome, relatório vazio |
| Persistência | 7 | isolamento, congelamento, paginação |
| **Integridade** | 3 | **domínio, vereditos, escrita isolada** |
| Seções por tipo | 5 | cada tipo tem suas seções |

### A prova de integridade

```python
antes = {"reconciliation": …, "evidence": …, "audit": …, "calculation": …}
for tipo in ("EXECUTIVO", "PERIODO", "SUBSISTEMA", "ANOMALIAS"):
    svc.gerar(usuario_id="u1", tipo=tipo, incluir_ia=True, …)
depois = {…}
assert depois == antes
```

Quatro relatórios gerados **com IA executada** e as contagens de domínio não
mudam. Isso mede o banco — não inspeciona código.

### Suíte completa

```
932 passed, 38 skipped
```

Eram 909. **+46 testes** (os 46 rodam no banco isolado; no banco de teste
recriado, 15 deles são pulados por ausência de dados, o que explica a
diferença de contagem entre as execuções).

---

## 11. Ruff, Mypy, build

| Ferramenta | Resultado |
|---|---|
| Ruff | **All checks passed** |
| Mypy | **Success: no issues found in 67 source files** |
| Build Angular | **PASS** — 288.96 kB inicial |

---

## 12. Migrações e bancos

### Migration 0017

| Item | Valor |
|---|---|
| Nome | `0017_reports` |
| Revisa | `0016_copilot` |
| Operação | **cria tabela nova** |
| Altera dados | **não** |

### Onde foi aplicada

| Banco | Migration | `report` |
|---|---|---|
| **Original** | `0013_source_health` | **ausente** |
| **Isolado** | `0017_reports` | criada |
| Teste | `0017_reports` | criada |

### Integridade — original

| Grandeza | Valor | Baseline |
|---|---|---|
| `event` | 222.096 | 222.096 ✅ |
| `reconciliation` | **7.546** | 7.546 ✅ |
| `evidence_association` | 37.730 | 37.730 ✅ |
| `audit_event` | 32 | 32 ✅ |
| Hash da cadeia | `0f59ea1888091452` | idêntico ✅ |

**O banco original não foi tocado.**

### Integridade — isolado

222.096 eventos · 26.844 reconciliações · 134.220 evidências · 55 auditorias ·
11 cálculos. Idênticos ao baseline.

---

## 13. Um bug real encontrado e corrigido

O filtro de seções era:

```python
secoes=[s for s in secoes if s.kpis or s.linhas or s.series]
```

Uma seção **só com texto** era descartada. Consequência: no relatório de
anomalias sem desvios detectados, a seção "Nenhum desvio acima do limiar"
sumia — e o leitor concluiria que a detecção falhou, quando a ausência de
anomalia **é um resultado**.

Corrigido para incluir `or s.texto`. Descoberto porque um teste assertou
`"anomalias" in ids` e falhou.

---

## 14. Restrições e pendências

| # | Item | Estado |
|---|---|---|
| 1 | **Chamada real ao Gemini** | bloqueada — exige autorização |
| 2 | Interpretação validada em produção | depende de #1 |
| 3 | Orçamento de tokens do Analyst | **não tocado** |
| 4 | Link no menu de navegação | não feito (exigiria alterar o shell) |
| 5 | Testes de componente Angular | não escritos |
| 6 | Formatos além de PDF | não previsto na doc |

### Sobre a pendência 2

A seção interpretativa usa `responseSchema` — o mesmo caminho já corrigido no
Analyst e Intelligence. Mas **nunca foi exercitada contra o provedor real**, e
**herda `max_tokens_saida=1200`**, que já causou `MAX_TOKENS` no Analyst.

Registro como risco. A falha, porém, é **graciosa**: o relatório sai completo
com `FALHA_IA` e o motivo registrado.

---

## 15. Confirmação: zero chamadas reais

| Provedor | Chamadas |
|---|---|
| Gemini | **0** |
| Resend | **0** |
| MCP | **0** |

Todos os testes injetam transporte falso. Os PDFs de amostra foram gerados com
`FLEXCURTAIL_GEMINI_API_KEY` vazia, forçando o caminho sem IA.

---

## 16. Situação final

# `CONCLUÍDO COM RESTRIÇÕES`

**Concluído porque:** backend e frontend implementados e integrados; 4 tipos de
relatório; PDF profissional validado; persistência congelada; isolamento por
usuário; 46 testes; suíte 932; ruff e mypy limpos; build passa; banco original
intacto.

**Com restrições porque:** a interpretação por IA nunca rodou contra o provedor
real. A geração determinística e o PDF são comprovados com dados reais
(26.844 associações de setembro/2025).

---

## 17. Prontidão para validação real

**Sim, tecnicamente pronto.**

| Requisito | Estado |
|---|---|
| Endpoints registrados e documentados | **SIM** — 4 rotas |
| Consolidação com dados reais | **SIM** — validada no isolado |
| PDF em 4 tipos | **SIM** — 0 transbordo |
| Fallback sem IA | **SIM** — testado |
| Fallback com IA falhando | **SIM** — testado |
| Isolamento entre usuários | **SIM** — testado |
| Integridade do domínio | **SIM** — medida |
| Migration só no isolado | **SIM** |

### Antes de autorizar

1. **Ajustar `max_tokens_saida`** — 1.200 é pouco; o relatório executivo tem
   7 KPIs e 26 linhas de tabela no prompt.
2. **Usar `incluir_ia=true` com período de setembro/2025** — o recorte com
   26.844 associações é o que produz interpretação útil.

---

## 18. Próximo passo

O roadmap de IA está completo: Analyst V1 · Intelligence · Copilot ·
Relatórios Inteligentes. O que resta não é nova capacidade, e sim **validação
real** das quatro.

Não iniciei nada além do escopo. Aguardo autorização.
