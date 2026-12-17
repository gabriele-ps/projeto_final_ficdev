# Evidências — #84 Lacunas do contrato OpenAPI encontradas nos wireframes (contrato 1.3.0)

**Branch:** `feat/nucleo/84-lacunas-contrato` · **Agente:** nucleo-arquiteta · **Data:** 13/12/2026

O contrato da F1 está fechado na versão **1.3.0**. Todas as mudanças são aditivas. Há duas exceções justificadas: o estreitamento de `SolicitacaoResumo.situacao` (ADR-006) e o enum `CodigoPendencia` (ADR-007), as duas sobre rotas que ainda não estão implementadas. As rotas de F2 e F3 ficam só no contrato. Até a implementação na fase indicada, a web usa MOCK.

## Decisões por item

Legenda: (a) entra no contrato agora · (b) fica fora da v1 · (c) já está atendido.

| Item | Decisão | Onde ficou | Implementação |
|---|---|---|---|
| L01 Perguntas sem evidência para o curador | (a) parcial: a rota entra agora; o resto do acervo fica na #78 | `GET /v1/acervo/perguntas-sem-evidencia` (`acervo:gerenciar`), `PerguntaSemEvidencia` (agregada, mascarada antes da camada gold, até 300 caracteres, frequência ≥ 2). Handoff Dados #105 | F2 (#78, #46) |
| L02 Termos vigentes antes do login | (a) | `GET /v1/termos/vigentes` (`catalogo_termos_vigentes`, público e isento de aceite), `TermoVigente` | F1 |
| L03 Link do convite | (a) só documentação | `auth_aceitar_convite`: `?convite=<token>`, token opaco de uso único guardado como hash, removido da URL na hora; validade de 72 h, hash SHA-256 e risco residual registrado | F2 (#35); revisão da segurança no PR |
| L04 Quem pode receber atribuição | (a) | `GET /v1/revisao/responsaveis` (`minuta:editar`), `Responsavel`; atribuir a outro usuário → 422 | F2 (#31) |
| L05 Reabertura após decurso | (a) | `SolicitacaoEntrada.protocolo_origem` e `SolicitacaoDetalhe.protocolo_origem` (protocolo novo, com vínculo) | F1 (#28) |
| L06 Formulário pré-preenchido pelo chat | (b) a rota de rascunho fica fora da v1; a parte de anexos entra em (a) | `Mensagem.anexos` mais pré-preenchimento na web (`servico_sugerido`, `conversa_id`, última pergunta). Rascunho por LLM custa tokens e exige guardrail, e o RF não pede | F1 |
| L07 Anexo no chat | (a) decisão de semântica | `mensagens_enviar`: o assistente não lê o anexo na v1 e oferece a solicitação; o upload continua em `solicitacao:propria`. Handoff IA #106 | F1 |
| L08 Marcar todas como lidas | (a) | `PUT /v1/notificacoes/leitura` (`ate` opcional) | F3 (#74) |
| L09 Convites, tags e retenção | (a) convites e retenção só leitura; (b) edição de tags e retenção | `GET /v1/admin/convites`, `DELETE /v1/admin/convites/{id}`, `SituacaoConvite`, `GET /v1/admin/retencao`; tags já saem em `admin_listar_servicos` | F2 (#35) e F3 (#49) |
| L10 Execuções do agente na auditoria | (a) | `GET /v1/admin/auditoria/execucoes` e `/{execucao_id}` (`admin_listar_execucoes` e `admin_obter_execucao`, com `auditoria:ver`), `ExecucaoAgente` e `ExecucaoAgenteDetalhe`. Handoff IA #106 | F2 |
| L11 Linha do tempo do solicitante | (a) **alta**, ADR-006 | `SituacaoPublica`, `EventoLinhaTempoPublico` e mapeamento em docs/01 §10.2. Nos 409 (`situacao_atual` e `detail`) e no filtro, só a situação pública; a conversão do 409 fica na #28 | F1 (#28), #60 |
| L12 Preferências de acessibilidade (RF27) | (a); a classificação "aceitável na v1" mudou com o achado AC-18 | `GET/PUT /v1/meus-dados/preferencias-acessibilidade`, `PreferenciasAcessibilidade` (4 campos, fora da camada gold) | F3 (#74) |
| L13 Mensagem da complementação | (a) **alta** | `SolicitacaoDetalhe.mensagem_complementacao`; `mensagem_ao_solicitante` vai como está. As pendências do solicitante vêm só do último pedido humano (`PendenciaPublica`) | F1 (#28) |
| L14 `relatorio_id` na notificação | (a) | `Notificacao.relatorio_id` | F2 (#32) |
| L15 Descrição curta e perguntas de exemplo | (a) `perguntas_exemplo`; (c) a descrição curta já é a `descricao` (L21) | `Servico.perguntas_exemplo`. Handoff Dados #105 | F1 (#65) |
| L16 Confirmar o e-mail novo | (a) | `POST /v1/meus-dados/email/confirmacao` (`titular_confirmar_email`); `senha_atual` obrigatória com `email`; e-mail de outra conta → mesmo 202; código errado → 422, nunca 401; a confirmação revoga as outras sessões | F3 (#39) |
| L17 Código e prazo da pendência | (a) **alta**, ADR-007 | `CodigoPendencia` (enum tolerante a código novo); `PendenciaPublica` sem `FUNDAMENTACAO_INSUFICIENTE`; `Pendencia.prazo`, `fonte_prazo` e `prazo_interno_simulacao` só leitura, calculados pelo domínio | F1/F2 (#31) |
| L18 Tipos de evento da auditoria | (a) enum sem rota nova | `TipoEventoAuditoria`; o filtro `tipo` continua texto (compatível) | F2 |
| L19 Relato de acessibilidade | (a) | `POST /v1/acessibilidade/relatos` (público, anônimo por padrão, ignora `Authorization`, sem IP, teto global de 30/h e 200/dia, `pagina` com pattern) e `GET /v1/admin/relatos-acessibilidade` | F3 (#75) |
| L20 Os dois 409 da mesa | (a) | `TransicaoInvalida` com os `type` `transicao-invalida` e `versao-desatualizada`; `Problema.versao_atual` | F2 (#31) |
| L21 = PR #83 (1) `descricao` em `Servico` | (a) | `Servico.descricao` (≤ 160) | F1 (#65) |
| PR #83 (2) `fonte` em `canais_oficiais` | (a) | `canais_oficiais[].fonte` (`FonteDocumento`) | F1 |
| PR #83 (3) fonte separada por prazo | (a), ADR-007 | `ServicoAdmin.prazos` (`PrazosServico` e `PrazoServico`); os campos comuns continuam (leitura conservadora). Handoff Dados #105 | F2 (#35, #44) |

## Correções da revisão (nucleo-revisor e nucleo-seguranca, 13/12/2026)
| Item | Correção | Onde |
|---|---|---|
| A (alta) | Pendências do solicitante: só as do último `PedidoComplementacao` humano, só em `aguardando_complementacao`; `FUNDAMENTACAO_INSUFICIENTE` nunca é pública (`PendenciaPublica`) e dá 422 no pedido | `SolicitacaoDetalhe`, `RespostaPublicada`, `PedidoComplementacao`, teste `test_pendencias_do_solicitante_so_da_equipe_e_sem_fundamentacao` |
| B | `situacao_atual` **e `detail`** só com a situação pública nas rotas `solicitacoes_*`; o parágrafo de compatibilidade do ADR-006 agora cita a máquina de estados da #29. **Tarefa da #28:** converter o 409 da `MaquinaEstados` quando o ator for o solicitante (comentado na #28) | `info` (decisão 8), `TransicaoInvalida`, ADR-006 |
| C | Relato: anônimo por padrão, ignora `Authorization`, isento de aceite, sem IP; 5 por hora por sessão (na web) e teto global de 30/h e 200/dia (#38); `codigo_suporte` só com opção marcada; aviso de dado sensível; `pagina` com pattern; texto não confiável na rota da equipe | `acessibilidade_registrar_relato`, `RelatoAcessibilidadeEntrada`, `admin_listar_relatos_acessibilidade` |
| D | Máscara nas categorias do RNF-LGPD-03 (#107); pergunta mascarada antes da camada gold, até 300 caracteres, frequência ≥ 2 | relato, `PerguntaSemEvidencia`, rota do acervo |
| E | `senha_atual` obrigatória com `email` (422 genérico); e-mail de outra conta → mesmo 202 e aviso; 409 do `PATCH` = exclusão em andamento; a confirmação revoga as outras sessões e perdeu o 409 | `titular_corrigir`, `titular_confirmar_email`, CHANGELOG |
| F | O cliente tolera `CodigoPendencia` desconhecido | `CodigoPendencia`, ADR-007 |
| G | `atualizada_em` do solicitante = último evento público | `SolicitacaoResumo`, docs/01 §10.2 |
| Baixas | Convite (72 h, reenvio invalida o anterior, SHA-256, sem token em log ou resposta, 409 explicado, risco residual); `ExecucaoAgente.erro` com pattern; preferências de acessibilidade fora das rotas da equipe e do log; reenvio cita a troca de e-mail; `400` em marcar todas como lidas; `admin_listar_execucoes`/`admin_obter_execucao`; unidade fixa por prazo e, na edição, `prazos` não se mistura com nenhum campo de prazo antigo (`fonte_prazo`, `prazo_interno_simulacao`, `prazo_complementacao_dias`, `sla_revisao_dias_uteis`); datas dos ADRs; testes de opcionalidade ampliados; retenção e inventário dos relatos e preferências comentados na #105 (para a #49) | contrato, ADRs, testes |

### Segunda rodada (segurança e revisor, 13/12/2026)
| Item | Correção | Onde |
|---|---|---|
| N1 (segurança) | `frequencia` = número de **pessoas distintas** (contagem por pseudônimo HMAC do usuário na silver); só entram perguntas feitas por 2 pessoas ou mais (#46/#105) | `PerguntaSemEvidencia` |
| N2 (segurança) | `dependentRequired: {email: [senha_atual]}`; `senha_atual` nunca vai para log nem para auditoria | `PATCH /v1/meus-dados`, teste `test_troca_de_email_exige_senha_e_nao_revela_conta` |
| R-N1 (revisor) | `prazos` não se mistura com `fonte_prazo`, `prazo_interno_simulacao`, `prazo_complementacao_dias` nem `sla_revisao_dias_uteis` (`not.anyOf`); SLA só em dias úteis | `ServicoAdminEdicao`, `admin_atualizar_servico`, teste dos prazos |
| R-N2 (revisor) | `pagina` = código da tela dos wireframes (`^[SE][0-9]{2}$`): "Início" daria 422 com o pattern anterior | `RelatoAcessibilidadeEntrada` |
| Sugestões | regra do aceite pendente cita a isenção do relato; `CampoPublico` diz que `pendencias` publica só `PendenciaPublica` | `info`, `CampoPublico` |
| ADRs | ADR-006 e ADR-007 aceitos (decisão da liderança técnica) | `docs/adr/` |

## ADRs
- `docs/adr/ADR-006-situacao-publica.md` (aceito em 13/12/2026): situação pública da solicitação (L11).
- `docs/adr/ADR-007-prazo-da-pendencia.md` (aceito em 13/12/2026): prazo da pendência calculado pelo domínio, com fonte por prazo (L17 e PR #83, ponto 3).

## Handoffs abertos
- #105 Núcleo → Dados: `perguntas_exemplo`, perguntas sem evidência mascaradas, `prazos` com fonte e retenção em `config/dominio/`.
- #106 Núcleo → IA: anexo no chat sem leitura do conteúdo, andamento pela situação pública, `CodigoPendencia` e campos de auditoria das execuções.

## Documentos alterados
- `contracts/openapi.yaml` (1.3.0; o cabeçalho, que dizia 1.0.0, foi corrigido).
- `docs/01-requisitos-e-regras.md`: §10.2 com a tabela de situação pública e uma nota sobre a RN02 e a RN03 no contrato.
- `docs/02-arquitetura-e-fluxogramas.md`: §6 (situação pública, com diagrama) e §4 (tags e retenção só leitura).
- Testes: `tests/unit/test_contrato_openapi.py`, com 25 testes novos que fixam as decisões. `tests/unit/test_dominio_permissoes.py`: `acervo:gerenciar` agora tem rota.

## Execuções (13/12/2026, depois das correções da revisão, Linux, Python 3.12, venv local)
```
$ python scripts/verificar_segredos.py --todos
ok: 159 arquivo(s) sem segredos
$ ruff check .
All checks passed!
$ ruff format --check .
138 files already formatted
$ python scripts/validar_contratos.py
contratos ok
$ pytest -q --cov
1042 passed, 17 skipped  (TOTAL de cobertura 99%; os pulados são de integração sem banco e a seed do PR #86)
```

## Pendências
- Revisão da `nucleo-seguranca` sobre o link do convite (L03) e o relato público (L19) no PR.
- Implementação, no domínio, do mapeamento da situação pública (#28) e do erro `versao-desatualizada` em `core/erros` (#31).
- Resolvido: ADR-006 e ADR-007 aceitos pelo Squad Núcleo em 13/12/2026.
