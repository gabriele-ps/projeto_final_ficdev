# Evidências — #84 Lacunas do contrato OpenAPI encontradas nos wireframes (contrato 1.3.0)

**Branch:** `feat/nucleo/84-lacunas-contrato` · **Agente:** nucleo-arquiteta · **Data:** 13/12/2026

O contrato da F1 está fechado na versão **1.3.0**. Todas as mudanças são aditivas. Há duas exceções justificadas: o estreitamento de `SolicitacaoResumo.situacao` (ADR-006) e o enum `CodigoPendencia` (ADR-007), as duas sobre rotas que ainda não estão implementadas. As rotas de F2 e F3 ficam só no contrato. Até a implementação na fase indicada, a web usa MOCK.

## Decisões por item

Legenda: (a) entra no contrato agora · (b) fica fora da v1 · (c) já está atendido.

| Item | Decisão | Onde ficou | Implementação |
|---|---|---|---|
| L01 Perguntas sem evidência para o curador | (a) parcial: a rota entra agora; o resto do acervo fica na #78 | `GET /v1/acervo/perguntas-sem-evidencia` (`acervo:gerenciar`), `PerguntaSemEvidencia` (agregada e mascarada). Handoff Dados #105 | F2 (#78, #46) |
| L02 Termos vigentes antes do login | (a) | `GET /v1/termos/vigentes` (`catalogo_termos_vigentes`, público e isento de aceite), `TermoVigente` | F1 |
| L03 Link do convite | (a) só documentação | `auth_aceitar_convite`: `?convite=<token>`, token opaco de uso único guardado como hash, removido da URL na hora | F2 (#35); revisão da segurança no PR |
| L04 Quem pode receber atribuição | (a) | `GET /v1/revisao/responsaveis` (`minuta:editar`), `Responsavel`; atribuir a outro usuário → 422 | F2 (#31) |
| L05 Reabertura após decurso | (a) | `SolicitacaoEntrada.protocolo_origem` e `SolicitacaoDetalhe.protocolo_origem` (protocolo novo, com vínculo) | F1 (#28) |
| L06 Formulário pré-preenchido pelo chat | (b) a rota de rascunho fica fora da v1; a parte de anexos entra em (a) | `Mensagem.anexos` mais pré-preenchimento na web (`servico_sugerido`, `conversa_id`, última pergunta). Rascunho por LLM custa tokens e exige guardrail, e o RF não pede | F1 |
| L07 Anexo no chat | (a) decisão de semântica | `mensagens_enviar`: o assistente não lê o anexo na v1 e oferece a solicitação; o upload continua em `solicitacao:propria`. Handoff IA #106 | F1 |
| L08 Marcar todas como lidas | (a) | `PUT /v1/notificacoes/leitura` (`ate` opcional) | F3 (#74) |
| L09 Convites, tags e retenção | (a) convites e retenção só leitura; (b) edição de tags e retenção | `GET /v1/admin/convites`, `DELETE /v1/admin/convites/{id}`, `SituacaoConvite`, `GET /v1/admin/retencao`; tags já saem em `admin_listar_servicos` | F2 (#35) e F3 (#49) |
| L10 Execuções do agente na auditoria | (a) | `GET /v1/admin/auditoria/execucoes` e `/{execucao_id}` (`auditoria:ver`), `ExecucaoAgente` e `ExecucaoAgenteDetalhe`. Handoff IA #106 | F2 |
| L11 Linha do tempo do solicitante | (a) **alta**, ADR-006 | `SituacaoPublica`, `EventoLinhaTempoPublico` e mapeamento em docs/01 §10.2. Nos 409 e no filtro, só a situação pública | F1 (#28), #60 |
| L12 Preferências de acessibilidade (RF27) | (a); a classificação "aceitável na v1" mudou com o achado AC-18 | `GET/PUT /v1/meus-dados/preferencias-acessibilidade`, `PreferenciasAcessibilidade` (4 campos, fora da camada gold) | F3 (#74) |
| L13 Mensagem da complementação | (a) **alta** | `SolicitacaoDetalhe.mensagem_complementacao`; `mensagem_ao_solicitante` vai como está | F1 (#28) |
| L14 `relatorio_id` na notificação | (a) | `Notificacao.relatorio_id` | F2 (#32) |
| L15 Descrição curta e perguntas de exemplo | (a) `perguntas_exemplo`; (c) a descrição curta já é a `descricao` (L21) | `Servico.perguntas_exemplo`. Handoff Dados #105 | F1 (#65) |
| L16 Confirmar o e-mail novo | (a) | `POST /v1/meus-dados/email/confirmacao` (`titular_confirmar_email`); código errado → 422, nunca 401 | F3 (#39) |
| L17 Código e prazo da pendência | (a) **alta**, ADR-007 | `CodigoPendencia` (enum); `Pendencia.prazo`, `fonte_prazo` e `prazo_interno_simulacao` só leitura, calculados pelo domínio | F1/F2 (#31) |
| L18 Tipos de evento da auditoria | (a) enum sem rota nova | `TipoEventoAuditoria`; o filtro `tipo` continua texto (compatível) | F2 |
| L19 Relato de acessibilidade | (a) | `POST /v1/acessibilidade/relatos` (público, sempre anônimo, texto mascarado, 429) e `GET /v1/admin/relatos-acessibilidade` | F3 (#75) |
| L20 Os dois 409 da mesa | (a) | `TransicaoInvalida` com os `type` `transicao-invalida` e `versao-desatualizada`; `Problema.versao_atual` | F2 (#31) |
| L21 = PR #83 (1) `descricao` em `Servico` | (a) | `Servico.descricao` (≤ 160) | F1 (#65) |
| PR #83 (2) `fonte` em `canais_oficiais` | (a) | `canais_oficiais[].fonte` (`FonteDocumento`) | F1 |
| PR #83 (3) fonte separada por prazo | (a), ADR-007 | `ServicoAdmin.prazos` (`PrazosServico` e `PrazoServico`); os campos comuns continuam (leitura conservadora). Handoff Dados #105 | F2 (#35, #44) |

## ADRs
- `docs/adr/ADR-006-situacao-publica.md`: situação pública da solicitação (L11).
- `docs/adr/ADR-007-prazo-da-pendencia.md`: prazo da pendência calculado pelo domínio, com fonte por prazo (L17 e PR #83, ponto 3).

## Handoffs abertos
- #105 Núcleo → Dados: `perguntas_exemplo`, perguntas sem evidência mascaradas, `prazos` com fonte e retenção em `config/dominio/`.
- #106 Núcleo → IA: anexo no chat sem leitura do conteúdo, andamento pela situação pública, `CodigoPendencia` e campos de auditoria das execuções.

## Documentos alterados
- `contracts/openapi.yaml` (1.3.0; o cabeçalho, que dizia 1.0.0, foi corrigido).
- `docs/01-requisitos-e-regras.md`: §10.2 com a tabela de situação pública e uma nota sobre a RN02 e a RN03 no contrato.
- `docs/02-arquitetura-e-fluxogramas.md`: §6 (situação pública, com diagrama) e §4 (tags e retenção só leitura).
- Testes: `tests/unit/test_contrato_openapi.py`, com 19 testes novos que fixam as decisões. `tests/unit/test_dominio_permissoes.py`: `acervo:gerenciar` agora tem rota.

## Execuções (13/12/2026, Linux, Python 3.12, venv local)
```
$ python scripts/verificar_segredos.py --todos
ok: 156 arquivo(s) sem segredos
$ ruff check .
All checks passed!
$ ruff format --check .
137 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q --cov
1036 passed, 17 skipped  (TOTAL de cobertura 99%; os pulados são de integração sem banco e a seed do PR #86)
```

## Pendências
- Revisão da `nucleo-seguranca` sobre o link do convite (L03) e o relato público (L19) no PR.
- Implementação, no domínio, do mapeamento da situação pública (#28) e do erro `versao-desatualizada` em `core/erros` (#31).
- ADR-006 e ADR-007 aguardam aprovação da Gabriele.
