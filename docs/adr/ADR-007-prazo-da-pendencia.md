# ADR-007 — Prazo da pendência calculado pelo domínio, com fonte por prazo

**Status:** aceito (13/12/2026) · **Decisão:** liderança técnica (Squad Núcleo) (seguiu a recomendação técnica) · **Proponente:** Squad Núcleo (arquiteta), issue #84 (L17) e PR #83 (ponto 3)

## Contexto
- `Pendencia.codigo` era texto livre e o contrato não dizia quem define `Pendencia.prazo`. O atendente poderia digitar um prazo sem fonte, o que viola a RN02: o prazo só muda com fonte; sem ela, é "prazo interno da simulação".
- O catálogo de serviços (`config/dominio/servicos.json`, PR #83) tem uma só marca `prazo_interno_simulacao` e uma só `fonte_prazo` para dois prazos de natureza diferente: a complementação (RN02, em dias corridos, que o cidadão vê) e o SLA de revisão (RN04, em dias úteis, interno, que pode ter base na LAI). Se só um deles ganhar fonte legal, a marca comum fica errada para o outro.

## Decisão
1. **Prazo da pendência:** o domínio calcula a data limite somando à data do pedido de complementação o prazo de complementação do serviço, em dias corridos no fuso America/Cuiaba. `Pendencia.prazo`, `fonte_prazo` e `prazo_interno_simulacao` são `readOnly`: o valor que o cliente envia é ignorado. O solicitante sempre vê a fonte do prazo ou o aviso "prazo interno da simulação".
2. **Códigos:** `Pendencia.codigo` passa a ser o enum `CodigoPendencia`, com estes valores: `DOC_AUSENTE`, `CAMPO_AUSENTE`, `DOC_ILEGIVEL`, `DOC_INVALIDO`, `INFORMACAO_DIVERGENTE`, `DESCRICAO_INSUFICIENTE`, `FUNDAMENTACAO_INSUFICIENTE` e `OUTRO`. O texto específico vai em `descricao`.
3. **Fonte por prazo:** `ServicoAdmin.prazos` (`PrazosServico`) tem `complementacao` e `sla_revisao`. Cada um é um `PrazoServico` com `dias`, `unidade`, `prazo_interno_simulacao` e `fonte`. A fonte é obrigatória quando o prazo não é de simulação. Os campos antigos continuam:
   - `prazo_interno_simulacao` fica `true` se **qualquer** prazo for de simulação (leitura conservadora);
   - `fonte_prazo` só vem preenchido quando os dois prazos têm a mesma fonte.

   Enquanto o catálogo tiver só a marca comum, os dois prazos herdam essa marca.

## Compatibilidade com a 1.x
- `prazos`, `fonte_prazo` e `prazo_interno_simulacao` em `Pendencia` são campos opcionais novos, então a mudança é aditiva.
- O enum em `Pendencia.codigo` restringe a entrada. Pela regra geral, isso seria incompatível. Aceitamos a mudança na 1.x porque **ainda não existe produtor nem consumidor**:
  - as rotas de revisão não estão implementadas (#31);
  - o `dicionario_resposta.v1.json` do Squad IA ainda não foi publicado (#15, #82).

  O único código citado nos documentos (`DOC_AUSENTE`) foi mantido. Depois da 1.3.0, código novo entra só como valor novo do enum, e **o cliente tolera código desconhecido**, mostrando um rótulo genérico (como o de `OUTRO`).
- `FUNDAMENTACAO_INSUFICIENTE` é interna (RN06): o schema `PendenciaPublica` a exclui do que vai ao solicitante (`SolicitacaoDetalhe.pendencias`, `RespostaPublicada.pendencias`), e `PedidoComplementacao` com ela → 422.

## Alternativas
1. **O atendente digita o prazo e o domínio só valida:** a fonte teria de ser enviada a cada pedido e o erro humano seria possível. Descartada.
2. **Catálogo de códigos em `config/dominio/` lido por uma rota:** fica flexível, mas a lista é pequena e estável. Um enum no contrato é mais simples e é verificado por teste. Descartada na v1.
3. **Separar os prazos só quando a #44 trouxer a primeira fonte:** adia o problema, mas `Pendencia.fonte_prazo` já precisa saber qual prazo cita. Por isso, a forma fica decidida agora.

## Consequências
- O RN02 fica garantido pelo código: nenhum prazo chega ao cidadão sem fonte ou sem a marca de simulação.
- O Squad Dados pode adotar `prazos` no `servicos.json` quando a #44 encontrar fonte para só um dos prazos (handoff aberto na #84). Até lá, a API deriva `prazos` dos campos comuns.
- O Squad IA usa `CodigoPendencia` no `DicionarioResposta` (#15, #82).
