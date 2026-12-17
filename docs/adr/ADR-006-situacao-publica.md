# ADR-006 — Situação pública da solicitação para o solicitante

**Status:** aceito (13/12/2026) · **Decisão:** liderança técnica (Squad Núcleo) (seguiu a recomendação técnica) · **Proponente:** Squad Núcleo (arquiteta), issue #84 (lacuna L11)

## Contexto
O contrato até a 1.2.0 usava `SituacaoSolicitacao` (os 11 estados internos do docs/01 §10) também nas rotas do solicitante: `SolicitacaoResumo.situacao`, a linha do tempo de `SolicitacaoDetalhe` e o `situacao_atual` dos 409. Com isso, o cidadão poderia receber `reprovada` ou `em_correcao`, que são decisões internas ainda não aprovadas. O RF06 e o RF19 proíbem comunicar decisão não aprovada. O Squad Experiência apontou o risco na #84 (L11): a web teria de lembrar de agrupar os estados, e um esquecimento vazaria a decisão.

## Decisão
1. Novo enum `SituacaoPublica` com 6 valores: `recebida`, `em_processamento`, `aguardando_complementacao`, `respondida`, `cancelada` e `cancelada_por_decurso`. São todos valores que já existiam em `SituacaoSolicitacao`.
2. O **domínio** converte o estado interno para o público (tabela em docs/01 §10.2). `aguardando_revisao`, `aprovada`, `reprovada`, `em_correcao` e `erro_processamento` viram `em_processamento`. A web nunca recebe o estado interno e não faz o mapeamento.
3. `SolicitacaoResumo.situacao` passa a ser `SituacaoPublica`. A linha do tempo do solicitante passa a usar o schema novo `EventoLinhaTempoPublico`: é fechado, não tem `situacao_anterior` e junta em um só os eventos seguidos com a mesma situação pública. Assim, a quantidade de eventos não revela uma reprovação. A mesa de revisão continua com `EventoLinhaTempo`, que mostra o estado interno.
4. Nas rotas `solicitacoes_*`, `situacao_atual` **e `detail`** do 409 usam só a situação pública: o texto nunca cita estado interno. O filtro `situacao` de `GET /v1/solicitacoes` ainda aceita os valores internos, por compatibilidade, mas os converte antes de filtrar.
5. A ferramenta de andamento do chat (SEP10, RN11, issue #60) usa o mesmo serviço do domínio.

## Por que é compatível com a 1.x
Na resposta, o campo passa a trazer um subconjunto dos valores de antes. Um cliente que aceitava `SituacaoSolicitacao` continua aceitando tudo o que chega. Na entrada, nada fica mais restrito. Nenhuma **rota** de solicitação estava implementada até a 1.2.0: só auth e RBAC existem (`src/seplag_ia/api`). Por isso, nenhum consumidor real foi afetado.

**Atenção para a #28:** a máquina de estados da #29 já existe e levanta `TransicaoInvalida` com o estado interno em `situacao_atual` e no `detail` (`src/seplag_ia/dominio/maquina_estados.py`, `_mensagem_invalida` e as checagens de versão e de situação em `aplicar`). Isso está certo para a equipe. Quando o ator for o solicitante, a camada das rotas `solicitacoes_*` (#28) tem de converter `situacao_atual` para a situação pública e trocar o `detail` por um texto que não cite estado interno.

## Alternativas
1. **Só documentar que a web agrupa os estados** (proposta B da L11): não exige mudança no contrato, mas deixa uma regra de LGPD e de negócio no cliente, o que contraria a regra 5 do CONTRIBUTING.md. Descartada.
2. **Valor novo `em_analise`**: é um nome melhor para o cidadão, mas é um valor fora do enum anterior. Um cliente que valida o enum quebraria, então seria preciso uma v2. Descartada. O rótulo "Em análise" fica na web.
3. **Omitir os eventos internos sem juntá-los**: dois eventos `em_processamento` seguidos ainda indicariam que algo voltou. Descartada.

## Consequências
- A favor: a proibição de vazar decisão não aprovada fica fixada pelo contrato e pelo teste das respostas 2xx (`test_rotas_do_solicitante_nao_expoem_estado_interno`). Os 409 dependem da conversão na #28 (acima).
- Contra: o cidadão não distingue "na fila de revisão" de "em correção". Isso é intencional pelo RF19. O domínio ganha um mapeamento a mais, que precisa de teste na #28.
- Implementação: #28 (rotas do solicitante), #60 (ferramenta do chat, Squad IA, handoff aberto na #84).
