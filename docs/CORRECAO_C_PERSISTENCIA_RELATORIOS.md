# Correção C — persistência de Relatórios

**Data:** 29/11/2026 · **Correção:** `CONCLUÍDA` ·
**Testes novos:** 9 · **Suíte:** `1216 passed`

---

## 1. Causa raiz

### O contrato estava documentado — e foi violado

`app/core/db.py`, `dependencia_sessao`:

```python
def dependencia_sessao() -> Iterator[Session]:
    """Dependência do FastAPI: uma sessão por requisição.

    A rota faz `commit()` quando a operação é mutável. Esta dependência garante
    que **nenhuma** transação sobreviva à requisição:

      - sucesso sem commit -> rollback (nada fica pela metade);
      - exceção -> rollback e propagação;
      - sempre -> rollback final e `close()`.
    """
    s = get_session_factory()()
    try:
        yield s
    except Exception:
        s.rollback()
        raise
    finally:
        with suppress(Exception):
            s.rollback()          # ← descarta o insert não confirmado
        s.close()
```

**A rota `POST /reports` não chamava `commit()`.**

### A sequência exata

```
1. ServicoRelatorios.gerar()
       self.s.add(Report(...))     ← INSERT na transação
       self.s.flush()              ← envia ao banco, obtém o id
       return relatorio            ← devolve o objeto com id

2. Rota retornava o objeto (sem commit)
       HTTP 200 com o id RP-xxxx

3. dependencia_sessao, no finally
       s.rollback()                ← DESCARTA o insert
       s.close()

4. GET /reports/{id}
       404 — o registro nunca existiu de fato
```

**Por que a resposta era 200:** o `flush()` faz o `INSERT` chegar ao banco
dentro da transação, e o objeto em memória já tem o `id`. A serialização da
resposta funcionava. **Só a durabilidade faltava.**

### Sintomas em produção

| Rota | Antes |
|---|---|
| `POST /reports` | 200 (parecia funcionar) |
| `GET /reports` | histórico **sempre vazio** |
| `GET /reports/{id}` | **404** |
| `GET /reports/{id}/export` | **404**, sem PDF |

**O usuário gerava um relatório que nunca podia reabrir nem exportar.**

### Por que a suíte não pegou

`test_relatorios.py` tem 46 testes, incluindo `test_relatorio_persistido_com_ia`.
Mas ele chama o **serviço direto** e faz o `flush()` sozinho:

```python
svc = ServicoRelatorios(sessao_db, cliente=c)
r = svc.gerar(...)
sessao_db.flush()          # ← o teste confirma o que a rota não confirmava
reg = sessao_db.execute(select(Report).where(Report.id == r.id))...
assert reg is not None     # passa, porque o teste fez o que a rota não fazia
```

**Nenhum teste exercitava o caminho HTTP.** A lacuna era de cobertura, não de
lógica.

---

## 2. Correção aplicada

**Um arquivo, uma linha de código:**

`backend/app/api/routers/relatorios.py`

```diff
     servico = ServicoRelatorios(session)
-    return servico.gerar(
+    relatorio = servico.gerar(
         usuario_id=usuario.id,
         tipo=corpo.tipo,
         de=de,
         ate=ate,
         subsistema=corpo.subsistema,
         incluir_ia=corpo.incluir_ia,
     )
+    # Sem isto o `rollback()` da dependência descarta o relatório recém-criado.
+    session.commit()
+    return relatorio
```

Mais uma docstring de 20 linhas explicando o defeito e a decisão.

---

## 3. Estratégia transacional adotada

### Onde ficou a responsabilidade: **na rota**, não no serviço

| Opção considerada | Por que não |
|---|---|
| `commit()` dentro do serviço | quebraria o padrão do projeto (serviço opera na sessão; rota delimita a transação) e impediria compor o serviço numa transação maior |
| `commit()` na dependência | inverteria o contrato documentado — rotas de leitura também commitariam, e uma falha posterior na mesma requisição não poderia mais desfazer |
| **`commit()` na rota** | **mesmo padrão das outras rotas mutáveis** (`operacao.py` tem 3+) |

### A consistência com o resto do projeto

| Rota mutável | Commit |
|---|---|
| `operacao.py:236` | `session.commit()` |
| `operacao.py:292` | `session.commit()` |
| `operacao.py:359` | `session.commit()` |
| **`relatorios.py` (POST /reports)** | **`session.commit()`** ← corrigido |

**A rota de relatórios era a única exceção.** Agora segue o padrão.

### Garantia de atomicidade preservada

O `commit()` vem **depois** de `servico.gerar()`. Se algo falhar antes — validação
de período, geração, IA — a exceção sobe, a dependência faz `rollback()` e
**nada é persistido**.

Se a falha ocorrer **depois** do `commit()` (impossível na rota atual, que só
retorna), o registro já estaria durável — comportamento correto para uma
operação que já foi confirmada.

**Testado:** o cenário 6 injeta uma falha após o insert e confirma que a
contagem de `report` não muda.

---

## 4. Testes

`backend/tests/test_relatorios_persistencia_http.py` — **9 testes**.

### Os 7 cenários exigidos

| # | Cenário | Teste | Resultado |
|---|---|---|---|
| 1 | POST retorna sucesso | `test_1_post_retorna_sucesso` | **PASSED** |
| 2 | Relatório persistido no banco | `test_2_relatorio_persistido_no_banco` | **PASSED** |
| 3 | Nova sessão consulta o registro | `test_3_nova_sessao_consulta_o_registro` | **PASSED** |
| 4 | Exportação recupera o relatório | `test_4_exportacao_recupera_o_relatorio` | **PASSED** |
| 5 | PDF com conteúdo válido | `test_5_pdf_exportado_tem_conteudo_valido` | **PASSED** |
| 6 | Falha não deixa transação parcial | `test_6_falha_apos_gerar_desfaz_a_transacao` | **PASSED** |
| 7 | Testes existentes continuam aprovados | suíte completa | **PASSED** |

Mais 2 testes de contrato (`TestContratoTransacional`) que travam o padrão:

- a rota precisa ter `session.commit()`
- a dependência precisa fazer `rollback()` no `finally`
- `operacao.py` continua commitando (referência)

### Como o teste 2 prova a durabilidade

**Não usa `flush()`.** Abre uma sessão **nova** e consulta:

```python
with sessao("verifica-persistencia") as s:
    reg = s.execute(select(Report).where(Report.id == rid)).scalars().first()
assert reg is not None
```

Se a rota não commitasse, essa sessão nova não enxergaria nada — o `rollback()`
da requisição teria descartado.

### Como o teste 5 prova o PDF

```python
assert pdf.content.startswith(b"%PDF")
assert len(pdf.content) > 1000
assert pdf.headers["content-type"].startswith("application/pdf")
```

**Não basta 200** — verifica assinatura, tamanho e MIME.

### Como o teste 6 prova a atomicidade

Injeta uma falha logo após `servico.gerar()`:

```python
def gerar_e_explodir(self, **kwargs):
    original(self, **kwargs)
    raise RuntimeError("falha simulada apos o insert")
```

E confirma:

```python
assert depois == antes   # nenhum registro órfão
```

---

## 5. Evidência HTTP real

Execução antes e depois da correção:

### Antes

```
gerar: 200 RP-c7e0d45d1a3d48ad
GET relatorio: 404
export: 404 {"error":{"code":"NOT_FOUND","message":"relatorio nao encontrado"}}
```

### Depois

```
gerar: 200 RP-69637c6aa11b440b
GET novo: 200
PDF: 200 7261 bytes
magic: b'%PDF'
```

**O ciclo completo funciona:** cria → persiste → reabre → exporta.

---

## 6. Resultados da suíte

| Verificação | Resultado |
|---|---|
| `test_relatorios_persistencia_http.py` | **9 passed** |
| **Suíte completa** | **1216 passed, 14 skipped** |
| Ruff | **All checks passed** |
| Mypy | **Success em 69 arquivos** |

### Sobre uma falha transitória observada

Na primeira execução da suíte completa, `test_gemini_integracao::test_forcar_ignora_cache`
falhou. Investiguei:

| Verificação | Resultado |
|---|---|
| Isolado (`test_gemini_integracao.py`) | **11 passed** |
| Junto com meus testes | **20 passed** |
| **3 rodadas consecutivas da suíte completa** | **1216 passed** em todas |

**Foi estado residual da primeira execução**, não regressão. O teste usa cache
de `gemini_analysis` com fixture `autouse` de limpeza; a primeira rodada
encontrou resíduo de execuções anteriores.

**Não é relacionado a Relatórios** — meus testes criam registros em `report`,
não em `gemini_analysis`.

---

## 7. Arquivos modificados

| Arquivo | Alteração |
|---|---|
| `backend/app/api/routers/relatorios.py` | +`session.commit()` + docstring do defeito |
| `backend/tests/test_relatorios_persistencia_http.py` | **novo** — 9 testes |

**Dois arquivos. Nenhuma outra funcionalidade tocada.**

---

## 8. Preservação

| Item | Estado |
|---|---|
| Banco local | **222.096 / 7.546 / 37.730** · `0f59ea1888091452` |
| Supabase | **7.546** · hash idêntico · `report` com **0 linhas** |
| `.env` | 29/11 07:25 — **não alterado** |
| `requirements-prod.txt` | 20:03 — da correção A, não tocado |
| `.gitignore` | 20:07 — da correção B, não tocado |
| Backups | **179 MB intactos** |
| Migrations | **nenhuma** |
| Estrutura de tabelas | **não alterada** |
| Git | **não inicializado** |
| Deploy | **nenhum** |
| Chamadas pagas | **nenhuma** |

**O Supabase tem 0 relatórios** — todos os testes rodaram no banco
descartável `flexcurtail_test`. Nenhum dado de produção foi criado.

---

## 9. Critério de conclusão — atendido

> *"A correção estará concluída somente quando o relatório criado via HTTP
> continuar disponível em uma nova sessão e puder ser exportado com sucesso."*

| Requisito | Evidência |
|---|---|
| Criado via HTTP | `POST /api/v1/reports` → 200 |
| Disponível em nova sessão | `test_3` — sessão independente enxerga o registro |
| Exportado com sucesso | `test_5` — 200, `%PDF`, 7.261 bytes |

**Correção C: CONCLUÍDA.**

---

## 10. Pendências restantes

| # | Item | Estado |
|---|---|---|
| 1 | Publicar frontend na Vercel | pendente |
| 2 | `DATABASE_URL` no Render | pendente |
| 3 | `SECRET_KEY` (`generateValue`) | pendente |
| 4 | `CORS_ORIGINS` | depende de 1 |
| 5 | `config.json` com URL do Render | depende de 6 |
| 6 | Publicar backend no Render | **livre** |
| 7 | Inicializar Git | **livre** |
| 8 | `criar_admin.py` | pendente |

**Nenhum bloqueador de código resta.** As três correções (A, B, C) estão
concluídas e cobertas por teste.

**O projeto está pronto para a sequência de deploy**, aguardando autorização.
